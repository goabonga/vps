# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of what alert-email.py and accounts-email.py ask: nothing that is typed is shown.

They need no host. What both share is in scripts/email_settings.py.
"""

import json
import os
import pty
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
ACCOUNTS = {
    "host": "smtp.example.invalid",
    "port": "587",
    "from": "alerts@example.invalid",
    "username": "the-user",
    "password": "the-password",
}
ALERTS = {**ACCOUNTS, "to": "owner@example.invalid"}
both = pytest.mark.parametrize(("script", "settings"), [("alert-email.py", ALERTS), ("accounts-email.py", ACCOUNTS)])


@pytest.fixture
def environment(tmp_path):
    """The cluster must not be called."""
    kubectl = tmp_path / "kubectl"
    kubectl.write_text(f"#!/bin/sh\ntouch {tmp_path}/called\nexit 1\n")
    kubectl.chmod(0o700)
    yield {**os.environ, "KUBECTL": str(kubectl)}
    assert not (tmp_path / "called").exists()


@both
def test_what_is_typed_is_not_shown(environment, script, settings):
    # A wrong port stops the script once everything is asked.
    typed = {**settings, "port": "2525"}
    ours, theirs = pty.openpty()
    process = subprocess.Popen([SCRIPTS / script, "set"], env=environment, stdin=theirs, stdout=theirs, stderr=theirs, start_new_session=True)
    os.close(theirs)
    shown = b""
    for value in typed.values():
        # Typed once it is asked, as somebody does.
        while not shown.endswith(b": "):
            shown += os.read(ours, 1024)
        os.write(ours, f"{value}\n".encode())
        shown += b"\n"
    try:
        while part := os.read(ours, 1024):
            shown += part
    except OSError:
        pass  # Linux says so when the other side is closed.
    os.close(ours)
    assert process.wait(10) == 1
    assert b"must be 465 or 587" in shown
    for value in typed.values():
        assert value.encode() not in shown.replace(b"smtp.example.invalid;", b"")


@pytest.mark.parametrize(
    ("name", "value"),
    [("host", "localhost"), ("host", "a_b.c"), ("port", "2525"), ("from", "nobody"), ("to", "a@b.invalid,c@d.invalid"), ("password", "")],
)
def test_a_wrong_value_is_refused_and_not_shown(environment, name, value):
    content = json.dumps({**ALERTS, name: value})
    run = subprocess.run([SCRIPTS / "alert-email.py", "set"], env=environment, input=content, capture_output=True, text=True, check=False)
    assert run.returncode == 1
    assert "this must be" in run.stderr
    assert not value or value not in run.stderr


@both
def test_all_the_settings_are_needed(environment, script, settings):
    given = json.dumps({"host": "a.b"})
    run = subprocess.run([SCRIPTS / script, "set"], env=environment, input=given, capture_output=True, text=True, check=False)
    assert run.returncode == 1
    assert "password" in run.stderr
