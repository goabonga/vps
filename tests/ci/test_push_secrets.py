# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of infra/scripts/push-secrets.sh, with false gh and terragrunt. They write no secret."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "infra" / "scripts" / "push-secrets.sh"
KEYS = {"AWS_ACCESS_KEY_ID": "id-of-{}", "AWS_SECRET_ACCESS_KEY": "secret-of-{}"}
GH = """#!/usr/bin/env python3
import json, os, sys
if sys.argv[1] == "api" and sys.argv[2] in os.environ["MISSING"].split():
    sys.exit(1)
if sys.argv[1] == "secret":
    open(os.environ["WRITTEN"], "a").write(json.dumps([*sys.argv[3:], sys.stdin.read()]) + "\\n")
"""


@pytest.fixture
def push(tmp_path):
    """Runs a copy of the script, far from the .env of the owner."""
    infra, programs, written = tmp_path / "infra", tmp_path / "bin", tmp_path / "written"
    (infra / "scripts").mkdir(parents=True)
    (infra / "bootstrap").mkdir()
    programs.mkdir()
    script = shutil.copy(SCRIPT, infra / "scripts")

    def run(*arguments, repositories=None, missing=""):
        names = ("here-plan", "there-plan")
        outputs = {
            "ci_credentials": {"value": {name: {key: text.format(name) for key, text in KEYS.items()} for name in names}}
        }
        if repositories is not None:
            outputs["ci_repositories"] = {"value": repositories}
        (tmp_path / "outputs").write_text(json.dumps(outputs))
        for name, program in (("gh", GH), ("terragrunt", f"#!/bin/sh\ncat '{tmp_path / 'outputs'}'\n")):
            (programs / name).write_text(program)
            (programs / name).chmod(0o755)
        environment = {
            "PATH": f"{programs}:{os.environ['PATH']}",
            **{"AWS_ACCESS_KEY_ID": "one", "AWS_SECRET_ACCESS_KEY": "one", "MISSING": missing, "WRITTEN": str(written)},
        }
        done = subprocess.run([script, *arguments], env=environment, capture_output=True, text=True, check=False)
        done.written = [json.loads(line) for line in written.read_text().splitlines()] if written.exists() else []
        assert "secret-of" not in done.stdout + done.stderr
        return done

    return run


def test_each_secret_goes_to_the_repository_of_its_access(push):
    done = push("owner/here", repositories={"there-plan": "owner/there"})
    assert done.returncode == 0, done.stderr
    assert done.written == [
        [key, "--env", name, "--repo", repository, text.format(name)]
        for name, repository in (("here-plan", "owner/here"), ("there-plan", "owner/there"))
        for key, text in KEYS.items()
    ]


def test_a_state_of_before_only_knows_this_repository(push):
    done = push("owner/here")
    assert done.returncode == 0, done.stderr
    assert {call[4] for call in done.written} == {"owner/here"}


def test_a_check_writes_nothing(push):
    done = push("--check", "owner/here", repositories={"there-plan": "owner/there"})
    assert "would write AWS_ACCESS_KEY_ID in there-plan of owner/there" in done.stdout and not done.written


def test_nothing_is_written_when_an_environment_is_missing(push):
    missing = "repos/owner/there/environments/there-plan"
    done = push("owner/here", repositories={"there-plan": "owner/there"}, missing=missing)
    assert done.returncode == 1 and "there-plan of owner/there" in done.stderr and not done.written
