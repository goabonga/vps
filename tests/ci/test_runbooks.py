# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests that the runbooks follow the code: they are read when something is already broken. They need no host."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
RUNBOOKS = ROOT / "docs" / "runbooks"
PAGES = sorted(path for path in RUNBOOKS.glob("*.md") if path.name != "index.md")
WRITTEN = [*PAGES, RUNBOOKS / "index.md", *sorted((ROOT / "docs" / "continuity").glob("*.md"))]
FACTS = ["Identifier", "Use it when", "Who, access", "Pipeline", "Impact", "Duration", "Last verified"]
SECTIONS = ["Check first", "Steps", "It worked when", "Go back", "If it fails"]

# A branch, and a file that git ignores.
NOT_COMMITTED = ["kubernetes/production", "infra/.env"]


def name(path):
    return path.stem


@pytest.mark.parametrize("page", PAGES, ids=name)
def test_every_runbook_has_the_same_shape(page):
    text = page.read_text()
    facts = text.split("| --- | --- |\n", 1)[1].split("\n\n", 1)[0]
    assert re.findall(r"^\| ([^|]+) \| .+ \|$", facts, re.M) == FACTS
    assert re.findall(r"^## (.+)$", text, re.M) == SECTIONS
    # Reports cite it: it is the name of the file, which must not change.
    assert f"| Identifier | `RB-{page.stem}` |" in text


@pytest.mark.parametrize("page", PAGES, ids=name)
def test_the_index_leads_to_every_runbook(page):
    assert f"]({page.name})" in (RUNBOOKS / "index.md").read_text()
    assert f'"runbooks/{page.name}"' in (ROOT / "zensical.toml").read_text()


def test_every_alert_has_its_runbook():
    rules = yaml.safe_load((ROOT / "kubernetes/components/prometheus/files/rules.yaml").read_text())
    alerts = {rule["alert"]: rule["labels"]["severity"] for group in rules["groups"] for rule in group["rules"]}
    links = {rule["alert"]: rule["annotations"]["runbook_url"] for group in rules["groups"] for rule in group["rules"]}
    rows = re.findall(r"^\| `(\w+)` \| (\w+) \| \[.+\]\((.+)\) \|$", (RUNBOOKS / "index.md").read_text(), re.M)
    assert {alert: severity for alert, severity, _ in rows} == alerts
    for alert, _, page in rows:
        assert page == f"alert{re.sub('([A-Z])', r'-\1', alert).lower()}.md"
        assert links[alert] == f"https://github.com/goabonga/vps/blob/main/docs/runbooks/{page}"
        assert f"`{alert}`" in (RUNBOOKS / page).read_text()


@pytest.mark.parametrize("page", WRITTEN, ids=name)
def test_what_a_page_names_exists(page):
    text = page.read_text()
    # The scripts are run from the root, or from infra/.
    for script in re.findall(r"scripts/[a-z-]+\.(?:py|sh)", text):
        assert (ROOT / script).is_file() or (ROOT / "infra" / script).is_file(), script
    for path in re.findall(r"(?<![\w/.])(?:kubernetes|inventories|infra|roles|tests|application|docs)/[\w./-]*[\w/]", text):
        assert (ROOT / path).exists() or path in NOT_COMMITTED, path
    for workflow in re.findall(r"gh workflow run ([a-z-]+)|--workflow ([a-z-]+)", text):
        assert (ROOT / ".github/workflows" / f"{''.join(workflow)}.yml").is_file(), workflow
