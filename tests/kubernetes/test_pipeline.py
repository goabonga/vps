# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the scripts of the kubernetes pipelines that need no cluster."""

import copy
import importlib.util
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMMIT, OTHER = "a" * 40, "b" * 40
CHART, NEW_CHART = f"sha256:{'c' * 64}", f"sha256:{'d' * 64}"


def script(name):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def item(kind, name, spec, **status):
    ready = [{"type": "Ready", "status": "True", "message": "ready"}]
    return {
        "kind": kind,
        "metadata": {"name": name, "generation": 2},
        "spec": spec,
        "status": {"observedGeneration": 2, "conditions": ready, **status},
    }


@pytest.fixture
def state():
    """What Flux says of a cluster that runs the commit."""
    revision = f"kubernetes/production@sha1:{COMMIT}"
    return {
        "repository": item("GitRepository", "cluster", {"ref": {"branch": "x"}}, artifact={"revision": revision}),
        "source": item("OCIRepository", "app", {"ref": {"digest": CHART}}, artifact={"revision": CHART}),
        "files": item(
            "Kustomization",
            "app",
            {"sourceRef": {"kind": "GitRepository", "name": "cluster"}},
            lastAppliedRevision=revision,
        ),
        "release": item(
            "HelmRelease",
            "app",
            {"chartRef": {"kind": "OCIRepository", "name": "app"}},
            lastAttemptedRevisionDigest=CHART,
        ),
    }


def left(state, commit=COMMIT):
    return set(script("kubernetes-wait").pending(list(state.values()), commit))


def test_nothing_is_left_when_the_commit_runs(state):
    assert left(state) == set()


def test_the_commit_must_be_the_downloaded_one(state):
    assert left(state, OTHER) == {"GitRepository/cluster"}


def test_ready_with_the_previous_files_is_not_enough(state):
    state["files"]["status"]["lastAppliedRevision"] = f"kubernetes/production@sha1:{OTHER}"
    assert left(state) == {"Kustomization/app"}


def test_ready_with_the_previous_chart_is_not_enough(state):
    state["source"]["spec"]["ref"]["digest"] = NEW_CHART
    assert left(state) == {"OCIRepository/app"}
    state["source"]["status"]["artifact"]["revision"] = NEW_CHART
    assert left(state) == {"HelmRelease/app"}
    state["release"]["status"]["lastAttemptedRevisionDigest"] = NEW_CHART
    assert left(state) == set()


def test_a_change_that_flux_did_not_see_is_left(state):
    state["release"]["metadata"]["generation"] = 3
    assert left(state) == {"HelmRelease/app"}


def test_a_failure_is_left(state):
    state["release"]["status"]["conditions"][0].update(status="False", message="upgrade failed")
    assert script("kubernetes-wait").pending(list(state.values()), COMMIT) == {"HelmRelease/app": "upgrade failed"}


def test_an_object_that_flux_just_received_is_left(state):
    new = copy.deepcopy(state["files"])
    new["metadata"]["name"] = "new"
    del new["status"]
    assert left({**state, "new": new}) == {"Kustomization/new"}


def test_a_cluster_that_follows_nothing_never_passes(state):
    del state["repository"]
    assert left(state) == {"GitRepository/cluster"}


@pytest.fixture
def render(tmp_path):
    """The objects of an environment, from a copy of the directory that a test can change."""
    shutil.copytree(ROOT / "kubernetes", tmp_path / "kubernetes")
    return lambda environment: dict(script("kubernetes-render").render(tmp_path, environment))


def test_the_objects_hold_the_settings_of_the_environment(render):
    # Each development VM has its own authority: Flux reads these in its cluster.
    in_the_cluster = {"development": {"step_ca_root", "step_ca_key_id"}, "production": set()}
    for environment, expected in in_the_cluster.items():
        objects = render(environment)
        assert "kubernetes/components/cilium" in objects
        left = set()
        for manifest in yaml.safe_load_all("---\n".join(objects.values())):
            # Flux leaves the variables of such an object as they are: a script has its own.
            annotations = manifest["metadata"].get("annotations", {})
            if annotations.get("kustomize.toolkit.fluxcd.io/substitute") != "disabled":
                left.update(re.findall(r"\$\{([^}]*)", json.dumps(manifest)))
        assert left == expected
    assert render("development") != render("production")


def test_only_what_changes_for_the_environment_is_seen(render, tmp_path):
    before = render("production")
    (tmp_path / "kubernetes" / "README.md").write_text("changed")
    development = tmp_path / "kubernetes" / "environments" / "development" / "cilium.yaml"
    development.write_text(development.read_text().replace("10m", "20m"))
    assert render("production") == before
    source = tmp_path / "kubernetes" / "components" / "cilium" / "source.yaml"
    source.write_text(source.read_text().replace("24h", "12h"))
    assert render("production") != before


def test_a_commit_is_rendered_as_the_files_it_holds():
    command = [ROOT / "scripts" / "kubernetes-render.py", "HEAD", "production"]
    output = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert output.startswith("# kubernetes/environments/production\n")
