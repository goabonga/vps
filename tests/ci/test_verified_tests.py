# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/verified-tests.py: what the ci of main records as passed."""

import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "scripts/verified-tests.py"
REF = "refs/multicz/verified"
ALWAYS = ["lint", "syntax", "collection", "workflows", "audit", "multicz"]

COMPONENTS = """
[components.test-workflow]
versioned = false
paths = ["ci.yml"]

[components.test-checks]
versioned = false
paths = ["scripts/**"]

[components.test-hosts]
versioned = false
paths = ["uv.lock"]
depends_on = ["test-workflow"]

[components.test-ssh]
versioned = false
paths = ["roles/ssh/**", "tests/ssh/**"]
depends_on = ["test-hosts"]

[components.test-dns]
versioned = false
paths = ["roles/dns/**", "tests/dns/**"]
depends_on = ["test-hosts"]
"""


@pytest.fixture(scope="module")
def module():
    spec = importlib.util.spec_from_file_location("verified_tests", ROOT / SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_jobs_are_the_ones_of_the_workflow(module):
    """A job with another name would prove nothing for ever."""
    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    names = {re.sub(r"\$\{\{.*?\}\}", "ssh", job["name"]) for job in jobs.values()}
    wanted = module.jobs_of(ROOT, module.components())
    needed = {re.sub(r"^role \(.*\)$", "role (ssh)", name) for found in wanted.values() for name in found}
    # What sums up the others, and what chooses.
    assert names - needed == {"changes", "roles", "application"}
    assert needed <= names
    main = yaml.safe_load((ROOT / ".github/workflows/main.yml").read_text())["jobs"]
    assert f"{main['ci']['name']} / " == module.CALLED


def test_every_component_has_a_job_or_is_shared(module):
    known = module.components()
    without = set(known) - set(module.jobs_of(ROOT, known))
    assert without == {"test-workflow", "test-hosts", "test-application"}
    assert all(any(name in needs for needs in known.values()) for name in without)


@pytest.mark.parametrize(
    ("sources", "images", "proven"),
    [
        ("success", "success", {"test-api", "test-chart-api"}),
        # Only a chart changed: the images were not built.
        ("success", "skipped", {"test-chart-api"}),
        ("success", "failure", {"test-chart-api"}),
        ("failure", "success", set()),
        ("cancelled", "success", set()),
    ],
)
def test_a_component_needs_all_its_jobs(module, sources, images, proven):
    results = [("ci / application (sources)", sources), ("ci / application (images)", images), ("application", "success")]
    jobs = module.jobs_of(ROOT, ["test-api", "test-chart-api"])
    assert {name for name, needed in jobs.items() if needed <= module.passed(results)} == proven


@pytest.fixture
def main(github, clone, tmp_path):
    """Runs the script in a clone, after a run whose jobs ended so."""
    root = clone.directory
    (root / "scripts").mkdir()
    for name in ("verified-tests.py", "changed-tests.py"):
        shutil.copy(ROOT / "scripts" / name, root / "scripts" / name)
    (root / "multicz.toml").write_text(COMPONENTS)
    (root / ".gitignore").write_text("__pycache__\n")
    for path in ("ci.yml", "uv.lock", "roles/ssh/a", "roles/dns/a", "tests/ssh/test_ssh.py", "tests/dns/test_dns.py"):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text("1")
    (tmp_path / "bin/gh").write_text(f"#!/bin/sh\ncat {tmp_path}/jobs.txt\n")

    def commit(message, *paths):
        for path in paths:
            with (root / path).open("a") as file:
                file.write("2")
        clone("git", "add", "--all")
        clone("git", "commit", "--quiet", "--message", message)
        clone("git", "push", "--quiet", "origin", "HEAD:refs/heads/main")
        return clone("git", "rev-parse", "HEAD")

    def run(*arguments, **jobs):
        lines = [["sign", "success"], *([f"ci / {name}", jobs.get("always", "success")] for name in ALWAYS)]
        lines += [[f"ci / role ({name})", jobs[name]] for name in ("ssh", "dns") if name in jobs]
        (tmp_path / "jobs.txt").write_text("".join(f"{json.dumps(line)}\n" for line in lines))
        clone("python3", SCRIPT, *(arguments or ["record"]), GITHUB_REPOSITORY="owner/name", GITHUB_RUN_ID="1")
        return left()

    def left():
        """What a pull request reads: only what GitHub holds."""
        clone("git", "update-ref", "-d", REF)
        if clone("git", "ls-remote", "origin", REF):
            clone("git", "fetch", "--quiet", "origin", f"+{REF}:{REF}")
        return set(json.loads(clone("multicz", "changed", "--output", "json"))["changed"])

    run.commit, run.left = commit, left
    commit("feat: start")
    return run


def test_what_passed_is_recorded_when_something_else_failed(main):
    assert main(ssh="success", dns="failure") == {"test-dns", "test-hosts", "test-workflow"}
    # What they share is recorded with the last of them.
    assert main(dns="success") == set()


@pytest.mark.parametrize("result", ["failure", "skipped", "cancelled", None])
def test_only_a_success_proves_something(main, result):
    main(ssh="success", dns="success")
    main.commit("chore: change", "roles/ssh/a")
    assert main(**({"ssh": result} if result else {})) == {"test-ssh"}


def test_a_shared_file_waits_for_everything_that_uses_it(main):
    main(ssh="success", dns="success")
    main.commit("chore: change", "uv.lock")
    assert main.left() == {"test-hosts", "test-ssh", "test-dns"}
    assert main(ssh="success") == {"test-hosts", "test-dns"}


def test_nothing_is_written_when_nothing_passed(main, clone):
    main(always="failure")
    assert clone("git", "ls-remote", "origin", REF) == ""


def test_a_release_keeps_what_passed_and_nothing_more(main):
    tested = main.commit("chore: change", "roles/ssh/a")
    main(ssh="failure", dns="success")
    main.commit("chore(release): bump collection", "uv.lock")
    assert main("follow", tested) == {"test-ssh", "test-hosts", "test-workflow"}


def test_something_else_than_a_release_is_tested(main):
    tested = main.commit("chore: change", "roles/ssh/a")
    main(ssh="success", dns="success")
    main.commit("fix: change", "roles/dns/a")
    assert main("follow", tested) == {"test-dns"}


def test_two_runs_can_record_at_the_same_time(main, clone, tmp_path):
    """Another run writes its record between the reading and the push of this one."""
    main(ssh="success", dns="success")
    main.commit("chore: change", "roles/ssh/a", "roles/dns/a")
    hook = clone.directory / ".git/hooks/pre-push"
    hook.parent.mkdir(exist_ok=True)
    other = tmp_path / "other"
    clone("git", "clone", "--quiet", str(tmp_path / "origin"), str(other))
    hook.write_text(
        f"""#!/bin/sh
rm {hook}
unset GIT_DIR
cd {other}
git fetch --quiet origin +{REF}:{REF}
multicz verified record test-dns
git push --quiet origin {REF}
"""
    )
    hook.chmod(0o755)
    assert main(ssh="success") == set()
    assert not hook.exists()
