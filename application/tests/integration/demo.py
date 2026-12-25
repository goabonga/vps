# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Fills the catalogue of an api of this machine, for the tests and for a trial.

It publishes the free solution of this repository, and two solutions that need a subscription.
These two are invented and hold nothing to use: what is really sold is never in this repository.

    uv run --all-packages python tests/integration/demo.py http://127.0.0.1:8000
"""

import hashlib
import sys
import tempfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
    PublicFormat,
)

from vps_api.chevetre.__main__ import publish
from vps_api.chevetre.package import build
from vps_api.chevetre.signature import sign

SOLUTIONS = Path(__file__).parents[2] / "solutions"

# Everybody can make this key: only an api that is there to be tried may accept it.
KEY = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"chevetre demo").digest())

Invented = tuple[str, str, str, list[tuple[str, str]]]
INVENTED: list[Invented] = [
    (
        "k3s-single-node",
        "k3s on one server",
        "A whole Kubernetes on a single machine, with its certificates and its backups.",
        [
            ("1.0.0", "First version."),
            ("1.1.0", "The backups are checked every week."),
            (
                "1.2.0",
                "k3s moves to its next version. Read the page “Update” first.",
            ),
        ],
    ),
    (
        "postgresql-standby",
        "PostgreSQL and its standby",
        "A database, its copy on a second server, and the restore drill.",
        [
            ("1.0.0", "First version."),
            ("1.0.1", "Corrects the delay of the takeover."),
        ],
    ),
]


def public_key() -> str:
    """What CATALOGUE_SIGNERS must hold."""
    line = KEY.public_key().public_bytes(Encoding.OpenSSH, PublicFormat.OpenSSH)
    return line.decode() + " demo"


def write_key(directory: Path) -> Path:
    path = directory / "key"
    path.touch(mode=0o600)
    path.write_bytes(
        KEY.private_bytes(Encoding.PEM, PrivateFormat.OpenSSH, NoEncryption())
    )
    return path


def invent(invented: Invented, index: int, directory: Path) -> Path:
    """The source of a version of an invented solution."""
    slug, title, summary, versions = invented
    number, change = versions[index]
    source = directory / f"{slug}-{number}"
    (source / "docs").mkdir(parents=True)
    (source / "solution.toml").write_text(
        f"""
slug = "{slug}"
version = "{number}"
title = "{title}"
summary = "{summary} Invented example: the zip holds nothing useful."
license = "Example"
contents = ["An example, without code"]
requirements = ["Nothing: this is an example"]
docs = ["docs/first-steps.md", "docs/update.md"]
"""
    )
    lines = [f"## {number} - 2026-12-24\n\n- {change}\n"]
    (source / "CHANGELOG.md").write_text("# Changelog\n\n" + "\n".join(lines))
    (source / "docs/first-steps.md").write_text(
        f"# First steps\n\nAn example of documentation, for {number}.\n\n"
        "```sh\necho example\n```\n\nNext: [update](update.md).\n"
    )
    (source / "docs/update.md").write_text(f"# Update\n\nTo {number}: {change}\n")
    return source


def fill(api: str) -> None:
    """Publishes everything. What is there already stays as it is."""
    with tempfile.TemporaryDirectory() as name:
        directory = Path(name)
        key = write_key(directory)
        sources = [SOLUTIONS / "ubuntu-server"]
        for one in INVENTED:
            for index in range(len(one[3])):
                sources.append(invent(one, index, directory))
        for source in sources:
            package = build(source, directory)
            sign(package, key)
            publish(package, api)


if __name__ == "__main__":
    if sys.argv[1:] == ["--public-key"]:
        print(public_key())
    else:
        fill(sys.argv[1])
