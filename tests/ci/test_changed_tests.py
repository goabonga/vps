# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of what the ci chooses to run for a change. They need no host."""

import importlib.util
import json
import shutil
import subprocess
import sys
from fnmatch import fnmatch
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "scripts/changed-tests.py"
# The directories of tests/ that change a host.
HOSTS = {path.parent.name for path in ROOT.glob("tests/*/test_*.py")} - {"ci", "collection", "environments"}
# Each one needs a cluster, as tests/kubernetes: the expected results do not name them.
COMPONENTS = {path.name for path in (ROOT / "kubernetes" / "components").iterdir()} - {"cilium", "flux"}
ALL = {"hosts": HOSTS, "services": True, "charts": True, "infra": True}


@pytest.fixture(scope="module")
def module():
    spec = importlib.util.spec_from_file_location("changed_tests", ROOT / SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def decide(tmp_path_factory):
    """What the script prints for a commit that changes files, in a copy of the repository."""
    root = tmp_path_factory.mktemp("repository")

    def git(*arguments):
        author = ["-c", "user.name=someone", "-c", "user.email=someone@example.com", "-c", "commit.gpgsign=false"]
        command = ["git", *author, *arguments]
        return subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout.strip()

    listed = ["git", "ls-files", "--cached", "--others", "--exclude-standard"]
    for name in subprocess.run(listed, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout.splitlines():
        if (ROOT / name).is_file():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(ROOT / name, root / name)
    git("init", "--quiet", "--initial-branch=main")
    git("add", "--all")
    git("commit", "--quiet", "--message", "chore: start")
    base = git("rev-parse", "HEAD")

    def decide(*paths, message="chore: change"):
        git("switch", "--quiet", "--detach", base)
        for path in paths:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            with (root / path).open("a") as file:
                file.write("\n")
        git("add", "--all")
        git("commit", "--quiet", "--message", message)
        command = [sys.executable, SCRIPT, base]
        printed = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout
        decision = json.loads(printed)
        return {**decision, "hosts": set(decision["hosts"])}

    return decide


def expected(*hosts, services=False, charts=False, infra=False):
    return {"hosts": set(hosts), "services": services, "charts": charts, "infra": infra}


@pytest.mark.parametrize(
    ("path", "decision"),
    [
        # A service: its image, and its chart, which deploys it.
        ("application/api/src/vps_api/main.py", expected(services=True, charts=True)),
        ("application/run/Dockerfile", expected(services=True, charts=True)),
        # The database: its image, and the ones of the services that embed it.
        ("application/bdd/src/vps_bdd/engine.py", expected(services=True, charts=True)),
        ("application/bdd/alembic.ini", expected(services=True, charts=True)),
        ("application/bdd/charts/vps-bdd/values.yaml", expected(charts=True)),
        # The web app has no image: multicz knows that the one of the ssr embeds it.
        ("application/web/src/App.tsx", expected(services=True, charts=True)),
        # A chart alone.
        ("application/api/charts/vps-api/values.yaml", expected(charts=True)),
        # What the services share, and what is not shipped.
        ("application/uv.lock", expected(services=True, charts=True)),
        ("application/conftest.py", expected(services=True, charts=True)),
        ("application/Makefile", expected(services=True, charts=True)),
        ("application/ssr/tests/unit/test_ssr.py", expected(services=True, charts=True)),
        ("application/something-new", expected(services=True, charts=True)),
        # The infrastructure. The README of a module is checked against its code.
        ("infra/modules/vps/main.tf", expected(infra=True)),
        ("infra/modules/vps/README.md", expected(infra=True)),
        ("infra/configs/production/config.yaml", expected(infra=True)),
        ("infra/something-new", expected(infra=True)),
        # A role. The tests of Cilium also run the firewall and the k3s ones.
        ("roles/ssh/tasks/main.yml", expected("ssh")),
        ("roles/firewall/templates/rules.nft.j2", expected("firewall", "cilium")),
        ("roles/k3s/defaults/main.yml", expected("k3s", "cilium", "flux", "kubernetes")),
        ("roles/version/tasks/main.yml", expected()),
        # A component of the cluster, and those that wait for it. An upgrade of k3s keeps the
        # network of Cilium.
        ("kubernetes/components/cilium/source.yaml", expected("k3s", "cilium", "flux", "kubernetes")),
        ("kubernetes/environments/development/flux.yaml", expected("flux", "kubernetes")),
        ("kubernetes/environments/production/kustomization.yaml", expected("kubernetes")),
        ("tests/k3s/test_k3s.py", expected("k3s")),
        ("tests/served.py", expected("dns", "k3s", "flux", "kubernetes")),
        ("tests/cluster.py", expected("k3s", "kubernetes")),
        ("scripts/kubernetes-wait.py", expected("kubernetes")),
        # Nothing to run for these ones.
        ("README.md", expected()),
        ("roles/k3s/README.md", expected()),
        ("application/README.md", expected()),
        ("docs/index.md", expected()),
        ("docs/images/network.svg", expected()),
        ("zensical.toml", expected()),
        ("application/api/multicz.component.toml", expected()),
        ("inventories/production/group_vars/all/main.yml", expected()),
        ("tests/environments/test_environments.py", expected()),
        (".github/workflows/release.yml", expected()),
        # The audit job, which always runs, reads them.
        (".gitleaks.toml", expected()),
        (".trivyignore.yaml", expected()),
        # The stack of the integration tests and the rules of ZAP.
        ("application/tests/compose.yaml", expected(services=True, charts=True)),
    ],
)
def test_runs_only_what_uses_the_file(decide, path, decision):
    found = decide(path)
    assert {**found, "hosts": found["hosts"] - COMPONENTS} == decision


@pytest.mark.parametrize("path", [".github/workflows/ci.yml", SCRIPT, "something/new", "plugins/new.py"])
def test_runs_everything_for_what_is_shared_or_unknown(decide, path):
    assert decide("roles/ssh/tasks/main.yml", path) == ALL


@pytest.mark.parametrize("path", ["tests/conftest.py", "scripts/install-collection.sh", "requirements.yml", "uv.lock"])
def test_runs_every_test_of_a_host_for_what_they_share(decide, path):
    assert decide(path) == expected(*HOSTS)


def test_adds_what_each_file_needs(decide):
    decision = decide("roles/ssh/tasks/main.yml", "roles/sysctl/tasks/main.yml", "infra/ovh/root.hcl", "README.md")
    assert decision == expected("ssh", "sysctl", infra=True)


def test_a_commit_that_multicz_ignores_runs_everything(decide):
    """It leaves out the commits of a release, which any commit can pretend to be."""
    assert decide("application/api/src/vps_api/main.py", message="chore(release): bump api") == ALL


def test_the_changelog_of_a_deployment_runs_nothing(decide):
    """A deployment writes it, in a commit that multicz leaves out."""
    path = "kubernetes/environments/production/CHANGELOG.md"
    assert decide(path, message="chore(release): bump kubernetes-production") == expected()


@pytest.mark.parametrize(
    ("tags", "found"),
    [
        (["web-v0.1.0", "kubernetes-v0.2.0"], "kubernetes-v0.2.0"),
        # The ci did not run before these ones.
        (["web-v0.1.0", "kubernetes-production-v0.2.0"], "web-v0.1.0"),
        (["web-v0.1.0", "ansible-production-v0.2.0", "terragrunt-production-v0.3.0"], "web-v0.1.0"),
        (["kubernetes-production-v0.2.0"], ""),
        ([], ""),
    ],
)
def test_main_compares_with_the_last_release(module, tmp_path, tags, found):
    def git(*arguments):
        author = ["-c", "user.name=someone", "-c", "user.email=someone@example.com", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", *author, *arguments], cwd=tmp_path, stdout=subprocess.DEVNULL, check=True)

    git("init", "--quiet")
    for tag in [*tags, None]:
        git("commit", "--quiet", "--allow-empty", "--message", "chore: change")
        if tag:
            git("-c", "tag.gpgsign=false", "tag", tag)
    assert module.last_release(tmp_path) == found


def test_every_deployment_has_a_tag_that_does_not_count(module):
    """multicz.toml: the name of a deployment starts with the tool that applies it."""
    command = [sys.executable, "-m", "multicz", "config", "--output", "json"]
    printed = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout
    names = json.loads(printed)["components"]
    excluded = {name for name in names if any(fnmatch(f"{name}-v1.0.0", pattern) for pattern in module.DEPLOYMENTS)}
    assert excluded == {name for name in names if name.endswith("-production")}


def test_runs_everything_without_a_commit():
    command = [sys.executable, SCRIPT, ""]
    decision = json.loads(subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout)
    assert {**decision, "hosts": set(decision["hosts"])} == ALL


@pytest.mark.parametrize("path", ["tests/authority.py", "scripts/step-ca.py"])
def test_the_authority_runs_the_tests_that_need_it(decide, path):
    assert decide(path)["hosts"] & {"step-ca", "cert-manager", "cilium", "kubernetes"} == {"step-ca"}


@pytest.mark.parametrize("path", ["tests/runbook.py", "scripts/runbook.py", "scripts/runbooks/restart.yaml"])
def test_the_runbooks_run_the_test_that_uses_them(decide, path):
    assert decide(path)["hosts"] == {"redis"}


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


def test_a_component_runs_the_tests_of_those_that_wait_for_it(module, repository):
    def changed(path):
        return module.select(repository, [path])

    assert changed("kubernetes/components/base/release.yaml") == ["base", "kubernetes", "top"]
    assert changed("kubernetes/environments/production/top.yaml") == ["kubernetes", "top"]
    assert changed("kubernetes/components/other/release.yaml") == ["kubernetes", "other"]
    assert changed("kubernetes/components/cilium/release.yaml") == ["base", "kubernetes", "other", "top"]
