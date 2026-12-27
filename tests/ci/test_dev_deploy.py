# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

"""Tests of scripts/dev_deploy.py: what is read, built and refused. They need no VM."""

import io
import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import dev_deploy
import pytest
import yaml
from dev_deploy import Failure, addresses, choose, describe, export, mismatch, parse, published, running, select

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ["api", "auth", "bdd", "run", "ssr"]


@pytest.fixture
def repository(clone, monkeypatch):
    """A clone whose main has the files of this project that the script reads."""
    for name in ("application", "kubernetes"):
        shutil.copytree(ROOT / name, clone.directory / name, ignore=shutil.ignore_patterns("node_modules", ".venv", "dist"))
    (clone.directory / ".gitignore").write_text(".dev/\n")
    clone("git", "add", "--all")
    clone("git", "commit", "--quiet", "--message=first")
    clone("git", "push", "--quiet", "origin", "main")
    monkeypatch.setattr(dev_deploy, "ROOT", clone.directory)
    return clone


@pytest.fixture
def read(repository, tmp_path_factory):
    """Copies the code that is asked, and gives its directory, its source and what is left out."""

    def copy(branch=None):
        tree = tmp_path_factory.mktemp("tree")
        source = choose(branch)
        return tree, source, export(source, tree)

    return copy


def change(repository, path, text="\n# changed\n"):
    with open(repository.directory / path, "a") as file:
        file.write(text)


def built(read, branch=None, asked=None):
    tree, source, _ = read(branch)
    return select(tree, source.changed, asked)


def test_main_keeps_the_released_images(read):
    assert built(read) == ([], [])


@pytest.mark.parametrize(
    ("path", "services"),
    [
        ("application/api/src/vps_api/main.py", ["api"]),
        ("application/bdd/src/vps_bdd/__init__.py", ["api", "auth", "bdd", "run"]),
        ("application/web/src/main.tsx", ["ssr"]),
        ("application/uv.lock", SERVICES),
        ("application/run/Dockerfile", ["run"]),
        ("application/ssr/charts/vps-ssr/values.yaml", ["ssr"]),
        ("application/api/tests/new.py", []),
        ("application/README.md", []),
        ("kubernetes/components/vps-api/release.yaml", []),
    ],
)
def test_only_the_services_that_use_a_changed_file_are_built(repository, read, path, services):
    change(repository, path)
    assert built(read) == (services, [])


def test_a_new_file_counts_before_it_is_committed(repository, read):
    change(repository, "application/run/src/vps_run/new.py")
    tree, source, _ = read()
    assert select(tree, source.changed) == (["run"], [])
    assert (tree / "application/run/src/vps_run/new.py").exists()
    assert source.revision == repository("git", "rev-parse", "HEAD") + "-dirty"


def test_a_removed_file_is_not_copied(repository, read):
    (repository.directory / "application/api/src/vps_api/main.py").unlink()
    tree, source, _ = read()
    assert select(tree, source.changed) == (["api"], [])
    assert not (tree / "application/api/src/vps_api/main.py").exists()


def test_a_branch_is_read_without_the_changes_of_the_working_tree(repository, read):
    repository("git", "switch", "--quiet", "--create=other")
    change(repository, "application/ssr/src/vps_ssr/main.py")
    repository("git", "commit", "--quiet", "--all", "--message=second")
    repository("git", "tag", "v1")
    commit = repository("git", "rev-parse", "HEAD")
    repository("git", "switch", "--quiet", "main")
    change(repository, "application/api/src/vps_api/main.py")
    before = repository("git", "status", "--porcelain")
    for name in ("other", "v1", commit, commit[:10]):
        tree, source, _ = read(name)
        assert (source.commit, source.revision) == (commit, commit)
        assert select(tree, source.changed) == (["ssr"], [])
        assert "# changed" not in (tree / "application/api/src/vps_api/main.py").read_text()
    assert built(read, "main") == ([], [])
    assert repository("git", "status", "--porcelain") == before
    assert repository("git", "branch", "--show-current") == "main"


@pytest.mark.parametrize("name", ["missing", "--all", "main:application", "a b"])
def test_a_branch_that_does_not_exist_is_refused(repository, name):
    with pytest.raises(Failure, match="git fetch origin"):
        choose(name)


def test_it_needs_main_to_compare(repository):
    repository("git", "update-ref", "-d", "refs/remotes/origin/main")
    with pytest.raises(Failure, match="git fetch origin"):
        choose(None)


def test_the_services_can_be_chosen(repository, read):
    change(repository, "application/bdd/src/vps_bdd/__init__.py")
    assert built(read, asked="api") == (["api"], ["auth", "bdd", "run"])
    assert built(read, asked="ssr,bdd") == (["bdd", "ssr"], ["api", "auth", "run"])
    assert built(read, asked="all") == (SERVICES, [])


@pytest.mark.parametrize("asked", ["web", "api,../auth", ",", ""])
def test_a_service_that_the_cluster_does_not_run_is_refused(read, asked):
    with pytest.raises(Failure, match="--build"):
        built(read, asked=asked)


def test_no_secret_leaves_the_computer(repository, read):
    secrets = ["application/.env", "application/api/.env.local", "application/api/src/tls.key", "kubernetes/id_ed25519"]
    for path in (*secrets, ".dev/ssh/id_ed25519"):
        (repository.directory / path).parent.mkdir(parents=True, exist_ok=True)
        (repository.directory / path).write_text("secret")
    tree, source, left_out = read()
    assert left_out == sorted(secrets)
    assert not set(secrets) & set(source.changed)
    sent = [path for path in tree.rglob("*") if path.is_file()]
    assert sent and not any(path.read_bytes() == b"secret" for path in sent)
    assert not any((tree / path).exists() for path in dev_deploy.UNUSED)


def test_a_link_is_not_followed(repository, read, tmp_path):
    (tmp_path / "private").write_text("secret")
    os.symlink(tmp_path / "private", repository.directory / "application/api/src/link")
    tree, _, _ = read()
    with tarfile.open(fileobj=io.BytesIO(dev_deploy.pack(tree, "application"))) as archive:
        assert archive.getmember("application/api/src/link").issym()
        assert {(item.uid, item.uname) for item in archive} == {(0, "root")}


def test_an_image_is_named_after_its_content(repository, read):
    name = describe(read()[0], "api").image
    # Neither a commit nor another service changes it.
    change(repository, "application/ssr/src/vps_ssr/main.py")
    repository("git", "commit", "--quiet", "--all", "--message=second")
    assert describe(read()[0], "api").image == name
    change(repository, "application/api/src/vps_api/main.py")
    service = describe(read()[0], "api")
    assert service.image != name
    assert service.image.startswith("localhost/vps-api:")
    # What Docker, Helm and the labels of Kubernetes accept.
    assert len(service.tag) <= 63 and len(f"vps-api-{service.version}") <= 63
    assert service.version.split("-", 1)[1] == service.tag.split("-", 1)[1]


def test_flux_reads_the_charts_and_the_images_that_were_built(read):
    tree, _, _ = read()
    services = [describe(tree, name) for name in ("api", "bdd")]
    dev_deploy.write_repository(tree, services)
    listed = yaml.safe_load((tree / "local/kustomization.yaml").read_text())
    charts = list(yaml.safe_load_all((tree / "local/charts.yaml").read_text()))
    assert listed["resources"] == ["../kubernetes/environments/development", "charts.yaml"]
    assert [patch["target"]["name"] for patch in listed["patches"]] == ["vps-api", "vps-bdd"]
    for service, chart, patch in zip(services, charts, listed["patches"], strict=True):
        described = yaml.safe_load((tree / chart["spec"]["chart"] / "Chart.yaml").read_text())
        assert (described["version"], described["appVersion"]) == (service.version, service.tag)
        release = json.loads(json.loads(patch["patch"])[0]["value"][0]["patch"])
        assert release["spec"]["chartRef"] == {"kind": "HelmChart", "name": chart["metadata"]["name"]}
        image = release["spec"]["values"]["image"]
        assert (f"{image['repository']}:{image['tag']}", image["pullPolicy"]) == (service.image, "Never")


def test_flux_reads_the_environment_as_it_is_when_nothing_is_built(read):
    tree, _, _ = read()
    dev_deploy.write_repository(tree, [])
    listed = yaml.safe_load((tree / "local/kustomization.yaml").read_text())
    assert listed["resources"] == ["../kubernetes/environments/development"]
    assert listed["patches"] == []


def test_patches_of_the_environment_are_not_lost(repository, read):
    change(repository, "kubernetes/environments/development/vps-api.yaml", "  patches: []\n")
    tree, _, _ = read()
    with pytest.raises(Failure, match="has patches"):
        dev_deploy.write_repository(tree, [describe(tree, "api")])


def pod(image, identifier, **metadata):
    status = {"containerStatuses": [{"name": "api", "imageID": identifier}]}
    containers = [{"name": "api", "image": image}, {"name": "mtls", "image": "docker.io/ghostunnel/ghostunnel:v1"}]
    return {"metadata": metadata, "spec": {"containers": containers}, "status": status}


def test_what_runs_is_compared_with_what_was_built(read):
    service = describe(read()[0], "api")

    def compare(*pods):
        return mismatch(service, running(pods).get("api"), {"sha256:good"})

    good, old = pod(service.image, "sha256:good"), pod("ghcr.io/goabonga/vps-api:0.2.0", "sha256:old")
    assert compare(good) is None
    assert "no pod" in compare()
    assert "ghcr.io" in compare(good, old)
    assert compare(good, {**old, "metadata": {"deletionTimestamp": "now"}}) is None
    assert "sha256:other" in compare(pod(service.image, "sha256:other"))
    assert "nothing yet" in compare(pod(service.image, ""))


def test_the_addresses_tell_how_to_reach_them():
    routes = [
        {"spec": {"hostnames": ["b.test", "a.test"], "parentRefs": [{"name": "public"}]}},
        {"spec": {}},
        {"spec": {"hostnames": ["$(bad)"]}},
        {"spec": {"hostnames": ["inside.test"], "parentRefs": [{"name": "vpn", "namespace": "gateway"}]}},
    ]
    names = published(routes)
    assert names == {"public": ["a.test", "b.test"], "vpn": ["inside.test"]}
    text = addresses("192.0.2.1", names, "198.51.100.254")
    assert "https://a.test" in text and "  192.0.2.1 a.test b.test\n" in text
    # Nothing answers to this name at the address of the VM.
    assert "https://inside.test" in text and "  198.51.100.254 inside.test" in text


ROUTES = {"items": [{"spec": {"hostnames": ["inside.test"], "parentRefs": [{"name": "vpn"}]}}]}


@pytest.fixture
def opened(monkeypatch):
    """Opens the pages of a VM that gives these answers. Gives what would run."""
    calls = []

    def run(*arguments, routes=ROUTES, reached=0):
        vm = dev_deploy.Machine("192.0.2.1", "/key")

        def kubectl(command):
            calls.append(command)
            answers = {"httproutes": json.dumps(routes), "gateway vpn": "198.51.100.254", "admin-password": "secret"}
            return next(answer for name, answer in answers.items() if name in command)

        monkeypatch.setattr(vm, "kubectl", kubectl)
        monkeypatch.setattr(vm, "try_root", lambda script: subprocess.CompletedProcess(script, reached))
        monkeypatch.setattr(vm, "root", lambda script, what: calls.append(script))
        monkeypatch.setattr(os, "execvp", lambda program, command: calls.append(command))
        options = parse(["pages", *arguments])
        options.run(vm, options, None)
        return calls

    return run


def test_the_pages_of_the_vpn_open_at_their_names(opened, capsys):
    command = opened()[-1]
    assert command[:2] == ["sudo", "ssh"] and command[-1] == "ubuntu@192.0.2.1"
    assert command[command.index("-L") + 1] == "127.0.0.2:443:198.51.100.254:443"
    assert "ExitOnForwardFailure=yes" in command
    said = capsys.readouterr().out
    assert "  127.0.0.2 inside.test\n" in said
    assert "password" not in said and "secret" not in said


def test_the_password_of_grafana_is_only_told_when_asked(opened, capsys):
    assert not any("admin-password" in call for call in opened())
    opened("--password")
    assert "secret" in capsys.readouterr().out


def test_no_tunnel_opens_without_a_page_or_a_vm(opened):
    with pytest.raises(Failure, match="has no page"):
        opened(routes={"items": []})
    with pytest.raises(Failure, match="does not answer"):
        opened(reached=255)


def test_the_playbook_only_reaches_the_vm(tmp_path, monkeypatch):
    """Whatever the inventory of a branch says, and without the tokens nor the agents of the owner."""
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda command, **options: calls.append((command, options)) or subprocess.CompletedProcess(command, 0))
    monkeypatch.setenv("GH_TOKEN", "secret")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/agent")
    vm = dev_deploy.Machine("192.0.2.1", "/key")
    dev_deploy.play(vm, tmp_path, {"flux_path": "local", "ansible_host": "198.51.100.1"})
    command, options = calls[-1]
    variables = json.loads(command[-1])
    assert (variables["ansible_host"], variables["flux_path"]) == ("192.0.2.1", "local")
    assert "inventories/development" in command
    for _, options in calls:
        assert not {"GH_TOKEN", "SSH_AUTH_SOCK"} & options["env"].keys()
        assert options["env"]["PATH"] == os.environ["PATH"]


def test_the_vm_reads_correct_commands(monkeypatch):
    """What runs as root in the VM is valid for sh, with the values that the script writes in it."""
    scripts = []
    vm = dev_deploy.Machine("192.0.2.1", "/key")

    def root(script, content=None, what=""):
        scripts.append(script)
        return "4096"

    monkeypatch.setattr(vm, "root", root)
    monkeypatch.setattr(vm, "try_root", root)
    monkeypatch.setattr(vm, "script", lambda *arguments: True)
    monkeypatch.setattr(dev_deploy, "pack", lambda tree, *names: b"")
    service = dev_deploy.Service("api", "vps-api", Path("chart"), "1.0.0-local-0123456789ab", "1.0.0-local-0123456789ab")
    dev_deploy.prepare_repository(vm)
    dev_deploy.build(vm, Path(), [service], "0" * 40)
    dev_deploy.load(vm, [service])
    dev_deploy.commit(vm, Path())
    dev_deploy.stop_waiting(vm)
    dev_deploy.make_accounts(vm, [dev_deploy.ACCOUNTS_KEY, dev_deploy.GRAFANA_SECRET])
    dev_deploy.restart_grafana(vm)
    dev_deploy.clean(vm)
    assert len(scripts) > 8
    for script in scripts:
        check = subprocess.run(["sh", "-n"], input=script, capture_output=True, text=True, check=False)
        assert check.returncode == 0, check.stderr + script


@pytest.mark.parametrize("runs", [True, False])
def test_the_secrets_come_before_the_files_when_openbao_runs(monkeypatch, runs):
    """Without them the new accounts do not start, and Flux goes back to the previous ones."""
    vm, asked = dev_deploy.Machine("192.0.2.1", "/key"), []
    monkeypatch.setattr(vm, "try_root", lambda *_: subprocess.CompletedProcess([], 0 if runs else 1))
    monkeypatch.setattr(vm, "root", lambda *_, **__: "")
    monkeypatch.setattr(vm, "script", lambda *arguments: asked.append(arguments) or True)
    assert dev_deploy.make_first(vm, [dev_deploy.API_SECRET, dev_deploy.SESSIONS_KEY]) is runs
    wanted = [("openbao.py", *dev_deploy.API_SECRET), ("openbao.py", *dev_deploy.SESSIONS_KEY)]
    assert asked == (wanted if runs else [])


def test_the_recovery_key_of_another_vm_is_kept(tmp_path):
    dev_deploy.set_aside(tmp_path)
    (tmp_path / "recovery.key").write_text("old")
    dev_deploy.set_aside(tmp_path)
    (kept,) = tmp_path.iterdir()
    assert kept.name.startswith("recovery.key.") and kept.read_text() == "old"


@pytest.mark.parametrize("arguments", [[], ["other"], ["reset", "--branch=main"], ["deploy", "extra"], ["pages", "extra"]])
def test_other_arguments_are_refused(arguments, capsys):
    with pytest.raises(SystemExit) as stopped:
        parse(arguments)
    assert stopped.value.code == 2


def test_the_help_warns_about_the_code_of_others(capsys):
    with pytest.raises(SystemExit):
        parse(["deploy", "--help"])
    assert "runs on this computer" in " ".join(capsys.readouterr().out.split())
