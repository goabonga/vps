# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/provider-updates.py, with a registry, a tofu and a gh made for them."""

import hashlib
import importlib.util
import json
import subprocess
from base64 import b64encode
from datetime import UTC, datetime
from pathlib import Path

import pytest
import updates

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "provider-updates.py"
NOW = datetime(2026, 12, 24, tzinfo=UTC)
CLOUD, OTHER = "registry.opentofu.org/some/cloud", "registry.opentofu.org/hashicorp/other"
PLATFORMS = ("linux_amd64", "linux_arm64", "darwin_arm64")
RELEASES = {
    CLOUD: {
        "1.0.0": "2026-01-01",
        "1.2.0": "2026-02-01",
        "1.10.0": "2026-12-01",
        "1.11.0": "2026-12-22",
        "1.12.0-beta1": "2026-02-01",
        "2.0.0": "2026-11-01",
        "3.0.0-rc.1": "2026-11-01",
    },
    OTHER: {"0.1.0": "2026-01-01", "0.1.1": "2026-02-01", "0.2.0": "2026-02-01"},
}


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("provider_updates", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def checksums(provider, version, platform):
    digest = hashlib.sha256(f"{provider} {version} {platform}".encode()).digest()
    return [f"h1:{b64encode(digest).decode()}", f"zh:{digest.hex()}"]


def lock(provider, version, constraints, platforms=PLATFORMS):
    """A block of a lock file, as tofu writes it."""
    hashes = [checksums(provider, version, one) for one in PLATFORMS]
    kept = sorted([h1 for one, (h1, _) in zip(PLATFORMS, hashes, strict=True) if one in platforms] + [zh for _, zh in hashes])
    listed = "".join(f'    "{one}",\n' for one in kept)
    lines = f'  version     = "{version}"\n  constraints = "{constraints}"\n  hashes = [\n{listed}  ]\n'
    return f'\nprovider "{provider}" {{\n{lines}}}\n'


HEADER = '# This file is maintained automatically by "tofu init".\n# Manual edits may be lost in future updates.\n'
ROW = '| <a name="{0}_{1}"></a> [{1}](#{0}\\_{1}) | {2} |\n'


@pytest.fixture
def project(clone, monkeypatch):
    """An infra/ whose units and modules the test writes, and a registry."""

    def fetch(url, headers=None):
        if url == "https://registry.opentofu.org/.well-known/terraform.json":
            return {"providers.v1": "/v1/providers/"}
        parts = url.split("/")
        if parts[2] == "api.github.com":
            version = parts[-1].removeprefix("v")
            provider = f"registry.opentofu.org/{parts[4]}/{parts[5].removeprefix('provider-')}"
            return {"published_at": f"{RELEASES[provider][version]}T00:00:00Z", "assets": [], "body": "Thanks @somebody, closes #1"}
        provider = "/".join(["registry.opentofu.org", *parts[5:7]])
        if parts[-1] == "versions":
            return {"versions": [{"version": one} for one in RELEASES[provider]]}
        version = parts[7]
        return {
            "download_url": f"https://github.com/{parts[5]}/provider-{parts[6]}/releases/download/v{version}/file.zip",
            "packages": {one: {"hashes": checksums(provider, version, one)} for one in PLATFORMS},
        }

    monkeypatch.setattr(updates, "fetch", fetch)
    root = clone.directory

    def write(path, text):
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)

    def module(name, more="", **constraints):
        entries = "".join(
            f'    {one} = {{\n      source  = "{"some/" if one == "cloud" else "hashicorp/"}{one}"\n      version = "{wanted}"\n    }}\n'
            for one, wanted in constraints.items()
        )
        write(f"infra/modules/{name}/versions.tf", f'terraform {{\n  required_version = ">= 1.7.0"\n\n  required_providers {{\n{entries}  }}\n}}\n')
        write(f"infra/modules/{name}/main.tf", f'resource "cloud_server" "this" {{\n}}\n{more}')
        rows = "".join(ROW.format(kind, one, wanted) for kind in ("requirement", "provider") for one, wanted in constraints.items())
        write(f"infra/modules/{name}/README.md", f"# {name}\n\n{rows}")

    def unit(name, module, *locks):
        source = "../" * len(Path(name).parts) + f"modules/{module}"
        write(f"infra/{name}/terragrunt.hcl", f'include "root" {{\n  path = "root.hcl"\n}}\n\nterraform {{\n  source = "{source}"\n}}\n')
        write(f"infra/{name}/.terraform.lock.hcl", HEADER + "".join(locks))

    def commit():
        clone("git", "add", "--all")
        clone("git", "commit", "--quiet", "--message", "chore: change")

    clone.root, clone.module, clone.unit, clone.commit = root, module, unit, commit
    return clone


@pytest.fixture
def one(project):
    """A single unit, behind."""
    project.module("server", cloud="~> 1.0")
    project.unit("ovh/server", "server", lock(CLOUD, "1.2.0", "~> 1.0"))
    project.commit()
    return project


def names(found, part="updates"):
    return [(one["id"], one.get("to") or one["version"]) for one in found[part]]


# --- find


def test_finds_the_newest_version_and_apart_the_one_that_may_break(script, one):
    found = script.find(one.root, 7, NOW)
    assert names(found) == [("provider/some-cloud-1", "1.10.0"), ("provider/some-cloud-next", "2.0.0")]
    assert [update["breaking"] for update in found["updates"]] == [False, True]
    assert found["updates"][0]["units"] == {"infra/ovh/server": "1.2.0"}
    assert found["updates"][0]["url"] == "https://github.com/some/provider-cloud/releases/tag/v1.10.0"
    assert names(found, "waiting") == [("provider/some-cloud-1", "1.11.0")]
    assert names(script.find(one.root, 1, NOW))[0] == ("provider/some-cloud-1", "1.11.0")
    assert found["problems"] == []


def test_follows_every_unit_module_and_provider_without_a_list(script, one):
    one.module("disk", cloud="~> 1.10", other="0.1.0")
    one.unit("disk", "disk", lock(OTHER, "0.1.0", "0.1.0"), lock(CLOUD, "1.10.0", "~> 1.10"))
    one.module("unused", cloud="~> 1.0")
    one.commit()
    found = script.find(one.root, 7, NOW)
    assert names(found)[:2] == [("provider/hashicorp-other-0.1", "0.1.1"), ("provider/hashicorp-other-next", "0.2.0")]
    # The unit that has the version already is left out.
    assert found["updates"][2]["units"] == {"infra/ovh/server": "1.2.0"}
    assert found["updates"][3]["units"] == {"infra/disk": "1.10.0", "infra/ovh/server": "1.2.0"}
    assert found["unfollowed"] == ["infra/modules/unused"]


def test_a_unit_that_is_a_major_version_ahead_does_not_hide_the_others(script, one):
    one.module("next", cloud="~> 2.0")
    one.unit("next", "next", lock(CLOUD, "2.0.0", "~> 2.0"))
    one.commit()
    found = script.find(one.root, 7, NOW)
    assert names(found) == [("provider/some-cloud-1", "1.10.0"), ("provider/some-cloud-next", "2.0.0")]
    assert found["updates"][1]["units"] == {"infra/ovh/server": "1.2.0"}


def test_a_provider_that_cannot_be_read_does_not_stop_the_others(script, one):
    one.module("disk", gone="1.0.0")
    one.unit("disk", "disk", lock("registry.opentofu.org/hashicorp/gone", "1.0.0", "1.0.0"))
    one.commit()
    found = script.find(one.root, 7, NOW)
    assert len(found["updates"]) == 2
    assert len(found["problems"]) == 1
    assert "hashicorp/gone" in found["problems"][0]


# --- the files


def test_writes_the_lock_as_tofu_does_and_nothing_else(script, one):
    update = script.find(one.root, 7, NOW)["updates"][0]
    assert script.propose(one.root, update) == {"infra/ovh/server/.terraform.lock.hcl": HEADER + lock(CLOUD, "1.10.0", "~> 1.0")}


def test_a_version_that_may_break_changes_the_constraint_everywhere(script, one):
    # The module of the unit calls a second one, which has its own constraint.
    one.module("server", 'module "part" {\n  source = "../part"\n}\n', cloud="~> 1.0")
    one.module("part", cloud="= 1.2.0")
    one.unit("ovh/server", "server", lock(OTHER, "0.1.0", "0.1.0"), lock(CLOUD, "1.2.0", "1.2.0, ~> 1.0"))
    one.commit()
    update = next(update for update in script.find(one.root, 7, NOW)["updates"] if update["provider"] == CLOUD and update["breaking"])
    files = script.propose(one.root, update)
    assert sorted(files) == [
        "infra/modules/part/README.md",
        "infra/modules/part/versions.tf",
        "infra/modules/server/README.md",
        "infra/modules/server/versions.tf",
        "infra/ovh/server/.terraform.lock.hcl",
    ]
    assert '      version = "~> 2.0"\n' in files["infra/modules/server/versions.tf"]
    assert '      version = "= 2.0.0"\n' in files["infra/modules/part/versions.tf"]
    assert files["infra/modules/server/README.md"].count("| ~> 2.0 |") == 2
    # The other provider of the lock is the same.
    text = files["infra/ovh/server/.terraform.lock.hcl"]
    assert text.startswith(HEADER + lock(OTHER, "0.1.0", "0.1.0"))
    assert '"2.0.0, ~> 2.0"' in text
    for path, new in files.items():
        assert script.check(path, (one.root / path).read_text(), new) == ""


def test_a_lock_of_some_platforms_keeps_them(script, one):
    one.unit("ovh/server", "server", lock(CLOUD, "1.2.0", "~> 1.0", PLATFORMS[:2]))
    one.commit()
    update = script.find(one.root, 7, NOW)["updates"][0]
    assert list(script.propose(one.root, update).values()) == [HEADER + lock(CLOUD, "1.10.0", "~> 1.0", PLATFORMS[:2])]


def test_a_lock_that_the_registry_does_not_know_is_not_replaced(script, one):
    update = script.find(one.root, 7, NOW)["updates"][0]
    one.unit("ovh/server", "server", lock(CLOUD, "1.0.0", "~> 1.0").replace('"1.0.0"', '"1.2.0"'))
    with pytest.raises(script.Problem, match="none of the checksums"):
        script.propose(one.root, update)


@pytest.mark.parametrize(
    ("constraint", "version", "accepted", "wider"),
    [
        ("~> 2.0", "2.27.0", True, None),
        ("~> 2.26.1", "2.27.0", False, "~> 2.27.0"),
        ("~> 2.26", "3.1.4", False, "~> 3.1"),
        ("~> 2", "3.1.4", False, "~> 3"),
        ("2.26.0", "2.27.0", False, "2.27.0"),
        ("= 2.26.0", "2.27.0", False, "= 2.27.0"),
        (">= 2.0, < 3.0", "2.27.0", True, None),
        (">= 2.0, < 3.0", "3.1.4", False, "~> 3.1"),
        (">= 2.0, != 2.27.0", "2.27.0", False, None),
        (">= 2.0", "3.1.4", True, None),
    ],
)
def test_reads_the_constraints(script, constraint, version, accepted, wider):
    assert script.accepts(constraint, version) == accepted
    if wider:
        assert script.widen(constraint, version) == wider
        assert script.accepts(wider, version)


@pytest.mark.parametrize(
    ("path", "old", "new"),
    [
        ("infra/ovh/root.hcl", "a", "b"),
        ("infra/configs/production/config.yaml", 'version = "1.0.0"\n', 'version = "1.1.0"\n'),
        ("infra/scripts/bootstrap.sh", "a", "b"),
        ("scripts/a.tf", 'version = "1.0.0"\n', 'version = "1.1.0"\n'),
        ("infra/ovh/vps/.terraform.lock.hcl", None, 'version = "1.1.0"\n'),
        ("infra/modules/vps/main.tf", 'version = "1.0.0"\n', 'version = "1.1.0"\nresource "a" "b" {}\n'),
        ("infra/modules/vps/versions.tf", 'source = "a/b"\n', 'source = "a/c"\n'),
        ("infra/modules/vps/versions.tf", 'version = "1.0.0"\n', 'version = "${file(1)}"\n'),
        ("infra/modules/vps/README.md", "text\n", "other text\n"),
        ("infra/ovh/vps/.terraform.lock.hcl", 'provider "a/b" {\n', 'provider "a/c" {\n'),
    ],
)
def test_refuses_any_other_change(script, path, old, new):
    assert script.check(path, old, new)


# --- test


TOFU = """#!/usr/bin/env python3
import pathlib, sys
for one in sys.argv[4:]:
    print("- Retrieved some/cloud 1.10.0 for " + one.partition("=")[2] + " (SIGNED)")
pathlib.Path(".terraform.lock.hcl").write_text('''LOCK''')
"""


@pytest.mark.parametrize(
    ("says", "adds", "expected"),
    [
        ("signed, key ID F56D1A6CBDAAADA5", "", True),
        ("unauthenticated", "", False),
        # The downloaded file is not the one that the registry tells.
        ("signed, key ID F56D1A6CBDAAADA5", f'    "h1:{"A" * 43}=",\n', False),
    ],
)
def test_only_takes_a_signed_provider(script, one, tmp_path, monkeypatch, says, adds, expected):
    (tmp_path / "bin").mkdir()
    text = lock(CLOUD, "1.10.0", "1.10.0").replace("  hashes = [\n", f"  hashes = [\n{adds}")
    (tmp_path / "bin" / "tofu").write_text(TOFU.replace("SIGNED", says).replace("LOCK", text))
    (tmp_path / "bin" / "tofu").chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"), prepend=":")
    update = script.find(one.root, 7, NOW)["updates"][0]
    assert script.signed(script.propose(one.root, update), update)[0] == expected


def test_says_what_changed_in_what_the_modules_use(script):
    def block(attributes, version=0, **more):
        return {"version": version, "block": {"attributes": attributes, **more}}

    def nested(**attributes):
        return {"nested": {"nested_type": {"nesting_mode": "list", "attributes": attributes}}}

    def disk(**attributes):
        return {"disk": {"nesting_mode": "list", "block": {"attributes": attributes}}}

    text = {"type": "string", "optional": True}
    before = {name: text for name in ("same", "gone", "needed", "fixed", "old", "kept", "moved")}
    after = {
        "same": text,
        "needed": {"type": "string", "required": True},
        "fixed": {"type": "string", "computed": True},
        "old": {**text, "deprecated": True},
        "kept": {**text, "description": "The name. **Changing this value recreates the resource.**"},
        "moved": {**text, "type": ["list", "string"]},
        "new": text,
        "asked": {"type": "string", "required": True},
    }
    old = {
        "resource_schemas": {
            "server": block(before, block_types=disk(size=text)),
            "removed": block({}),
            "unused": block({"gone": text}),
        },
        "data_source_schemas": {"server": block(nested(a=text))},
    }
    new = {
        "resource_schemas": {"server": block(after, version=1, block_types=disk()), "unused": block({})},
        "data_source_schemas": {"server": block(nested())},
    }
    used = {("resource", "server"), ("resource", "removed"), ("data", "server"), ("resource", "of_another_provider")}
    assert set(script.differences(used, old, new)) == {
        ("resource.removed", "gone"),
        ("resource.server", "state"),
        ("resource.server.gone", "gone"),
        ("resource.server.needed", "required"),
        ("resource.server.asked", "required"),
        ("resource.server.fixed", "read-only"),
        ("resource.server.old", "deprecated"),
        ("resource.server.kept", "replaces"),
        ("resource.server.moved", "type"),
        ("resource.server.disk.size", "gone"),
        ("data.server.nested.a", "gone"),
    }
    assert list(script.differences(used, old, old)) == []


# --- publish


@pytest.fixture
def pipeline(script, one, github, tmp_path):
    """Publishes what find gives, with the reports that the test job would leave."""
    one("git", "push", "--quiet", "origin", "main")

    def run(days=7, change=lambda report: None, breaks=False):
        found = script.find(one.root, days, NOW)
        found["updates"] = [update for update in found["updates"] if update["breaking"] == breaks]
        for update in found["updates"]:
            passed = {name: {"ok": True, "output": ""} for name in script.CHECKS}
            files = script.propose(one.root, update)
            report = {"id": update["id"], "to": update["to"], "files": files, "checks": passed, "changes": []}
            report = change(report) or report
            place = tmp_path / "reports" / f"{update['id'].split('/')[1]}.json"
            place.parent.mkdir(exist_ok=True)
            place.write_text(report if isinstance(report, str) else json.dumps(report))
        results, run.accepted = script.publish(one.root, found, tmp_path / "reports", updates.Publisher(one.root), "https://run")
        return [outcome for _, _, outcome in results]

    run.project, run.github = one, github
    return run


def test_proposes_the_update_with_the_notes_only_in_the_issue(pipeline):
    assert pipeline() == ["opened"]
    state = pipeline.github.state()
    assert state.pr[0]["title"] == "chore: bump some/cloud to 1.10.0"
    assert "`terragrunt-plan` opens the pull request" in state.pr[0]["body"]
    assert "| `infra/ovh/server` | 1.2.0 | 1.10.0 |" in state.issue[0]["body"]
    assert "Thanks @\u200bsomebody, closes #\u200b1" in state.issue[0]["body"]
    assert "somebody" not in state.pr[0]["body"]
    one = pipeline.project
    one("git", "fetch", "--quiet", "origin")
    changed = one("git", "diff", "--name-only", "origin/main", "origin/update/provider/some-cloud-1")
    assert changed == "infra/ovh/server/.terraform.lock.hcl"
    assert pipeline() == ["updated"]
    assert pipeline.accepted


def test_says_that_a_major_version_may_break(pipeline):
    assert pipeline(breaks=True) == ["opened"]
    request = pipeline.github.state().pr[0]
    assert request["title"] == "chore: bump some/cloud to 2.0.0 (major)"
    assert "This version may break" in request["body"]


def test_a_failure_is_told_and_opens_a_draft(pipeline, script):
    def fail(report):
        report["checks"][script.CHECKS[2]] = {"ok": False, "output": "</details> @somebody\n```\n# title"}
        report["changes"] = [["resource.cloud_server.size", "gone"], ["<b>@somebody</b>", "gone"], ["a", "unknown"]]

    assert pipeline(change=fail) == ["opened"]
    request = pipeline.github.state().pr[0]
    assert request["isDraft"]
    assert "**failed**: The modules are valid" in request["body"]
    assert "`resource.cloud_server.size` does not exist anymore" in request["body"]
    assert "@somebody" not in request["body"]
    assert request["body"].count("</details>") == 1


def test_a_check_that_did_not_run_did_not_pass(pipeline, script):
    def forget(report):
        del report["checks"][script.CHECKS[-1]]

    assert pipeline(change=forget) == ["opened"]
    request = pipeline.github.state().pr[0]
    assert request["isDraft"]
    assert "- not run: The tables" in request["body"]


@pytest.mark.parametrize(
    "report",
    [" ", "[]", "{}", '{"checks": 1}', '{"id": "provider/some-cloud-1", "to": "9.9.9", "files": {}, "checks": {}, "changes": []}'],
)
def test_without_a_report_only_the_issue_says_it(pipeline, report):
    assert pipeline(change=lambda _: report) == ["issue"]
    state = pipeline.github.state()
    assert "The test gave no report" in state.issue[0]["body"]
    assert state.pr == []


def test_an_unsigned_provider_is_only_an_issue(pipeline, script):
    def unsigned(report):
        report["checks"] = {script.SIGNED: {"ok": False, "output": "unauthenticated"}}

    assert pipeline(change=unsigned) == ["issue"]
    assert pipeline.github.state().pr == []


def test_what_the_test_changed_is_never_committed(pipeline):
    def add(report):
        report["files"][".github/workflows/ci.yml"] = "on: push"

    def alter(report):
        report["files"] = {path: text.replace("zh:", "zh:0") for path, text in report["files"].items()}

    for change in (add, alter):
        assert pipeline(change=change) == ["not published: see the log"]
        assert not pipeline.accepted
    assert pipeline.github.state().calls == []


def test_closes_what_main_already_has(pipeline):
    pipeline()
    one = pipeline.project
    one.unit("ovh/server", "server", lock(CLOUD, "1.11.0", "~> 1.0"))
    one.commit()
    assert pipeline() == ["closed"]


def test_a_longer_wait_does_not_go_back(pipeline):
    pipeline(days=0)
    assert pipeline() == ["left at 1.11.0, proposed with a shorter wait"]
    assert pipeline.github.state().pr[0]["title"].endswith("1.11.0")


def test_reads_the_units_of_this_repository(script):
    root = SCRIPT.parents[1]
    found = script.units(root)
    assert found
    for unit, providers in found.items():
        needed = [one for module in script.modules(root / unit) for one in script.requirements(module)]
        assert {one["provider"] for one in needed} == set(providers)
        assert all(script.accepts(one["constraint"], providers[one["provider"]]) for one in needed)


def test_a_wait_is_a_number_of_days():
    done = subprocess.run([str(SCRIPT), "find", "soon"], capture_output=True, text=True)
    assert done.returncode == 2
    assert "invalid int value" in done.stderr
