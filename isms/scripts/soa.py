#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Checks the statement of applicability, and its proofs in the code.

The 93 controls of Annex A of ISO/IEC 27001:2022 must be there, once each. A control "in place"
needs a proof with a text that the file holds. The proofs are read in the history of this
repository, at the commit that the statement names: a later change of the code neither breaks nor
confirms them, and a new assessment names a new commit.
"""

import re
import subprocess
import sys
from pathlib import Path

import documents
from ruamel.yaml import YAML

FILE = documents.HOME / "data" / "soa.yaml"
EXPECTED = [
    f"A.{theme}.{number}"
    for theme, count in ((5, 37), (6, 8), (7, 14), (8, 34))
    for number in range(1, count + 1)
]
STATES = ("in place", "partial", "planned", "absent", "not applicable")


def load(file: Path = FILE) -> dict:
    return YAML(typ="safe").load(file.read_text())


def git(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(documents.ROOT), *arguments], capture_output=True)


def read(commit: str, path: str) -> str | None:
    """The content of a file, or None when the commit has no such file."""
    done = git("cat-file", "blob", f"{commit}:{path}")
    return done.stdout.decode(errors="replace") if done.returncode == 0 else None


def check_control(control: dict) -> list[str]:
    state = control["state"]
    if state not in STATES:
        return [f"unknown state: {state}"]
    errors = []
    if not control["justification"]:
        errors.append("no justification")
    if control["applicable"] == (state == "not applicable"):
        errors.append("the state does not agree with 'applicable'")
    if state in ("partial", "planned", "absent") and not control.get("gap"):
        errors.append(f"{state}, but nothing says what is missing")
    if state in ("in place", "not applicable") and control.get("gap"):
        errors.append(f"{state}, but something is missing")
    if state == "in place" and not any(proof.get("contains") for proof in control["proofs"]):
        errors.append("in place, without a proof that names a text of the code")
    return errors


def check(statement: dict) -> list[str]:
    """Everything wrong in the statement. An empty list when all is well."""
    found = [control["id"] for control in statement["controls"]]
    errors = [f"{name}: missing" for name in EXPECTED if name not in found]
    errors += [f"{name}: unknown" for name in found if name not in EXPECTED]
    errors += [f"{name}: twice" for name in sorted(set(found)) if found.count(name) > 1]
    commit = statement["code"]["commit"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        return [*errors, "code.commit is not a complete commit"]
    if git("cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        return [*errors, f"code.commit: {commit} is not in this clone, which needs the whole history"]
    for control in statement["controls"]:
        errors += [f"{control['id']}: {error}" for error in check_control(control)]
        for proof in control["proofs"]:
            content = read(commit, proof["path"])
            if content is None:
                errors.append(f"{control['id']}: {proof['path']} does not exist")
            elif proof.get("contains", "") not in content:
                errors.append(f"{control['id']}: {proof['path']}: no '{proof['contains']}'")
    return errors


def main() -> int:
    statement = load()
    errors = check(statement)
    states = [control["state"] for control in statement["controls"]]
    count = ", ".join(f"{states.count(state)} {state}" for state in STATES)
    print("\n".join(errors) or f"The statement is coherent: {count}.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
