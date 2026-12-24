# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/updates.py, with a repository, a key and a gh made for them."""

from datetime import UTC, datetime

import pytest
import updates
from updates import Commit, Publisher, Refused, Update, newest, quote, version

NOW = datetime(2026, 12, 24, tzinfo=UTC)
DATES = {
    "1.9.0": "2026-10-01T00:00:00Z",
    "1.10.0": "2026-11-01T00:00:00Z",
    "1.11.0": "2026-12-20T00:00:00Z",
    "2.0.0": "2026-11-20T00:00:00Z",
    "3.0.0-rc.1": "2026-10-01T00:00:00Z",
}
BRANCH = "refs/heads/update/tool/thing-1"


def choose(current, days, breaks=False, dates=DATES):
    return newest(current, dates, dates.get, days, NOW, breaks)


# --- Versions


def test_a_version_is_a_number_and_not_a_text():
    assert version("1.10.0") > version("1.9.0") == version("v1.9")
    assert [version(one) for one in ("3.0.0-rc.1", "1.0.0+a", "latest", "1", "1.0.0.0", "١.0.0", "")] == [None] * 7


def test_a_new_version_waits_and_an_older_one_is_taken():
    assert choose("1.9.0", 7) == ("1.10.0", ["1.11.0"])
    assert choose("1.9.0", 4) == ("1.11.0", [])
    assert choose("1.10.0", 7) == (None, ["1.11.0"])
    assert choose("1.11.0", 0) == (None, [])


def test_a_version_that_may_break_is_apart_and_a_pre_release_is_never_taken():
    assert choose("1.10.0", 0, breaks=True) == ("2.0.0", [])
    assert choose("2.0.0", 0, breaks=True) == (None, [])
    assert updates.breaking("0.1.0", "0.2.0")
    assert not updates.breaking("0.1.0", "0.1.9")


def test_a_version_without_a_date_waits():
    assert choose("1.9.0", 0, dates={**DATES, "1.11.0": None}) == ("1.10.0", ["1.11.0"])


def test_only_the_newest_versions_are_asked_for_their_date():
    asked = []
    newest("1.0.0", DATES, lambda one: asked.append(one) or DATES[one], 7, NOW)
    assert asked == ["1.11.0", "1.10.0"]


def test_a_release_whose_file_was_replaced_is_as_old_as_this_file(monkeypatch):
    found = {"published_at": "2026-01-01T00:00:00Z", "assets": [{"updated_at": "2026-02-01T00:00:00Z"}], "body": None}
    monkeypatch.setattr(updates, "fetch", lambda url, headers: found)
    release = updates.github_release("owner/name", "v1.0.0")
    assert release["published"] == "2026-02-01T00:00:00Z"
    assert release["url"] == "https://github.com/owner/name/releases/tag/v1.0.0"


def test_only_https_is_read():
    with pytest.raises(ValueError):
        updates.fetch("file:///etc/passwd")


# --- Release notes


def test_the_notes_of_others_say_nothing_to_github():
    quoted = quote(
        "Thanks @somebody\r\ncloses #12, owner/name#13 and GH-14, see https://github.com/owner/name/pull/15\n"
        "```\n<!-- update {} --> <img src=x onerror=alert(1)> ![spy](https://example.com/a.png)\n````\n"
        "\u202e\x1b[31m ${{ secrets.GH_PAT }} $(id)"
    )
    # The block ends only at its end.
    assert quoted.startswith("`````text\n")
    assert quoted.endswith("\n`````")
    assert quoted.count("`````") == 2
    for gone in ("@somebody", "#12", "#13", "GH-14", "://", "<", "example.com", "\u202e", "\x1b"):
        assert gone not in quoted
    # Nothing evaluates it: it stays a text.
    assert "$(id)" in quoted


def test_a_comment_that_does_not_end_hides_nothing():
    assert "hidden" not in quote("shown <!-- hidden")


def test_the_notes_are_cut_at_a_line():
    quoted = quote("a line\n" * 1000, limit=100)
    assert len(quoted) < 130
    assert quoted.endswith("a line\n[...]\n```")


# --- The issue and the pull request


@pytest.fixture
def publish(github):
    """Publishes the version of a tool, whose version is in a file of main."""
    (github.root / "infra").mkdir()
    (github.root / "infra" / "tool").write_text("1.0.0\n")
    (github.root / "other").write_text("other\n")
    github.clone("git", "add", "infra", "other")
    github.clone("git", "commit", "--quiet", "--message", "chore: start")
    github.clone("git", "push", "--quiet", "origin", "main")

    def publish(to="1.1.0", passed=True, problem="", check=lambda path, old, new: "", dry_run=False, **files):
        commits = [Commit(f"chore: bump the tool to {to}", files or {"infra/tool": f"{to}\n"})]
        update = Update("tool/thing-1", to, f"tool {to}", "The summary.\n", commits, "The notes.\n", passed, problem)
        return Publisher(github.root, dry_run=dry_run).publish(update, check)

    publish.github = github
    return publish


def branch(github, *what):
    return github.clone("git", "ls-remote", "origin", BRANCH).split("\t")[0]


def test_opens_an_issue_and_a_pull_request_with_a_signed_commit(publish):
    assert publish() == "opened"
    state = publish.github.state()
    assert (state.issue[0]["title"], state.pr[0]["title"]) == ("tool 1.1.0", "tool 1.1.0")
    assert state.issue[0]["body"].endswith("-->\nThe summary.\nThe notes.\n")
    assert state.pr[0]["body"].endswith("-->\nCloses #1\n\nThe summary.\n")
    assert not state.pr[0]["isDraft"]
    clone = publish.github.clone
    clone("git", "fetch", "--quiet", "origin")
    shown = clone("git", "log", "--format=%G? %s", f"origin/main..{branch(publish.github)}")
    assert shown in ("G chore: bump the tool to 1.1.0", "U chore: bump the tool to 1.1.0")
    # The clone itself did not change.
    assert clone("git", "status", "--porcelain") == ""
    assert len(clone("git", "worktree", "list").splitlines()) == 1


def test_the_same_run_again_changes_nothing(publish):
    publish()
    before = branch(publish.github)
    assert publish() == "updated"
    state = publish.github.state()
    assert (len(state.issue), len(state.pr), state.comments) == (1, 1, [])
    assert branch(publish.github) == before


def test_the_branch_follows_main_when_what_it_is_about_changed(publish):
    publish()
    before, clone = branch(publish.github), publish.github.clone
    clone("git", "commit", "--quiet", "--allow-empty", "--message", "chore: elsewhere")
    publish()
    assert branch(publish.github) == before
    (publish.github.root / "infra" / "next").write_text("next\n")
    clone("git", "add", "infra/next")
    clone("git", "commit", "--quiet", "--message", "chore: next")
    publish()
    assert branch(publish.github) != before


def test_a_newer_version_takes_the_place_of_the_other(publish):
    publish()
    assert publish("1.2.0") == "updated"
    state = publish.github.state()
    assert [one["title"] for one in [*state.issue, *state.pr]] == ["tool 1.2.0"] * 2
    assert state.comments == ["`1.2.0` replaces `1.1.0`.\n"]
    assert Publisher(publish.github.root).pending("tool/thing-1") == "1.2.0"


def test_an_update_that_fails_is_a_draft_until_it_passes(publish):
    assert publish(passed=False) == "opened"
    assert publish.github.state().pr[0]["isDraft"]
    # Somebody decided otherwise, and nothing changed since.
    publish.github.state(pr={"isDraft": False})
    publish(passed=False)
    assert not publish.github.state().pr[0]["isDraft"]
    publish()
    publish(passed=False)
    assert publish.github.state().pr[0]["isDraft"]
    publish()
    assert not publish.github.state().pr[0]["isDraft"]


def test_an_update_that_cannot_be_committed_is_only_an_issue(publish):
    assert publish(problem="no signature", passed=True) == "issue"
    state = publish.github.state()
    assert (len(state.issue), state.pr, branch(publish.github)) == (1, [], "")
    # Its pull request, when there is one, is not ready anymore.
    publish()
    publish(problem="no signature", passed=True)
    state = publish.github.state()
    assert (len(state.issue), state.pr[0]["isDraft"]) == (1, True)


@pytest.mark.parametrize("closed", [{"issue": {"state": "CLOSED", "stateReason": "NOT_PLANNED"}}, {"pr": {"state": "CLOSED"}}])
def test_a_refused_version_is_not_proposed_again(publish, closed):
    publish()
    publish.github.state(**closed)
    assert publish() == "refused"
    assert publish() == "refused"
    assert Publisher(publish.github.root, author="owner").refused("tool/thing-1", "1.1.0")
    state = publish.github.state()
    assert (len(state.issue), len(state.pr), state.pr[0]["state"]) == (1, 1, "CLOSED")
    # The next one is.
    assert publish("1.2.0") == "opened"
    assert publish.github.state().pr[-1]["title"] == "tool 1.2.0"


def test_a_merged_update_that_comes_back_is_proposed_again(publish):
    publish()
    publish.github.state(issue={"state": "CLOSED", "stateReason": "COMPLETED"}, pr={"state": "MERGED"})
    assert publish() == "opened"


def test_the_branch_of_somebody_is_left_alone(publish):
    publish()
    clone, calls = publish.github.clone, publish.github.state().calls
    clone("git", "fetch", "--quiet", "origin", BRANCH)
    clone("git", "checkout", "--quiet", "FETCH_HEAD")
    clone("git", "commit", "--quiet", "--allow-empty", "--message", "fix: by hand")
    clone("git", "push", "--quiet", "origin", f"HEAD:{BRANCH}")
    clone("git", "checkout", "--quiet", "main")
    before = branch(publish.github)
    assert publish("1.2.0") == "held"
    assert branch(publish.github) == before
    assert publish.github.state().calls == calls


def test_an_issue_that_names_the_update_somewhere_else_is_not_ours(publish):
    publish()
    publish.github.state(issue={"body": "I found this:\n" + publish.github.state().issue[0]["body"]})
    assert publish() == "held"


@pytest.mark.parametrize(
    "path", ["../out", "/etc/passwd", ".git/hooks/pre-commit", ".github/workflows/ci.yml", "infra//tool", "link", "link/tool", "infra"]
)
def test_refuses_a_path_outside_of_the_files(publish, path):
    clone = publish.github.clone
    (publish.github.root / "link").symlink_to("infra")
    clone("git", "add", "link")
    clone("git", "commit", "--quiet", "--message", "chore: link")
    with pytest.raises(Refused):
        publish(**{path: "content"})
    assert publish.github.state().calls == []


def test_refuses_what_the_caller_does_not_accept(publish):
    seen = []

    def check(path, old, new):
        seen.append((path, old, new))
        return "not expected" if path == "infra/new" else ""

    with pytest.raises(Refused, match="infra/new: not expected"):
        publish(check=check, **{"infra/tool": "1.1.0\n", "infra/new": "new"})
    assert seen == [("infra/tool", "1.0.0\n", "1.1.0\n"), ("infra/new", None, "new")]
    with pytest.raises(Refused, match="nothing changes"):
        publish(**{"infra/tool": "1.0.0\n"})
    with pytest.raises(Refused, match="not the subject"):
        publish(to="1.1.0" + "0" * 80)
    assert publish.github.state().calls == []


def test_several_commits_go_in_one_pull_request(publish):
    commits = [Commit("fix(api): bump it", {"infra/tool": "2\n"}), Commit("chore: bump the rest", {"other": "2\n"})]
    update = Update("tool/thing-1", "sha256:" + "a" * 64, "title", "summary", commits, passed=True)
    Publisher(publish.github.root).publish(update, lambda *_: "")
    clone = publish.github.clone
    clone("git", "fetch", "--quiet", "origin")
    shown = clone("git", "log", "--format=%s", "origin/main..origin/update/tool/thing-1")
    assert shown.splitlines() == ["chore: bump the rest", "fix(api): bump it"]


def test_closes_what_is_not_an_update_anymore(publish):
    publish()
    root = publish.github.root
    assert Publisher(root).close("other", [], "Gone.") == []
    assert Publisher(root).close("tool", ["tool/thing-1"], "Gone.") == []
    assert Publisher(root).close("tool", [], "Gone.") == ["tool/thing-1"]
    state = publish.github.state()
    assert (state.issue[0]["state"], state.pr[0]["state"], state.comments) == ("CLOSED", "CLOSED", ["Gone."])
    # The owner refused nothing: it can come back.
    assert publish() == "opened"


def test_a_dry_run_writes_nothing(publish, capsys):
    assert publish(dry_run=True) == "opened"
    assert publish.github.state().calls == []
    assert branch(publish.github) == ""
    assert "Would run: gh pr create" in capsys.readouterr().out
