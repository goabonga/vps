#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Makes the keys of the OpenBao of an environment, and writes secrets in it.

No secret is ever printed. What this computer keeps is not encrypted: move a copy of the
directory to a safe place, out of the server. Without seal.key, nobody can read the data of
OpenBao, nor its backups.

  init   makes what is missing, and changes nothing that exists:
         - seal.key, which unlocks OpenBao when it starts, and its Secret in the cluster;
         - recovery.key, once OpenBao runs: it gives a root token to who has lost access.
  put    writes a secret of an application: kv/<namespace>/<service>/<name>, in the field
         "value". It is asked for, or read from the standard input. The application must be
         in kubernetes/components/openbao/config/applications to read it.
  make   writes 32 random bytes in base64 as such a secret, unless it exists: a key that is
         replaced loses what it encrypted. Nobody sees them.
  share  writes one new random secret for two applications, that prove themselves to each other
         with it. Nobody sees it. Call it again to replace it, then restart both.

Usage: scripts/openbao.py init <env> [--directory <path>]
       scripts/openbao.py put <namespace>/<service> <name>
       scripts/openbao.py make <namespace>/<service> <name>
       scripts/openbao.py share <namespace>/<service> <namespace>/<service> <name>
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
"""

import argparse
import base64
import getpass
import json
import os
import re
import secrets
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KUBECTL = shlex.split(os.environ.get("KUBECTL", "kubectl"))
NAMESPACE = "--namespace=openbao"
SEAL = "openbao-seal"
# The name of the key in config/server.hcl.
KEY_ID = "1"
NAME = r"[a-z0-9]([a-z0-9-]*[a-z0-9])?"

# Runs in the pod, whose certificate has the rights of config/admin.hcl.
LOGIN = "set -eu; BAO_TOKEN=$(bao login -method=cert -token-only name=admin); export BAO_TOKEN; "
RECOVERY = "bao write -format=json sys/rotate/recovery/init secret_shares=1 secret_threshold=1"


def fail(message):
    sys.exit(f"openbao.py: {message}")


def kubectl(*arguments, content=None):
    run = subprocess.run([*KUBECTL, *arguments], input=content, stdout=subprocess.PIPE, text=True, check=False)
    if run.returncode:
        fail(f"kubectl {' '.join(arguments[:3])} failed")
    return run.stdout


def in_pod(script, content=None):
    # Quoted, as ssh gives the command to a shell.
    quoted = shlex.quote(script) if Path(KUBECTL[0]).name == "ssh" else script
    return kubectl(NAMESPACE, "exec", "--stdin", "openbao-0", "--container=configure", "--", "sh", "-c", quoted, content=content)


def save(path, content):
    """Writes a new file that only its owner reads, and never over another one."""
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())


def make_seal(directory):
    path = directory / "seal.key"
    found = kubectl(NAMESPACE, "get", "secret", SEAL, "--ignore-not-found", "--output=json")
    if found.strip():
        if not path.exists():
            fail(f"the cluster has a key that {directory} does not hold: put seal.key back there")
        if base64.b64decode(json.loads(found)["data"][KEY_ID]) != path.read_bytes():
            fail(f"the key of the cluster is not the one of {directory}")
        return
    if not path.exists():
        save(path, secrets.token_bytes(32))
    if not kubectl("get", "namespace", "openbao", "--ignore-not-found", "--output=name").strip():
        kubectl("create", "namespace", "openbao")
    manifest = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": SEAL, "namespace": "openbao"},
        "data": {KEY_ID: base64.b64encode(path.read_bytes()).decode()},
    }
    # By its input: arguments are visible to other programs. Not "apply", which would keep a
    # copy of the key in an annotation.
    kubectl("create", "--filename=-", content=json.dumps(manifest))


def make_recovery(directory):
    """True once the recovery key is there, false while OpenBao does not run."""
    path = directory / "recovery.key"
    ready = kubectl(NAMESPACE, "get", "pod", "openbao-0", "--ignore-not-found", "--output=json").strip()
    conditions = json.loads(ready).get("status", {}).get("conditions", []) if ready else []
    if not any(c["type"] == "Ready" and c["status"] == "True" for c in conditions):
        return False
    made = json.loads(in_pod("bao status -format=json"))["n"] > 0
    if made != path.exists():
        fail(f"OpenBao {'has' if made else 'has not'} a recovery key, and {path} {'does not exist' if made else 'does'}")
    if not made:
        answer = json.loads(in_pod(LOGIN + RECOVERY))
        save(path, answer["data"]["keys_base64"][0].encode())
    return True


def init(options):
    default = Path.home() / ".local/share/goabonga-vps/openbao" / options.environment
    directory = (options.directory or default).resolve()
    if directory.is_relative_to(ROOT):
        fail("the keys must stay out of the repository")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    make_seal(directory)
    if make_recovery(directory):
        print(f"OpenBao has all its keys. {directory} holds them: keep a copy out of the server.")
        return
    print(f"The key of OpenBao is in the cluster and in {directory}: keep a copy out of the server.")
    print(f'Set openbao_replicas to "1" in kubernetes/environments/{options.environment}/openbao.yaml if it is not.')
    print("Once OpenBao runs, run this again: it makes the recovery key.")


def write(path, value):
    """Writes a secret, which goes through the standard input of the command."""
    in_pod(f"{LOGIN}bao kv put {path} value=- > /dev/null", content=value)
    print(f"{path} is written.")


def secret_path(application, name):
    if not re.fullmatch(f"{NAME}/{NAME}", application) or not re.fullmatch(NAME, name):
        fail("names are made of lowercase letters, digits and hyphens")
    return f"kv/{application}/{name}"


def make(options):
    path = secret_path(options.application, options.name)
    # OpenBao refuses the first version of what has one already, also when two ask together.
    script = (
        f"{LOGIN}if said=$(bao kv put -cas=0 {path} value=- 2>&1 > /dev/null); then echo made; "
        'else case $said in *check-and-set*) echo kept;; *) echo "$said" >&2; exit 1;; esac; fi'
    )
    said = in_pod(script, content=base64.b64encode(secrets.token_bytes(32)).decode()).strip()
    print(f"{path} is written." if said == "made" else f"{path} exists: it is kept.")


def share(options):
    paths = [secret_path(application, options.name) for application in (options.application, options.other)]
    value = secrets.token_urlsafe(48)
    # When the second one fails, both are written again by another call.
    for path in paths:
        write(path, value)


def put(options):
    path = secret_path(options.application, options.name)
    value = getpass.getpass(f"Value of {path}: ") if sys.stdin.isatty() else sys.stdin.read().removesuffix("\n")
    if not value:
        fail("the value is empty")
    write(path, value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(required=True)
    action = actions.add_parser("init")
    action.add_argument("environment", choices=sorted(p.name for p in (ROOT / "kubernetes/environments").iterdir()))
    action.add_argument("--directory", type=Path, help="~/.local/share/goabonga-vps/openbao/<env> by default")
    action.set_defaults(run=init)
    action = actions.add_parser("put")
    action.add_argument("application", help="<namespace>/<service>")
    action.add_argument("name")
    action.set_defaults(run=put)
    action = actions.add_parser("make")
    action.add_argument("application", help="<namespace>/<service>")
    action.add_argument("name")
    action.set_defaults(run=make)
    action = actions.add_parser("share")
    action.add_argument("application", help="<namespace>/<service>")
    action.add_argument("other", help="<namespace>/<service>")
    action.add_argument("name")
    action.set_defaults(run=share)
    options = parser.parse_args()
    os.umask(0o077)
    options.run(options)


if __name__ == "__main__":
    main()
