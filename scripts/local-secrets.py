#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Copies the secrets that this project keeps on your computer, and puts them back.

It takes what its inventory names, and nothing else: "list" shows it. It never prints a
secret, and never writes one in clear anywhere but in its place. gpg and pass ask for the
passphrases themselves.

  list    says what a copy would hold and what is missing. It reads no secret.
  export  to a directory, such as a USB stick: one new file, goabonga-vps-<time>.tar.gpg,
          always encrypted with a passphrase. The passphrase is asked once more at the end,
          to open the file that was written and compare it.
          to pass: one entry for each file, under goabonga-vps/.
  check   opens a copy, compares it with this computer, and changes nothing.
  import  puts back what is missing. When a file is already there with another content, it
          writes nothing at all and says which one.

Usage: scripts/local-secrets.py list
       scripts/local-secrets.py export <directory>|pass [--vpn] [--replace] [--allow-remote]
       scripts/local-secrets.py check <file>|pass
       scripts/local-secrets.py import <file>|pass [--replace]
  --without <name>  leaves an item out, or all the ones of a directory of the inventory such
                    as "development". Can be repeated
  --vpn             also takes the authority and the devices of the VPN, that only the server
                    has, through SSH. They are never written in clear on this computer
  --replace         import: replaces the files that differ, and keeps the previous ones in
                    ~/.local/share/goabonga-vps/replaced/<time>/
                    export to pass: replaces the entries that differ, and keeps the previous
                    ones under goabonga-vps/replaced/<time>/
  --allow-remote    writes in a store of pass that has a Git remote
  VPS_HOST          the name or the address of the server, for its line of known_hosts and for
                    --vpn

It ends with 0 when all is done, 1 when something failed, 2 when a parameter is wrong, and 3
when it is done but something required is missing or differs. It needs gpg and ssh-keygen,
and pass or ssh when they are asked for.
"""

import argparse
import io
import os
import re
import secrets
import subprocess
import sys
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import backup
import openbao

SHARE = Path.home() / ".local/share/goabonga-vps"
PREFIX = "goabonga-vps"
VPN_DIRECTORY = "/etc/openvpn/goabonga-vps"
KNOWN_HOSTS = "production/ssh/known_hosts"
SIGNING_KEY = "production/signing-key.asc"
VPN = "production/vpn.tar"
README = "README"
HOST = r"[A-Za-z0-9][A-Za-z0-9.:-]*"
# Everything together takes less than 100 KiB.
LIMIT = 16 * 1024 * 1024
NOW = datetime.now(UTC).strftime(backup.TIME)


class Item(NamedTuple):
    name: str  # in the copy
    path: Path | None  # on this computer
    required: bool = True
    mode: int = 0o600


def inventory():
    root, ssh = openbao.ROOT, Path.home() / ".ssh"
    items = [
        Item("production/infra/env", root / "infra/.env"),
        Item("production/ssh/ovh_vps", ssh / "ovh_vps"),
        Item("production/ssh/ovh_vps.pub", ssh / "ovh_vps.pub", required=False, mode=0o644),
        # The key of the pipelines, when they have their own.
        Item("production/ssh/ovh_vps.ci", ssh / "ovh_vps.ci", required=False),
        Item("production/ssh/ovh_vps.ci.pub", ssh / "ovh_vps.ci.pub", required=False, mode=0o644),
        # Only the lines of the server.
        Item(KNOWN_HOSTS, ssh / "known_hosts", required=False, mode=0o644),
        # Only the keys that Flux trusts.
        Item(SIGNING_KEY, None),
        Item(VPN, None, required=False),
        Item("development/ssh/id_ed25519", root / ".dev/ssh/id_ed25519", required=False),
        Item("development/ssh/id_ed25519.pub", root / ".dev/ssh/id_ed25519.pub", required=False, mode=0o644),
    ]
    for environment in backup.ENVIRONMENTS:
        required = environment == "production"
        for name in ("step-ca/root.crt", "step-ca/root.key", "openbao/seal.key", "openbao/recovery.key", "backup/postgresql.crt", "backup/postgresql.key"):
            program, file = name.split("/")
            items.append(Item(f"{environment}/{name}", SHARE / program / environment / file, required))
        # The state of the bootstrap has it too.
        items.append(Item(f"{environment}/backup/storage.json", SHARE / "backup" / environment / "storage.json", False))
    return sorted(items)


ITEMS = {item.name: item for item in inventory()}


def fail(message):
    sys.exit(f"local-secrets.py: {message}")


def say(state, name, detail=""):
    print(f"{state:<11} {name}{f': {detail}' if detail else ''}")


def call(*command, content=None, **options):
    """Runs a command, and keeps what it writes."""
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")} | {"LC_ALL": "C"}
    if "GPG_TTY" not in environment:
        # The standard input is not the terminal, where the passphrase is asked.
        for stream in (0, 2):
            if os.isatty(stream):
                environment["GPG_TTY"] = os.ttyname(stream)
                break
    source = {"input": content} if content is not None else {"stdin": subprocess.DEVNULL}
    captured = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE} | options
    return subprocess.run(command, env=environment, check=False, **source, **captured)


def reason(done):
    """What gpg says when it fails, alone or called by pass. It does not quote what it reads."""
    lines = [line for line in done.stderr.decode(errors="replace").splitlines() if line.startswith("gpg: ")]
    return f" ({lines[-1].removeprefix('gpg: ')})" if lines else ""


# ---- What is on this computer -----------------------------------------------------------


def primary_keys(listing, secret=False):
    """The fingerprints of the primary keys that gpg lists."""
    found, wanted = set(), False
    for line in listing.decode(errors="replace").splitlines():
        fields = line.split(":")
        if fields[0] in ("pub", "sec"):
            # The keyring says "+" when it holds the secret half: not a stub, nor a card.
            wanted = not secret or fields[14] == "+"
        elif fields[0] == "fpr" and wanted:
            found.add(fields[9])
            wanted = False
    return found


def trusted_keys():
    """The keys that sign the deployments, from the file that Flux gets."""
    listing = call("gpg", "--batch", "--with-colons", "--show-keys", openbao.ROOT / "inventories/signing-key.asc")
    found = primary_keys(listing.stdout)
    if listing.returncode or not found:
        fail("gpg does not read inventories/signing-key.asc")
    return found


def my_signing_keys():
    listed = (call("gpg", "--batch", "--with-colons", "--list-secret-keys", key) for key in trusted_keys())
    return set().union(*(primary_keys(listing.stdout, secret=True) for listing in listed))


def server():
    host = os.environ.get("VPS_HOST", "")
    if host and not re.fullmatch(HOST, host):
        fail("VPS_HOST is not a name nor an address")
    return host


def known_lines(host):
    """The lines of the server in known_hosts, by number, with its name in clear."""
    path = ITEMS[KNOWN_HOSTS].path
    if not host or not path.exists():
        return {}
    found, number = {}, 0
    for line in call("ssh-keygen", "-F", host, "-f", path).stdout.decode(errors="replace").splitlines():
        if mark := re.fullmatch(r"# Host .* found: line (\d+).*", line):
            number = int(mark[1])
        elif not line.startswith(("#", "@")):
            found[number] = " ".join([host, *line.split()[1:3]])
    return found


def host_of(content):
    return content.decode().split(" ", 1)[0]


def read(item, host=""):
    """What this computer has of an item, or None."""
    if item.name == KNOWN_HOSTS:
        return "".join(f"{line}\n" for line in sorted(set(known_lines(host).values()))).encode() or None
    if item.name == SIGNING_KEY:
        keys = my_signing_keys()
        if not keys:
            return None
        # It stays protected by its own passphrase, that the agent asks for.
        done = call("gpg", "--armor", "--export-secret-keys", *sorted(keys))
        if done.returncode or primary_keys(call("gpg", "--batch", "--with-colons", "--show-keys", content=done.stdout).stdout) != keys:
            fail(f"gpg did not give the key that signs{reason(done)}. --without {SIGNING_KEY} goes on without it")
        return done.stdout
    return item.path.read_bytes() if item.path.is_file() else None


def is_here(item):
    """Says whether this computer has an item, without reading it."""
    if item.name == VPN:
        return False
    if item.name == SIGNING_KEY:
        return bool(my_signing_keys())
    return bool(known_lines(server())) if item.name == KNOWN_HOSTS else item.path.is_file()


def compare(item, content):
    """Says whether this computer has the content of a copy: "same", "different" or "missing"."""
    if item.name == SIGNING_KEY:
        # gpg never writes the same key twice in the same way.
        theirs, mine = signing_keys_of(content), my_signing_keys()
        return "same" if theirs == mine else "different" if theirs < mine else "missing"
    mine = read(item, host_of(content) if item.name == KNOWN_HOSTS else "")
    return "missing" if mine is None else "same" if mine == content else "different"


def too_open(item):
    """The mode of a file that others may read, or an empty text."""
    if item.path is None or not item.path.is_file():
        return ""
    mode = item.path.stat().st_mode & 0o777
    return f"its mode is {mode:o}, and should be {item.mode:o}" if mode & ~item.mode & 0o077 else ""


def place(item):
    if item.path is None:
        return "the keyring of gpg" if item.name == SIGNING_KEY else f"{VPN_DIRECTORY}, on the server"
    if item.path.is_relative_to(openbao.ROOT):
        return f"{item.path.relative_to(openbao.ROOT)}, in the repository"
    return f"~/{item.path.relative_to(Path.home())}"


def missing(item):
    """Says that an item is missing, and whether this matters."""
    if item.name == VPN:
        say("not taken", item.name, "only the server has it, --vpn takes it")
    elif item.name == KNOWN_HOSTS and not server():
        say("missing", item.name, "set VPS_HOST to take the line of the server")
    else:
        say("MISSING" if item.required else "missing", item.name, place(item) if item.required else "optional")
    return item.required


def not_in_inventory():
    """Names the files next to the keys that no copy takes, such as a key that was moved away."""
    known = {item.path for item in ITEMS.values()}
    for path in sorted(SHARE.rglob("*")):
        if not path.is_dir() and path not in known and not path.is_relative_to(SHARE / "replaced"):
            say("not taken", f"~/{path.relative_to(Path.home())}", "not in the inventory")


# ---- What is on the server --------------------------------------------------------------


def fetch_vpn():
    host = server()
    if not host:
        fail("--vpn needs VPS_HOST")
    parent, name = VPN_DIRECTORY.rsplit("/", 1)
    options = ["-i", ITEMS["production/ssh/ovh_vps"].path, "-o", "StrictHostKeyChecking=yes"]
    remote = f"sudo tar -C {parent} --sort=name -c {name}"
    # Its questions and its errors go to the terminal.
    done = call("ssh", *options, f"ubuntu@{host}", remote, stderr=None)
    try:
        with tarfile.open(fileobj=io.BytesIO(done.stdout), mode="r:") as archive:
            names = archive.getnames()
    except tarfile.TarError:
        names = []
    if done.returncode or f"{name}/settings.json" not in names:
        fail("the server did not give the files of the VPN")
    return done.stdout


# ---- The encrypted file -----------------------------------------------------------------


def pack(contents):
    lines = [
        "The secrets of github.com/goabonga/vps, and where each one goes.",
        "scripts/local-secrets.py puts them back. Without it, copy them by hand, for their owner only (umask 077).",
        "",
        *(f"{name}  ->  {place(ITEMS[name])}" for name in contents),
    ]
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, content in {README: "\n".join([*lines, ""]).encode(), **contents}.items():
            member = tarfile.TarInfo(name)
            member.size, member.mode = len(content), 0o600
            member.mtime = int(datetime.now(UTC).timestamp())
            archive.addfile(member, io.BytesIO(content))
    return buffer.getvalue()


def unpack(archive):
    """The files of an archive. It may come from anybody: one wrong name, and nothing is taken."""
    contents = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as opened:
            for member in opened:
                if member.name not in ITEMS and member.name != README:
                    fail(f"refused: the copy holds {member.name!r}, that the inventory does not know")
                if member.type != tarfile.REGTYPE or member.name in contents or member.size > LIMIT:
                    fail(f"refused: {member.name} is there twice, too big, or not a plain file")
                contents[member.name] = opened.extractfile(member).read()
    except (tarfile.TarError, UnicodeError, ValueError):
        fail("refused: this is not a copy made by this script")
    contents.pop(README, None)
    return contents


def encrypt(archive):
    strong = ["--cipher-algo=AES256", "--s2k-mode=3", "--s2k-digest-algo=SHA512", "--s2k-count=65011712"]
    done = call("gpg", "--symmetric", "--compress-algo=none", *strong, "--no-symkey-cache", content=archive)
    if done.returncode or not done.stdout:
        fail(f"gpg did not encrypt the copy{reason(done)}")
    return done.stdout


def decrypt(file):
    """The content of an encrypted file. The passphrase is always asked: it proves that you have it."""
    options = ["--status-fd=2", "--no-symkey-cache", f"--max-output={LIMIT}"]
    done = call("gpg", *options, "--decrypt", content=file)
    status = set(re.findall(r"^\[GNUPG:\] (\w+)", done.stderr.decode(errors="replace"), re.M))
    # gpg also opens a file that is not encrypted, or that anybody encrypted for a public key.
    if "ENC_TO" in status or ("PLAINTEXT" in status and "NEED_PASSPHRASE_SYM" not in status):
        fail("refused: this file is not encrypted with a passphrase")
    if done.returncode or not {"DECRYPTION_OKAY", "GOODMDC"} <= status:
        fail(f"this file does not open: the passphrase is wrong, or the file is damaged{reason(done)}")
    return done.stdout


def export_file(directory, contents):
    archive = pack(contents)
    path = directory / f"{PREFIX}-{NOW}.tar.gpg"
    partial = path.with_name(f"{path.name}.part")
    encrypted = encrypt(archive)
    try:
        openbao.save(partial, encrypted)
        with partial.open("rb") as file:
            # From the stick itself, not from the memory.
            os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            written = file.read()
        print("The copy is written. Its passphrase once more, to check that it opens:", flush=True)
        if decrypt(written) != archive:
            fail("the copy does not hold what was written")
        # A stick has no link, and the name has the time: nothing is there.
        partial.rename(path)
        sync(directory)
    finally:
        partial.unlink(missing_ok=True)
    print(f"{path} is written, and opens. Keep its passphrase somewhere else.")
    if directory.stat().st_dev == Path.home().stat().st_dev:
        print("It is on the same disk as your home: it would be lost with this computer.")


# ---- pass -------------------------------------------------------------------------------


def store():
    return Path(os.environ.get("PASSWORD_STORE_DIR") or Path.home() / ".password-store")


def store_keys():
    """The primary keys that open the entries, which a directory of the store may change."""
    ids = os.environ.get("PASSWORD_STORE_KEY", "").split()
    if not ids:
        found = [path for path in (store() / PREFIX / ".gpg-id", store() / ".gpg-id") if path.is_file()]
        if not found:
            fail('pass has no store: make one with "pass init"')
        ids = [line.split("#")[0].strip() for line in found[0].read_text().splitlines()]
    keys = set()
    for name in filter(None, ids):
        key = primary_keys(call("gpg", "--batch", "--with-colons", "--list-keys", "--", name).stdout)
        if not key:
            fail(f"gpg does not know {name}, for which pass encrypts")
        keys |= key
    return keys


def opens_itself(keys):
    """True when the key that signs is the only one that opens pass: pass cannot be its copy."""
    if not keys <= trusted_keys():
        return False
    say("not taken", SIGNING_KEY, "it opens pass, so pass cannot be its copy. Export it to a USB stick")
    return True


def read_entry(name):
    if not (store() / PREFIX / f"{name}.gpg").is_file():
        return None
    done = call("pass", "show", f"{PREFIX}/{name}")
    if done.returncode:
        fail(f"pass does not open {PREFIX}/{name}{reason(done)}")
    return done.stdout


def write_entry(entry, content):
    done = call("pass", "insert", "--multiline", "--force", entry, content=content)
    if done.returncode or call("pass", "show", entry).stdout != content:
        fail(f"pass did not keep {entry}{reason(done)}")


def read_store(options):
    """The entries of the inventory."""
    contents = {name: read_entry(name) for name in ITEMS if name not in options.without}
    return {name: content for name, content in contents.items() if content is not None}


def check_remote(options):
    directory = store() / PREFIX if (store() / PREFIX).is_dir() else store()
    if not call("git", "-C", directory, "remote").stdout.strip():
        return
    if not options.allow_remote:
        fail("the store of pass has a Git remote: the entries would leave this computer, and stay in its history. --allow-remote accepts it")
    print("The store of pass has a Git remote: the entries leave this computer with the next push, and stay in its history.")


def export_pass(options, contents, keys):
    current = read_store(options)
    same = {name for name in contents.keys() & current.keys() if compare_entry(name, contents[name], current[name])}
    differ = sorted(contents.keys() & current.keys() - same)
    if differ and not options.replace:
        for name in differ:
            say("different", name)
        fail("nothing is written: pass holds something else. --replace replaces it, and keeps the previous entries")
    for name, content in contents.items():
        if name in same:
            say("same", name)
            continue
        if name in current:
            write_entry(f"{PREFIX}/replaced/{NOW}/{name}", current[name])
        write_entry(f"{PREFIX}/{name}", content)
        say("written", name)
    print(f"Only these keys open them, so keep each one out of pass too: {', '.join(sorted(keys))}.")


def compare_entry(name, mine, theirs):
    return signing_keys_of(mine) == signing_keys_of(theirs) if name == SIGNING_KEY else mine == theirs


# ---- Putting back -----------------------------------------------------------------------


def signing_keys_of(content):
    return primary_keys(call("gpg", "--batch", "--with-colons", "--show-keys", content=content).stdout)


def validate(contents):
    """Refuses what would add something else than its name says."""
    if SIGNING_KEY in contents and not set() < signing_keys_of(contents[SIGNING_KEY]) <= trusted_keys():
        fail(f"refused: {SIGNING_KEY} is not a key of inventories/signing-key.asc. --without {SIGNING_KEY} goes on without it")
    if KNOWN_HOSTS in contents:
        lines = contents[KNOWN_HOSTS].decode(errors="replace").splitlines()
        found = [re.fullmatch(rf"({HOST}) [a-z0-9@.-]+ [A-Za-z0-9+/=]+", line) for line in lines]
        if not lines or not all(found) or len({line[1] for line in found}) != 1:
            fail(f"refused: {KNOWN_HOSTS} must hold the lines of one server")


def sync(directory):
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write(path, content, mode, replace):
    """Writes a file at once, with its mode, and never over another one unless asked."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{secrets.token_hex(4)}")
    try:
        openbao.save(temporary, content)
        temporary.chmod(mode)
        if replace:
            temporary.replace(path)
        else:
            os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    sync(path.parent)


def keep(name, path):
    previous = SHARE / "replaced" / NOW / name
    previous.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    openbao.save(previous, path.read_bytes())


def put(item, content, state):
    if item.name == SIGNING_KEY:
        call("gpg", "--batch", "--import", content=content)
        if not signing_keys_of(content) <= my_signing_keys():
            fail("gpg did not take the key")
        return
    if state == "different":
        keep(item.name, item.path)
    if item.name == KNOWN_HOSTS and item.path.exists():
        old = known_lines(host_of(content))
        lines = item.path.read_bytes().splitlines()
        kept = [line + b"\n" for number, line in enumerate(lines, 1) if number not in old]
        write(item.path, b"".join(kept) + content, item.path.stat().st_mode & item.mode, replace=True)
        return
    write(item.path, content, item.mode, replace=state == "different")


# ---- The actions ------------------------------------------------------------------------


def wanted(options):
    return [item for item in ITEMS.values() if item.name not in options.without]


def show(options):
    lost = False
    for item in wanted(options):
        if is_here(item):
            say("ready", item.name, ", ".join(filter(None, [place(item), too_open(item)])))
        else:
            lost |= missing(item)
    not_in_inventory()
    return 3 if lost else 0


def export(options):
    to_pass = options.copy == "pass"
    if to_pass:
        keys = store_keys()
        check_remote(options)
        if SIGNING_KEY not in options.without and opens_itself(keys):
            options.without.add(SIGNING_KEY)
    else:
        directory = Path(options.copy).resolve()
        if not directory.is_dir():
            fail(f"{directory} is not a directory: is the stick mounted?")
        if directory.is_relative_to(openbao.ROOT):
            fail("the copy must stay out of the repository")
    contents, lost = {}, False
    for item in wanted(options):
        if item.name == VPN:
            content = fetch_vpn() if options.vpn else None
        else:
            content = read(item, server())
        if content is None:
            lost |= missing(item)
        elif len(content) > LIMIT // 2:
            fail(f"{item.name} is too big to be a secret")
        else:
            contents[item.name] = content
            say("taken", item.name, too_open(item))
    not_in_inventory()
    if not contents:
        fail("there is nothing to copy")
    if to_pass:
        export_pass(options, contents, keys)
    else:
        export_file(directory, contents)
    if lost:
        print("Something required is missing from this copy: see MISSING above.")
    return 3 if lost else 0


def opened(options):
    """What a copy holds, once it is known to be safe to put back."""
    if options.copy == "pass":
        if SIGNING_KEY not in options.without and opens_itself(store_keys()):
            options.without.add(SIGNING_KEY)
        contents = read_store(options)
    else:
        contents = unpack(decrypt(Path(options.copy).read_bytes()))
        contents = {name: content for name, content in contents.items() if name not in options.without}
    if not contents:
        fail("the copy holds nothing")
    validate(contents)
    return contents


def check(options):
    contents = opened(options)
    wrong = False
    for item in wanted(options):
        if item.name == VPN:
            detail = "to put back on the server" if VPN in contents else "only the server has it"
            say("in copy" if VPN in contents else "not in copy", VPN, detail)
        elif item.name in contents:
            state = compare(item, contents[item.name])
            wrong |= state != "same"
            say({"missing": "only copy"}.get(state, state), item.name, too_open(item))
        elif is_here(item):
            say("NOT IN COPY" if item.required else "not in copy", item.name)
            wrong = True
        else:
            wrong |= missing(item)
    print("The copy and this computer are not the same: see above." if wrong else "The copy opens, and holds the same as this computer.")
    return 3 if wrong else 0


def restore(options):
    contents = opened(options)
    if contents.pop(VPN, None) is not None:
        say("left", VPN, "it goes on the server, see docs/operations/local-secrets.md")
    states = {name: compare(ITEMS[name], content) for name, content in contents.items()}
    if states.get(SIGNING_KEY) == "different":
        states[SIGNING_KEY] = "same"  # the keyring has more keys: nothing to add
    for name, state in states.items():
        path = ITEMS[name].path
        if state != "same" and path and (path.is_symlink() or path.exists() and not path.is_file()):
            fail(f"nothing is written: {path} is not a plain file")
    differ = [name for name, state in states.items() if state == "different"]
    if differ and not options.replace:
        for name in differ:
            say("different", name, place(ITEMS[name]))
        fail("nothing is written: these files hold something else. --replace replaces them, and keeps the previous ones")
    done = []
    for name, state in states.items():
        item = ITEMS[name]
        try:
            if state != "same":
                put(item, contents[name], state)
                done.append(name)
                say("replaced" if state == "different" else "written", name, place(item))
            elif too_open(item):
                item.path.chmod(item.mode)
                done.append(name)
                say("closed", name, f"its mode is now {item.mode:o}")
            else:
                say("same", name)
        except (OSError, SystemExit) as error:
            reason = error.strerror if isinstance(error, OSError) else error
            fail(f"{name} is not written ({reason}). Before it: {', '.join(done) or 'nothing'}. Call it again to go on")
    if differ:
        print(f"The previous files are in {SHARE / 'replaced' / NOW}: delete them once you do not need them.")
    lost = [item.name for item in wanted(options) if item.required and item.name not in contents]
    for name in lost:
        say("NOT IN COPY", name)
    return 3 if lost else 0


def item_names(text):
    found = {name for name in ITEMS if name == text or name.startswith(f"{text.rstrip('/')}/")}
    if not found:
        raise argparse.ArgumentTypeError("a name that list shows, or its directory")
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(required=True)
    for name, action in {"list": show, "export": export, "check": check, "import": restore}.items():
        found = actions.add_parser(name)
        found.set_defaults(run=action)
        if name != "list":
            found.add_argument("copy", help='"pass", or a directory for export and a file for the others')
        found.add_argument("--without", type=item_names, action="append", default=[], metavar="NAME")
        if name in ("export", "import"):
            found.add_argument("--replace", action="store_true")
        if name == "export":
            found.add_argument("--vpn", action="store_true")
            found.add_argument("--allow-remote", action="store_true")
    options = parser.parse_args()
    options.without = set().union(*options.without)
    os.umask(0o077)
    try:
        sys.exit(options.run(options))
    except OSError as error:
        fail(f"{error.filename}: {error.strerror}")
    except KeyboardInterrupt:
        fail("stopped")


if __name__ == "__main__":
    main()
