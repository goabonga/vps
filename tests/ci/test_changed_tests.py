# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of what the ci chooses to run for a change. They need no host."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "scripts/changed-tests.py"
# The directories of tests/ that change a host.
HOSTS = {path.parent.name for path in ROOT.glob("tests/*/test_*.py")} - {"ci", "collection", "environments"}
ROLES = {path.name for path in (ROOT / "roles").iterdir()}
# Each one needs a cluster, as tests/kubernetes: the expected results do not name them.
COMPONENTS = {path.name for path in (ROOT / "kubernetes" / "components").iterdir()} - {"cilium", "flux"}
SERVICES = {"api", "auth", "bdd", "run", "ssr", "web"}
CHARTS = {f"chart-{path.parent.name}" for path in ROOT.glob("application/*/charts")}
INFRA = {"infra", "module-bootstrap", "module-vps"}


def expected(hosts=(), services=(), charts=(), infra=()):
    return {"hosts": set(hosts), "services": set(services), "charts": set(charts), "infra": set(infra)}


ALL = expected(HOSTS, SERVICES, CHARTS, INFRA)
NOTHING = expected()


def read(decision):
    """What the script prints, with tests/kubernetes among the others that need a host."""
    kubernetes = {"kubernetes"} if decision["kubernetes"] else set()
    hosts = kubernetes | {*decision["roles"], *decision["components"]}
    return expected(hosts, decision["services"], decision["charts"], decision["infra"])


@pytest.fixture(scope="module")
def module():
    spec = importlib.util.spec_from_file_location("changed_tests", ROOT / SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def select(module):
    return lambda *files: read(module.sort(ROOT, module.select(ROOT, files)))


@pytest.mark.parametrize(
    ("path", "parts", "images", "integration"),
    [
        # The image of the ssr holds the web app: it is the one that is built again.
        ("application/web/src/App.tsx", {"ssr", "web"}, {"ssr"}, True),
        ("application/run/Dockerfile", {"run"}, {"run"}, True),
        # A chart is only checked.
        ("application/bdd/charts/vps-bdd/values.yaml", {"bdd"}, set(), False),
        ("application/uv.lock", SERVICES, SERVICES - {"web"}, True),
        ("roles/ssh/tasks/main.yml", set(), set(), False),
    ],
)
def test_the_steps_of_the_application(module, path, parts, images, integration):
    decision = module.sort(ROOT, module.select(ROOT, [path]))
    assert (set(decision["parts"]), set(decision["images"]), decision["integration"]) == (parts, images, integration)


def test_a_host_is_for_a_role_or_for_a_component(module):
    decision = module.sort(ROOT, ["test-ssh", "test-cilium", "test-grafana", "test-kubernetes"])
    # cilium is both: its role installs it.
    assert (decision["roles"], decision["components"]) == (["ssh", "cilium"], ["grafana"])
    decision = module.sort(ROOT, module.select(ROOT, [".github/workflows/kubernetes.yml"]))
    assert (decision["roles"], {*decision["components"], "kubernetes"}) == ([], HOSTS - ROLES)


def test_the_accounts_do_not_run_in_the_stack(module):
    assert not module.sort(ROOT, ["test-auth"])["integration"]


@pytest.mark.parametrize(
    ("path", "decision"),
    [
        # A service, and the ones that embed it or whose tests start it.
        ("application/api/src/vps_api/main.py", expected(services={"api", "ssr"})),
        ("application/run/Dockerfile", expected(services={"run"})),
        ("application/bdd/src/vps_bdd/engine.py", expected(services={"api", "auth", "bdd", "run", "ssr"})),
        ("application/bdd/alembic.ini", expected(services={"api", "auth", "bdd", "run", "ssr"})),
        ("application/web/src/App.tsx", expected(services={"ssr", "web"})),
        ("application/ssr/tests/unit/test_ssr.py", expected(services={"ssr"})),
        # A chart alone.
        ("application/bdd/charts/vps-bdd/values.yaml", expected(charts={"chart-bdd"})),
        # What the services share, with the stack of the integration tests.
        ("application/uv.lock", expected(services=SERVICES, charts=CHARTS)),
        ("application/conftest.py", expected(services=SERVICES, charts=CHARTS)),
        ("application/Makefile", expected(services=SERVICES, charts=CHARTS)),
        ("application/something-new", expected(services=SERVICES, charts=CHARTS)),
        ("application/tests/compose.yaml", expected(services=SERVICES, charts=CHARTS)),
        # The infrastructure. The README of a module is checked against its code.
        ("infra/modules/vps/main.tf", expected(infra={"module-vps"})),
        ("infra/modules/vps/README.md", expected(infra={"module-vps"})),
        ("infra/configs/production/config.yaml", expected(infra=INFRA)),
        ("infra/something-new", expected(infra=INFRA)),
        # A role. The tests of Cilium also run the firewall and the k3s ones.
        ("roles/ssh/tasks/main.yml", expected({"ssh"})),
        ("roles/firewall/templates/rules.nft.j2", expected({"firewall", "cilium"})),
        ("roles/k3s/defaults/main.yml", expected({"k3s", "cilium", "flux", "kubernetes"})),
        ("roles/version/tasks/main.yml", NOTHING),
        # A component of the cluster, and those that wait for it. An upgrade of k3s keeps the
        # network of Cilium.
        ("kubernetes/components/cilium/source.yaml", expected({"k3s", "cilium", "flux", "kubernetes"})),
        ("kubernetes/environments/development/flux.yaml", expected({"flux", "kubernetes"})),
        ("kubernetes/components/sign-in/vps-api/kustomization.yaml", expected({"kubernetes"})),
        ("kubernetes/environments/production/kustomization.yaml", expected({"kubernetes"})),
        ("tests/k3s/test_k3s.py", expected({"k3s"})),
        ("tests/served.py", expected({"dns", "k3s", "flux", "kubernetes"})),
        ("tests/cluster.py", expected({"k3s", "kubernetes"})),
        ("scripts/kubernetes-wait.py", expected({"kubernetes"})),
        # What every test of a host shares.
        ("tests/conftest.py", expected(HOSTS)),
        ("scripts/install-collection.sh", expected(HOSTS)),
        ("requirements.yml", expected(HOSTS)),
        ("uv.lock", expected(HOSTS)),
        # How the ci tests.
        (".github/workflows/ci.yml", ALL),
        (".github/workflows/application.yml", expected(services=SERVICES, charts=CHARTS)),
        (".github/workflows/service.yml", expected(services=SERVICES, charts=CHARTS)),
        (".github/workflows/terraform.yml", expected(infra=INFRA)),
        (".github/workflows/host.yml", expected(hosts=HOSTS)),
        (".github/workflows/ansible.yml", expected(hosts=HOSTS & ROLES)),
        (".github/workflows/kubernetes.yml", expected(hosts={"kubernetes"})),
        (".github/workflows/web.yml", expected(services={"ssr", "web"})),
        (SCRIPT, ALL),
        # Nothing to run for these ones.
        ("README.md", NOTHING),
        ("roles/k3s/README.md", NOTHING),
        ("application/README.md", NOTHING),
        ("docs/index.md", NOTHING),
        ("docs/images/network.svg", NOTHING),
        ("zensical.toml", NOTHING),
        # The jobs that always run look at these ones.
        ("application/api/multicz.component.toml", NOTHING),
        ("inventories/production/group_vars/all/main.yml", NOTHING),
        ("tests/environments/test_environments.py", NOTHING),
        (".github/workflows/release.yml", NOTHING),
        (".gitleaks.toml", NOTHING),
        (".trivyignore.yaml", NOTHING),
    ],
)
def test_runs_only_what_uses_the_file(select, path, decision):
    found = select(path)
    everything = decision["hosts"] == HOSTS
    assert {**found, "hosts": found["hosts"] - (set() if everything else COMPONENTS)} == decision


def test_the_files_of_the_sign_in_test_the_component_that_they_change(select):
    alone = select("kubernetes/components/vps-ssr/release.yaml")
    assert "vps-ssr" in alone["hosts"]
    assert select("kubernetes/components/sign-in/vps-ssr/secret.yaml") == alone


def test_adds_what_each_file_needs(select):
    decision = select("roles/ssh/tasks/main.yml", "roles/sysctl/tasks/main.yml", "infra/modules/vps/main.tf", "README.md")
    assert decision == expected({"ssh", "sysctl"}, infra={"module-vps"})


@pytest.mark.parametrize("path", ["tests/authority.py", "scripts/step-ca.py"])
def test_the_authority_runs_the_tests_that_need_it(select, path):
    assert select(path)["hosts"] & {"step-ca", "cert-manager", "cilium", "kubernetes"} == {"step-ca"}


@pytest.mark.parametrize("path", ["tests/runbook.py", "scripts/runbook.py", "scripts/runbooks/restart.yaml"])
def test_the_runbooks_run_the_test_that_uses_them(select, path):
    assert select(path)["hosts"] == {"redis"}


@pytest.fixture(scope="module")
def start(tmp_path_factory):
    """A copy of the repository, that one commit adds."""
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
    git("commit", "--quiet", "--message", "feat: add everything")
    return root, git, git("rev-parse", "HEAD")


@pytest.fixture
def repository(start):
    """Gives what the script prints, after commits and records."""
    root, git, first = start
    git("switch", "--quiet", "--force-create", "main", first)
    git("update-ref", "-d", "refs/multicz/verified")

    def multicz(*arguments):
        return subprocess.run(["multicz", *arguments], cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout

    def passed(*names):
        """As scripts/verified-tests.py does on main."""
        known = json.loads(multicz("config", "--output", "json"))["components"]
        multicz("verified", "record", *(names or [name for name in known if name.startswith("test-")]))

    def commit(message, *paths):
        for path in paths:
            with (root / path).open("a") as file:
                file.write("\n")
        git("commit", "--quiet", "--all", "--message", message)
        return git("rev-parse", "HEAD")

    def decide(*arguments):
        command = [sys.executable, SCRIPT, *arguments]
        return read(json.loads(subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout))

    decide.git, decide.commit, decide.passed, decide.multicz = git, commit, passed, multicz
    return decide


def test_without_a_record_everything_is_tested(repository):
    assert repository() == ALL
    repository.passed()
    assert repository() == NOTHING


def test_what_failed_is_tested_again(repository):
    repository.passed()
    repository.commit("chore: change", "roles/ssh/tasks/main.yml", "roles/sysctl/tasks/main.yml")
    assert repository() == expected({"ssh", "sysctl"})
    repository.passed("test-ssh")
    assert repository() == expected({"sysctl"})


def test_what_goes_back_to_what_passed_is_not_tested_again(repository):
    repository.passed()
    repository.commit("feat: change", "roles/ssh/tasks/main.yml")
    repository.git("revert", "--no-edit", "HEAD")
    assert repository() == NOTHING


def test_what_a_component_uses_counts(repository):
    repository.passed()
    repository.commit("fix: change", "application/bdd/src/vps_bdd/engine.py")
    assert repository() == expected(services={"api", "auth", "bdd", "run", "ssr"})
    # Its own files are the same, and what it embeds passed: only the others are left.
    repository.passed("test-bdd", "test-api")
    assert repository() == expected(services={"auth", "run", "ssr"})


def test_a_commit_cannot_pretend_to_be_a_release(repository):
    repository.passed()
    repository.commit("chore(release): bump ssh", "roles/ssh/tasks/main.yml")
    assert repository() == expected({"ssh"})


def test_a_release_keeps_what_passed(repository):
    repository.passed()
    tested = repository.git("rev-parse", "HEAD")
    # What the versions are written in: every service, and every host, use these files.
    repository.commit("chore(release): bump api", "application/api/pyproject.toml", "application/uv.lock", "galaxy.yml")
    assert repository() != NOTHING
    repository.multicz("verified", "follow", tested)
    assert repository() == NOTHING


def test_every_week_tests_everything(repository):
    repository.passed()
    assert repository("--all") == ALL
