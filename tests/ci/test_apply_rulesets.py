# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/apply-rulesets.sh with a GitHub that only writes down what it is asked, and of
the policies that it applies."""

import json
import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
POLICIES = [json.loads(path.read_text()) for path in sorted((ROOT / ".github" / "policies").glob("*.json"))]
GH = """#!/usr/bin/env bash
if [ "$2" = -X ]; then
  echo "$3 $4 $(basename "$6")" >> "$ASKED"
elif [[ "$2" = */actions/policies ]]; then
  jq -r "$4" <<< "$EXISTING_POLICIES"
else
  jq -r "$4" <<< "$EXISTING_RULESETS"
fi
"""


@pytest.fixture
def apply(tmp_path):
    """Runs the script on what GitHub already has, and gives what it asked to write."""
    (tmp_path / "gh").write_text(GH)
    (tmp_path / "gh").chmod(0o755)
    asked = tmp_path / "asked"

    def run(rulesets=(), policies=()):
        environment = os.environ | {
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "ASKED": str(asked),
            "EXISTING_RULESETS": json.dumps(list(rulesets)),
            "EXISTING_POLICIES": json.dumps({"total_count": len(policies), "policies": list(policies)}),
        }
        subprocess.run([ROOT / "scripts" / "apply-rulesets.sh", "owner/repo"], env=environment, check=True)
        return asked.read_text().splitlines()

    return run


def test_what_does_not_exist_is_created(apply):
    asked = apply()
    assert "POST repos/owner/repo/rulesets main.json" in asked
    assert "POST repos/owner/repo/actions/policies resign.json" in asked
    assert not [line for line in asked if line.startswith("PUT")]


def test_what_exists_is_updated(apply):
    asked = apply(rulesets=[{"id": 1, "name": "main"}], policies=[{"id": 2, "name": "other"}, {"id": 3, "name": "resign"}])
    assert "PUT repos/owner/repo/rulesets/1 main.json" in asked
    assert "PUT repos/owner/repo/actions/policies/3 resign.json" in asked
    assert "POST repos/owner/repo/rulesets ansible.json" in asked


def test_a_policy_names_workflows_that_exist():
    for policy in POLICIES:
        for path in policy["conditions"]["workflow_path"]["include"]:
            assert (ROOT / path).is_file(), path


def test_only_the_owner_starts_what_runs_on_a_pull_request_with_the_secrets():
    # GitHub refuses this event in a public repository, but where a policy allows it.
    allowed = {
        path
        for policy in POLICIES
        for path in policy["conditions"]["workflow_path"]["include"]
        if {rule["type"] for rule in policy["rules"]} == {"restrict_action_events", "restrict_actions_actors"}
        if any("pull_request_target" in rule["parameters"].get("allowed_events", ()) for rule in policy["rules"])
    }
    # YAML 1.1 reads the key "on" as true.
    started = {
        str(path.relative_to(ROOT))
        for path in WORKFLOWS.glob("*.yml")
        if "pull_request_target" in (yaml.safe_load(path.read_text())[True] or {})
    }
    assert allowed == started
