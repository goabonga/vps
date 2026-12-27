# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the runbooks that a pipeline runs: who may, with what, and what they do. They need no host."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "runbook.py"
FILES = {path.stem: yaml.safe_load(path.read_text()) for path in (ROOT / "scripts" / "runbooks").glob("*.yaml")}
WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "runbook.yml").read_text())
# "on" is a boolean in YAML 1.1.
INPUTS = WORKFLOW[True]["workflow_dispatch"]["inputs"]
RESTART = {"RUNBOOK": "restart", "COMPONENT": "api"}
GO_BACK = {"RUNBOOK": "go-back", "COMPONENT": "vps-api", "RELEASE": "kubernetes-v1.2.3"}


@pytest.fixture
def runbook(tmp_path):
    """Runs the script as the workflow does, with programs that only write what they are asked."""
    calls = tmp_path / "calls"
    program = f"""#!{sys.executable}
import json, os, sys
with open({str(calls)!r}, "a") as file:
    file.write(json.dumps([os.path.basename(sys.argv[0]), *sys.argv[1:]]) + "\\n")
print(os.environ.get("ANSWER", ""))
print("a secret of the server", file=sys.stderr)
sys.exit(os.environ.get("FAILS", "nothing") in sys.argv)
"""
    for name in ("kubectl", "ssh", "df", "free"):
        (tmp_path / "bin").mkdir(exist_ok=True)
        (tmp_path / "bin" / name).write_text(program)
        (tmp_path / "bin" / name).chmod(0o755)

    def run(action="run", **asked):
        calls.write_text("")
        environment = {
            "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}",
            "GITHUB_REPOSITORY_OWNER": "Owner",
            "GITHUB_ACTOR": "owner",
            "GITHUB_TRIGGERING_ACTOR": "owner",
            "GITHUB_REF": "refs/heads/main",
            "ENVIRONMENT": "production",
            "DRY_RUN": "true",
            **asked,
        }
        done = subprocess.run([sys.executable, SCRIPT, action], env=environment, capture_output=True, text=True, check=False)
        done.calls = [json.loads(line) for line in calls.read_text().splitlines()]
        return done

    return run


def refused(done):
    return done.returncode == 1 and done.stderr.startswith("Refused: ") and not done.stdout and not done.calls


@pytest.mark.parametrize("action", ["check", "run"])
@pytest.mark.parametrize(
    ("who", "allowed"),
    [
        ({}, True),
        ({"GITHUB_ACTOR": "OWNER"}, True),
        ({"GITHUB_ACTOR": "someone"}, False),
        # Started by the owner, and started again by somebody else.
        ({"GITHUB_TRIGGERING_ACTOR": "someone"}, False),
        ({"GITHUB_ACTOR": "someone", "GITHUB_TRIGGERING_ACTOR": "someone", "RUNBOOK_OPERATORS": "else, Someone"}, True),
        ({"GITHUB_ACTOR": "someone", "RUNBOOK_OPERATORS": "someone2,some,one"}, False),
        ({"GITHUB_ACTOR": "someone", "RUNBOOK_OPERATORS": "*"}, False),
        ({"GITHUB_ACTOR": "", "RUNBOOK_OPERATORS": ",,"}, False),
        ({"GITHUB_ACTOR": "github-actions[bot]"}, False),
        ({"GITHUB_REPOSITORY_OWNER": ""}, False),
        ({"GITHUB_REF": "refs/heads/another"}, False),
        ({"GITHUB_REF": "refs/tags/main"}, False),
    ],
)
def test_only_the_operators_run_a_runbook(runbook, action, who, allowed):
    done = runbook(action, **RESTART, **who)
    assert done.returncode == 0 if allowed else refused(done)


@pytest.mark.parametrize(
    "asked",
    [
        {"RUNBOOK": ""},
        {"RUNBOOK": "../runbooks/restart"},
        {"RUNBOOK": "restart; id"},
        {"RUNBOOK": "diagnose", "COMPONENT": "api"},
        {"RUNBOOK": "diagnose", "RELEASE": "kubernetes-v1.2.3"},
        {**RESTART, "ENVIRONMENT": "development"},
        {**RESTART, "ENVIRONMENT": "production\n"},
        {**RESTART, "DRY_RUN": ""},
        {**RESTART, "DRY_RUN": "False"},
        {**RESTART, "COMPONENT": ""},
        {**RESTART, "COMPONENT": "postgresql"},
        {**RESTART, "COMPONENT": "api --all"},
        {**RESTART, "COMPONENT": "$(id)"},
        {**RESTART, "COMPONENT": "api\nssr"},
        {**GO_BACK, "COMPONENT": "../../.github"},
        {**GO_BACK, "COMPONENT": "postgresql"},
        {**GO_BACK, "RELEASE": ""},
        {**GO_BACK, "RELEASE": "main"},
        {**GO_BACK, "RELEASE": "--upload-pack=id"},
        {**GO_BACK, "RELEASE": "kubernetes-v1.2.3\n"},
        {**GO_BACK, "RELEASE": "kubernetes-v1.2.3;id"},
        {**GO_BACK, "RELEASE": "kubernetes-v١.٢.٣"},
    ],
    ids=str,
)
def test_refuses_what_no_file_allows(runbook, asked):
    done = runbook(**asked)
    assert refused(done)
    # Nor does it repeat it, in a page that everybody reads.
    assert not any(value and value in done.stderr for value in asked.values() if not value.isalpha())


def test_says_what_a_run_needs(runbook):
    def check(**asked):
        return runbook("check", **asked).stdout.split()

    assert check(RUNBOOK="diagnose", DRY_RUN="false") == ["changes=false", "needs=cluster"]
    assert check(**RESTART) == ["changes=false", "needs=cluster"]
    assert check(**RESTART, DRY_RUN="false") == ["changes=true", "needs=cluster"]
    assert check(**GO_BACK, DRY_RUN="false") == ["changes=false", "needs=repository"]


def test_a_dry_run_only_reads(runbook):
    done = runbook(**RESTART)
    assert done.returncode == 0
    assert done.calls == [["kubectl", "-n", "vps", "get", "deployment/api"]]
    assert "$ kubectl -n vps rollout restart deployment/api\nNot done: this is a dry run." in done.stdout


def test_a_run_changes_and_waits(runbook):
    done = runbook(**RESTART, DRY_RUN="false")
    assert done.returncode == 0
    assert [call[3:5] for call in done.calls] == [["get", "deployment/api"], ["rollout", "restart"], ["rollout", "status"]]


def test_nothing_changes_after_a_failure(runbook):
    done = runbook(**RESTART, DRY_RUN="false", FAILS="get")
    assert done.returncode == 1
    assert len(done.calls) == 1


def test_a_diagnosis_goes_on_after_a_failure(runbook):
    done = runbook(RUNBOOK="diagnose", FAILS="--raw=/readyz")
    assert done.returncode == 1
    assert len(done.calls) == len(FILES["diagnose"]["steps"])


def test_ssh_gets_one_quoted_command(runbook):
    done = runbook(RUNBOOK="diagnose", RUNBOOK_SSH="ssh ubuntu@server")
    assert {tuple(call[:2]) for call in done.calls} == {("ssh", "ubuntu@server")}
    assert all(len(call) == 3 for call in done.calls)
    assert done.calls[2][2] == "sudo /usr/local/bin/k3s kubectl get --raw=/readyz"
    # The shell of the server must not read the characters of the columns.
    assert """'custom-columns=KIND:.kind""" in done.calls[3][2]


def test_shows_no_address_no_error_and_no_order_to_github(runbook):
    answer = "::set-output name=a::b\n10.8.0.1 and 2001:db8::1:2:3 at 12:34:56\nend 2026-12-24T12:34:56Z\n\x1b[31mred"
    done = runbook(RUNBOOK="diagnose", ANSWER=answer, FAILS="-h")
    assert "secret" not in done.stdout + done.stderr
    assert "10.8.0.1" not in done.stdout and "2001:db8" not in done.stdout and "\x1b" not in done.stdout
    assert "at 12:34:56" in done.stdout and "2026-12-24T12:34:56Z" in done.stdout
    assert not any(line.lstrip().startswith("::") for line in done.stdout.splitlines())


@pytest.mark.parametrize("name", FILES)
def test_the_page_shows_the_same_commands(name):
    """Whoever follows the page by hand does what the pipeline does."""
    file = FILES[name]
    assert set(file) <= {"page", "component", "release", "steps", "script"}
    assert ("steps" in file) != ("script" in file)
    text = (ROOT / "docs" / "runbooks" / f"{file['page']}.md").read_text()
    assert re.search(rf"^\| Pipeline \| .*`{name}`", text, re.M)
    shown = " ".join(text.replace("\\\n", " ").split())
    for step in file.get("steps", []):
        ((kind, command),) = step.items()
        assert kind in ("read", "change", "wait")
        assert " ".join(command.split()) in shown
        assert set(re.findall(r"<(\w+)>", command)) <= set(next(iter(file.get("component", {"": {}}).values())))
    if "script" in file:
        assert file["script"] in shown
        assert os.access(ROOT / file["script"], os.X_OK)


def test_the_steps_that_read_change_nothing():
    for file in FILES.values():
        for step in file.get("steps", []):
            if "read" in step:
                assert re.match(r"df -h /$|free -m$|kubectl (-n \S+ )?get ", step["read"])


def test_the_pages_only_name_pipelines_that_exist():
    for page in (ROOT / "docs" / "runbooks").glob("*.md"):
        text = page.read_text()
        line = re.search(r"^\| Pipeline \| (.+) \|$", text, re.M)
        assert line or page.name == "index.md", page.name
        if line:
            assert set(re.findall(r"\[`([\w-]+)`\]\(", line[1])) <= set(FILES)
            assert "[`" in line[1] or line[1].startswith("by hand: ")
        assert set(re.findall(r"-f runbook=([\w-]+)", text)) <= set(FILES)


def test_what_is_restarted_exists():
    names = {"api": "vps-api", "ssr": "vps-ssr", "run": "vps-run"}
    for name, values in FILES["restart"]["component"].items():
        kind, workload = values["workload"].split("/")
        directory = ROOT / "kubernetes" / "components" / names.get(name, name)
        text = "\n".join(path.read_text() for path in directory.glob("*.yaml"))
        if name in names:
            override = re.search(r"fullnameOverride: (\S+)", text)
            assert workload == (override[1] if override else names[name])
            assert kind == "deployment"
        else:
            items = [item for item in yaml.safe_load_all(text) if item]
            assert (kind, workload) in {(i["kind"].lower(), i["metadata"]["name"]) for i in items if "metadata" in i}
        assert f"namespace: {values['namespace']}" in text.lower().replace("targetnamespace", "namespace")
    for name in FILES["go-back"]["component"]:
        assert (ROOT / "kubernetes" / "components" / name.removesuffix("-tables")).is_dir()


def test_the_workflow_offers_every_runbook():
    assert INPUTS["runbook"]["options"] == sorted(FILES)
    assert INPUTS["dry_run"]["default"] is True
    environments = {path.stem.removeprefix("runbooks-") for path in (ROOT / ".github/environments").glob("runbooks-*")}
    assert set(INPUTS["environment"]["options"]) == environments


def test_the_secrets_are_behind_an_approval_and_main():
    check, run = WORKFLOW["jobs"]["check"], WORKFLOW["jobs"]["run"]
    assert "secrets." not in json.dumps(check) and "environment" not in check
    assert run["environment"] == "runbooks-${{ inputs.environment }}"
    # The second check comes before the first secret.
    steps = [json.dumps(step) for step in run["steps"]]
    again = next(i for i, step in enumerate(steps) if "runbook.py check" in step)
    assert again < min(i for i, step in enumerate(steps) if "secrets." in step)
    for path in (ROOT / ".github/environments").glob("runbooks-*.json"):
        settings = json.loads(path.read_text())
        assert settings["branches"] == ["main"] and settings["reviewers"]


def test_nothing_that_is_typed_reaches_a_shell():
    for job in WORKFLOW["jobs"].values():
        for step in job["steps"]:
            assert "${{" not in step.get("run", "")
