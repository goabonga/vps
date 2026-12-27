# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of the components of multicz.tests.toml: they must say what the tests use."""

import importlib.util
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def module():
    spec = importlib.util.spec_from_file_location("test_components", ROOT / "scripts" / "test-components.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_file_and_every_need_is_declared(module):
    """When it fails, run scripts/test-components.py: the lines that start with + are missing."""
    assert "\n".join(module.check(ROOT)) == ""


def test_they_have_no_version():
    """changed-tests.py knows them by their name, and a release leaves them out."""
    tests = tomllib.loads((ROOT / "multicz.tests.toml").read_text())["components"]
    assert all(name.startswith("test-") and one["versioned"] is False for name, one in tests.items())
    for path in [ROOT / "multicz.toml", *ROOT.glob("*/**/multicz.component.toml")]:
        assert not any(name.startswith("test-") for name in tomllib.loads(path.read_text()).get("components", {}))


@pytest.fixture
def repository(tmp_path):
    """A copy of the repository, without its history."""
    for name in subprocess.run(["git", "ls-files"], cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout.splitlines():
        if (ROOT / name).is_file():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, tmp_path / name)
    subprocess.run(["git", "init", "--quiet"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "--all"], cwd=tmp_path, check=True)
    return tmp_path


@pytest.mark.parametrize(
    ("path", "content", "missing"),
    [
        # A test that uses another role, component, module or script.
        ("tests/ssh/test_ssh.py", 'run_role("sysctl")', '+    "/roles/sysctl/**",'),
        ("tests/redis/test_redis.py", 'run_components("loki")', '+    "/kubernetes/components/loki/**",'),
        ("tests/ssh/test_ssh.py", "import vpn", '+    "/tests/vpn.py",'),
        ("tests/ssh/test_ssh.py", "# openbao.py", '+    "/scripts/openbao.py",'),
        ("tests/firewall/test_more.py", 'run_role("dns")', '+    "/roles/dns/**",'),
        # A service that embeds another one, and new ones.
        ("application/bdd/src/vps_bdd/engine.py", "import vps_run", '+    "test-run",'),
        ("application/new/pyproject.toml", "", "+[components.test-new]"),
        ("infra/modules/new/main.tf", "", "+[components.test-module-new]"),
        # A role without tests: the lint reads it.
        ("roles/new/tasks/main.yml", "", '+    "/roles/new/**",'),
        # Tests of nothing, and files that nobody declared.
        ("tests/new/test_new.py", "", "tests/new/test_new.py belongs to no test component"),
        ("tests/new.py", "", "tests/new.py belongs to no test component"),
        ("new/file", "", "new/file belongs to no test component"),
        # Documentation needs none.
        ("docs/new.svg", "", ""),
        ("roles/ssh/NEW.md", "", ""),
    ],
)
def test_names_what_is_missing(module, repository, path, content, missing):
    (repository / path).parent.mkdir(parents=True, exist_ok=True)
    with (repository / path).open("a") as file:
        file.write(f"\n{content}\n")
    subprocess.run(["git", "add", path], cwd=repository, check=True)
    problems = module.check(repository)
    if missing:
        assert any(line.startswith(missing) for line in problems)
    else:
        assert problems == []


def test_what_git_does_not_track_does_not_count(module, repository):
    """The jobs of the ci write their output next to the files."""
    (repository / "output.txt").touch()
    assert module.check(repository) == []


def test_a_component_runs_the_tests_of_those_that_wait_for_it(module, tmp_path):
    files = {
        "tests/base/test_base.py": 'run_components("base")',
        "tests/top/test_top.py": 'run_components("top")',
        "kubernetes/components/base/release.yaml": "",
        "kubernetes/components/top/release.yaml": "",
        "kubernetes/environments/development/top.yaml": "spec:\n  dependsOn:\n    - name: base\n  path: a\n",
        "kubernetes/environments/development/base.yaml": "spec:\n  path: a\n",
        "scripts/a.sh": "",
    }
    for path, content in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(content)
    uses = module.suites(tmp_path)
    base, top = "/kubernetes/components/base/**", "/kubernetes/components/top/**"
    assert {base, top} & set(module.paths_of(tmp_path, "base", uses["base"])) == {base}
    assert {base, top} & set(module.paths_of(tmp_path, "top", uses["top"])) == {base, top}
