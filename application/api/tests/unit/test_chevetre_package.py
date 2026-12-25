# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the packages: how they are made, and what they refuse."""

import hashlib
import io
import json
import os
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path

import pytest

from vps_api.chevetre.package import (
    MANIFEST,
    PackageError,
    build,
    changes_of,
    read,
)

DESCRIPTION = """
slug = "small-server"
version = "1.2.0"
title = "A small server"
summary = "A server, and nothing else."
license = "MIT"
free = true
contents = ["a playbook"]
requirements = ["Ansible 2.18"]
docs = ["docs/first-steps.md"]
"""
CHANGELOG = """# Changelog

## 1.2.0 - 2026-12-24

- New: a firewall.

## 1.1.0 - 2026-11-02

- Fixed: the time.
"""


@pytest.fixture
def solution(tmp_path: Path) -> Path:
    directory = tmp_path / "solution"
    (directory / "docs").mkdir(parents=True)
    (directory / "solution.toml").write_text(DESCRIPTION)
    (directory / "CHANGELOG.md").write_text(CHANGELOG)
    (directory / "docs/first-steps.md").write_text("# First steps\n\nRun it.\n")
    (directory / "run.sh").write_text("#!/bin/sh\n")
    (directory / "run.sh").chmod(0o755)
    return directory


def problems(solution: Path, tmp_path: Path) -> list[str]:
    with pytest.raises(PackageError) as error:
        build(solution, tmp_path)
    return error.value.problems


def test_a_package_says_what_it_holds(solution: Path, tmp_path: Path) -> None:
    path = build(solution, tmp_path)

    assert path.name == "small-server-1.2.0.zip"
    with path.open("rb") as file:
        package = read(file)
    assert package.numbers == (1, 2, 0)
    assert package.description.free
    assert package.changelog == "- New: a firewall."
    (doc,) = package.docs
    assert (doc.slug, doc.title) == ("first-steps", "First steps")
    assert package.files == ["CHANGELOG.md", "docs/first-steps.md", "run.sh"]


def test_the_same_sources_give_the_same_bytes(solution: Path, tmp_path: Path) -> None:
    first = build(solution, tmp_path).read_bytes()
    copy = tmp_path / "elsewhere"
    shutil.copytree(solution, copy)
    for path in copy.rglob("*"):
        os.utime(path, (1_000_000_000, 1_000_000_000))
    # Nor do the rights of the machine count, but the one to run.
    (copy / "CHANGELOG.md").chmod(0o600)

    assert build(copy, tmp_path).read_bytes() == first


def test_only_what_was_executable_is(solution: Path, tmp_path: Path) -> None:
    with zipfile.ZipFile(build(solution, tmp_path)) as archive:
        rights = {
            entry.filename: entry.external_attr >> 16 for entry in archive.infolist()
        }

    assert rights["small-server-1.2.0/run.sh"] == 0o100755
    assert rights["small-server-1.2.0/CHANGELOG.md"] == 0o100644


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        "config/production.env",
        "terraform.tfstate",
        "terraform.tfstate.backup",
        "terraform.tfvars",
        "keys/id_ed25519",
        "tls/server.pem",
        "TLS.KEY",
        ".vault_pass",
        "kubeconfig",
        "credentials.json",
    ],
)
def test_a_file_with_the_name_of_a_secret_is_refused(
    solution: Path, tmp_path: Path, path: str
) -> None:
    file = solution / path
    file.parent.mkdir(exist_ok=True)
    file.write_text("nothing")

    (problem,) = problems(solution, tmp_path)
    assert "may hold a secret or a state" in problem


@pytest.mark.parametrize("folder", [".git", ".terraform", "__pycache__", ".ansible"])
def test_what_the_tools_leave_is_refused(
    solution: Path, tmp_path: Path, folder: str
) -> None:
    (solution / folder).mkdir()
    (solution / folder / "file").touch()

    assert problems(solution, tmp_path) == [f"{folder}/ does not belong in a package"]


# In two parts: the check of the secrets of this repository would find them too.
SECRETS = [
    "-----BEGIN OPENSSH " + "PRIVATE KEY-----",
    "$ANSIBLE_" + "VAULT;1.1;AES256",
    "AKIA" + "ABCDEFGHIJKLMNOP",
    "ghp" + "_" + "a" * 36,
    "sk" + "_live_" + "a" * 24,
    "whsec" + "_" + "a" * 24,
    '{"terraform_' + 'version": "1.12.0"}',
]


@pytest.mark.parametrize("secret", SECRETS)
def test_a_file_that_holds_a_secret_is_refused(
    solution: Path, tmp_path: Path, secret: str
) -> None:
    (solution / "notes.txt").write_text(f"before {secret} after")

    (problem,) = problems(solution, tmp_path)
    assert problem.startswith("notes.txt: looks like it holds")
    # The message ends in a log.
    assert secret not in problem


def test_an_example_of_settings_is_accepted(solution: Path, tmp_path: Path) -> None:
    (solution / "terraform.tfvars.example").write_text('region = "gra"')
    (solution / ".env.example").write_text("PORT=80")

    assert build(solution, tmp_path).exists()


def test_a_link_is_refused(solution: Path, tmp_path: Path) -> None:
    (solution / "passwords").symlink_to("/etc/passwd")

    (problem,) = problems(solution, tmp_path)
    assert problem.startswith("passwords: a link")


def test_every_problem_is_told_at_once(solution: Path, tmp_path: Path) -> None:
    (solution / "solution.toml").write_text(
        DESCRIPTION.replace("1.2.0", "2.0.0").replace("first-steps", "missing")
    )

    assert problems(solution, tmp_path) == [
        "CHANGELOG.md: says nothing under ## 2.0.0",
        "docs/missing.md: missing",
        "docs/missing.md: must start with a title, `# ...`",
    ]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('"small-server"', '"../../etc"'),
        ('"1.2.0"', '"1.2"'),
        ('"1.2.0"', '"01.2.0"'),
        ("free = true", 'free = "yes"'),
        ('"A small server"', '""'),
        ('["a playbook"]', '"a playbook"'),
        ('"MIT"', '"MIT"\nprice = 3'),
    ],
)
def test_a_wrong_description_is_refused(
    solution: Path, tmp_path: Path, before: str, after: str
) -> None:
    assert before in DESCRIPTION
    (solution / "solution.toml").write_text(DESCRIPTION.replace(before, after))

    assert len(problems(solution, tmp_path)) == 1


def test_the_changes_of_a_version_are_only_its_own() -> None:
    assert changes_of(CHANGELOG, "1.1.0") == "- Fixed: the time."
    assert changes_of(CHANGELOG, "1.2.0") == "- New: a firewall."
    assert changes_of(CHANGELOG, "1.2") == ""
    assert changes_of("## 1x2y0\n\nno", "1.2.0") == ""


def changed(
    package: Path, change: Callable[[dict[str, bytes]], None], **options: int
) -> io.BytesIO:
    """The package after a change of its files, by name."""
    with zipfile.ZipFile(package) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    change(files)
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", options.get("compression", 0)) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return result


@pytest.mark.parametrize(
    "path",
    [
        "small-server-1.2.0/../../etc/cron.d/evil",
        "../evil",
        "/etc/evil",
        "small-server-1.2.0/a\\..\\evil",
        "small-server-1.2.0/a//evil",
    ],
)
def test_a_path_that_leaves_the_package_is_refused(
    solution: Path, tmp_path: Path, path: str
) -> None:
    manifest = f"small-server-1.2.0/{MANIFEST}"

    def add(files: dict[str, bytes]) -> None:
        files[path] = b"evil"
        content = json.loads(files[manifest])
        name = path.removeprefix("small-server-1.2.0/")
        content["files"][name] = hashlib.sha256(b"evil").hexdigest()
        files[manifest] = json.dumps(content).encode()

    with pytest.raises(PackageError):
        read(changed(build(solution, tmp_path), add))


def test_a_file_that_changed_is_refused(solution: Path, tmp_path: Path) -> None:
    def change(files: dict[str, bytes]) -> None:
        files["small-server-1.2.0/run.sh"] = b"rm -rf /\n"

    with pytest.raises(PackageError, match="does not say what the package holds"):
        read(changed(build(solution, tmp_path), change))


def test_a_compressed_package_is_refused(solution: Path, tmp_path: Path) -> None:
    """It could take much more memory than its size."""
    package = changed(
        build(solution, tmp_path), lambda files: None, compression=zipfile.ZIP_DEFLATED
    )

    with pytest.raises(PackageError, match="not made by the build command"):
        read(package)


@pytest.mark.parametrize(
    "content", [b"", b"PK\x03\x04", b"hello", b"PK\x05\x06" + b"\0" * 18]
)
def test_what_is_not_a_package_is_refused(content: bytes) -> None:
    with pytest.raises(PackageError, match="not a package"):
        read(io.BytesIO(content))
