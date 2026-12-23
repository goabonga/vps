# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of what the ci chooses to run for a change. They need no host."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVERYTHING = ["cilium", "firewall", "flux", "k3s", "kubernetes", "openvpn", "ssh", "sysctl"]
# Each one needs a cluster, as tests/kubernetes: the expected results do not name them.
COMPONENTS = {path.name for path in (ROOT / "kubernetes" / "components").iterdir()} - set(EVERYTHING)


@pytest.fixture(scope="module")
def select():
    spec = importlib.util.spec_from_file_location("changed_tests", ROOT / "scripts" / "changed-tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return lambda *files, root=ROOT: module.select(root, files)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("roles/ssh/tasks/main.yml", {"ssh"}),
        # The tests of Cilium also run the firewall role.
        ("roles/firewall/templates/rules.nft.j2", {"firewall", "cilium"}),
        ("roles/k3s/defaults/main.yml", {"k3s", "cilium", "flux", "kubernetes"}),
        ("roles/version/tasks/main.yml", set()),
        ("kubernetes/components/cilium/source.yaml", {"cilium", "flux", "kubernetes"}),
        ("kubernetes/environments/development/flux.yaml", {"flux", "kubernetes"}),
        ("kubernetes/environments/production/kustomization.yaml", {"kubernetes"}),
        ("tests/k3s/test_k3s.py", {"k3s"}),
        ("tests/served.py", {"flux", "kubernetes"}),
        ("tests/cluster.py", {"kubernetes"}),
        ("scripts/kubernetes-wait.py", {"kubernetes"}),
        ("infra/modules/vps/main.tf", set()),
        ("roles/k3s/README.md", set()),
    ],
)
def test_runs_only_what_uses_the_file(select, path, expected):
    assert set(select(path)) - COMPONENTS == expected


@pytest.mark.parametrize(
    "path",
    [
        "tests/conftest.py",
        "scripts/install-collection.sh",
        "scripts/changed-tests.py",
        ".github/workflows/ci.yml",
        "uv.lock",
        "something/new",
    ],
)
def test_runs_everything_for_what_is_shared_or_unknown(select, path):
    assert set(EVERYTHING) <= set(select("roles/ssh/tasks/main.yml", path))


def test_adds_what_each_file_needs(select):
    assert select("roles/ssh/tasks/main.yml", "roles/sysctl/tasks/main.yml", "README.md") == ["ssh", "sysctl"]


@pytest.fixture
def repository(tmp_path):
    """Two components, "top" that waits for "base", and a third one that nothing needs."""
    files = {
        "tests/conftest.py": "",
        "tests/kubernetes/test_kubernetes.py": "run_components()",
        "tests/top/test_top.py": 'with run_components("top") as repository:',
        "tests/base/test_base.py": 'with run_components("base") as repository:',
        "tests/other/test_other.py": 'with run_components("other") as repository:',
        "kubernetes/environments/development/top.yaml": "spec:\n  dependsOn:\n    - name: base\n  path: a\n",
        "kubernetes/environments/development/base.yaml": "spec:\n  path: a\n",
        "scripts/a.sh": "",
    }
    for name in ("top", "base", "other"):
        files[f"kubernetes/components/{name}/release.yaml"] = ""
    for path, content in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(content)
    return tmp_path


def test_a_component_runs_the_tests_of_those_that_wait_for_it(select, repository):
    def changed(path):
        return select(path, root=repository)

    assert changed("kubernetes/components/base/release.yaml") == ["base", "kubernetes", "top"]
    assert changed("kubernetes/environments/production/top.yaml") == ["kubernetes", "top"]
    assert changed("kubernetes/components/other/release.yaml") == ["kubernetes", "other"]
    assert changed("kubernetes/components/cilium/release.yaml") == ["base", "kubernetes", "other", "top"]


@pytest.mark.parametrize("path", ["tests/authority.py", "scripts/step-ca.py"])
def test_the_authority_runs_the_tests_that_need_it(select, path):
    assert set(select(path)) & {"step-ca", "cert-manager", "cilium", "kubernetes"} == {"step-ca"}
