# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/image-updates.py, with registries, a Trivy and a gh made for them."""

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import registry
import updates
import yaml
from registries import Registries

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime.now(UTC)
OLD, NEW = f"sha256:{'a' * 64}", f"sha256:{'b' * 64}"
DISTROLESS = "gcr.io/distroless/python3-debian13"
GHOSTUNNEL = "docker.io/ghostunnel/ghostunnel"
# The services that have an image, and the ones whose chart has the sidecar of mutual TLS.
SERVICES = sorted(path.parent.name for path in ROOT.glob("application/*/Dockerfile"))
CHARTS = sorted(path.parts[-4] for path in ROOT.glob("application/*/charts/*/values.yaml") if GHOSTUNNEL in path.read_text())


@pytest.fixture(scope="module")
def images():
    spec = importlib.util.spec_from_file_location("image_updates", ROOT / "scripts/image-updates.py")
    module = importlib.util.module_from_spec(spec)
    # The dataclasses look for their module.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# --- Where the images are ---------------------------------------------------


def test_every_pinned_image_of_the_application_is_found(images):
    found = images.pins(ROOT)
    files = subprocess.run(
        ["git", "grep", "-lE", "sha256:[0-9a-f]{64}", "--", "application", ":!*.lock", ":!*package-lock.json"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    ).stdout.split()
    lines = {
        (path, number)
        for path in files
        for number, line in enumerate((ROOT / path).read_text().splitlines(), 1)
        if re.search("sha256:[0-9a-f]{64}", line)
    }
    assert lines
    assert {(pin.path, pin.line) for pin in found if pin.path.startswith("application/")} == lines


def test_every_dockerfile_publishes_one_image_and_only_builds_with_the_others(images):
    services = {path.parent.name for path in ROOT.glob("application/*/Dockerfile")}
    published = [pin for pin in images.pins(ROOT) if pin.use == images.RUNTIME]
    assert sorted(pin.path.split("/")[1] for pin in published) == sorted(services)
    assert {pin.image for pin in published} == {DISTROLESS}


def test_what_goes_together_agrees(images):
    """The Python that builds is the one that runs, and the tests use the PostgreSQL and the Redis of the cluster."""
    found = {pin.image: pin for pin in images.pins(ROOT)}
    python = images.runtime_python(ROOT)
    assert found[images.PYTHON].tag.startswith(f"{python}-")
    assert (ROOT / "application/.python-version").read_text().strip() == python
    for image, path in images.FOLLOWED.items():
        _, tag, _ = images.PINNED.search((ROOT / path).read_text()).groups()
        assert registry.Tag.parse(tag).numbers == registry.Tag.parse(found[image].tag).numbers


def test_the_uses_of_the_stages(images):
    text = f"""
FROM --platform=linux/amd64 docker.io/a/base:1@{OLD} AS base
FROM docker.io/a/build:1@{OLD} as Build
COPY --from=docker.io/a/tool:1@{OLD} /tool /tool
RUN --mount=type=bind,from=docker.io/a/data:1@{OLD},target=/data make
# FROM a comment
FROM base
COPY --from=build /made /made
COPY --from=0 /made /made
COPY --from=docker.io/a/copied:1@{OLD} /it /it
"""
    found = {pin.image: pin.use for pin in images.dockerfile("Dockerfile", text)}
    tools = {"docker.io/a/build", "docker.io/a/tool", "docker.io/a/data"}
    assert {name for name, use in found.items() if use == images.TOOL} == tools
    assert {name for name, use in found.items() if use == images.RUNTIME} == {"docker.io/a/base", "docker.io/a/copied"}


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("application/new/Dockerfile", "FROM docker.io/library/python:3.13\n"),
        ("application/new/Dockerfile", f"FROM python:3.13@{OLD}\n"),
        ("application/new/Dockerfile", f"FROM docker.io/library/python@{OLD}\n"),
        ("application/new/Dockerfile", "ARG BASE\nFROM ${BASE}\n"),
        ("application/new/Dockerfile", f"FROM docker.io/a/b:1@{OLD} \\\n  AS build\n"),
        ("application/new/Dockerfile", f"FROM docker.io/a/b:1@{OLD}\nCOPY --from=ghcr.io/a/tool:1 / /\n"),
        ("application/new/Dockerfile", "# nothing\n"),
        ("application/new/compose.yaml", "services:\n  a:\n    image: docker.io/library/redis:8\n"),
        ("application/new/charts/new/values.yaml", "image:\n  repository: docker.io/a/b\n  tag: v1\n"),
        ("application/new/charts/new/values.yaml", f'image:\n  repository: docker.io/a/b\n  tag: ""\n  digest: {OLD}\n'),
        ("application/new/charts/new/templates/pod.yaml", "spec:\n  image: docker.io/a/b:1\n"),
        ("application/new/run.sh", f"docker run docker.io/a/b:1@{OLD}\n"),
        ("kubernetes/components/new/pod.yaml", f"image: {GHOSTUNNEL}:v9\n"),
    ],
)
def test_an_image_that_is_not_understood_is_an_error(images, repository, path, text):
    file = repository.directory / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    repository("git", "add", path)
    with pytest.raises(images.Unknown, match=re.escape(path)):
        images.pins(repository.directory)


def test_a_new_service_is_found_without_any_change(images, repository):
    shutil.copytree(repository.directory / "application/api", repository.directory / "application/new")
    repository("git", "add", "application/new")
    group = images.groups(images.pins(repository.directory))["images/python3-debian13"]
    subjects = [subject for subject, _ in images.change(repository.directory, group, "nonroot", NEW)]
    assert "fix(new): use the rebuilt python3-debian13:nonroot" in subjects


# --- What changes in the files ----------------------------------------------


def copy(root, *listed):
    command = ["git", "ls-files", "-z", "--", *listed]
    names = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE, text=True, check=True).stdout.split("\0")
    for name in filter(None, names):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, root / name)


@pytest.fixture
def repository(clone):
    """The files of this repository that name images."""
    code = (":!application/web/src", ":!application/*/tests", ":!application/*.lock", ":!application/*-lock.json")
    copy(clone.directory, "application", *code)
    copy(clone.directory, "kubernetes/components", "docs/reference", "tests/grafana", "tests/loki")
    clone("git", "add", ".")
    clone("git", "commit", "--quiet", "--no-gpg-sign", "--message", "chore: start")
    clone("git", "push", "--quiet", "origin", "HEAD:refs/heads/main")
    return clone


def write(root, commits):
    for _, files in commits:
        for path, text in files.items():
            (root / path).write_text(text)


def test_the_published_image_is_a_fix_of_each_service_and_changes_one_line_of_each(images, repository):
    group = images.groups(images.pins(repository.directory))["images/python3-debian13"]
    commits = images.change(repository.directory, group, "nonroot", NEW)
    assert [subject for subject, _ in commits] == [
        f"fix({service}): use the rebuilt python3-debian13:nonroot" for service in SERVICES
    ]
    write(repository.directory, commits)
    changed = repository("git", "diff", "--unified=0").splitlines()
    added = [line for line in changed if line.startswith("+") and not line.startswith("+++")]
    assert added == [f"+FROM {DISTROLESS}:nonroot@{NEW}"] * len(SERVICES)


def test_what_only_builds_is_one_chore(images, repository):
    group = images.groups(images.pins(repository.directory))["images/uv"]
    ((subject, files),) = images.change(repository.directory, group, "0.99.0", NEW)
    assert subject == "chore: update the uv image to 0.99.0"
    assert set(files) == {f"application/{name}/Dockerfile" for name in SERVICES}


def test_the_image_of_the_charts_changes_in_the_cluster_and_in_its_documentation(images, repository):
    root = repository.directory
    copy(root, ".github", "docs", "infra", "inventories", "kubernetes", "multicz.toml", "roles", "scripts")
    repository("git", "add", ".")
    group = images.groups(images.pins(root))["images/ghostunnel"]
    commits = images.change(root, group, "v9.9.9-distroless", NEW)
    assert [subject.split(":")[0] for subject, _ in commits] == [
        *(f"fix(chart-{name})" for name in CHARTS),
        "fix(kubernetes)",
        "docs(kubernetes)",
    ]
    write(root, commits)
    chart = yaml.safe_load((root / "application/api/charts/vps-api/values.yaml").read_text())
    assert chart["mtls"]["image"]["tag"] == "v9.9.9-distroless"
    assert chart["mtls"]["image"]["digest"] == NEW
    # The pages are the ones that the script of the documentation writes.
    before = repository("git", "stash", "create")
    subprocess.run([sys.executable, "scripts/docs-reference.py"], cwd=root, check=True)
    assert repository("git", "diff", before, "--", "docs/reference/components") == ""


def test_an_image_whose_pins_differ_becomes_the_same_everywhere(images, repository):
    root = repository.directory
    path = root / "application/api/Dockerfile"
    path.write_text(re.sub(rf"({DISTROLESS}:nonroot@)\S+", rf"\g<1>{NEW}", path.read_text()))
    group = images.groups(images.pins(root))["images/python3-debian13"]
    assert "fix(api)" not in {subject.split(":")[0] for subject, _ in images.change(root, group, "nonroot", NEW)}


def test_the_subjects_fit_whatever_the_image(images, repository):
    for group in images.groups(images.pins(repository.directory)).values():
        for tag in (group[0].tag, f"99{group[0].tag}"):
            for subject, _ in images.change(repository.directory, group, tag, NEW):
                assert len(subject) <= 72


def test_the_checker_accepts_what_is_written_and_nothing_else(images, repository):
    root = repository.directory
    for group in images.groups(images.pins(root)).values():
        image, tag = group[0].image, f"9{group[0].tag}"
        check = images.checker(image, tag, NEW)
        for _, files in images.change(root, group, tag, NEW):
            for path, new in files.items():
                old = (root / path).read_text()
                assert check(path, old, new) == ""
                assert "lines" in check(path, old, new + "RUN evil\n")
                assert "something else" in check(path, old, new.replace("\n", " # evil\n", 1))
                assert "something else" in check(path, old, new.replace(NEW, OLD) if NEW in new else new.replace(tag, "8"))
    path = "application/api/Dockerfile"
    text = (root / path).read_text()
    moved = text.replace(f"{DISTROLESS}:nonroot", "gcr.io/evil/python3-debian13:nonroot")
    assert "something else" in images.checker(DISTROLESS, "nonroot", NEW)(path, text, moved)
    assert check("scripts/updates.py", "", "") and check(path, None, text)


# --- What to propose --------------------------------------------------------


def vulnerability(name, severity="HIGH", package="libssl3t64"):
    return {"VulnerabilityID": name, "PkgName": package, "Severity": severity, "FixedVersion": "2"}


# The versions that the tests start from: an update of the real ones changes nothing here.
STARTS = {"images/ghostunnel": "v1.12.0-distroless", "images/node": "24-trixie-slim", "images/uv": "0.13.9"}


class World:
    """The registries, what Trivy finds in each digest, and the releases of the projects."""

    def __init__(self, images, repository):
        self.images, self.repository, self.root = images, repository, repository.directory
        self.registries = Registries()
        self.registries.page = 1000
        self.found, self.released, self.commands, self.refused, self.known = {}, {}, [], set(), {}
        self.now = NOW
        groups = images.groups(images.pins(self.root))
        for id, tag in STARTS.items():
            write(self.root, images.change(self.root, groups[id], tag, OLD))
        for pin in images.pins(self.root):
            if pin.tag not in self.registries.repositories.get(pin.image, {"tags": {}})["tags"]:
                self.push(pin.image, pin.tag)
        self.push(images.NODE, "lts-trixie-slim", env=["NODE_VERSION=24.1.0"])
        self.pin_what_is_pushed()

    def push(self, image, tag, found=(), layers=(b"a",), env=(), **more):
        digest = self.registries.push(image, tag, {"config": {"Env": list(env)}, "created": "1970-01-01T00:00:00Z"}, layers=layers, **more)
        self.found[digest] = list(found)
        return digest

    def pin_what_is_pushed(self):
        """The files of the repository name the images of these registries."""
        for id, group in self.images.groups(self.images.pins(self.root)).items():
            tag = group[0].tag
            digest = self.registries.repositories[group[0].image]["tags"][tag]
            write(self.root, self.images.change(self.root, group, tag, digest))
            assert id
        cluster = self.root / self.images.FOLLOWED["docker.io/library/redis"]
        digest = self.registries.repositories["docker.io/library/redis"]["tags"]
        text = cluster.read_text()
        for tag, one in digest.items():
            text = re.sub(rf"(library/redis:{re.escape(tag)}@)\S+", rf"\g<1>{one}", text)
        cluster.write_text(text)
        self.repository("git", "commit", "--quiet", "--no-gpg-sign", "--all", "--message", "chore: pin")
        self.repository("git", "push", "--quiet", "--force", "origin", "HEAD:refs/heads/main")

    def run(self, *command, root=None):
        if command[0] == "git":
            return subprocess.run(command, cwd=root, stdout=subprocess.PIPE, text=True, check=True).stdout
        self.commands.append(command)
        if any(digest in command[-1] for digest in self.refused):
            raise subprocess.CalledProcessError(1, command)
        return ""

    def release(self, project, tag):
        days = self.released.get(tag)
        if days is None:
            raise OSError(f"no release {tag}")
        return {"published": (self.now - timedelta(days=days)).isoformat(), "url": "https://example.com", "notes": "See #1"}

    def find(self, limit=10):
        source = registry.Registry(self.registries.open, lambda seconds: None)
        self.finder = self.images.Finder(
            self.root,
            source,
            self.now,
            lambda image, digest: {"Results": [{"Vulnerabilities": self.found[digest]}]},
            self.release,
            self.run,
            lambda id, to: self.known.get((id, to), ""),
        )
        return self.finder.all(limit)

    def said(self, id):
        return " ".join(note["text"] for note in self.finder.notes if note["id"] == id)


@pytest.fixture
def world(images, repository):
    return World(images, repository)


def test_nothing_is_proposed_when_nothing_moved(world):
    assert world.find() == []
    assert (world.finder.notes, world.finder.keep, world.finder.failed) == ([], set(), False)


def test_a_rebuild_that_corrects_what_runs_is_proposed_at_once(world):
    world.found[world.registries.repositories[DISTROLESS]["tags"]["nonroot"]] = [vulnerability("CVE-1"), vulnerability("CVE-2")]
    digest = world.push(DISTROLESS, "nonroot", [vulnerability("CVE-2")], layers=(b"new",))
    (update,) = world.find()
    assert (update["id"], update["kind"], update["urgent"]) == ("images/python3-debian13", "rebuild", True)
    assert update["to"] == f"nonroot@{digest}"
    assert [[one["id"] for one in update[key]] for key in ("corrected", "added", "left")] == [["CVE-1"], [], ["CVE-2"]]
    assert update["services"] and not update["hosts"]
    assert update["signed"]
    assert world.commands[0][:2] == ("cosign", "verify")
    assert world.commands[0][-1] == f"{DISTROLESS}@{digest}"


@pytest.mark.parametrize(("severity", "days", "proposed"), [("LOW", 0, False), ("LOW", 40, True), (None, 40, False)])
def test_a_rebuild_that_corrects_little_waits(world, severity, days, proposed):
    if severity:
        world.found[world.registries.repositories[DISTROLESS]["tags"]["nonroot"]] = [vulnerability("CVE-1", severity)]
    world.push(DISTROLESS, "nonroot", layers=(b"new",))
    world.now += timedelta(days=days)
    assert bool(world.find()) == proposed
    if not proposed:
        assert "was made again" in world.said("images/python3-debian13")


def test_a_rebuild_of_a_tool_is_never_urgent(world, images):
    world.found[world.registries.repositories[images.PYTHON]["tags"]["3.13-slim-trixie"]] = [vulnerability("CVE-1")]
    world.push(images.PYTHON, "3.13-slim-trixie", layers=(b"new",))
    assert world.find() == []
    world.now += timedelta(days=31)
    (update,) = world.find()
    assert not update["urgent"]


def test_a_rebuild_for_another_platform_is_not_an_update(world, images):
    world.push(images.PYTHON, "3.13-slim-trixie", platforms=("linux/amd64", "linux/riscv64"))
    assert world.find() == []
    assert "not for linux/amd64" in world.said("images/python")


def test_an_image_that_its_registry_deleted_is_replaced_at_once(world):
    files = world.registries.repositories[DISTROLESS]
    del files["content"][files["tags"]["nonroot"]]
    world.push(DISTROLESS, "nonroot", layers=(b"new",))
    (update,) = world.find()
    assert update["urgent"] and update["before"] is None


def test_an_image_without_a_valid_signature_is_not_proposed(world):
    world.found[world.registries.repositories[DISTROLESS]["tags"]["nonroot"]] = [vulnerability("CVE-1")]
    world.refused.add(world.push(DISTROLESS, "nonroot", layers=(b"new",)))
    assert world.find() == []
    assert world.finder.failed
    assert "the check failed" in world.said("images/python3-debian13")


def test_a_version_waits_for_its_cooldown(world):
    world.push(GHOSTUNNEL, "v1.12.1-distroless")
    world.push(GHOSTUNNEL, "v1.12.1")
    world.push(GHOSTUNNEL, "v1.13.0-rc.1-distroless")
    world.released = {"v1.12.1": 3}
    assert world.find() == []
    assert "v1.12.1-distroless" in world.said("images/ghostunnel")
    world.released = {"v1.12.1": 7}
    (update,) = world.find()
    assert (update["kind"], update["to"]) == ("version", "v1.12.1-distroless")
    assert update["hosts"] == ["grafana", "loki"] and not update["services"]


def test_a_recent_version_that_corrects_what_runs_waits_less(world):
    old = world.registries.repositories[GHOSTUNNEL]["tags"]["v1.12.0-distroless"]
    world.found[old] = [vulnerability("CVE-1", "CRITICAL")]
    world.push(GHOSTUNNEL, "v1.12.1-distroless", layers=(b"new",))
    world.released = {"v1.12.1": 1}
    assert world.find() == []
    world.released = {"v1.12.1": 2}
    (update,) = world.find()
    assert update["urgent"]


@pytest.mark.parametrize(("days", "proposed"), [(29, False), (30, True)])
def test_a_tool_does_not_change_every_week(world, days, proposed):
    world.push("ghcr.io/astral-sh/uv", "0.13.99")
    world.released = {"0.13.99": 10, "0.13.9": days}
    assert bool(world.find()) == proposed
    assert ("waits" in world.said("images/uv")) != proposed
    assert not world.finder.failed


def test_a_major_version_is_apart_and_may_come_with_another_one(world):
    world.push(GHOSTUNNEL, "v1.13.0-distroless")
    world.push(GHOSTUNNEL, "v2.0.0-distroless")
    world.released = {"v1.13.0": 20, "v2.0.0": 20}
    assert [(one["id"], one["kind"]) for one in world.find()] == [
        ("images/ghostunnel", "version"),
        ("images/ghostunnel-major", "major"),
    ]


def test_another_python_is_a_decision(world, images):
    world.push(images.PYTHON, "3.14-slim-trixie")
    world.push(images.PYTHON, "3.14-slim-bookworm")
    (update,) = world.find(limit=0)
    assert (update["id"], update["kind"], update["to"]) == ("images/python-decision", "decision", "3.14-slim-trixie")
    assert "Python 3.13" in update["reason"]


def test_node_waits_for_its_long_support(world, images):
    world.push(images.NODE, "26-trixie-slim")
    assert world.find() == []
    assert "without a long support" in world.said("images/node")
    world.push(images.NODE, "lts-trixie-slim", env=["NODE_VERSION=26.1.0"])
    (update,) = world.find()
    assert (update["id"], update["to"]) == ("images/node-major", "26-trixie-slim")
    package = world.root / "application/web/package.json"
    package.write_text(re.sub(r'"node": ".*"', '"node": "^24.15.0"', package.read_text()))
    (update,) = world.find()
    assert update["kind"] == "decision"


@pytest.mark.parametrize(
    ("engines", "major", "accepted"),
    [("^22.22.2 || >=24.15.0", 26, True), ("^22.22.2 || >=24.15.0", 23, False), ("^24.1.0", 24, True), ("*", 24, False)],
)
def test_engines(images, engines, major, accepted):
    assert images.accepts(engines, major) == accepted


def test_the_databases_follow_the_cluster(world):
    redis, postgres = "docker.io/library/redis", "docker.io/library/postgres"
    world.push(redis, "99.0.0-alpine")
    world.push(postgres, "18.99-alpine")
    world.push(postgres, "99.0-alpine")
    assert world.find() == []
    digest = world.push(redis, "8.99.0-alpine")
    path = world.root / "kubernetes/components/redis/release.yaml"
    path.write_text(re.sub(rf"{redis}:\S+", f"{redis}:8.99.0-alpine@{digest}", path.read_text()))
    path = world.root / "kubernetes/components/postgresql/cluster.yaml"
    path.write_text(re.sub(r"(cloudnative-pg/postgresql):[\d.]+", r"\1:18.99", path.read_text()))
    found = {one["id"]: one for one in world.find()}
    assert set(found) == {"images/postgres", "images/redis"}
    assert found["images/redis"]["digest"] == digest
    assert found["images/postgres"]["tag"] == "18.99-alpine"
    assert not found["images/redis"]["urgent"]


def test_a_registry_that_does_not_answer_hides_nothing(world):
    world.push(GHOSTUNNEL, "v1.12.1-distroless")
    world.released = {"v1.12.1": 20}
    del world.registries.repositories["ghcr.io/astral-sh/uv"]
    assert [one["id"] for one in world.find()] == ["images/ghostunnel"]
    assert world.finder.failed
    assert "images/uv" in world.finder.keep


def test_what_the_owner_knows_is_not_tested_again(world):
    world.push(GHOSTUNNEL, "v1.12.1-distroless")
    world.released = {"v1.12.1": 20}
    world.known = {("images/ghostunnel", "v1.12.1-distroless"): "refused"}
    assert world.find() == []
    assert "already refused" in world.said("images/ghostunnel")
    assert "images/ghostunnel" in world.finder.keep


def test_the_limit_keeps_what_is_urgent(world, images):
    world.push(GHOSTUNNEL, "v1.12.1-distroless")
    world.released = {"v1.12.1": 20}
    world.found[world.registries.repositories[DISTROLESS]["tags"]["nonroot"]] = [vulnerability("CVE-1")]
    world.push(DISTROLESS, "nonroot", layers=(b"new",))
    assert [one["id"] for one in world.find(limit=1)] == ["images/python3-debian13"]
    assert "waits for the next run" in world.said("images/ghostunnel")
    assert "images/ghostunnel" in world.finder.keep


# --- What is published ------------------------------------------------------


@pytest.fixture
def published(images, repository, github, tmp_path):
    """Finds, then publishes with these results, and gives what GitHub holds."""
    world = World(images, repository)
    world.found[world.registries.repositories[DISTROLESS]["tags"]["nonroot"]] = [vulnerability("CVE-2026-1", package="@owner <b>")]

    def publish(found=None, outcomes=None, change=None):
        updates_found = world.find() if found is None else found
        for update in updates_found:
            name = update["id"].split("/")[1]
            if outcomes is not None:
                (tmp_path / f"result-{name}.json").write_text(json.dumps(outcomes))
            if change:
                update.update(change)
        everything = {"updates": updates_found, "keep": sorted(world.finder.keep), "failed": world.finder.failed}
        publish.failed = images.publish(world.root, everything, tmp_path, updates.Publisher(world.root), "https://example.com/run")
        return github.state()

    publish.world, publish.github = world, github
    return publish


def passed(images):
    return dict.fromkeys(images.STEPS, "success")


def test_an_update_gives_an_issue_and_a_pull_request_with_a_commit_for_each_service(published, images):
    published.world.push(DISTROLESS, "nonroot", layers=(b"new",))
    state = published(outcomes=passed(images))
    (issue,), (request,) = state.issue, state.pr
    assert not published.failed and not request["isDraft"]
    assert f"Closes #{issue['number']}" in request["body"]
    assert "CVE-2026-1" in issue["body"] and "`?owner" not in issue["body"]
    assert "@owner <b>" not in issue["body"]
    assert "vps-*/source.yaml" in issue["body"]
    clone = published.github.clone
    log = clone("git", "log", "--reverse", "--format=%s", "origin/main..origin/update/images/python3-debian13")
    assert log.splitlines() == [f"fix({one}): use the rebuilt python3-debian13:nonroot" for one in SERVICES]


@pytest.mark.parametrize("outcomes", [None, {}, {"build": "success"}, {"build": "<b>owned</b>"}])
def test_a_test_that_did_not_pass_gives_a_draft(published, images, outcomes):
    published.world.push(DISTROLESS, "nonroot", layers=(b"new",))
    state = published(outcomes=outcomes)
    assert state.pr[0]["isDraft"]
    assert "no result" in state.issue[0]["body"] and "owned" not in state.issue[0]["body"]


@pytest.mark.parametrize(
    "change",
    [
        {"image": "docker.io/evil/image"},
        {"id": "images/unknown"},
        {"digest": "sha256:0\nRUN evil"},
        {"tag": "nonroot@evil"},
        {"tag": "debug"},
    ],
)
def test_what_find_wrote_is_checked(published, images, change):
    published.world.push(DISTROLESS, "nonroot", layers=(b"new",))
    state = published(outcomes=passed(images), change=change)
    assert published.failed
    assert (state.issue, state.pr) == ([], [])


def test_a_decision_opens_an_issue_only(published, images):
    published.world.push(images.PYTHON, "3.14-slim-trixie")
    state = published()
    assert (len(state.issue), state.pr) == (1, [])
    assert not published.failed


def test_what_is_not_proposed_anymore_is_closed(published, images):
    published.world.push(images.PYTHON, "3.14-slim-trixie")
    published()
    del published.world.registries.repositories[images.PYTHON]["tags"]["3.14-slim-trixie"]
    assert published().issue[0]["state"] == "CLOSED"


def test_the_types_of_the_commits_release_what_runs_and_nothing_else(images):
    """multicz decides: a fix must release its component, and a chore must not."""
    config = (ROOT / "multicz.toml").read_text()
    assert 'fix = "patch"' in config and "chore = " not in config
    declared = "".join(path.read_text() for path in ROOT.glob("*/**/multicz.component.toml"))
    contributing = (ROOT / "CONTRIBUTING.md").read_text()
    for group in images.groups(images.pins(ROOT)).values():
        for subject, _ in images.change(ROOT, group, group[0].tag, NEW):
            if scope := re.match(r"fix\((.*?)\)", subject):
                assert f"[components.{scope[1]}]" in declared
                assert f"- `{scope[1]}`:" in contributing
