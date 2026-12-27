# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the signing-key action, with a repository and a key made for them."""

import re
import tempfile
from pathlib import Path

GITHUB = Path(__file__).resolve().parents[2] / ".github"
SCRIPT = GITHUB / "actions" / "signing-key" / "import.sh"
WORKFLOWS = GITHUB / "workflows"


def test_git_signs_as_the_key_says(clone, keyring):
    with tempfile.TemporaryDirectory(dir="/tmp") as home:
        clone(str(SCRIPT), GNUPGHOME=home, GPG_PRIVATE_KEY=keyring.key, GPG_PASSPHRASE=keyring.passphrase)
        # The variables of the tests would hide the committer that the action sets.
        name, address = clone("git", "config", "user.name"), clone("git", "config", "user.email")
        committer = {"GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": address, "GNUPGHOME": home}
        clone("git", "commit", "--quiet", "--allow-empty", "-S", "--message", "signed", **committer)
        shown = clone("git", "log", "-1", "--format=%G? %cn <%ce>", GNUPGHOME=home)
        clone("gpgconf", "--kill", "gpg-agent", GNUPGHOME=home)
    assert shown in (f"G {keyring.signer}", f"U {keyring.signer}")


def test_the_passphrase_is_kept_longer_than_a_job_lasts(clone, keyring):
    with tempfile.TemporaryDirectory(dir="/tmp") as home:
        clone(str(SCRIPT), GNUPGHOME=home, GPG_PRIVATE_KEY=keyring.key, GPG_PASSPHRASE=keyring.passphrase)
        options = [line.split(":") for line in clone("gpgconf", "--list-options", "gpg-agent", GNUPGHOME=home).splitlines()]
        clone("gpgconf", "--kill", "gpg-agent", GNUPGHOME=home)
    kept = {option[0]: int(option[9] or 0) for option in options if option[0].endswith("-cache-ttl")}
    longest = max(
        int(minutes) for file in WORKFLOWS.glob("*.yml") for minutes in re.findall(r"timeout-minutes: (\d+)", file.read_text())
    )
    assert min(kept["default-cache-ttl"], kept["max-cache-ttl"]) > longest * 60


def test_the_key_is_required(clone):
    done = clone(str(SCRIPT), check=False, GPG_PRIVATE_KEY="", GPG_PASSPHRASE="")
    assert done.returncode == 1
    assert "GPG_PRIVATE_KEY secret is required" in done.stdout
