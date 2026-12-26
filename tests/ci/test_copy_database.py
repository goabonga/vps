# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/copy-database.py: a deployment that migrates the database has a copy first. They need no host."""

import json
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "copy-database.py"
CRONJOB = {"spec": {"template": {"spec": {"initContainers": [{"name": "dump", "env": []}], "containers": []}}}}
# Keeps what it is asked, and answers as a cluster where the job ends with $ENDS.
KUBECTL = f"""#!{sys.executable}
import json, os, sys
arguments = sys.argv[2:]
content = "" if sys.stdin.isatty() else sys.stdin.read()
open(os.environ["CALLS"], "a").write(json.dumps([arguments, content]) + "\\n")
if os.environ.get("FAILS", "nothing") in arguments:
    print("the address of the server", file=sys.stderr)
    sys.exit(1)
if "--dry-run=client" in arguments:
    print({json.dumps(json.dumps(CRONJOB))})
elif arguments[0] == "get":
    print(json.dumps({{"status": {{"conditions": [{{"type": os.environ["ENDS"], "status": "True"}}]}}}}))
elif arguments[0] == "logs":
    print("kept 2026-12-26T101502Z\\ncopied bytes=12")
"""


@pytest.fixture
def deployment(clone, tmp_path):
    """Releases of kubernetes/, the first one deployed, and the script that comes before the next one."""
    (tmp_path / "kubectl").write_text(KUBECTL)
    (tmp_path / "kubectl").chmod(0o755)
    summary = tmp_path / "summary"

    def release(tag, suspended="false", **components):
        settings = {"spec": {"postBuild": {"substitute": {"backup_suspended": suspended}}}}
        files = {"kubernetes/environments/production/postgresql-backup.yaml": yaml.safe_dump(settings)}
        files |= {f"kubernetes/components/{name.replace('_', '-')}/source.yaml": text for name, text in components.items()}
        for name, text in files.items():
            (clone.directory / name).parent.mkdir(parents=True, exist_ok=True)
            (clone.directory / name).write_text(text)
        clone("git", "add", "--all")
        clone("git", "commit", "--quiet", "--allow-empty", "-m", tag or "not released")
        if tag:
            clone("git", "tag", tag)

    def run(*arguments, ends="Complete", **environment):
        calls = tmp_path / "calls"
        calls.write_text("")
        variables = {"KUBECTL": str(tmp_path / "kubectl"), "CALLS": str(calls), "ENDS": ends, "GITHUB_STEP_SUMMARY": str(summary)}
        done = clone(sys.executable, str(SCRIPT), *arguments, check=False, **variables, **environment)
        done.calls = [json.loads(line) for line in calls.read_text().splitlines()]
        done.summary = summary.read_text() if summary.exists() else ""
        return done

    run.release = release
    release("kubernetes-v0.1.0", vps_bdd="one", grafana="one")
    release("kubernetes-production-v0.1.0")
    return run


@pytest.mark.parametrize("component", ["vps_bdd", "vps_auth"])
def test_a_release_that_migrates_waits_for_a_kept_copy(deployment, component):
    deployment.release("kubernetes-v0.2.0", **{component: "two"})
    done = deployment("production", "HEAD")
    assert done.returncode == 0, done.stdout + done.stderr
    created = json.loads(next(content for arguments, content in done.calls if "--filename=-" in arguments))
    assert {"name": "KEEP", "value": "true"} in created["spec"]["template"]["spec"]["initContainers"][0]["env"]
    assert "2026-12-26T101502Z" in done.stdout and "2026-12-26T101502Z" in done.summary


def test_a_release_without_migration_needs_no_copy(deployment):
    deployment.release("kubernetes-v0.2.0", grafana="two")
    done = deployment("production", "HEAD")
    assert done.returncode == 0 and not done.calls
    assert "no copy is needed" in done.stdout


def test_a_migration_that_waited_during_a_deployment_is_not_forgotten(deployment):
    """The record of a deployment may come after commits that it did not deploy."""
    deployment.release("kubernetes-v0.2.0", grafana="two")
    deployment.release("", vps_bdd="two")
    deployment.release("kubernetes-production-v0.2.0")
    deployment.release("kubernetes-v0.3.0")
    assert deployment("production", "HEAD").calls


def test_a_deployment_that_was_never_recorded_is_copied_again(deployment):
    """Its migration may have failed, long before this one."""
    deployment.release("kubernetes-v0.2.0", vps_bdd="two")
    deployment.release("kubernetes-v0.3.0", grafana="two")
    assert deployment("production", "HEAD").calls


def test_an_environment_without_copies_says_it(deployment):
    deployment.release("kubernetes-v0.2.0", suspended="true", vps_bdd="two")
    done = deployment("production", "HEAD")
    assert done.returncode == 0 and not done.calls
    assert "WITHOUT A COPY" in done.stdout


@pytest.mark.parametrize("problem", [{"ends": "Failed"}, {"FAILS": "create"}, {"FAILS": "logs"}])
def test_no_copy_no_deployment(deployment, problem):
    done = deployment(**problem)
    assert done.returncode == 1
    assert "copy-database.py: " in done.stderr and "Nothing was deployed" in done.stderr
    assert "address" not in done.stdout + done.stderr and not done.summary


def test_the_pipeline_copies_before_flux_sees_the_release():
    steps = yaml.safe_load((ROOT / ".github/workflows/kubernetes-apply.yml").read_text())["jobs"]["apply"]["steps"]
    ((copy, step),) = [(n, s) for n, s in enumerate(steps) if "scripts/copy-database.py" in s.get("run", "")]
    (move,) = [n for n, s in enumerate(steps) if s.get("name", "").startswith("Move the branch")]
    assert copy < move
    # Neither a failure nor a condition lets the deployment go on without it.
    assert not {"if", "continue-on-error"} & step.keys()
