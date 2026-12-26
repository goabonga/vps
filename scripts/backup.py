#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Gives the backups of an environment what they need, and restores them.

It never asks a question, and prints neither a secret nor what a copy holds. It ends with 0
when all is done, 1 when something failed, 2 when a parameter is wrong. The names are the
times of the copies, in UTC, such as 2026-12-24T101502Z.

  init     reads the output "backup" of the bootstrap on its standard input. It makes the key
           of the copies of PostgreSQL if there is none, checks that the accesses of the server
           cannot read nor remove a copy, writes them in OpenBao, and lets the role of the copies
           into the databases. It keeps in the directory:
           - postgresql.key, the only thing that reads these copies: keep it out of the server;
           - storage.json, an access that only reads the buckets.
           Call it again after a change of the accesses.
  open     only lets the role of the copies into the databases: after a database that is new.
  list     lists the copies that can be restored.
  restore  postgresql: into another database, vps_restored, next to the live one, which is not
           touched. With --replace, does "swap" afterwards.
           accounts: the same for the database of the accounts, auth, into auth_restored.
           openbao: replaces everything that OpenBao holds, so it asks for --replace. OpenBao
           must run with the same seal.key.
           The last copy, or the one of --name, or the last one --before a time. With
           --dry-run, gets the copy and checks it, and changes nothing in the cluster.
  swap     gives the name of the live database, vps or auth, to a restored one. The old one stays
           under the name <database>_replaced_<time>, where nobody can connect.

Usage: scripts/backup.py init <env> < backup.json
       scripts/backup.py open <env>
       scripts/backup.py list <env> postgresql|accounts|openbao
       scripts/backup.py restore <env> postgresql|accounts|openbao [--name <name> | --before <name>]
                         [--database <database>] [--replace] [--dry-run]
       scripts/backup.py swap <env> [postgresql|accounts] [--database <database>]
  --directory    where the keys are, ~/.local/share/goabonga-vps/backup/<env> by default
  --show-errors  prints what a command says when it fails. It may show data
  KUBECTL        how to reach the cluster, "kubectl" by default, for instance
                 "ssh <host> sudo k3s kubectl"

It needs curl, openssl and kubectl.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET  # noqa: S405 - the answers of our own storage
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlencode

import openbao

ENVIRONMENTS = sorted(path.name for path in (openbao.ROOT / "kubernetes/environments").iterdir())
# Who writes in the buckets, each one under its own name only.
WRITERS = ("postgresql", "openbao")
# What can be restored: where its copies are, and how their names end.
PLACES = {"postgresql": ("postgresql", ".dump.cms"), "accounts": ("postgresql/auth", ".dump.cms"), "openbao": ("openbao", ".snap")}
TIME = "%Y-%m-%dT%H%M%SZ"
# The databases, and their owners, who have the same name.
LIVE = {"postgresql": "vps", "accounts": "auth"}
# The pod of the database, and not the one that upgrades its files to a new major version.
PRIMARY = "--selector=cnpg.io/cluster=postgresql,cnpg.io/instanceRole=primary,cnpg.io/podRole=instance"
SHOW_ERRORS = False


def fail(message):
    sys.exit(f"backup.py: {message}")


def run(what, command, source=None):
    """The output of a command. Its errors may quote data: they are only shown on demand."""
    done = subprocess.run(command, stdin=source or subprocess.DEVNULL, capture_output=True, check=False)
    if done.returncode:
        if SHOW_ERRORS:
            print(done.stderr.decode(errors="replace"), file=sys.stderr)
        fail(f"{what} failed" + ("" if SHOW_ERRORS else ": --show-errors says why"))
    return done.stdout.decode()


def kubectl(what, *arguments, source=None):
    return run(what, [*openbao.KUBECTL, *arguments], source)


def in_pod(what, namespace, pod, container, script, source=None):
    # Quoted, as ssh gives the command to a shell.
    quoted = shlex.quote(script) if Path(openbao.KUBECTL[0]).name == "ssh" else script
    command = ["exec", "--stdin", pod, f"--container={container}", "--", "sh", "-ec", quoted]
    return kubectl(what, f"--namespace={namespace}", *command, source=source)


# ---- The storage ------------------------------------------------------------------------


def call(storage, access, method, path, query=None, body=None, output=None):
    """Calls the storage: the status, the version that it answers with, and the content."""
    url = f"{storage['endpoint']}/{quote(path)}" + (f"?{urlencode(sorted(query.items()))}" if query else "")
    # Through its standard input: arguments are visible to other programs.
    config = [
        f'url = "{url}"',
        f'request = "{method}"',
        f'user = "{access["access_key_id"]}:{access["secret_access_key"]}"',
        f'aws-sigv4 = "aws:amz:{storage["region"]}:s3"',
        r'write-out = "%{stderr}%{http_code} %header{x-amz-version-id}"',
    ]
    if body:
        digest = base64.b64encode(hashlib.md5(body.encode(), usedforsecurity=False).digest()).decode()
        config += [f'data-raw = "{body}"', f'header = "Content-MD5: {digest}"', 'header = "Content-Type: text/plain"']
    if output:
        config.append(f'output = "{output}"')
    command = ["curl", "--silent", "--config", "-", "--connect-timeout", "10", "--retry", "3"]
    done = subprocess.run(command, input="\n".join(config).encode(), capture_output=True, check=False)
    if done.returncode:
        fail(f"the storage does not answer (curl ends with {done.returncode})")
    status, _, version = done.stderr.decode().partition(" ")
    return int(status), version.strip(), done.stdout


def copies(storage, what):
    """The copies of a program: {name: (bucket, version, size)}, the oldest one first.

    A name is only written once. If somebody writes it again, or hides it, its first version is
    still there: this is the one that counts. A copy that arrived long after the time of its name
    was not sent by the backup.
    """
    found = {}
    place, suffix = PLACES[what]
    for bucket in storage["buckets"].values():
        query = {"versions": "", "prefix": f"{place}/"}
        while True:
            status, _, content = call(storage, storage["access"], "GET", bucket, query)
            if status != 200:
                fail(f"the storage refuses to list {bucket} ({status})")
            answer = ET.fromstring(content)  # noqa: S314
            fields = {"": answer.tag.partition("}")[0].removeprefix("{")}
            for item in answer.findall("Version", fields):
                name = item.findtext("Key", "", fields).removeprefix(f"{place}/")
                if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d{6}Z" + re.escape(suffix), name):
                    continue
                name = name.removesuffix(suffix)
                sent = datetime.fromisoformat(item.findtext("LastModified", "", fields))
                if abs(sent - datetime.strptime(name, TIME).replace(tzinfo=UTC)) > timedelta(minutes=15):
                    continue
                version = (sent, bucket, item.findtext("VersionId", "", fields), int(item.findtext("Size", "0", fields)))
                found[name] = min(found.get(name, version), version)
            if answer.findtext("IsTruncated", "", fields) != "true":
                break
            query["key-marker"] = answer.findtext("NextKeyMarker", "", fields)
            query["version-id-marker"] = answer.findtext("NextVersionIdMarker", "", fields)
    return {name: found[name][1:] for name in sorted(found)}


def check_writer(storage, writer, access):
    """Fails unless the access of the server may add a copy, and do nothing else."""
    for bucket in storage["buckets"].values():
        mine = f"{bucket}/{writer}/check"
        status, version, _ = call(storage, access, "PUT", mine, body="a check of the access")
        if status != 200:
            fail(f"the access of {writer} cannot write in {bucket} ({status})")
        other = next(name for name in WRITERS if name != writer)
        forbidden = {
            "read a copy": ("GET", mine, None, None),
            "list the copies": ("GET", bucket, {"list-type": "2"}, None),
            "list the versions": ("GET", bucket, {"versions": ""}, None),
            "hide a copy": ("DELETE", mine, None, None),
            "remove a copy": ("DELETE", mine, {"versionId": version}, None),
            "write for another program": ("PUT", f"{bucket}/{other}/check", None, "a check of the access"),
        }
        for action, (method, path, query, body) in forbidden.items():
            status, _, _ = call(storage, access, method, path, query, body)
            if status != 403:
                fail(f"the access of {writer} may {action} in {bucket}, or the storage does not say ({status})")


# ---- The actions ------------------------------------------------------------------------


def read_storage(directory):
    path = directory / "storage.json"
    if not path.exists():
        fail(f"{path} does not exist: run init first")
    return json.loads(path.read_text())


def make_key(directory):
    """The key that reads the copies of PostgreSQL, and the certificate that encrypts them."""
    key, certificate = directory / "postgresql.key", directory / "postgresql.crt"
    if key.exists() != certificate.exists():
        fail(f"{directory} has only one of postgresql.key and postgresql.crt: put the other one back")
    if not key.exists():
        # The date does not matter: nobody checks it, and the key has no end.
        subject = ["-subj", "/CN=backup of postgresql", "-days", "36500"]
        files = ["-keyout", str(key), "-out", str(certificate)]
        run("openssl", ["openssl", "req", "-x509", "-newkey", "rsa:4096", "-sha256", "-noenc", *subject, *files])
    return certificate.read_text()


def init(options):
    try:
        given = json.load(sys.stdin)
        storage = {name: given[name] for name in ("endpoint", "region", "buckets")}
        accesses = {name: given["accesses"][name] for name in (*WRITERS, "restore")}
        if not all(access[key] for access in accesses.values() for key in ("access_key_id", "secret_access_key")):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        fail("the standard input is not the output backup of the bootstrap")
    if options.directory.is_relative_to(openbao.ROOT):
        fail("the keys must stay out of the repository")
    options.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    certificate = make_key(options.directory)
    for writer in WRITERS:
        check_writer(storage, writer, accesses[writer])
    print("The accesses of the server may add copies, and nothing else.")
    path = options.directory / "storage.json"
    path.unlink(missing_ok=True)
    openbao.save(path, json.dumps({**storage, "access": accesses["restore"]}).encode())
    openbao.write("kv/postgresql/backup/certificate", certificate)
    for writer in WRITERS:
        openbao.write(f"kv/{writer}/backup/access-key", accesses[writer]["access_key_id"])
        openbao.write(f"kv/{writer}/backup/secret-key", accesses[writer]["secret_access_key"])
    if kubectl("the search of PostgreSQL", "--namespace=postgresql", "get", "pod", PRIMARY, "--output=name"):
        open_databases(options)
    else:
        print("There is no PostgreSQL yet: call open once it runs, or no copy of it can be made.")
    print(f"{options.directory} holds the key of the copies: keep a copy out of the server and of this computer.")
    print(f'Set backup_suspended to "false" in kubernetes/environments/{options.environment}/*-backup.yaml if it is not.')


def open_databases(options):
    for database in LIVE.values():
        if exists(database):
            open_to_backup(database, database)
            print(f"The role of the copies may read the database {database}.")
        else:
            print(f"There is no database {database} yet: call open once it is there, or no copy of it can be made.")


def show(options):
    for name, (bucket, _, size) in copies(read_storage(options.directory), options.what).items():
        print(f"{name}  {size:>12}  {bucket}")


def fetch(options, directory):
    """Gets the wanted copy, decrypted: its name and its file."""
    storage = read_storage(options.directory)
    found = copies(storage, options.what)
    if options.before:
        found = {name: copy for name, copy in found.items() if name < options.before}
    name = options.name or max(found, default=None)
    if name not in found:
        fail("no such copy")
    bucket, version, size = found[name]
    place, suffix = PLACES[options.what]
    path = f"{bucket}/{place}/{name}{suffix}"
    file = directory / "copy"
    status, _, _ = call(storage, storage["access"], "GET", path, {"versionId": version}, output=file)
    if status != 200 or file.stat().st_size != size:
        fail(f"the storage did not give the whole copy ({status})")
    if options.what in LIVE:
        key = options.directory / "postgresql.key"
        if not key.exists():
            fail(f"{key} does not exist: nothing else reads the copies")
        plain = directory / "plain"
        command = ["openssl", "cms", "-decrypt", "-binary", "-inform", "DER", "-inkey", str(key)]
        run("the decryption", [*command, "-in", str(file), "-out", str(plain)])
        return name, plain
    # OpenBao puts the digest of each file in its snapshot.
    try:
        with tarfile.open(file) as snapshot:
            content = {item.name: snapshot.extractfile(item).read() for item in snapshot if item.isfile()}
        sums = dict(line.split()[::-1] for line in content["SHA256SUMS"].decode().splitlines())
        whole = {"meta.json", "state.bin"} <= sums.keys() and all(
            hashlib.sha256(content[item]).hexdigest() == digest for item, digest in sums.items()
        )
    except (tarfile.TarError, EOFError, OSError, KeyError, ValueError):
        whole = False
    if not whole:
        fail("the copy is damaged")
    return name, file


def in_database(what, script, source=None):
    pod = kubectl("the search of the database", "--namespace=postgresql", "get", "pod", PRIMARY, "--output=name").strip()
    if not pod:
        fail("PostgreSQL does not run")
    return in_pod(what, "postgresql", pod, "postgres", script, source)


def sql(what, command, database="postgres"):
    options = "--no-psqlrc --quiet --tuples-only --no-align --set=ON_ERROR_STOP=1"
    return in_database(what, f'psql {options} --dbname={database} --command="{command}"').strip()


def open_to_backup(database, live):
    """The operator lets nobody but the owner connect: the role of the copies needs it too."""
    grant = f"revoke connect on database {database} from public; grant connect on database {database} to backup"
    # In a new PostgreSQL, the operator makes the role a few seconds after the database.
    tries = f'for i in 1 2 3 4 5 6; do psql --no-psqlrc --quiet --dbname=postgres --command="{grant}" && exit 0; sleep 5; done; exit 1'
    in_database("the access of the copies", tries)
    if database != live:
        # The operator has a role of its own for its measures.
        like_live = f"""select format('grant connect on database {database} to %I', pg_get_userbyid(acl.grantee))
          from pg_database, aclexplode(datacl) acl
          where datname = '{live}' and acl.privilege_type = 'CONNECT' and acl.grantee not in (0, datdba)"""  # noqa: S608
        script = f'printf "%s\\n" "{like_live}" "\\gexec" | psql --no-psqlrc --quiet --set=ON_ERROR_STOP=1 --dbname=postgres'
        in_database("the access of the other roles", script)


def exists(database):
    # The parser only accepts names without a special character.
    return sql("the search of the database", f"select 1 from pg_database where datname = '{database}'") == "1"  # noqa: S608


def swap(options):
    if not exists(options.database):
        fail(f"there is no database {options.database}")
    live = LIVE[options.what]
    if not exists(live):
        # The volume was lost, and the operator did not make this database again yet.
        sql("the change of the name", f"alter database {options.database} rename to {live}")
        print(f"{options.database} is now {live}.")
        return
    old = f"{live}_replaced_{datetime.now(UTC):%Y%m%d%H%M%S}"
    begin = time.monotonic()
    # In one command: when the names cannot change, the live database is opened again.
    in_database(
        "the change of the names",
        f"""psql() {{ command psql --no-psqlrc --quiet --output=/dev/null --set=ON_ERROR_STOP=1 --dbname=postgres "$@"; }}
psql --command="alter database {live} with allow_connections false"
if ! psql --command="select pg_terminate_backend(pid) from pg_stat_activity where datname in ('{live}', '{options.database}')" \\
  || ! psql --single-transaction --command="alter database {live} rename to {old}" \\
       --command="alter database {options.database} rename to {live}"; then
  psql --command="alter database {live} with allow_connections true"
  exit 1
fi""",  # noqa: S608 - the parser only accepts names without a special character
    )
    print(f"{options.database} is now {live}, after {time.monotonic() - begin:.0f} seconds without a database. The old one is {old}.")


def restore_database(options, file):
    with file.open("rb") as source:
        in_database("the check of the copy", "pg_restore --file=/dev/null", source)
    if options.dry_run:
        return
    if exists(options.database):
        fail(f"the database {options.database} exists already: remove it, or give another name with --database")
    in_database("the creation of the database", f"createdb --template=template0 --owner={LIVE[options.what]} {options.database}")
    open_to_backup(options.database, LIVE[options.what])
    with file.open("rb") as source:
        in_database(
            "the restoration",
            f"pg_restore --exit-on-error --single-transaction --dbname={options.database}"
            f" || {{ dropdb --force {options.database}; exit 1; }}",
            source,
        )
    sql("the statistics", "analyze", options.database)


def restore_openbao(options, file):
    if options.dry_run:
        return
    with file.open("rb") as source:
        in_pod(
            "the restoration",
            "openbao",
            "openbao-0",
            "configure",
            f"{openbao.LOGIN}bao operator raft snapshot restore -force /dev/stdin",
            source,
        )
    # It starts with the seal.key of the cluster, and applies the policies of the repository.
    kubectl("the restart of OpenBao", "--namespace=openbao", "delete", "pod", "openbao-0")
    state = ["rollout", "status", "statefulset/openbao", "--timeout=180s"]
    kubectl("the start of OpenBao with this copy", "--namespace=openbao", *state)


def restore(options):
    begin = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="backup-") as directory:
        name, file = fetch(options, Path(directory))
        if options.what in LIVE:
            restore_database(options, file)
            target = f"the database {options.database}"
        else:
            restore_openbao(options, file)
            target = "OpenBao"
    seconds = time.monotonic() - begin
    if options.dry_run:
        print(f"The copy {name} of {options.what} is good, and would go into {target}. Nothing changed ({seconds:.0f} seconds).")
        return
    print(f"The copy {name} is in {target}, after {seconds:.0f} seconds.")
    if options.what in LIVE and options.replace:
        swap(options)


def moment(text):
    try:
        datetime.strptime(text, TIME)
    except ValueError:
        raise argparse.ArgumentTypeError("a time is written as 2026-12-24T101502Z") from None
    return text


def database(text):
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", text) or text in (*LIVE.values(), "postgres", "template0", "template1"):
        raise argparse.ArgumentTypeError("a new name, of lowercase letters, digits and underscores")
    return text


def main():
    global SHOW_ERRORS
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(required=True)
    for name, action in {"init": init, "open": open_databases, "list": show, "restore": restore, "swap": swap}.items():
        found = actions.add_parser(name)
        found.set_defaults(run=action)
        found.add_argument("environment", choices=ENVIRONMENTS)
        if name in ("list", "restore"):
            found.add_argument("what", choices=sorted(PLACES))
        if name == "swap":
            found.add_argument("what", choices=sorted(LIVE), nargs="?", default="postgresql")
        if name == "restore":
            wanted = found.add_mutually_exclusive_group()
            wanted.add_argument("--name", type=moment)
            wanted.add_argument("--before", type=moment)
            found.add_argument("--replace", action="store_true")
            found.add_argument("--dry-run", action="store_true")
        if name in ("restore", "swap"):
            found.add_argument("--database", type=database)
        found.add_argument("--directory", type=Path)
        found.add_argument("--show-errors", action="store_true")
    options = parser.parse_args()
    if options.run is restore and options.what == "openbao" and not (options.replace or options.dry_run):
        parser.error("a restoration of openbao replaces all that it holds: ask for it with --replace")
    if "database" in options and not options.database and options.what in LIVE:
        options.database = f"{LIVE[options.what]}_restored"
    default = Path.home() / ".local/share/goabonga-vps/backup" / options.environment
    options.directory = (options.directory or default).resolve()
    SHOW_ERRORS = options.show_errors
    os.umask(0o077)
    options.run(options)


if __name__ == "__main__":
    main()
