# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/kubernetes_compare.py: what the owner must see before an upgrade."""

import copy

import pytest
from kubernetes_compare import attention, difference, images, missing_values, unserved, vulnerabilities

DIGEST = "sha256:" + "a" * 64


def deployment(image="ghcr.io/project/app:1.0.0", **options):
    safe = {
        "allowPrivilegeEscalation": False,
        "runAsNonRoot": True,
        "readOnlyRootFilesystem": True,
        **options.pop("security", {}),
    }
    container = {"name": "app", "image": image, "securityContext": safe, **options.pop("container", {})}
    metadata = {"name": "app", "namespace": "app", "labels": {"helm.sh/chart": image}}
    pod = {"containers": [container], **options}
    return {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": metadata, "spec": {"template": {"spec": pod}}}


def role(*rules):
    listed = [{"apiGroups": [group], "resources": [one], "verbs": verbs} for group, one, verbs in rules]
    return {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "ClusterRole", "metadata": {"name": "app"}, "rules": listed}


def definition(*served, storage="v1", gone=()):
    versions = [{"name": one, "served": one not in gone, "storage": one == storage} for one in served]
    spec = {"group": "app.test", "names": {"kind": "App"}, "versions": versions}
    metadata = {"name": "apps.app.test"}
    return {"apiVersion": "apiextensions.k8s.io/v1", "kind": "CustomResourceDefinition", "metadata": metadata, "spec": spec}


def simple(kind, api="v1", **spec):
    return {"apiVersion": api, "kind": kind, "metadata": {"name": "app"}, "spec": spec}


@pytest.mark.parametrize(
    ("options", "line"),
    [
        ({"hostNetwork": True}, "hostNetwork"),
        ({"hostPID": True}, "hostPID"),
        ({"volumes": [{"name": "a", "hostPath": {"path": "/etc"}}]}, "reads /etc of the server"),
        ({"security": {"privileged": True}}, "app: privileged"),
        ({"security": {"capabilities": {"add": ["NET_ADMIN"]}}}, "app: capability NET_ADMIN"),
        ({"security": {"runAsNonRoot": False}}, "app: may run as root"),
        ({"security": {"runAsUser": 0}}, "app: runs as root"),
        ({"security": {"allowPrivilegeEscalation": True}}, "app: may get more privileges"),
        ({"security": {"readOnlyRootFilesystem": False}}, "app: writes in its image"),
        ({"container": {"ports": [{"hostPort": 80}]}}, "app: port 80 of the server"),
    ],
)
def test_a_new_power_is_seen(options, line):
    found = dict(attention([deployment()], [deployment(**copy.deepcopy(options))]))
    assert f"Deployment.apps/app/app: {line}" in found["New powers of the containers"]
    same = deployment(**copy.deepcopy(options))
    assert attention([same], [same]) == []


@pytest.mark.parametrize(
    ("before", "after", "title", "text"),
    [
        (role(("", "pods", ["get"])), role(("", "pods", ["get", "delete"])), "New rights", "delete: core/{pods}"),
        (role(("", "pods", ["*"])), role(), "Rights that go away", "*: core/{pods}"),
        (definition("v1"), None, "Definitions that go away, with their objects", "apps.app.test"),
        (
            definition("v1beta1", "v1"),
            definition("v1beta1", "v1", gone=["v1beta1"]),
            "Versions of a definition that are not served anymore",
            "v1beta1",
        ),
        (definition("v1", "v2"), definition("v1", "v2", storage="v2"), "Going back may be impossible", "stored as v2"),
        (simple("NetworkPolicy", a=1), None, "Network policies", "goes away"),
        (simple("CiliumNetworkPolicy", a=1), simple("CiliumNetworkPolicy", a=2), "Network policies", "changes"),
        (None, simple("ValidatingWebhookConfiguration"), "What checks or changes the other objects", "is new"),
        (deployment(), deployment("evil.test/project/app:1.0.0"), "New images", "evil.test/project/app"),
        (
            simple("StatefulSet", volumeClaimTemplates=[1]),
            simple("StatefulSet", volumeClaimTemplates=[2]),
            "Refused by a cluster that has the old one",
            "changes its volumes",
        ),
    ],
)
def test_what_matters_is_put_forward(before, after, title, text):
    found = dict(attention([before] if before else [], [after] if after else []))
    assert any(text in line for line in found[title]), found


def test_a_right_on_fewer_names_is_not_a_new_one():
    before, after = role(("", "secrets", ["get"])), role(("", "secrets", ["get"]))
    before["rules"][0]["resourceNames"], after["rules"][0]["resourceNames"] = ["one", "two"], ["one"]
    line = "ClusterRole.rbac.authorization.k8s.io/app: get: core/{secrets} only two"
    assert attention([before], [after]) == [("Rights that go away", [line])]


def test_a_new_version_of_the_same_image_is_not_a_surprise():
    assert attention([deployment()], [deployment("ghcr.io/project/app:1.1.0")]) == []


def test_our_objects_must_be_in_a_version_that_is_served():
    ours = [simple("App", "app.test/v1beta1"), simple("App", "app.test/v1"), simple("Pod")]
    before, after = definition("v1beta1", "v1"), definition("v1")
    assert unserved([before], [after], ours) == ["App.app.test/app is written in app.test/v1beta1"]
    assert unserved([before], [before], ours) == []


def test_our_values_that_the_new_chart_ignores_are_told():
    ours = {"image": {"tag": "1"}, "webhook": {"port": 1}, "labels": {"mine": 1}, "typo": 1}
    old = {"image": {"tag": "", "name": ""}, "webhook": {"port": 0}, "labels": {}}
    assert missing_values(ours, old, {"image": {"name": ""}, "labels": {}}) == ["image.tag", "webhook"]
    assert missing_values(ours, old, old) == []


def test_the_objects_that_change_are_listed_without_the_noise_of_a_chart():
    label = deployment()
    label["metadata"]["labels"]["helm.sh/chart"] = "another"
    text = difference([deployment(), simple("ConfigMap")], [label, simple("Secret")])
    assert text.splitlines() == ["1 new, 1 removed, 0 changed, 1 with only another label", "+ Secret/app", "- ConfigMap/app"]
    text = difference([deployment()], [deployment("ghcr.io/project/app:1.1.0")])
    assert any(line.startswith("+") and line.endswith("image: ghcr.io/project/app:1.1.0") for line in text.splitlines())


def test_the_images_given_to_a_program_are_seen():
    container = {"args": [f"--solver=quay.io/project/solver:v1@{DIGEST}", "--url=https://a.test/x", "--listen=0.0.0.0:80"]}
    database = simple("Cluster", imageName=f"ghcr.io/project/data:18.1@{DIGEST}")
    assert images([deployment(container=container), database]) == {
        ("ghcr.io/project/app", "1.0.0", None),
        ("quay.io/project/solver", "v1", DIGEST),
        ("ghcr.io/project/data", "18.1", DIGEST),
    }


def test_the_images_in_a_configuration_are_seen():
    """The ones that a program starts by itself."""
    text = f'helper = "quay.io/project/helper:1.0@{DIGEST}"\nbase = "quay.io/project/base:2.0"\nurl = "https://a.test/x:1.0"\n'
    config = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "app"}, "data": {"app.toml": text}}
    assert images([config]) == {("quay.io/project/helper", "1.0", DIGEST), ("quay.io/project/base", "2.0", None)}


def test_the_vulnerabilities_are_the_ones_of_the_images_that_change():
    reports = {"1.0.0": ["CVE-1", "CVE-2"], "1.1.0": ["CVE-2", "CVE-3"]}

    def scan(image):
        found = [(one, name) for one in reports[image[1]] for name in ("lib", "libs")]
        items = [{"VulnerabilityID": one, "PkgName": name, "Severity": "HIGH"} for one, name in found]
        return {"Results": [{"Vulnerabilities": items}]}

    text = vulnerabilities([deployment()], [deployment("ghcr.io/project/app:1.1.0")], scan)
    assert [line.split()[1] for line in text.splitlines() if "CVE" in line] == ["CVE-1", "CVE-3", "CVE-2"]
    assert "  1 corrected\n    HIGH     CVE-1 lib, libs" in text
    assert vulnerabilities([deployment()], [deployment()], scan) == "No image changes."
