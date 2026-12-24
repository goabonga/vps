#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Installs the pinned programs of toolchain.yaml in .tools/, after checking their checksum."""

import hashlib
import io
import os
import platform
import sys
import tarfile
import urllib.request
from pathlib import Path

from ruamel.yaml import YAML

# The directory isms/.
HOME = Path(__file__).resolve().parent.parent
PLATFORMS = {
    ("Linux", "x86_64"): "x86_64-unknown-linux-musl",
    ("Linux", "aarch64"): "aarch64-unknown-linux-musl",
}


def toolchain() -> dict:
    return YAML(typ="safe").load((HOME / "toolchain.yaml").read_text())


def typst_path() -> Path:
    directory = Path(os.environ.get("ISMS_TOOLS", HOME / ".tools"))
    return directory / f"typst-{toolchain()['typst']['version']}"


def extract(archive: bytes, checksum: str) -> bytes:
    """The program of an archive, once the archive is the expected one."""
    found = hashlib.sha256(archive).hexdigest()
    if found != checksum:
        raise SystemExit(f"typst: checksum {found} instead of {checksum}: nothing was installed")
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:xz") as files:
        member = next(item for item in files if item.isfile() and item.name.endswith("/typst"))
        return files.extractfile(member).read()


def install() -> Path:
    target = typst_path()
    if target.exists():
        return target
    typst = toolchain()["typst"]
    system = (platform.system(), platform.machine())
    if system not in PLATFORMS:
        raise SystemExit(f"typst: no checksum for {system}: add it to toolchain.yaml")
    name = PLATFORMS[system]
    url = typst["url"].format(version=typst["version"], platform=name)
    # The address is in toolchain.yaml, and the answer is checked.
    with urllib.request.urlopen(url, timeout=60) as answer:  # noqa: S310
        program = extract(answer.read(), typst["sha256"][name])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(program)
    target.chmod(0o755)
    return target


if __name__ == "__main__":
    print(install())
    sys.exit(0)
