# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of what the ci chooses to run for a change. They need no host."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVERYTHING = ["cilium", "firewall", "flux", "k3s", "kubernetes", "openvpn", "ssh", "sysctl"]


@pytest.fixture(scope="module")
def select():
    spec = importlib.util.spec_from_file_location("changed_tests", ROOT / "scripts" / "changed-tests.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return lambda *files: module.select(ROOT, files)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("roles/ssh/tasks/main.yml", {"ssh"}),
        # The tests of Cilium also run the firewall role.
        ("roles/firewall/templates/rules.nft.j2", {"firewall", "cilium"}),
        ("roles/k3s/defaults/main.yml", {"k3s", "cilium", "flux", "kubernetes"}),
        ("roles/version/tasks/main.yml", set()),
        ("kubernetes/components/cilium/source.yaml", {"cilium", "flux", "kubernetes"}),
        ("tests/k3s/test_k3s.py", {"k3s"}),
        ("tests/served.py", {"flux", "kubernetes"}),
        ("scripts/kubernetes-wait.py", {"kubernetes"}),
        ("infra/modules/vps/main.tf", set()),
        ("roles/k3s/README.md", set()),
    ],
)
def test_runs_only_what_uses_the_file(select, path, expected):
    assert set(select(path)) == expected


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
