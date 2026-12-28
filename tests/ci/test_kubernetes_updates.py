# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/kubernetes-updates.py, with registries, a GitHub and a kubernetes/ made for them."""

import json
import urllib.error
from datetime import UTC, datetime
from types import SimpleNamespace

import deployed_objects
import pytest
import updates
import yaml
from registries import Registries
from registry import GitHub, Registry

pipeline = deployed_objects.script("kubernetes-updates")

NOW = datetime(2026, 12, 24, tzinfo=UTC)
CHARTS = "ghcr.io/project/charts/app"
SETTINGS = {
    "cooldown": 7,
    "limit": 3,
    "one_minor_at_a_time": [],
    "follows": {},
    "draft": {},
    "warnings": {},
    "by_hand": {"ghcr.io/owner/": "by hand"},
    "projects": {"docker.io/library/web": "web/web", "ghcr.io/project/data": "project/data"},
}
SOURCE = """kind: OCIRepository
metadata: {{name: {name}}}
spec:
  url: oci://{url}
  ref:
    tag: {tag}
    digest: {digest}
"""
RELEASE = """kind: HelmRelease
metadata: {{name: app}}
spec:
  chartRef: {{kind: OCIRepository, name: app}}
  targetNamespace: app
  values:
    size: 1 # stays
    image:
      tag: {tag}
      digest: {digest}
"""
TABLE = """import pathlib
root = pathlib.Path(__file__).resolve().parents[1]
found = [line.split("image: ")[1].split("@")[0] for path in sorted(root.glob("kubernetes/components/*/pod.yaml"))
         for line in path.read_text().splitlines()]
(root / "docs/reference/components/index.md").write_text("| " + " | ".join(found) + " |\\n")
"""


class World:
    """The repository, and what is published."""

    def __init__(self, root, monkeypatch):
        self.root, self.registries, self.releases, self.settings = root, Registries(), {}, dict(SETTINGS)
        self.refuse = set()
        monkeypatch.setattr(updates, "github_release", self.release)
        monkeypatch.setattr(deployed_objects, "script", self.script)
        monkeypatch.setattr(deployed_objects, "Cluster", lambda root: SimpleNamespace(template=self.template))

    def write(self, path, text):
        place = self.root / path
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(text)

    def image(self, repository, *tags, date="2026-12-01T00:00:00Z", **options):
        """Publishes tags, and gives their digests."""
        return [self.registries.push(repository, tag, {"created": date, "tag": tag}, **options) for tag in tags]

    def chart(self, version, image_tag, date="2026-12-01T00:00:00Z"):
        source = {"org.opencontainers.image.source": "https://github.com/project/app", "org.opencontainers.image.created": date}
        layers = [json.dumps({"tag": image_tag}).encode()]
        return self.registries.push(CHARTS, version, {"version": version}, platforms=(), annotations=source, layers=layers)

    def release(self, project, tag):
        if (project, tag) not in self.releases:
            raise urllib.error.HTTPError("https://api.github.com", 404, "not found", {}, None)
        return self.releases[project, tag]

    def script(self, name):
        def render(root, environment):
            for path in sorted((root / "kubernetes" / "components").glob("app/*.yaml")):
                yield f"kubernetes/components/{path.parent.name}", path.read_text()

        def suites(root):
            return {
                "web": {"web", "component/web", "cluster.py"},
                "app": {"app", "component/app", "component/web", "cluster.py"},
                "all": {"component/app", "component/web", "component/data", "cluster.py"},
                "lint": {"component/web"},
            }

        return SimpleNamespace(render=render, suites=suites)

    def template(self, release, chart, values):
        """The chart of the tests: one image, whose tag is the one of the values, or its own."""
        image = values.get("image", {})
        tag = image.get("tag") or json.loads(chart)["tag"]
        digest = f"@{image['digest']}" if image.get("digest") else ""
        container = {"name": "app", "image": f"ghcr.io/project/app:{tag}{digest}"}
        spec = {"template": {"spec": {"containers": [container]}}}
        return [{"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": "app"}, "spec": spec}]

    def find(self, known=None, only=()):
        registry = Registry(self.registries.open, lambda seconds: None)

        def pull(repository, digest):
            return registry.blob(repository, registry.manifest(repository, digest)["layers"][0]["digest"])

        downloads = SimpleNamespace(pull=pull)
        github = GitHub(open=self.registries.open, wait=lambda seconds: None)
        return pipeline.find(self.root, self.settings, registry, github, downloads, known, NOW, only)

    def verify(self, update):
        registry = Registry(self.registries.open, lambda seconds: None)
        pipeline.verify(self.root, update, registry, GitHub(open=self.registries.open))


@pytest.fixture
def world(github, monkeypatch):
    """A chart with its image, an image in two components, and a database. Nothing is newer."""
    world = World(github.root, monkeypatch)
    world.github = github
    chart = world.chart("1.0.0", "v2.0.0")
    (image,) = world.image("ghcr.io/project/app", "v2.0.0")
    (web,) = world.image("docker.io/library/web", "1.0.0-alpine")
    (data,) = world.image("ghcr.io/project/data", "18.1")
    world.write("kubernetes/components/app/source.yaml", SOURCE.format(name="app", url=CHARTS, tag="1.0.0", digest=chart))
    world.write("kubernetes/components/app/release.yaml", RELEASE.format(tag="v2.0.0", digest=image))
    world.write("kubernetes/components/web/pod.yaml", f"image: docker.io/library/web:1.0.0-alpine@{web} # the page\n")
    world.write("kubernetes/components/proxy/pod.yaml", f"image: docker.io/library/web:1.0.0-alpine@{web}\n")
    world.write("kubernetes/components/data/pod.yaml", f"image: ghcr.io/project/data:18.1@{data}\n")
    world.write("scripts/docs-reference.py", TABLE)
    world.write("docs/reference/components/index.md", "")
    world.write(".github/kubernetes-updates.yaml", yaml.safe_dump(SETTINGS))
    commit(world)
    pipeline.tables(world.root)
    commit(world)
    world.clone_push = github.clone("git", "push", "--quiet", "origin", "HEAD:refs/heads/main")
    return world


def commit(world):
    world.github.clone("git", "add", "--all")
    world.github.clone("git", "commit", "--quiet", "--message", "a change", check=False)


def names(result):
    return {update["name"]: (update["from"], update["to"]) for update in result["updates"]}


# --- What is found


def test_nothing_is_said_when_all_is_up_to_date(world):
    result = world.find()
    assert (result["updates"], result["moved"], result["problems"]) == ([], [], [])
    assert {row["name"] for row in result["table"]} == {"app", "web", "data"}


def test_an_image_keeps_its_suffix_and_moves_wherever_it_is(world):
    new, _ = world.image("docker.io/library/web", "1.1.0-alpine", "1.2.0")
    world.image("docker.io/library/web", "1.2.0-rc1-alpine", "1.3-alpine")
    result = world.find()
    assert names(result) == {"web": ("1.0.0", "1.1.0")}
    update = result["updates"][0]
    assert [change["to_digest"] for change in update["changes"].values()] == [new]
    assert update["components"] == ["proxy", "web"]
    assert update["tests"] == ["web"]
    assert "No test starts `proxy` in a cluster." in update["warnings"]
    files = pipeline.new_files(world.root, update)
    assert files["kubernetes/components/web/pod.yaml"] == f"image: docker.io/library/web:1.1.0-alpine@{new} # the page\n"
    assert files["kubernetes/components/proxy/pod.yaml"] == f"image: docker.io/library/web:1.1.0-alpine@{new}\n"
    assert "web:1.1.0-alpine" in files["docs/reference/components/index.md"]
    assert len(files) == 3


def test_a_chart_takes_its_images_with_it(world):
    (image,) = world.image("ghcr.io/project/app", "v2.3.0")
    world.image("ghcr.io/project/app", "v2.9.0")
    chart = world.chart("1.4.0", "v2.3.0")
    result = world.find()
    assert names(result) == {"app": ("1.0.0", "1.4.0")}
    changes = {change["to_tag"]: change["to_digest"] for change in result["updates"][0]["changes"].values()}
    assert changes == {"1.4.0": chart, "v2.3.0": image}
    files = pipeline.new_files(world.root, result["updates"][0])
    text = files["kubernetes/components/app/release.yaml"]
    assert yaml.safe_load(text)["spec"]["values"]["image"] == {"tag": "v2.3.0", "digest": image}
    assert "size: 1 # stays" in text


def test_an_image_that_the_new_chart_drops_is_a_problem(world, monkeypatch):
    world.image("ghcr.io/project/app", "v2.3.0")
    world.chart("1.4.0", "v2.3.0")
    before = world.template
    dropped = lambda *arguments: before(*arguments) if "2.0.0" in arguments[1].decode() else []  # noqa: E731
    monkeypatch.setattr(deployed_objects, "Cluster", lambda root: SimpleNamespace(template=dropped))
    result = world.find()
    assert result["updates"] == []
    assert "does not use the image ghcr.io/project/app" in result["problems"][0]


def test_an_image_released_with_its_chart_takes_its_version(world, monkeypatch):
    """The chart only names it when our values do."""
    (old, _) = world.image("ghcr.io/project/app", "1.0.0", "1.4.0")
    world.write("kubernetes/components/app/release.yaml", RELEASE.format(tag="1.0.0", digest=old))
    commit(world)
    world.chart("1.4.0", "v2.0.0")
    before = world.template
    hidden = lambda *arguments: before(*arguments) if "tag" in arguments[2].get("image", {}) else []  # noqa: E731
    monkeypatch.setattr(deployed_objects, "Cluster", lambda root: SimpleNamespace(template=hidden))
    result = world.find()
    assert result["problems"] == []
    changed = {change["repository"]: change["to_tag"] for change in result["updates"][0]["changes"].values()}
    assert changed["ghcr.io/project/app"] == "1.4.0"


def test_a_component_is_compared_where_it_runs(tmp_path):
    for environment, components in (("production", ["app"]), ("development", ["app", "trial"])):
        place = tmp_path / "kubernetes" / "environments" / environment
        place.mkdir(parents=True)
        for name in components:
            (place / f"{name}.yaml").write_text("")
    assert pipeline.environment_of(tmp_path, ["app"]) == "production"
    assert pipeline.environment_of(tmp_path, ["app", "trial"]) == "development"
    with pytest.raises(deployed_objects.NotUnderstood):
        pipeline.environment_of(tmp_path, ["other"])


def test_a_major_version_is_apart(world):
    world.image("ghcr.io/project/data", "18.2", "19.0")
    result = world.find()
    assert names(result) == {"data": ("18.1", "18.2"), "data-major": ("18.1", "19.0")}
    assert [update["breaks"] for update in result["updates"]] == [False, True]


def test_a_new_version_waits(world):
    world.image("docker.io/library/web", "1.1.0-alpine", date="2026-12-10T10:00:00.123Z")
    world.image("docker.io/library/web", "1.2.0-alpine", date="2026-12-22T00:00:00Z")
    result = world.find()
    assert names(result) == {"web": ("1.0.0", "1.1.0")}
    assert result["table"][-1]["waiting"] == ["1.2.0"]


def test_the_last_date_is_the_one_that_counts(world):
    """An image can say that it is older than it is: its release tells when it was published."""
    world.image("docker.io/library/web", "1.1.0-alpine")
    world.releases["web/web", "1.1.0"] = {"published": "2026-12-23T00:00:00Z", "url": "", "notes": ""}
    assert world.find()["updates"] == []


def test_an_image_without_a_date_waits(world):
    world.image("docker.io/library/web", "1.1.0-alpine", date="1970-01-01T00:00:00Z")
    result = world.find()
    assert result["updates"] == []
    assert result["table"][-1]["waiting"] == ["1.1.0"]


def test_a_correction_of_a_release_is_taken(world):
    world.image("docker.io/library/web", "1.0.0-security-01-alpine")
    assert names(world.find()) == {"web": ("1.0.0", "1.0.0-security-01")}


def test_one_minor_at_a_time(world):
    world.image("ghcr.io/project/data", "18.2", "18.3")
    world.settings["one_minor_at_a_time"] = ["data"]
    assert names(world.find()) == {"data": ("18.1", "18.2")}


def test_the_images_of_the_application_are_left_to_their_pipeline(world):
    world.image("docker.io/library/web", "1.1.0-alpine")
    world.write("application/api/charts/api/values.yaml", "proxy:\n  repository: docker.io/library/web\n")
    result = world.find()
    assert result["updates"] == []
    assert result["table"][-1]["state"] == "with the images of the application"


def test_the_application_is_only_told(world):
    world.settings["by_hand"] = {"ghcr.io/project/charts/": "by hand"}
    world.chart("1.4.0", "v2.3.0")
    result = world.find()
    assert result["updates"] == []
    assert (result["table"][0]["new"], result["table"][0]["state"]) == ("1.4.0", "by hand")


def test_a_tag_that_moved_is_told_and_not_taken(world):
    before = Registry(world.registries.open).digest("ghcr.io/project/data", "18.1")
    (now,) = world.image("ghcr.io/project/data", "18.1", date="2026-12-20T00:00:00Z")
    result = world.find()
    assert result["updates"] == []
    assert result["moved"] == [{"name": "ghcr.io/project/data", "tag": "18.1", "digest": before, "now": now}]


def test_a_tag_that_only_moved_for_another_platform_is_not_told(world):
    world.image("ghcr.io/project/data", "18.1", platforms=("linux/amd64",))
    assert world.find()["moved"] == []


def test_a_registry_that_is_down_does_not_hide_the_others(world, monkeypatch):
    world.image("docker.io/library/web", "1.1.0-alpine")
    opened = world.registries.open

    def open(request, timeout):
        if "/project/data/" in request.full_url:
            world.registries.fail(request.full_url, 503)
        return opened(request, timeout)

    monkeypatch.setattr(world.registries, "open", open)
    result = world.find()
    assert names(result) == {"web": ("1.0.0", "1.1.0")}
    assert "answers 503" in result["problems"][0]
    assert result["unknown"] == ["data"]


def test_what_is_not_understood_is_a_problem(world):
    world.write("kubernetes/components/new/pod.yaml", "image: docker.io/library/new:1.0.0\n")
    assert "is not written name:tag@sha256" in world.find()["problems"][0]


def test_a_run_proposes_few_new_updates_the_oldest_first(world):
    world.settings["limit"] = 1
    world.image("ghcr.io/project/data", "18.2", date="2026-12-05T00:00:00Z")
    world.image("docker.io/library/web", "1.1.0-alpine", date="2026-12-04T00:00:00Z")
    result = world.find()
    assert (names(result), result["later"]) == ({"web": ("1.0.0", "1.1.0")}, ["data 18.2"])
    # One that is already proposed does not count.
    known = SimpleNamespace(refused=lambda id, to: False, pending=lambda id: id == "kubernetes/data")
    assert names(world.find(known)).keys() == {"web", "data"}
    known.refused = lambda id, to: (id, to) == ("kubernetes/web", "1.1.0")
    result = world.find(known)
    assert result["refused"] == [{"name": "web", "to": "1.1.0"}]
    assert names(result).keys() == {"data"}


def test_a_follower_takes_the_version_that_its_leader_was_built_with(world):
    api = "https://api.github.com/repos/kinds/api"
    commits = {"v1.0.0": "a" * 40, "v1.1.0": "b" * 40}
    for tag, value in commits.items():
        world.registries.pages[f"{api}/commits/refs%2Ftags%2F{tag}"] = {"sha": value}
    world.write(
        "kubernetes/components/kinds/source.yaml",
        "kind: GitRepository\nmetadata: {name: kinds}\nspec:\n  url: https://github.com/kinds/api\n"
        f"  ref:\n    tag: v1.0.0\n    commit: {commits['v1.0.0']}\n",
    )
    world.settings["follows"] = {"kinds": {"name": "app", "module": "kinds.test/api"}}
    built = {"1.0.0": "v1.0.0", "1.4.0": "v1.1.0"}
    opened = world.registries.open

    def open(request, timeout):
        if request.full_url.startswith("https://raw.githubusercontent.com/project/app/v"):
            from registries import Answer

            return Answer(f"require (\n\tkinds.test/api {built[request.full_url.split('/')[5][1:]]}\n)\n".encode())
        return opened(request, timeout)

    world.registries.open = open
    assert world.find()["updates"] == []
    # The leader of today was built with a newer one: the follower was late.
    built["1.0.0"] = "v1.1.0"
    world.releases["kinds/api", "v1.1.0"] = {"published": "2026-12-01T00:00:00Z", "url": "", "notes": ""}
    assert names(world.find()) == {"kinds": ("1.0.0", "1.1.0")}
    # A new leader takes it along.
    world.image("ghcr.io/project/app", "v2.3.0")
    world.chart("1.4.0", "v2.3.0")
    result = world.find()
    assert names(result) == {"app": ("1.0.0", "1.4.0")}
    assert result["updates"][0]["components"] == ["app", "kinds"]
    assert commits["v1.1.0"] in [change["to_digest"] for change in result["updates"][0]["changes"].values()]


# --- What is published


@pytest.fixture
def plan(world):
    """An update of the web image, whose tests all passed."""
    world.image("docker.io/library/web", "1.1.0-alpine")
    world.releases["web/web", "1.1.0"] = {
        "published": "2026-12-01T00:00:00Z",
        "url": "https://github.com/web/web/releases/tag/1.1.0",
        "notes": "Thanks @someone, closes #1 <!-- hidden --> [click](https://bad.test)\n```\n# a title",
    }
    result = world.find()
    world.results = world.root.parent / "results"
    for name in ("files", "objects", "attention", "vulnerabilities"):
        pipeline.keep(world.results / "results-web-files", name, True, f"text of {name}")
    pipeline.keep(world.results / "results-web-cluster-web", "cluster-web", True, "1 passed")
    return result


def publish(world, plan):
    world.github.clone("git", "reset", "--quiet", "--hard")
    publisher = updates.Publisher(world.root)
    registry = Registry(world.registries.open, lambda seconds: None)
    github = GitHub(open=world.registries.open)
    return pipeline.publish(world.root, plan, world.results, publisher, registry, github, "https://run.test")


def test_an_update_gets_an_issue_a_pull_request_and_a_signed_commit(world, plan):
    assert publish(world, plan) == {"web": "opened"}
    state = world.github.state()
    (issue,), (request,) = state.issue, state.pr
    assert request["title"] == "feat(kubernetes): update web to 1.1.0"
    assert f"Closes #{issue['number']}" in request["body"]
    assert request["isDraft"] is False
    for text in ("`docker.io/library/web`", "text of attention", "text of vulnerabilities", "releases/tag/1.1.0", "passed"):
        assert text in request["body"]
    assert "text of objects" in issue["body"]
    clone = world.github.clone
    clone("git", "fetch", "--quiet", "origin")
    changed = clone("git", "diff", "--name-only", "origin/main", "origin/update/kubernetes/web").split()
    assert changed == [
        "docs/reference/components/index.md",
        "kubernetes/components/proxy/pod.yaml",
        "kubernetes/components/web/pod.yaml",
    ]
    assert clone("git", "log", "-1", "--format=%s", "origin/update/kubernetes/web") == request["title"]


def test_the_words_of_others_do_nothing(world, plan):
    plan["updates"][0]["warnings"].append("cc @someone")
    pipeline.keep(world.results / "results-web-files", "attention", True, "@someone closes #1\n```\n<img src=x>")
    publish(world, plan)
    state = world.github.state()
    for body in (state.issue[0]["body"], state.pr[0]["body"].replace(f"Closes #{state.issue[0]['number']}", "")):
        for text in ("@someone", "#1 ", "#1\n", "<img", "bad.test", "hidden"):
            assert text not in body


def test_a_second_run_changes_nothing(world, plan):
    publish(world, plan)
    calls = len(world.github.state().calls)
    assert publish(world, plan) == {"web": "updated"}
    state = world.github.state()
    assert (len(state.issue), len(state.pr)) == (1, 1)
    assert {action for _, action in state.calls[calls:]} <= {"edit"}


@pytest.mark.parametrize("missing", [True, False])
def test_a_failed_test_makes_a_draft_that_says_why(world, plan, missing):
    if missing:
        (world.results / "results-web-cluster-web" / "cluster-web.json").unlink()
    else:
        pipeline.keep(world.results / "results-web-cluster-web", "cluster-web", False, "it does not start")
    assert publish(world, plan) == {"web": "opened"}
    (request,) = world.github.state().pr
    assert request["isDraft"] is True
    assert "**A test failed**: `cluster-web`" in request["body"]
    assert ("It gave no result." if missing else "it does not start") in request["body"]


def test_a_job_cannot_answer_for_another_one(world, plan):
    (world.results / "results-web-files" / "files.json").unlink()
    pipeline.keep(world.results / "results-web-cluster-web", "files", True, "all is well")
    publish(world, plan)
    assert world.github.state().pr[0]["isDraft"] is True


def test_what_has_no_backup_stays_a_draft(world, plan):
    plan["updates"][0]["draft"] = "No backup."
    publish(world, plan)
    (request,) = world.github.state().pr
    assert request["isDraft"] is True
    assert "**This pull request stays a draft.** No backup." in request["body"]


def change(update):
    return next(iter(update["changes"].values()))


@pytest.mark.parametrize(
    ("break_it", "message"),
    [
        (lambda one: change(one).update(to_digest="sha256:" + "0" * 64), "is not sha256:0000"),
        (lambda one: change(one).update(to_tag="1.0.0-alpine"), "does not follow"),
        (lambda one: change(one).update(to_tag="1.1.0"), "does not follow"),
        (lambda one: change(one).update(repository="evil.test/library/web"), "uses docker.io/library/web"),
        (lambda one: one.update(changes={"sha256:" + "0" * 64: change(one)}), "anymore"),
        (lambda one: one.update(name="../main"), "not the name of an update"),
    ],
    ids=["digest", "older", "suffix", "registry", "unknown", "name"],
)
def test_a_plan_that_was_changed_is_refused(world, plan, break_it, message):
    break_it(plan["updates"][0])
    done = publish(world, plan)
    assert len(done) == 1
    assert "not published" in next(iter(done.values())) and message in next(iter(done.values()))
    assert world.github.state().calls == []


@pytest.mark.parametrize(
    ("path", "old", "new", "accepted"),
    [
        ("kubernetes/components/a/a.yaml", "tag: 1.0.0", "tag: 1.1.0", True),
        ("kubernetes/components/a/a.yaml", "tag: v1.0", "tag: v1.1\nprivileged: true", False),
        ("kubernetes/components/a/a.yaml", None, "tag: v1.1", False),
        ("kubernetes/components/a/a.yaml", "image: a:1.0.0", "image: b:1.0.0", False),
        ("docs/reference/components/a.md", "a `1.0.0`", "a `1.1.0`", True),
        ("docs/index.md", "1.0.0", "1.1.0", False),
        ("scripts/a.py", "1.0.0", "1.1.0", False),
        ("kubernetes/components/a/run.sh", "1.0.0", "1.1.0", False),
        (".github/workflows/ci.yml", "1.0.0", "1.1.0", False),
    ],
)
def test_only_versions_change_in_the_expected_files(path, old, new, accepted):
    assert (pipeline.only_versions(path, old, new) == "") is accepted


def test_what_is_closed_and_what_stays(world, plan):
    publish(world, plan)
    # The state of the registry is not known: nothing is closed.
    empty = {"updates": [], "later": [], "refused": [], "moved": [], "unknown": ["web"], "problems": []}
    assert publish(world, empty) == {}
    assert publish(world, {**empty, "unknown": [], "later": ["web 1.1.0"]}) == {}
    # It was merged.
    assert publish(world, {**empty, "unknown": []}) == {"web": "closed"}


def test_tags_that_moved_have_one_issue(world):
    world.results = world.root.parent
    moved = {"name": "docker.io/library/web", "tag": "1.0.0", "digest": "sha256:a", "now": "sha256:b"}
    plan = {"updates": [], "later": [], "refused": [], "moved": [moved], "unknown": [], "problems": []}
    for _ in range(2):
        assert publish(world, plan) == {"moved-tags": "issue"}
    state = world.github.state()
    assert (len(state.issue), len(state.pr)) == (1, 0)
    world.github.state(issue={"state": "CLOSED", "stateReason": "NOT_PLANNED"})
    assert publish(world, plan) == {"moved-tags": "refused"}
    assert publish(world, {**plan, "moved": [{**moved, "now": "sha256:c"}]}) == {"moved-tags": "issue"}
