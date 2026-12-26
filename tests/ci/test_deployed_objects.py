# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/deployed_objects.py, without Helm nor Kustomize: the pipeline runs them."""

import io
import tarfile
from pathlib import Path

import deployed_objects
import pytest
from deployed_objects import Downloads, NotUnderstood
from registries import Registries
from registry import Registry, Unreachable

ROOT = Path(__file__).resolve().parents[2]


def archive(name):
    content = io.BytesIO()
    with tarfile.open(fileobj=content, mode="w:gz") as files:
        item = tarfile.TarInfo(name)
        item.size = 4
        files.addfile(item, io.BytesIO(b"a: 1"))
    return content.getvalue()


@pytest.fixture
def registries():
    return Registries()


@pytest.fixture
def downloads(registries, tmp_path):
    return Downloads(tmp_path, Registry(registries.open, lambda seconds: None))


def source(digest, repository="ghcr.io/project/files"):
    return {"kind": "OCIRepository", "spec": {"url": f"oci://{repository}", "ref": {"digest": digest}}}


def test_the_files_of_a_project_are_downloaded_once(registries, downloads):
    pushed = registries.push("ghcr.io/project/files", "1.0.0", platforms=(), layers=[archive("all.yaml")])
    place = downloads.get(source(pushed))
    assert (place / "all.yaml").read_text() == "a: 1"
    asked = len(registries.asked)
    assert downloads.get(source(pushed)) == place
    assert len(registries.asked) == asked


def test_an_archive_does_not_write_elsewhere(registries, downloads, tmp_path):
    pushed = registries.push("ghcr.io/project/files", "1.0.0", platforms=(), layers=[archive("../../outside.yaml")])
    with pytest.raises(tarfile.OutsideDestinationError):
        downloads.get(source(pushed))


def test_what_is_not_published_is_an_error(downloads):
    with pytest.raises(Unreachable):
        downloads.get(source("sha256:" + "0" * 64))
    with pytest.raises(NotUnderstood):
        downloads.get({"kind": "Bucket", "spec": {}})


@pytest.mark.parametrize("field", ["valuesFrom", "chart", "kubeConfig"])
def test_what_would_be_ignored_is_an_error(field):
    item = {"kind": "HelmRelease", "metadata": {"name": "app"}, "spec": {"values": {}, field: {}}}
    with pytest.raises(NotUnderstood, match=field):
        deployed_objects.check(item)


def test_a_chart_knows_the_cluster_that_it_is_for():
    cluster = deployed_objects.Cluster(ROOT)
    assert cluster.version.startswith("v1.") and "+" not in cluster.version
    assert {"cert-manager.io/v1", "cert-manager.io/v1/Certificate"} <= cluster.apis
