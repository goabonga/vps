# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/kubernetes_pins.py: nothing is missed, and nothing else is changed."""

import re
from pathlib import Path

import kubernetes_pins
import pytest

ROOT = Path(__file__).resolve().parents[2]
OLD, NEW, OTHER = (f"sha256:{letter * 64}" for letter in "abc")
CHART = f"""---
# The digest is what is installed.
apiVersion: source.toolkit.fluxcd.io/v1
kind: OCIRepository
metadata:
  name: app
spec:
  url: oci://ghcr.io/project/charts/app
  ref:
    tag: 1.0.0   # with its digest
    digest: {OLD}
"""


@pytest.fixture
def files(tmp_path):
    """Writes the files of a component, and reads what they pin."""

    def write(**contents):
        directory = tmp_path / "kubernetes" / "components" / "app"
        directory.mkdir(parents=True, exist_ok=True)
        for name, content in contents.items():
            (directory / f"{name}.yaml").write_text(content)
        return kubernetes_pins.find(tmp_path)

    write.root = tmp_path
    return write


def release(values):
    lines = "\n".join(f"    {line}" for line in values.splitlines())
    head = "kind: HelmRelease\nmetadata: {name: app}\nspec:\n  chartRef: {kind: OCIRepository, name: app}\n  values:\n"
    return f"{head}{lines}\n"


def test_every_version_of_the_repository_is_found():
    """Read another way: every digest, and every commit, that the files hold."""
    found = kubernetes_pins.find(ROOT)
    assert found.problems == []
    known = {pin.digest for pin in found.pins}
    components = set()
    for path in (ROOT / "kubernetes").rglob("*"):
        if path.is_file() and path.suffix != ".md":
            text = path.read_text()
            assert set(re.findall(r"sha256:[0-9a-f]{64}|\b[0-9a-f]{40}\b", text)) <= known, path
            components |= {path} if re.search(r"^\s*(- )?(image|imageName): [^{\s]", text, re.MULTILINE) else set()
            components |= {path} if re.search(r"^kind: (OCI|Git|Helm)Repository$|^\s+tag: ", text, re.MULTILINE) else set()
    assert {str(path.relative_to(ROOT)) for path in components} == {pin.path for pin in found.pins}


def test_a_replacement_only_changes_the_versions(files):
    files(source=CHART)
    text = kubernetes_pins.replace(files.root, {OLD: ("1.0.0", "1.1.0", NEW)})["kubernetes/components/app/source.yaml"]
    assert text == CHART.replace("1.0.0", "1.1.0").replace(OLD, NEW)
    assert "# with its digest" in text


def test_the_image_of_a_patch_is_found_and_replaced(files):
    text = "patches:\n  - patch: |\n      - op: add\n        value:\n          image: {}\n"
    found = files(kustomization=text.format(f"ghcr.io/project/app:1.0.0@{OLD}"))
    assert found.problems == []
    assert [(pin.repository, pin.tag, pin.digest) for pin in found.pins] == [("ghcr.io/project/app", "1.0.0", OLD)]
    changed = kubernetes_pins.replace(files.root, {OLD: ("1.0.0", "1.1.0", NEW)})
    assert changed == {"kubernetes/components/app/kustomization.yaml": text.format(f"ghcr.io/project/app:1.1.0@{NEW}")}
    assert "is not written" in files(kustomization=text.format("ghcr.io/project/app:1.0.0")).problems[0]


def test_an_anchor_is_replaced_once_and_its_alias_follows(files):
    content = f"a: {{image: &image ghcr.io/project/app:1.0.0-alpine@{OLD}}}\nb: {{image: *image}} # the same\n"
    found = files(pod=content)
    assert [(pin.repository, pin.tag) for pin in found.pins] == [("ghcr.io/project/app", "1.0.0-alpine")]
    text = kubernetes_pins.replace(files.root, {OLD: ("1.0.0-alpine", "1.1.0-alpine", NEW)})
    assert list(text.values()) == [content.replace("1.0.0", "1.1.0").replace(OLD, NEW)]


def test_the_name_of_an_image_may_hold_its_tag(files):
    files(pod=f"image: ghcr.io/project/v1.0.0:v1.0.0@{OLD}\n")
    text = kubernetes_pins.replace(files.root, {OLD: ("v1.0.0", "v1.1.0", NEW)})
    assert list(text.values()) == [f"image: ghcr.io/project/v1.0.0:v1.1.0@{NEW}\n"]


@pytest.mark.parametrize(
    "image", [f"tag: v2.0.0\ndigest: {OTHER}", f"tag: v2.0.0@{OTHER}", f'digest: "{OTHER}"\ntag: "v2.0.0"']
)
def test_a_tag_and_its_digest_are_found_in_the_values_of_a_chart(files, image):
    values = "webhook:\n  image:\n" + "\n".join(f"    {line}" for line in image.splitlines())
    found = files(source=CHART, release=release(values))
    assert found.problems == []
    pin = next(pin for pin in found.pins if pin.kind == "value")
    assert (pin.name, pin.tag, pin.digest, pin.keys) == ("app", "v2.0.0", OTHER, ("webhook", "image"))
    text = kubernetes_pins.replace(files.root, {OTHER: ("v2.0.0", "v2.1.0", NEW)})
    assert text == {"kubernetes/components/app/release.yaml": release(values).replace("v2.0.0", "v2.1.0").replace(OTHER, NEW)}


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("kind: Pod\nspec: {containers: [{image: ghcr.io/project/app:1.0.0}]}", "is not written name:tag@sha256"),
        ("kind: Pod\nspec: {containers: [{image: redis}]}", "is not written name:tag@sha256"),
        (f"kind: Pod\nspec: {{containers: [{{image: ghcr.io/project/app@{OLD}}}]}}", "is not written name:tag@sha256"),
        (f"kind: Pod\nspec: {{containers: [{{image: ghcr.io/project/app:latest@{OLD}}}]}}", "latest is not a version"),
        (f"# {OLD}\nkind: Pod", "belongs to nothing"),
        (f"args: [--other={OLD}]", "belongs to nothing"),
        (f"args: [--commit={'d' * 40}]", "belongs to nothing"),
        (CHART.replace("    tag: 1.0.0   # with its digest\n", ""), "must have a url, a tag and a digest"),
        (CHART.replace("tag: 1.0.0  ", "semver: 1.x"), "must have a url, a tag and a digest"),
        (CHART.replace("oci://", "https://"), "does not start with oci://"),
        ("kind: GitRepository\nspec: {url: https://github.com/a/b, ref: {branch: main}}", "a tag and a commit"),
        ("kind: HelmRepository\nspec: {url: https://charts.test}", "a HelmRepository is not understood"),
        ("kind: HelmRelease\nspec: {chart: {spec: {chart: app, version: 1.0.0}}}", "has no chartRef"),
        (release("image: {tag: 1.0.0}"), "this tag has no digest"),
        (release(f"image: {{tag: 1.0.0@{OTHER}}}"), "no OCIRepository is named app"),
        ("kind: Kustomization\nimages: [{name: app, newTag: 1.0.0}]", "newTag is not understood"),
        ("kind: Kustomization\nresources: ['https://github.com/a/b?ref=v1']", "downloaded without a digest"),
        ("a: [", "not a YAML file"),
    ],
)
def test_what_is_not_understood_is_told(files, content, message):
    assert any(message in problem for problem in files(new=content).problems)


def test_a_digest_that_is_not_the_one_of_the_tag_is_not_replaced(files):
    files(source=CHART)
    with pytest.raises(ValueError, match="is 1.0.0, not 0.9.0"):
        kubernetes_pins.replace(files.root, {OLD: ("0.9.0", "1.1.0", NEW)})
