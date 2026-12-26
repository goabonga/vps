#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Makes the internal authority of an environment, that step-ca serves in its cluster.

The key of the root stays on this computer, encrypted by a password that is asked for: back
up its directory, and keep it out of the cluster. The cluster gets an intermediate, signed
by the root, and the key that step-issuer proves itself with, each with a password made
here that is never shown.

  init   makes what is missing, and changes nothing that exists. It prints the settings of
         kubernetes/environments/<env>/, which are public. When the environment reads them
         in its cluster, as development does, it also puts them there.
  renew  signs a new intermediate with the same root, and restarts step-ca. What the
         previous one signed stays valid.

Usage: scripts/step-ca.py init|renew <env> [--directory <path>] [--root-password-file <path>]
  KUBECTL  how to reach the cluster, "kubectl" by default, for instance
           "ssh <host> sudo k3s kubectl"
  STEP     the command of Smallstep, "step-cli" or "step" by default
"""

import argparse
import base64
import json
import os
import secrets
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KUBECTL = shlex.split(os.environ.get("KUBECTL", "kubectl"))
INTERMEDIATE = ("step-ca", "step-ca-intermediate")
PROVISIONER = ("step-ca", "step-ca-provisioner")
PASSWORD = ("cert-manager", "step-issuer-password")
# What Flux reads, in the environments that name it.
SETTINGS = "step-ca-settings"
ROOT_LIFETIME = "175200h"  # 20 years
INTERMEDIATE_LIFETIME = "17520h"  # 2 years

# Devices trust the root: whoever takes the intermediate must not be able to sign a name of
# the Internet with it.
TEMPLATE = """{
  "subject": {{ toJson .Subject }},
  "keyUsage": ["certSign", "crlSign"],
  "basicConstraints": {"isCA": true, "maxPathLen": 0},
  "nameConstraints": {
    "critical": true,
    "permittedDNSDomains": ["svc", "svc.cluster.local", "%s"],
    "excludedIPRanges": ["0.0.0.0/0", "::/0"]
  }
}
"""


def fail(message):
    sys.exit(f"step-ca.py: {message}")


def step_command():
    """The command of Smallstep: other programs are named "step" too."""
    for name in [os.environ["STEP"]] if "STEP" in os.environ else ["step-cli", "step"]:
        if shutil.which(name):
            run = subprocess.run([name, "version"], capture_output=True, text=True, check=False)
            if "Smallstep" in run.stdout:
                return name
    return fail("the step command of Smallstep is needed: https://smallstep.com/docs/step-cli/installation")


def step(*arguments, **options):
    return subprocess.run([step_command(), *map(str, arguments)], check=True, text=True, **options)


def kubectl(*arguments, content=None):
    run = subprocess.run([*KUBECTL, *arguments], input=content, stdout=subprocess.PIPE, text=True, check=False)
    if run.returncode:
        fail(f"kubectl {' '.join(arguments[:3])} failed")
    return run.stdout


def read(secret):
    """The content of a Secret of the cluster, or None."""
    namespace, name = secret
    found = kubectl("--namespace", namespace, "get", "secret", name, "--ignore-not-found", "--output=json")
    if not found.strip():
        return None
    return {key: base64.b64decode(value).decode() for key, value in json.loads(found)["data"].items()}


def write(secret, content):
    """Writes a Secret, given to kubectl by its input: arguments are visible to other programs."""
    namespace, name = secret
    if not kubectl("get", "namespace", namespace, "--ignore-not-found", "--output=name").strip():
        kubectl("create", "namespace", namespace)
    manifest = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name, "namespace": namespace},
        "stringData": content,
    }
    # Not "apply", which would keep a copy of the content in an annotation.
    action = "replace" if read(secret) else "create"
    kubectl(action, "--filename=-", content=json.dumps(manifest))


def write_settings(settings):
    """Gives the public settings to Flux, which applies them at once thanks to the label."""
    metadata = {"name": SETTINGS, "namespace": "flux-system", "labels": {"reconcile.fluxcd.io/watch": "Enabled"}}
    manifest = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": metadata, "data": settings}
    kubectl("apply", "--filename=-", content=json.dumps(manifest))
    print(f"Flux reads these settings in the ConfigMap {SETTINGS} of the cluster.", file=sys.stderr)


def password(path):
    path.write_text(secrets.token_urlsafe(32))
    return path


def make_root(directory, environment, options):
    certificate, key = directory / "root.crt", directory / "root.key"
    if certificate.exists() and key.exists():
        return
    if certificate.exists() or key.exists():
        fail(f"{directory} holds only one of root.crt and root.key")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("The password of the root key is asked once here, then to sign an intermediate.", file=sys.stderr)
    arguments = ["--profile=root-ca", "--kty=EC", "--crv=P-256", f"--not-after={ROOT_LIFETIME}"]
    if options.root_password_file:
        arguments.append(f"--password-file={options.root_password_file}")
    step("certificate", "create", f"vps {environment} root", certificate, key, *arguments, stdout=sys.stderr)


def make_intermediate(directory, environment, options, work):
    template = work / "intermediate.tpl"
    template.write_text(TEMPLATE % options.domain)
    arguments = [
        f"--template={template}",
        f"--ca={directory / 'root.crt'}",
        f"--ca-key={directory / 'root.key'}",
        f"--password-file={password(work / 'password')}",
        f"--not-after={INTERMEDIATE_LIFETIME}",
        "--kty=EC",
        "--crv=P-256",
    ]
    if options.root_password_file:
        arguments.append(f"--ca-password-file={options.root_password_file}")
    names = [work / "tls.crt", work / "tls.key"]
    step("certificate", "create", f"vps {environment} intermediate", *names, *arguments, stdout=sys.stderr)
    write(INTERMEDIATE, {name: (work / name).read_text() for name in ("tls.crt", "tls.key", "password")})


def make_provisioner(work):
    secret = password(work / "provisioner-password")
    public, private = work / "public.json", work / "private.json"
    arguments = ["--kty=EC", "--crv=P-256", "--use=sig", f"--password-file={secret}"]
    step("crypto", "jwk", "create", public, private, *arguments, stdout=sys.stderr)
    compact = step("crypto", "jose", "format", input=private.read_text(), stdout=subprocess.PIPE).stdout
    write(PASSWORD, {"password": secret.read_text()})
    key = json.dumps(json.loads(public.read_text()), separators=(",", ":"))
    write(PROVISIONER, {"key": key, "encrypted-key": compact.strip()})


def check_root(directory, intermediate, work):
    """The intermediate of the cluster must come from the root of this computer."""
    certificate = work / "current.crt"
    certificate.write_text(intermediate["tls.crt"])
    try:
        step("certificate", "verify", certificate, f"--roots={directory / 'root.crt'}", stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        fail(f"the cluster has the authority of another root than the one of {directory}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["init", "renew"])
    parser.add_argument("environment", choices=sorted(p.name for p in (ROOT / "kubernetes/environments").iterdir()))
    parser.add_argument("--directory", type=Path, help="~/.local/share/goabonga-vps/step-ca/<env> by default")
    parser.add_argument("--domain", default="goabonga.com", help="the only names outside of the cluster it may sign")
    parser.add_argument("--root-password-file", type=Path, help="instead of asking for it")
    options = parser.parse_args()
    environment = options.environment
    default = Path.home() / ".local/share/goabonga-vps/step-ca" / environment
    directory = (options.directory or default).resolve()
    if directory.is_relative_to(ROOT):
        fail("the root must stay out of the repository")
    os.umask(0o077)
    step_command()

    current = read(INTERMEDIATE)
    if (current or options.action == "renew") and not (directory / "root.crt").exists():
        fail(f"{directory} does not hold the root of this authority")
    with tempfile.TemporaryDirectory(dir="/dev/shm" if Path("/dev/shm").is_dir() else None) as temporary:
        work = Path(temporary)
        if current:
            check_root(directory, current, work)
        if options.action == "renew":
            if not current:
                fail("the cluster has no authority: use init")
            make_intermediate(directory, environment, options, work)
            kubectl("--namespace=step-ca", "rollout", "restart", "statefulset/step-ca")
            print("The new intermediate is in place, and step-ca restarts.")
            return
        make_root(directory, environment, options)
        if not current:
            make_intermediate(directory, environment, options, work)
        # The key and its password only work together.
        if not (read(PROVISIONER) and read(PASSWORD)):
            make_provisioner(work)
    root = base64.b64encode((directory / "root.crt").read_bytes()).decode()
    settings = {"step_ca_root": root, "step_ca_key_id": json.loads(read(PROVISIONER)["key"])["kid"]}
    for name, value in settings.items():
        print(f"{name}: {value}")
    if SETTINGS in (ROOT / "kubernetes/environments" / environment / "step-ca.yaml").read_text():
        write_settings(settings)


if __name__ == "__main__":
    main()
