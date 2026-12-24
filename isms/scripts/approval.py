#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Approves a package, signs a version of it, or verifies a signed one.

    approval.py approve <package>                    only for the owner, in a terminal
    approval.py sign <package> <version> --key <key> only for the owner, in a terminal
    approval.py verify <package> <version>           anyone who has the repository

approve writes who approves and when in the register, and commits it. That commit goes through a
pull request like any other: the pipelines then release the version 1.0.0 and publish its files.

sign makes these files again from the tag, and signs SHA256SUMS, which names every file. The
signature, its time stamp and the checksums are kept in isms/signatures/<package>-v<version>/.
The pipelines hold a key too, the one of the commits: it is refused here, because a signature
that they could make would not prove that the owner approved.
"""

import argparse
import contextlib
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import documents
import tools
from ruamel.yaml import YAML

PENDING = ("TO COMPLETE", "TO VALIDATE")
SENTENCE = "I approve"
# The public half of the key that the pipelines sign with.
PIPELINES = documents.ROOT / "inventories" / "signing-key.asc"
SIGNATURES = documents.HOME / "signatures"


def run(*command: str, cwd: Path | None = None) -> str:
    environment = os.environ | {"ISMS_TOOLS": str(tools.typst_path().parent)}
    done = subprocess.run(
        command, check=True, stdout=subprocess.PIPE, text=True, cwd=cwd or documents.ROOT, env=environment
    )
    return done.stdout


def in_a_terminal() -> None:
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise SystemExit("An approval is a decision: it needs a person in a terminal.")


def agreed(question: str) -> None:
    if input(f"Write '{SENTENCE}' {question}: ").strip() != SENTENCE:
        raise SystemExit("Nothing was approved.")


def pending(directory: Path) -> list[str]:
    """What the documents still ask to the owner."""
    from pypdf import PdfReader

    found = []
    for file in sorted(directory.glob("*.pdf")):
        text = " ".join(page.extract_text() for page in PdfReader(file).pages)
        text = " ".join(text.split())
        count = sum(text.count(mark) for mark in PENDING)
        if count:
            found.append(f"{file.name}: {count}")
    return found


def approve_register(path: Path, approver: str, today: datetime.date) -> None:
    """Writes the approval in every document that waits for it."""
    yaml = YAML()
    yaml.width = 120
    yaml.indent(mapping=2, sequence=4, offset=2)
    register = yaml.load(path.read_text())
    for entry in register["documents"]:
        if entry["state"] == "draft":
            raise SystemExit(f"{entry['id']} is a draft: it cannot be approved")
        if entry["state"] == "approved":
            continue
        version = "1.0" if entry["version"].startswith("0.") else entry["version"]
        entry |= {
            "state": "approved",
            "version": version,
            "date": today.isoformat(),
            "approver": approver,
            "approved_on": today.isoformat(),
            "next_review": today.replace(year=today.year + 1, day=min(today.day, 28)).isoformat(),
        }
        entry["history"].append(
            {"version": version, "date": today.isoformat(), "change": f"Approval by {approver}"}
        )
    with path.open("w") as file:
        yaml.dump(register, file)


def approve(package: str) -> int:
    in_a_terminal()
    if run("git", "status", "--porcelain").strip():
        raise SystemExit("The repository has changes: commit them first.")
    with tempfile.TemporaryDirectory() as directory:
        documents.build(package, Path(directory) / package)
        left = pending(Path(directory) / package)
    if left:
        raise SystemExit("Still to complete or to decide:\n  " + "\n  ".join(left))
    home = documents.packages()[package]
    waiting = [entry for entry in documents.register(home)["documents"] if entry["state"] != "approved"]
    if not waiting:
        raise SystemExit("Every document is approved already.")
    print("\n".join(f"{entry['id']} {entry['version']}  {entry['title']}" for entry in waiting))
    print("\nThis repository is public: the name that you write is published with the documents.")
    approver = input("Your name, as it must appear on the documents: ").strip()
    if not approver:
        raise SystemExit("Nothing was approved.")
    agreed("to approve these documents")
    first = any(entry["version"].startswith("0.") for entry in waiting)
    approve_register(home / "register.yaml", approver, datetime.date.today())
    run("git", "add", str(home / "register.yaml"))
    # A breaking change: multicz then releases the version 1.0.0, the first that is approved.
    run("git", "commit", "--quiet", "-m", f"feat({package}){'!' if first else ''}: approve the documents")
    print("Approved. Open a pull request, then sign the version that it releases.")
    return 0


@contextlib.contextmanager
def built_from_tag(package: str, version: str) -> Iterator[Path]:
    """The files that the sources of a released version give."""
    name = f"{package}-v{version}"
    with tempfile.TemporaryDirectory() as directory:
        clone, output = Path(directory) / "source", Path(directory) / "output"
        run("git", "clone", "--quiet", "--branch", name, str(documents.ROOT), str(clone))
        run(sys.executable, "isms/scripts/documents.py", "build", package, "--output", str(output), cwd=clone)
        yield output


def fingerprints(*arguments: str) -> set[str]:
    listed = run("gpg", "--with-colons", *arguments)
    return {line.split(":")[9] for line in listed.splitlines() if line.startswith("fpr:")}


def approval_key(key: str) -> str:
    """The key that signs an approval: never one that the pipelines hold."""
    found = fingerprints("--list-secret-keys", key)
    if found & fingerprints("--show-keys", str(PIPELINES)):
        raise SystemExit("The pipelines sign with this key: an approval needs a key that only the owner holds.")
    return key


def stamp(signature: Path, url: str) -> None:
    """Asks for the date of a signature. Only its SHA-256 leaves the computer."""
    query = signature.with_name(signature.name + ".tsq")
    answer = signature.with_name(signature.name + ".tsr")
    run("openssl", "ts", "-query", "-data", str(signature), "-sha256", "-cert", "-out", str(query))
    # The address is in toolchain.yaml.
    request = urllib.request.Request(  # noqa: S310
        url, data=query.read_bytes(), headers={"Content-Type": "application/timestamp-query"}
    )
    with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
        answer.write_bytes(reply.read())
    text = run("openssl", "ts", "-reply", "-in", str(answer), "-text")
    query.unlink()
    if "Status: Granted" not in text:
        raise SystemExit(f"the time stamp was refused:\n{text}")


def sign(package: str, version: str, key: str, with_stamp: bool) -> int:
    in_a_terminal()
    key = approval_key(key)
    kept = SIGNATURES / f"{package}-v{version}"
    if kept.exists():
        raise SystemExit(f"{kept.name} is signed already.")
    with built_from_tag(package, version) as output:
        manifest = json.loads((output / "MANIFEST.json").read_text())
        waiting = [entry["id"] for entry in manifest["documents"] if entry["state"] != "approved"]
        if waiting:
            raise SystemExit(f"Not approved in this version: {', '.join(waiting)}")
        for entry in manifest["documents"]:
            print(f"{entry['sha256'][:16]}  {entry['file']}  {entry['title']}")
        print(f"\nKey of the signature: {key}")
        if with_stamp:
            print(f"Time stamp asked to: {tools.toolchain()['timestamp']['url']}")
        agreed("to sign these files")
        sums = output / "SHA256SUMS"
        signature = sums.with_name("SHA256SUMS.asc")
        run("gpg", "--armor", "--local-user", key, "--output", str(signature), "--detach-sign", str(sums))
        if with_stamp:
            stamp(signature, tools.toolchain()["timestamp"]["url"])
        kept.mkdir(parents=True)
        for file in output.glob("SHA256SUMS*"):
            shutil.copy(file, kept)
    print(f"Signed: {kept}. Commit this directory, and open a pull request.")
    return 0


def verify(package: str, version: str, authority: Path | None) -> int:
    """Checks the signature, then that the tag gives the signed files."""
    kept = SIGNATURES / f"{package}-v{version}"
    sums = kept / "SHA256SUMS"
    signed = run("gpg", "--status-fd", "1", "--verify", str(sums) + ".asc", str(sums))
    line = next(line.split() for line in signed.splitlines() if " VALIDSIG " in line)
    if {line[2], line[-1]} & fingerprints("--show-keys", str(PIPELINES)):
        raise SystemExit("Signed with the key of the pipelines: this is not an approval.")
    answer = kept / "SHA256SUMS.asc.tsr"
    if answer.exists() and authority:
        run("openssl", "ts", "-verify", "-in", str(answer), "-data", str(sums) + ".asc",
            "-CAfile", str(authority))  # fmt: skip
    elif answer.exists():
        print("The time stamp was not checked: give the root of its authority with --authority.")
    with built_from_tag(package, version) as output:
        if (output / "SHA256SUMS").read_text() != sums.read_text():
            raise SystemExit("The files made from the tag are not the signed ones.")
    print(json.dumps({"package": package, "version": version, "signature": "valid", "key": line[-1]}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    parsers = {name: commands.add_parser(name) for name in ("approve", "sign", "verify")}
    for command in parsers.values():
        command.add_argument("package", choices=documents.packages())
    for name in ("sign", "verify"):
        parsers[name].add_argument("version")
    parsers["sign"].add_argument("--key", required=True)
    parsers["sign"].add_argument("--no-timestamp", action="store_true")
    parsers["verify"].add_argument("--authority", type=Path)
    arguments = parser.parse_args()
    if arguments.command == "approve":
        return approve(arguments.package)
    if arguments.command == "sign":
        return sign(arguments.package, arguments.version, arguments.key, not arguments.no_timestamp)
    return verify(arguments.package, arguments.version, arguments.authority)


if __name__ == "__main__":
    sys.exit(main())
