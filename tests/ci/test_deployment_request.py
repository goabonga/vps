# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/deployment-request.sh, with a repository and a gh made for them."""

import json
import os
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "deployment-request.sh"
TITLE = "kubernetes(production): pending deployment"
# Keeps what it is asked in a file, a call on each line, with the content of the files it is given.
GH = """#!/usr/bin/env python3
import json, os, pathlib, sys
state = pathlib.Path(os.environ["GH_STATE"])
arguments = sys.argv[1:]
call = [pathlib.Path(v).read_text() if o == "--body-file" else v for o, v in zip(["", *arguments], arguments)]
with (state / "calls").open("a") as file:
    file.write(json.dumps(call) + "\\n")
what = " ".join(arguments[:2])
if what in ("issue list", "pr list"):
    print((state / arguments[0]).read_text())
elif what == "issue create":
    print("https://github.com/owner/name/issues/7")
elif what == "pr create":
    print("https://github.com/owner/name/pull/8")
elif what == "api user":
    print("owner")
elif "--add-reviewer" in arguments and (state / "refused").exists():
    sys.exit(1)
"""


@pytest.fixture
def request_(clone, tmp_path):
    """Runs the script for kubernetes/production, and gives the calls to gh that change something."""
    state = tmp_path / "gh"
    state.mkdir()
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "gh").write_text(GH)
    (tmp_path / "bin" / "gh").chmod(0o755)
    clone("git", "commit", "--quiet", "--allow-empty", "--message", "start")
    clone("git", "push", "--quiet", "origin", "HEAD:refs/heads/kubernetes/production")
    clone("git", "commit", "--quiet", "--allow-empty", "--message", "next")
    (clone.directory / "summary.md").write_text("The summary.\n")
    (clone.directory / "details.md").write_text("The details.\n")

    def run(action, *arguments, issues=(), pull_requests=(), base="kubernetes/production", check=True):
        (state / "issue").write_text(json.dumps([{"number": n, "title": title} for n, title in issues]))
        (state / "pr").write_text(json.dumps([{"number": n} for n in pull_requests]))
        (state / "calls").write_text("")
        environment = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "GH_STATE": str(state)}
        run.result = clone(str(SCRIPT), action, base, *arguments, check=check, **environment)
        calls = [json.loads(line) for line in (state / "calls").read_text().splitlines()]
        return [call for call in calls if call[:2] not in (["issue", "list"], ["pr", "list"], ["api", "user"])]

    run.state = state
    run.clone = clone
    return run


OPEN = ("open", "HEAD", "kubernetes(production): deploy it", "summary.md", "details.md")
BODY = "Tracking issue: #7\n\nThe summary.\nThe details.\n"


def test_opens_an_issue_and_a_pull_request_that_refers_to_it(request_):
    issue, pull_request, review = request_(*OPEN, issues=[(3, "another one")])
    assert issue == ["issue", "create", "--title", TITLE, "--body-file", "The summary.\n", "--assignee", "@me"]
    assert pull_request[:6] == ["pr", "create", "--base", "kubernetes/production", "--head", "plan/kubernetes-production"]
    assert pull_request[-1] == BODY
    assert review == ["pr", "edit", "8", "--add-reviewer", "owner"]
    assert request_.clone("git", "ls-remote", "origin", "refs/heads/plan/kubernetes-production")


def test_updates_the_ones_that_are_open(request_):
    issue, pull_request, review = request_(*OPEN, issues=[(3, "another one"), (7, TITLE)], pull_requests=[8])
    assert issue[:3] == ["issue", "edit", "7"]
    assert pull_request[:3] == ["pr", "edit", "8"]
    assert BODY in pull_request
    assert review[:3] == ["pr", "edit", "8"]


def test_a_refused_review_is_only_a_warning(request_):
    (request_.state / "refused").touch()
    request_(*OPEN)
    assert "::warning::" in request_.result


def test_the_deployed_branch_must_exist(request_):
    assert request_(*OPEN, base="kubernetes/other", check=False) == []
    assert request_.result.returncode == 1
    assert "kubernetes/other does not exist" in request_.result.stdout


def test_closes_both_when_nothing_is_pending(request_):
    calls = request_("close", "Clean.", issues=[(7, TITLE)], pull_requests=[8])
    assert [call[:3] for call in calls] == [["pr", "comment", "8"], ["pr", "close", "8"], ["issue", "close", "7"]]
    assert [call[:3] for call in request_("close", "Clean.", issues=[(7, TITLE)])] == [["issue", "close", "7"]]
    assert request_("close", "Clean.") == []


def test_the_issue_of_a_merged_deployment_stays(request_):
    assert request_("close", "Clean.", "--merged", issues=[(7, TITLE)]) == []
    assert len(request_("close", "Clean.", "--merged", issues=[(7, TITLE)], pull_requests=[8])) == 3


def test_the_apply_closes_the_issue(request_):
    calls = request_("deployed", "Deployed.", issues=[(7, TITLE)], pull_requests=[8])
    assert calls == [["issue", "close", "7", "--comment", "Deployed."]]
