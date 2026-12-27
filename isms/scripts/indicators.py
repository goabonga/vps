#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Measures the indicators that the code, the registers and the API of GitHub can give today.

    indicators.py            show the values
    indicators.py --record   add them to data/measures.yaml, with the date and the commit

Only reads, with the account of gh. An indicator that nothing measures stays without a value.
"""

import argparse
import datetime
import json
import re
import subprocess
import sys
from collections.abc import Callable, Iterable

import documents
import soa
from ruamel.yaml import YAML

DATA = documents.HOME / "data"
# gh replaces {owner} and {repo} by the ones of this clone.
REPOSITORY = "repos/{owner}/{repo}"
RECORD = DATA / "measures.yaml"
APPLIES = ("ansible-apply.yml", "kubernetes-apply.yml", "terragrunt-apply.yml")
USES = re.compile(r"^\s*(?:- )?uses: ([^\s#]+)", re.MULTILINE)
IMAGE = re.compile(r"^\s*(?:- )?image(?:Name)?: (?:&\w+ )?([\w.-]+/\S+)", re.MULTILINE)


def share(good: int, total: int) -> str:
    return f"{100 * good / total:.0f}% ({good} of {total})" if total else "no data"


def api(path: str, *options: str) -> object:
    command = ["gh", "api", *options, path]
    return json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


def runs(workflow: str, days: int) -> list[dict]:
    since = datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=days)
    path = f"{REPOSITORY}/actions/workflows/{workflow}/runs?per_page=100&created=>={since}"
    pages = api(path, "--paginate", "--slurp")
    return [run for page in pages for run in page["workflow_runs"]]


def succeeded(found: Iterable[dict]) -> str:
    """Cancelled runs were replaced by a newer one: they say nothing."""
    ended = [run["conclusion"] for run in found if run["conclusion"] in ("success", "failure")]
    return share(ended.count("success"), len(ended))


def files(commit: str, directory: str, suffixes: tuple[str, ...]) -> list[str]:
    names = soa.git("ls-tree", "-r", "--name-only", commit, directory).stdout.decode().split()
    return [soa.read(commit, name) or "" for name in names if name.endswith(suffixes)]


def pinned_actions(commit: str) -> str:
    found = {
        name
        for text in files(commit, ".github", (".yml",))
        for name in USES.findall(text)
        if not name.startswith("./")
    }
    return share(sum(bool(re.search(r"@[0-9a-f]{40}$", name)) for name in found), len(found))


def pinned_images(commit: str) -> str:
    found = {
        name
        for text in files(commit, "kubernetes/components", (".yaml",))
        for name in IMAGE.findall(text)
    }
    return share(sum("@sha256:" in name for name in found), len(found))


def verified_commits(commit: str) -> str:
    pages = api(
        f"{REPOSITORY}/commits?sha={commit}&per_page=100",
        "--paginate", "--slurp",
    )  # fmt: skip
    found = [item["commit"]["verification"]["verified"] for page in pages for item in page]
    return share(sum(found), len(found))


def audit() -> str:
    """The checks of the last run of main that ended."""
    ended = [
        run
        for run in runs("main.yml", 30)
        if run["conclusion"] in ("success", "failure")
    ]
    for run in sorted(ended, key=lambda item: item["created_at"], reverse=True):
        jobs = api(f"{REPOSITORY}/actions/runs/{run['id']}/jobs?per_page=100")
        found = {job["name"].split(" / ")[-1]: job["conclusion"] for job in jobs["jobs"]}
        # A run that only signs the commits has no check.
        if found.get("audit") in ("success", "failure"):
            words = {"success": "passed", "failure": "failed"}
            return (
                ", ".join(
                    f"{name} {words.get(found.get(name), 'not run')}"
                    for name in ("audit", "application")
                )
                + f" (on {run['created_at'][:10]})"
            )
    return "no data"


def vulnerability_alerts() -> bool:
    """The alerts of Dependabot. GitHub answers 204 when they are enabled, 404 when they are not."""
    command = ["gh", "api", f"{REPOSITORY}/vulnerability-alerts"]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0 and "HTTP 404" not in done.stderr:
        raise SystemExit(done.stderr)
    return done.returncode == 0


def github_protections() -> str:
    repository = api(REPOSITORY)
    settings = repository["security_and_analysis"]
    names = ("secret_scanning", "secret_scanning_push_protection")
    active = sum(settings[name]["status"] == "enabled" for name in names)
    active += vulnerability_alerts()
    active += api(f"{REPOSITORY}/private-vulnerability-reporting")["enabled"]
    return f"{active} of 4"


def controls(statement: dict) -> str:
    states = [item["state"] for item in statement["controls"] if item["applicable"]]
    return share(states.count("in place"), len(states))


def major_nonconformities(register: dict) -> str:
    return str(
        sum(
            item["severity"] == "major" and item["status"] != "closed"
            for item in register["nonconformities"]
        )
    )


def measure() -> dict[str, str]:
    statement = soa.load()
    commit = statement["code"]["commit"]
    registry = YAML(typ="safe").load((DATA / "nonconformities.yaml").read_text())
    ways: dict[str, Callable[[], str]] = {
        "verified_commits": lambda: verified_commits(commit),
        "main_runs": lambda: succeeded(runs("main.yml", 30)),
        "applies": lambda: succeeded(
            run for name in APPLIES for run in runs(name, 90)
        ),
        "pinned_actions": lambda: pinned_actions(commit),
        "pinned_images": lambda: pinned_images(commit),
        "audit": audit,
        "github_protections": github_protections,
        "controls": lambda: controls(statement),
        "major_nonconformities": lambda: major_nonconformities(registry),
    }
    return {name: way() for name, way in ways.items()}


def record(values: dict[str, str]) -> None:
    yaml = YAML()
    yaml.width = 120
    yaml.indent(mapping=2, sequence=4, offset=2)
    content = yaml.load(RECORD.read_text())
    content["measures"].append(
        {
            "date": datetime.datetime.now(datetime.UTC).date().isoformat(),
            "commit": soa.load()["code"]["commit"],
            "values": values,
        }
    )
    with RECORD.open("w") as file:
        yaml.dump(content, file)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--record", action="store_true")
    arguments = parser.parse_args()
    values = measure()
    for name, value in values.items():
        print(f"{name}: {value}")
    if arguments.record:
        record(values)
    return 0


if __name__ == "__main__":
    sys.exit(main())
