#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Records on GitHub which test components passed on main, for the next `multicz changed`.

  record           reads the result of each job of this run, and records the components that every
                   job testing them passed. A job that failed, was skipped or cancelled, or did not
                   run proves nothing: what was recorded before stays, for the files of that time.
  follow <commit>  after a release, gives the commit that is checked out what passed at the one
                   that was tested: only the versions changed. Does nothing when something else did.

What only others share has no job: it is recorded when nothing that depends on it is left to test.

The record is the ref refs/multicz/verified, which no branch nor tag shows. Two runs may write it at
the same time: the second one reads it again, and starts again.

Usage: uv run --only-group release scripts/verified-tests.py record | follow <commit>
  GH_TOKEN           for gh, may write contents and read actions
  GITHUB_REPOSITORY  owner/name
  GITHUB_RUN_ID      the run whose jobs are read
"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = "refs/multicz/verified"
# ci.yml is called by main.yml: this comes before the name of its jobs.
CALLED = "ci / "
ALWAYS = {"lint", "workflows", "audit", "multicz", "ansible / lint", "ansible / syntax", "ansible / collection"}
INFRA = {"terraform / format", "terraform / docs", "terraform / test"}


def changed_tests():
    spec = importlib.util.spec_from_file_location("changed_tests", ROOT / "scripts" / "changed-tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def jobs_of(root, names):
    """The jobs of ci.yml, and of the workflows that it calls, that test each component. They all must pass."""
    tests = changed_tests()
    found = tests.sort(root, names)

    def steps(service):
        """What the ci does with a service. web has no image: the one of the ssr takes its build."""
        yield from (f"application / {service} / check", f"application / {service} / test")
        if service in found["images"]:
            yield f"application / {service} / image"
            if tests.sort(root, [f"test-{service}"])["integration"]:
                yield "application / integration"
        else:
            yield f"application / {service} / build"

    return {
        "test-checks": ALWAYS,
        **{f"test-{name}": {f"ansible / {name} / test"} for name in found["roles"]},
        **{f"test-{name}": {f"kubernetes / {name} / test"} for name in found["components"]},
        **({"test-kubernetes": {"kubernetes / cluster / test"}} if found["kubernetes"] else {}),
        **{f"test-{name}": set(steps(name)) for name in found["services"]},
        **{f"test-{name}": {f"application / {name.removeprefix('chart-')} / check"} for name in found["charts"]},
        **{f"test-{name}": INFRA for name in found["infra"]},
    }


def passed(results):
    """The jobs that succeeded, from the lines of the API: a name and a conclusion."""
    seen = {}
    for name, conclusion in results:
        if name.startswith(CALLED):
            seen.setdefault(name.removeprefix(CALLED), set()).add(conclusion)
    return {name for name, conclusions in seen.items() if conclusions == {"success"}}


def output(*command):
    return subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout


def components():
    """The test components, with what they depend on."""
    config = json.loads(output("multicz", "config", "--output", "json"))["components"]
    return {name: one["depends_on"] for name, one in config.items() if name.startswith("test-")}


def results_of_the_run():
    address = f"repos/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']}/jobs"
    lines = output("gh", "api", "--paginate", f"{address}?filter=latest&per_page=100", "--jq", ".jobs[] | [.name, .conclusion]")
    return [json.loads(line) for line in lines.splitlines()]


def record():
    known = components()
    jobs, succeeded = jobs_of(ROOT, list(known)), passed(results_of_the_run())
    proven = sorted(name for name, needed in jobs.items() if needed <= succeeded)
    if not proven:
        print("nothing passed")
        return

    def change():
        output("multicz", "verified", "record", *proven)
        left = set(json.loads(output("multicz", "changed", "--output", "json"))["changed"])
        # What depends on something that is left is left too, for this question only.
        users = {name: {other for other, needs in known.items() if name in needs} for name in known}

        def done(name):
            return name not in left if name in jobs else all(done(user) for user in users[name])

        if shared := [name for name in known if name not in jobs and done(name)]:
            output("multicz", "verified", "record", *shared)

    push(change)
    print("\n".join(proven))


def follow(commit):
    def change():
        done = subprocess.run(["multicz", "verified", "follow", commit], cwd=ROOT)
        # 3: something else than a release came in between. The next run tests what changed.
        if done.returncode not in (0, 3):
            sys.exit(done.returncode)

    push(change)


def push(change):
    """Changes the last record of GitHub, and gives it back."""
    helper = ["-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential"]
    for _ in range(5):
        if output("git", "ls-remote", "origin", REF):
            output("git", "fetch", "--quiet", "origin", f"+{REF}:{REF}")
        change()
        if subprocess.run(["git", "rev-parse", "--quiet", "--verify", REF], cwd=ROOT, stdout=subprocess.DEVNULL).returncode:
            return
        if subprocess.run(["git", *helper, "push", "--quiet", "origin", REF], cwd=ROOT).returncode == 0:
            return
    sys.exit("GitHub refused the record five times")


def main():
    match sys.argv[1:]:
        case ["record"]:
            record()
        case ["follow", commit]:
            follow(commit)
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
