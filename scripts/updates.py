# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""What the pipelines that propose updates share: which version to take, the release notes, and
the issue and the pull request of each update. It knows nothing of what is updated.

The scripts of the pipelines import it. Only the standard library: Publisher runs next to the
GH_PAT token and the GPG key.

An update has an id that never changes, <kind>/<name>. It gives the branch, update/<id>, and
finds the issue and the pull request again: the first line of their bodies says which update
they are about, to which version, and the commits that the pipeline pushed.

- An issue closed as not planned, or a pull request closed without a merge, refuses this version:
  only another one is proposed again.
- A branch that holds something else than what the pipeline pushed is left alone.
"""

import json
import os
import re
import subprocess
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

ID = re.compile(r"[a-z0-9-]+/[a-z0-9]+([.-][a-z0-9]+)*")
TARGET = re.compile(r"[\w.:+@/-]{1,200}", re.ASCII)
MARKER = re.compile(r"<!-- update (\{[^<>]*\}) -->")
# The limit of GitHub is 65536 characters.
BODY = 60000


class Refused(Exception):
    """The update must not be published. Nothing was written."""


# --- Versions ---------------------------------------------------------------


def version(text):
    """What sorts a stable version, with or without a v. None for a pre-release and the rest."""
    found = re.fullmatch(r"v?(\d{1,9})\.(\d{1,9})(?:\.(\d{1,9}))?", text, re.ASCII)
    return tuple(int(part or 0) for part in found.groups()) if found else None


def breaking(old, new):
    """Whether semantic versioning allows the new version to break: 1.x to 2.x, 0.1 to 0.2."""
    old, new = version(old), version(new)
    return old[0] != new[0] or (old[0] == 0 and old[1] != new[1])


def matured(candidates, published, days, now):
    """The first candidate that is at least some days old, and the ones before it, which wait.

    published gives the date of a candidate, and is not asked after the chosen one. A candidate
    without a date waits.
    """
    waiting = []
    for one in candidates:
        date = published(one)
        if date and datetime.fromisoformat(date) <= now - timedelta(days=days):
            return one, waiting
        waiting.append(one)
    return None, waiting


def newest(current, versions, published, days, now, breaks=False):
    """The newest stable version that is old enough, and the newer ones that wait. Either among
    the versions that may not break, or with breaks, only among the ones that may."""
    newer = {one for one in versions if version(one) and version(one) > version(current)}
    candidates = [one for one in newer if breaking(current, one) == breaks]
    return matured(sorted(candidates, key=version, reverse=True), published, days, now)


# --- What is read outside ---------------------------------------------------


def fetch(url, headers=None):
    """The JSON of an address, 20 MB at most."""
    if not url.startswith("https://"):
        raise ValueError(f"not an https address: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "update-check", **(headers or {})})  # noqa: S310
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310
                return json.loads(answer.read(20_000_000))
        except urllib.error.HTTPError as error:
            if error.code < 500 or attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
        time.sleep(2**attempt)
    raise AssertionError


def github_release(repository, tag):
    """The date, the address and the notes of a release. GH_TOKEN, when set, only raises the
    number of requests that GitHub allows.

    A file that is replaced later is a new publication: the date is the one of the last change.
    """
    token = os.environ.get("GH_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    found = fetch(f"https://api.github.com/repos/{repository}/releases/tags/{tag}", headers)
    return {
        "published": max([found["published_at"], *(asset["updated_at"] for asset in found["assets"])]),
        "url": f"https://github.com/{repository}/releases/tag/{tag}",
        "notes": found["body"] or "",
    }


def quote(text, limit=3000):
    """A text written by others, as a block of code: cut, without HTML, link nor invisible
    character. It mentions nobody, refers to no issue and closes none."""
    text = text.replace("\r\n", "\n")
    text = "".join(one for one in text if one in "\n\t" or unicodedata.category(one)[0] != "C")
    text = re.sub(r"<!--.*?(-->|\Z)", "", text, flags=re.DOTALL)
    text = re.sub(r"</?[a-zA-Z][^<>]*>", "", text)
    text = re.sub(r"!?\[([^\[\]]*)\]\([^()\s]*\)", r"\1", text)
    if len(text) > limit:
        text = text[:limit].rsplit("\n", 1)[0] + "\n[...]"
    # GitHub links nothing in a block of code. A space without width keeps it so elsewhere.
    text = re.sub(r"(@|#(?=\d)|GH-(?=\d)|:(?=//))", "\\1\u200b", text)
    fence = "`" * max([3, *(len(run) + 1 for run in re.findall("`+", text))])
    return f"{fence}text\n{text.strip()}\n{fence}"


# --- The issue and the pull request -----------------------------------------


@dataclass
class Commit:
    subject: str
    files: dict[str, str]  # path: the whole new content


@dataclass
class Update:
    """What to propose. summary and details are markdown, published as they are: quote() what
    they hold of others."""

    id: str  # <kind>/<name>, always the same
    to: str  # the version, or the digest: what is refused when the owner refuses
    title: str
    summary: str  # in the issue and the pull request
    commits: list[Commit] = field(default_factory=list)
    details: str = ""  # in the issue only
    passed: bool = False  # else, the pull request is a draft
    problem: str = ""  # why there is nothing to commit: only the issue is written


def read_marker(body):
    found = MARKER.fullmatch((body or "").split("\n", 1)[0].strip())
    try:
        return json.loads(found[1]) if found else {}
    except ValueError:
        return {}


def write_marker(**values):
    return f"<!-- update {json.dumps(values)} -->\n"


class Publisher:
    """Writes the updates to GitHub, from a clean clone of main in root.

    gh acts with GH_TOKEN. git signs with user.signingkey (.github/actions/signing-key).
    With dry_run, it says what it would do, and changes nothing. author is who opens the issues:
    who gh acts as, but in a job that only reads them with the token of the workflow.
    """

    def __init__(self, root, assignee="", dry_run=False, author="@me"):
        self.root, self.assignee, self.dry_run = Path(root), assignee or "@me", dry_run
        # Only our own issues: anyone can write a marker in theirs.
        fields = "number,title,body,state,stateReason"
        found = self.gh("issue", "list", f"--author={author}", "--state=all", "--limit=2000", f"--json={fields}")
        self.issues = [{**issue, "marker": read_marker(issue["body"])} for issue in json.loads(found)]

    def run(self, *command, cwd=None, stdin=None, check=True):
        done = subprocess.run(command, cwd=cwd or self.root, input=stdin, stdout=subprocess.PIPE, text=True)
        if check and done.returncode:
            raise RuntimeError(f"{' '.join(command[:3])} failed")
        return done.stdout.strip() if check else done

    def gh(self, *arguments, body=None):
        return self.run("gh", *arguments, *(["--body-file=-"] if body else []), stdin=body)

    def change(self, *arguments, body=None):
        """A call to gh that writes."""
        if not self.dry_run:
            return self.gh(*arguments, body=body)
        print(f"\nWould run: gh {' '.join(arguments)}\n{body or ''}")
        return "https://github.com/dry/run/0"

    # What exists already

    def issues_of(self, id):
        return [issue for issue in self.issues if issue["marker"].get("id") == id]

    def issue_of(self, id):
        return next((issue for issue in self.issues_of(id) if issue["state"] == "OPEN"), None)

    def requests_of(self, id):
        """The pull requests of the branch, the last one first."""
        fields = "--json=number,body,state,isDraft,isCrossRepository"
        found = json.loads(self.gh("pr", "list", f"--head=update/{id}", "--state=all", "--limit=100", fields))
        return [{**one, "marker": read_marker(one["body"])} for one in found if not one["isCrossRepository"]]

    def pending(self, id):
        """The version of the open issue of this update."""
        issue = self.issue_of(id)
        return issue["marker"]["to"] if issue else None

    def refused(self, id, to):
        """Whether the owner closed the issue or the pull request of this version."""
        issues = [one for one in self.issues_of(id) if one["stateReason"] == "NOT_PLANNED"]
        found = [*issues, *self.requests_of(id)]
        return any(one["state"] == "CLOSED" and one["marker"].get("to") == to for one in found)

    # What is written

    def publish(self, update, check):
        """Opens or updates the issue and the pull request, and says what was done: opened,
        updated, issue (no pull request to merge), refused by the owner, or held by somebody.

        check(path, old, new) gives the reason to refuse the new content of a file, or nothing.
        old is None for a new file.
        """
        if not ID.fullmatch(update.id) or not TARGET.fullmatch(update.to):
            raise Refused(f"not an update: {update.id} {update.to}")
        head = None if update.problem else self.commit(update, check)

        issue, requests = self.issue_of(update.id), self.requests_of(update.id)
        opened = next((one for one in requests if one["state"] == "OPEN"), None)
        if self.refused(update.id, update.to):
            if opened and not issue and opened["marker"].get("to") == update.to:
                self.change("pr", "comment", str(opened["number"]), body="Its issue was closed as not planned.\n")
                self.change("pr", "close", str(opened["number"]))
            return "refused"

        branch = f"refs/heads/update/{update.id}"
        remote = self.run("git", "ls-remote", "origin", branch).split("\t")[0]
        heads = [known for one in self.issues_of(update.id) for known in one["marker"].get("heads", [])]
        if remote and remote not in heads:
            print(f"::warning::update/{update.id} holds a commit that this pipeline did not push: left as it is")
            return "held"
        if head and remote and self.same(remote, head, update):
            head = remote

        # The issue first: the pull request refers to it. It names the commit before the push:
        # if the job stops between the two, the next run still knows its own branch.
        marker = {"id": update.id, "to": update.to}
        body = write_marker(**marker, heads=[one for one in dict.fromkeys([head, remote]) if one]) + update.summary
        body += update.details if len(body) + len(update.details) < BODY else "\nThe details are too long.\n"
        number = self.write("issue", issue, update.title, body)
        if head and head != remote and not self.dry_run:
            # Only over the commit that was seen.
            lease = f"--force-with-lease={branch}:{remote}"
            credential = ("-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential")
            self.run("git", *credential, "push", "--quiet", lease, "origin", f"{head}:{branch}")
        if update.problem and not opened:
            return "issue"

        passed = update.passed and not update.problem
        body = write_marker(**marker, passed=passed) + f"Closes #{number}\n\n{update.summary}"
        draft = [] if passed else ["--draft"]
        number = self.write("pr", opened, update.title, body, f"--head=update/{update.id}", "--base=main", *draft)
        if not opened:
            return "opened"
        # Not when the result is the same: somebody may have decided otherwise.
        if passed != opened["marker"].get("passed") and passed == opened["isDraft"]:
            self.change("pr", "ready", number, *([] if passed else ["--undo"]))
        before = opened["marker"].get("to")
        if before != update.to:
            self.change("pr", "comment", number, body=f"`{update.to}` replaces `{before}`.\n")
        return "issue" if update.problem else "updated"

    def commit(self, update, check):
        """Commits on top of main, in a directory of its own, and gives the last commit."""
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory).resolve() / "tree"
            self.run("git", "worktree", "add", "--quiet", "--detach", str(tree), "HEAD")
            try:
                if not update.commits:
                    raise Refused("nothing to commit")
                for commit in update.commits:
                    self.commit_one(tree, commit, check)
                return self.run("git", "rev-parse", "HEAD", cwd=tree)
            finally:
                self.run("git", "worktree", "remove", "--force", str(tree))

    def commit_one(self, tree, commit, check):
        if not re.fullmatch(r"[a-z]+(\([a-z0-9-]+\))?: \S[^\n]*", commit.subject) or len(commit.subject) > 72:
            raise Refused(f"not the subject of a commit: {commit.subject!r}")
        if not commit.files:
            raise Refused(f"no file in the commit: {commit.subject}")
        for path, new in commit.files.items():
            # A workflow would run with the rights of the token.
            if not path.isprintable() or {"", ".", "..", ".git", ".github"} & set(path.split("/")):
                raise Refused(f"not a path to write: {path!r}")
            place = tree / path
            if place.resolve() != place or place.is_dir():
                raise Refused(f"not a file: {path}")
            old = place.read_text() if place.exists() else None
            if reason := "nothing changes" if old == new else check(path, old, new):
                raise Refused(f"{path}: {reason}")
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_text(new)
        self.run("git", "--literal-pathspecs", "add", "--", *commit.files, cwd=tree)
        # Nobody pushes the commits of a dry run: they need no key.
        who = ["-c", "user.name=nobody", "-c", "user.email=nobody", "-c", "commit.gpgsign=false"]
        sign = [] if self.dry_run else ["-S"]
        self.run("git", *who * self.dry_run, "commit", "--quiet", *sign, f"--message={commit.subject}", cwd=tree)

    def same(self, remote, head, update):
        """Whether the branch already holds these commits, on the same state of what they are about."""
        self.run("git", "fetch", "--quiet", "origin", remote)
        count = f"--max-count={len(update.commits)}"
        if self.run("git", "log", count, "--format=%s", remote) != self.run("git", "log", count, "--format=%s", head):
            return False
        around = sorted({path.split("/")[0] for commit in update.commits for path in commit.files})
        return self.run("git", "diff", "--quiet", remote, head, "--", *around, check=False).returncode == 0

    def write(self, what, existing, title, body, *options):
        """Creates an issue or a pull request, or updates it, and gives its number."""
        if existing:
            self.change(what, "edit", str(existing["number"]), f"--title={title}", body=body)
            return str(existing["number"])
        options = (f"--title={title}", f"--assignee={self.assignee}", *options)
        return self.change(what, "create", *options, body=body).rsplit("/", 1)[-1]

    def close(self, kind, keep, comment):
        """Closes what is open for a kind, but the ids of keep, and gives the ids that it closed."""
        closed = []
        for issue in self.issues:
            id = issue["marker"].get("id", "")
            if issue["state"] != "OPEN" or not id.startswith(f"{kind}/") or id in keep:
                continue
            for request in self.requests_of(id):
                if request["state"] == "OPEN":
                    # Without its version: the owner refused nothing.
                    body = write_marker(id=id) + "\n".join(request["body"].splitlines()[1:])
                    self.change("pr", "edit", str(request["number"]), body=body)
                    self.change("pr", "comment", str(request["number"]), body=comment)
                    self.change("pr", "close", str(request["number"]))
            self.change("issue", "close", str(issue["number"]), "--reason=completed", f"--comment={comment}")
            closed.append(id)
        return closed
