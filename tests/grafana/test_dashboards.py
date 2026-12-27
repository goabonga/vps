# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the files of the dashboards, which need no cluster: uv run pytest tests/grafana/test_dashboards.py"""

import json
import re
from pathlib import Path

import pytest
import yaml

COMPONENT = Path(__file__).resolve().parents[2] / "kubernetes" / "components" / "grafana"
FILES = {str(path.relative_to(COMPONENT)): json.loads(path.read_text()) for path in COMPONENT.rglob("*.json")}
DATABASE = COMPONENT.parent / "postgresql" / "cluster.yaml"
SOURCES = yaml.safe_load((COMPONENT / "datasources.yaml").read_text())["datasources"]
# What a ConfigMap may hold.
LIMIT = 1 << 20

every_dashboard = pytest.mark.parametrize("dashboard", FILES.values(), ids=FILES.keys())


def panels(dashboard):
    """The panels, without the titles that separate them."""
    return [panel for panel in dashboard["panels"] if panel["type"] != "row"]


def generated():
    """The files of each ConfigMap that holds dashboards."""
    maps = yaml.safe_load((COMPONENT / "kustomization.yaml").read_text())["configMapGenerator"]
    return {item["name"]: item["files"] for item in maps if item["name"].startswith("grafana-dashboards-")}


def test_every_file_is_given_to_grafana():
    """Each directory has its ConfigMap, its volume and its folder."""
    wanted = {}
    for file in FILES:
        wanted.setdefault(f"grafana-dashboards-{Path(file).parent.name}", []).append(file)
    assert {name: sorted(files) for name, files in generated().items()} == {k: sorted(v) for k, v in wanted.items()}
    deployment = next(yaml.safe_load_all((COMPONENT / "deployment.yaml").read_text()))["spec"]["template"]["spec"]
    volumes = {item["name"]: item["configMap"]["name"] for item in deployment["volumes"] if "configMap" in item}
    mounts = {item["mountPath"]: volumes.get(item["name"]) for item in deployment["containers"][0]["volumeMounts"]}
    providers = yaml.safe_load((COMPONENT / "dashboards.yaml").read_text())["providers"]
    assert {mounts[item["options"]["path"]] for item in providers} == wanted.keys()
    for item in providers:
        assert mounts[item["options"]["path"]] == f"grafana-dashboards-{item['name']}"


def test_a_config_map_holds_each_folder():
    for name, files in generated().items():
        assert sum((COMPONENT / file).stat().st_size for file in files) < LIMIT / 2, name


def test_each_uid_is_used_once():
    uids = [dashboard["uid"] for dashboard in FILES.values()]
    assert sorted(uids) == sorted(set(uids))


def test_the_tag_is_the_folder():
    """The page Overview lists each folder by its tag."""
    for file, dashboard in FILES.items():
        folder = Path(file).parent.name
        assert dashboard["tags"] == ([] if folder == "home" else [folder]), file


def test_the_links_lead_to_a_dashboard():
    uids = {dashboard["uid"] for dashboard in FILES.values()}
    tags = {tag for dashboard in FILES.values() for tag in dashboard["tags"]}
    for file, dashboard in FILES.items():
        assert set(re.findall(r"/d/([\w-]+)", json.dumps(dashboard))) <= uids, file
        assert {tag for link in dashboard["links"] for tag in link.get("tags", [])} <= tags, file


@every_dashboard
def test_a_panel_tells_what_it_shows(dashboard):
    assert dashboard["title"] and dashboard["description"]
    assert not dashboard["editable"]
    titles = [panel["title"] for panel in panels(dashboard)]
    assert len(titles) == len(set(titles))
    for panel in panels(dashboard):
        assert panel["description"].endswith("."), panel["title"]
        # A number has a unit, or words in its place. A table gives one to each column.
        settings = panel["fieldConfig"]["defaults"]
        assert panel["type"] in ("logs", "table") or {"unit", "mappings"} & settings.keys(), panel["title"]


@every_dashboard
def test_the_sources_are_named_by_their_uid(dashboard):
    known = {(source["type"], source["uid"]) for source in SOURCES}
    for panel in panels(dashboard):
        for target in [panel, *panel["targets"]]:
            assert (target["datasource"]["type"], target["datasource"]["uid"]) in known, panel["title"]


def test_the_limit_of_the_accounts_is_the_one_of_the_database():
    """No measure has it."""
    roles = yaml.safe_load(DATABASE.read_text())["spec"]["managed"]["roles"]
    limit = next(role["connectionLimit"] for role in roles if role["name"] == "auth")
    panels = FILES["dashboards/application/accounts.json"]["panels"]
    panel = next(panel for panel in panels if panel["title"] == "Connections to the database")
    assert panel["fieldConfig"]["defaults"]["thresholds"]["steps"][-1]["value"] == limit
    assert f"gives them {limit}," in panel["description"]


@every_dashboard
def test_nothing_personal_is_written(dashboard):
    """Neither an address of the network, an e-mail, nor a public name: the pages are in a public repository."""
    text = json.dumps(dashboard)
    assert not re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|[\w.+-]+@[\w-]+\.\w+|https?://[^\"\s]+|goabonga", text)
