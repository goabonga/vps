# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the signing-key action, with a repository and a key made for them."""

import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "actions" / "signing-key" / "import.sh"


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


def test_the_key_is_required(clone):
    done = clone(str(SCRIPT), check=False, GPG_PRIVATE_KEY="", GPG_PASSPHRASE="")
    assert done.returncode == 1
    assert "GPG_PRIVATE_KEY secret is required" in done.stdout
