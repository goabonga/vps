#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Checks the registers of the documents, and builds the PDF files of a package.

    documents.py check
    documents.py build <package> [--output <directory>]

A package is a directory with a register.yaml, the metadata of its documents: isms/ itself, and
the directories in it. The PDF files only depend on the commit: two builds of the same commit
give the same bytes.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import tools
from ruamel.yaml import YAML

HOME = tools.HOME
ROOT = HOME.parent
STATES = ("draft", "to be approved", "approved")
# From the most open to the least.
CLASSIFICATIONS = ("public", "internal", "confidential")
FIELDS = {
    "id", "title", "version", "date", "classification", "otherwise", "author", "owner", "approver",
    "state", "next_review", "history",
}  # fmt: skip
IDENTIFIER = re.compile(r"ISMS-[A-Z]{3,4}(-\d{2})?")
VERSION = re.compile(r"\d+\.\d+")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


def packages(home: Path = HOME) -> dict[str, Path]:
    """The name and the directory of each package."""
    found = [home / "register.yaml", *sorted(home.glob("*/register.yaml"))]
    return {register(path.parent)["package"]: path.parent for path in found if path.exists()}


def register(directory: Path) -> dict:
    return YAML(typ="safe").load((directory / "register.yaml").read_text())


def date_error(value: object) -> bool:
    """A date is a text between quotes: Typst and Python then read the same thing."""
    if not isinstance(value, str) or not DATE.fullmatch(value):
        return True
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return True
    return False


def check_document(entry: dict) -> list[str]:
    missing = FIELDS - entry.keys()
    if missing:
        return [f"fields missing: {', '.join(sorted(missing))}"]
    errors = []
    if not IDENTIFIER.fullmatch(entry["id"]):
        errors.append("the identifier has not the form ISMS-XXX or ISMS-XXX-00")
    if entry["state"] not in STATES:
        errors.append(f"unknown state: {entry['state']}")
    unknown = {entry["classification"], entry["otherwise"]} - set(CLASSIFICATIONS)
    if unknown:
        errors.append(f"unknown classification: {', '.join(sorted(unknown))}")
    elif CLASSIFICATIONS.index(entry["otherwise"]) < CLASSIFICATIONS.index(entry["classification"]):
        errors.append("the classification that it would have otherwise is more open than its own")
    if not isinstance(entry["version"], str) or not VERSION.fullmatch(entry["version"]):
        errors.append("the version must be a text such as '0.1'")
        return errors
    if date_error(entry["date"]) or date_error(entry["next_review"]):
        errors.append("a date must be a text such as '2026-12-24'")
        return errors
    if entry["next_review"] <= entry["date"]:
        errors.append("the next review is not after the date")
    history = entry["history"]
    if not history or history[-1]["version"] != entry["version"]:
        errors.append("the last line of the history is not the version of the document")
    elif history[-1]["date"] != entry["date"]:
        errors.append("the last line of the history has not the date of the document")
    approved = entry["state"] == "approved"
    if approved and (not entry["approver"] or date_error(entry.get("approved_on"))):
        errors.append("approved without the name of who approved, and the date")
    if approved and entry["version"].startswith("0."):
        errors.append("an approved document is at least 1.0")
    if not approved and not entry["version"].startswith("0."):
        # Only the revision of a document that was approved once.
        if "1.0" not in [line["version"] for line in history[:-1]]:
            errors.append("a document that was never approved has a version 0.x")
    if not approved and entry["approver"]:
        errors.append("an approver is named, but the document is not approved")
    return errors


def check(directory: Path) -> list[str]:
    """Everything wrong in the register of a package. An empty list when all is well."""
    documents = register(directory)["documents"]
    errors = [
        f"{entry.get('id', '?')}: {error}" for entry in documents for error in check_document(entry)
    ]
    names = [entry["id"] for entry in documents if "id" in entry]
    errors += [f"{name}: twice in the register" for name in sorted(set(names)) if names.count(name) > 1]
    files = {path.stem for path in (directory / "documents").glob("*.typ")}
    errors += [f"{name}: no file" for name in sorted(set(names) - files)]
    errors += [f"{name}: a file, but not in the register" for name in sorted(files - set(names))]
    return errors


def git(*arguments: str) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), *arguments], check=True, capture_output=True, text=True
    ).stdout.strip()


def edition(package: str) -> dict[str, str]:
    """What the title page says of the source: the release and the commit."""
    changed = bool(git("status", "--porcelain", "--untracked-files=normal", "--", str(HOME)))
    tags = [
        tag for tag in git("tag", "--points-at", "HEAD").split() if tag.startswith(f"{package}-v")
    ]
    return {
        "commit": git("rev-parse", "HEAD") + (" with changes" if changed else ""),
        "edition": tags[-1] if tags and not changed else "working edition, not published",
        "timestamp": git("show", "-s", "--format=%ct", "HEAD"),
    }


def compile_pdf(source: Path, target: Path, source_of: dict[str, str]) -> None:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("TYPST_")}
    command = [
        str(tools.install()), "compile",
        "--root", str(ROOT),
        "--ignore-system-fonts",
        "--jobs", "2",
        "--pdf-standard", tools.toolchain()["pdf"]["standards"],
        "--creation-timestamp", source_of["timestamp"],
        "--input", f"commit={source_of['commit']}",
        "--input", f"edition={source_of['edition']}",
        str(source), str(target),
    ]  # fmt: skip
    subprocess.run(command, check=True, env=environment)


def build(package: str, output: Path) -> None:
    """Builds every document, then the manifest and the checksums, in an empty directory."""
    directory = packages()[package]
    errors = check(directory)
    if errors:
        raise SystemExit("\n".join(errors))
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    source_of = edition(package)
    documents = register(directory)["documents"]
    entries, files = [], []
    for entry in documents:
        target = output / f"{entry['id']}-v{entry['version']}.pdf"
        compile_pdf(directory / "documents" / f"{entry['id']}.typ", target, source_of)
        files.append(target)
        entries.append(
            {
                key: entry[key]
                for key in (
                    "id", "title", "version", "date", "author", "state", "classification",
                    "otherwise",
                )
            }  # fmt: skip
            | {"file": target.name, "sha256": hashlib.sha256(target.read_bytes()).hexdigest()}
        )
    content = {
        "package": package,
        "edition": source_of["edition"],
        "commit": source_of["commit"],
        "approved": all(entry["state"] == "approved" for entry in documents),
        "typst": tools.toolchain()["typst"]["version"],
        "documents": entries,
    }
    manifest = output / "MANIFEST.json"
    manifest.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n")
    files.append(manifest)
    (output / "SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n" for file in files)
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check")
    building = commands.add_parser("build")
    building.add_argument("package", choices=packages())
    building.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    if arguments.command == "check":
        errors = [
            f"{package}: {error}"
            for package, directory in packages().items()
            for error in check(directory)
        ]
        print("\n".join(errors) or "The registers are coherent.")
        return 1 if errors else 0
    output = (arguments.output or HOME / "build" / arguments.package).resolve()
    build(arguments.package, output)
    print(f"{output}: {(output / 'SHA256SUMS').read_text().count('.pdf')} documents")
    return 0


if __name__ == "__main__":
    sys.exit(main())
