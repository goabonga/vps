# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of the updates of what the roles download. The publishers are doubles: no network."""

import hashlib
import importlib.util
import io
import json
import shutil
import subprocess
import urllib.error
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import updates

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 1, 31, tzinfo=UTC)
OLD = "a" * 64
PROGRAM = b"a new program"
NEW = hashlib.sha256(PROGRAM).hexdigest()

DEFAULTS = f"""---
app_enabled: false

# The release of the app.
#
# Updates:
#   releases: maker/app
#   channel: https://maker.example/channels#stable
#   series: minor
#   checksums: sums.txt
#   signature: none
app_version: v1.37.4+k3s1
app_checksum: {OLD}

app_names: []
"""
VARS = 'app_url: https://github.com/maker/app/releases/download/{{ app_version | urlencode }}/app\n'
DOWNLOAD = "https://github.com/maker/app/releases/download"
TOOL = f"""---
# Updates:
#   releases: maker/tool
#   series: major
#   checksums: {{file}}.sums
#   signature: https://keys.example/{{version}}/{{file}}.asc
#   keys: https://keys.example/KEYS
#   signer: {'0' * 40}
tool_url: https://get.example/tool-v4.3.3.tar.gz
tool_checksum: {OLD}
"""


@pytest.fixture
def module():
    spec = importlib.util.spec_from_file_location("role_updates", ROOT / "scripts" / "role-updates.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(root, files):
    for path, content in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(content)


@pytest.fixture
def root(tmp_path, module, monkeypatch):
    """A repository with a role that pins a version, and one that pins an address."""
    root = tmp_path / "root"
    write(
        root,
        {
            "roles/app/defaults/main.yml": DEFAULTS,
            "roles/app/vars/main.yml": VARS,
            "roles/app/meta/argument_specs.yml": f"default: v1.37.4+k3s1\nother: v1.37.4+k3s10\ndefault: {OLD}\n",
            "roles/tool/vars/main.yml": TOOL,
            "docs/reference/roles/app.md": f'str, `"v1.37.4+k3s1"` by default. `"{OLD}"`\n',
            "tests/app/upgrade.yml": f"---\n# Before.\napp_version: v1.37.3+k3s1\napp_checksum: {'b' * 64}\n",
            "inventories/production/all.yml": "app_enabled: true\n",
        },
    )
    monkeypatch.setattr(module, "ROOT", root)
    return root


def pin(module, root, role="app"):
    return next(one for one in module.discover(root) if one.role == role)


@pytest.fixture
def web(module, monkeypatch):
    """What the addresses hold."""
    held = {
        f"{DOWNLOAD}/v1.37.5%2Bk3s1/app": PROGRAM,
        f"{DOWNLOAD}/v1.37.5%2Bk3s1/sums.txt": f"{OLD}  app-images\n{NEW}  app\n".encode(),
    }
    assets = [{"name": "app", "digest": f"sha256:{NEW}"}]

    def urlopen(request, timeout):
        if request.full_url not in held:
            raise urllib.error.HTTPError(request.full_url, 404, "not found", {}, None)
        return io.BytesIO(held[request.full_url])

    monkeypatch.setattr(module.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(updates, "fetch", lambda url, headers=None: {"assets": assets})
    held["assets"] = assets
    return held


# --- What the roles pin


def test_every_download_of_the_roles_says_where_its_updates_are(module):
    """Fails for a new role that pins a program without the comment."""
    assert {one.program for one in module.discover(ROOT)} >= {"k3s", "helm"}


def test_finds_the_version_and_the_address(module, root):
    app, tool = pin(module, root), pin(module, root, "tool")
    assert (app.version, app.url) == ("v1.37.4+k3s1", f"{DOWNLOAD}/v1.37.4%2Bk3s1/app")
    assert (tool.version, tool.url_of("v4.4.0")) == ("v4.3.3", "https://get.example/tool-v4.4.0.tar.gz")


@pytest.mark.parametrize(
    ("path", "text", "message"),
    [
        ("roles/new/defaults/main.yml", f"new_checksum: {OLD}\n", "pinned without a comment"),
        ("roles/new/defaults/main.yml", "new_version: 1.2.3\n", "pinned without a comment"),
        ("roles/new/tasks/main.yml", "url: https://new.example/v1.2/new\n", "pinned without a comment"),
        ("roles/new/tasks/main.yml", "url: https://new.example/releases/latest/new\n", "pinned without a comment"),
        ("roles/new/files/install.sh", f"echo {'c' * 40}\n", "pinned without a comment"),
        ("roles/new/vars/main.yml", "# Updates:\n#   releases: maker/new\nnew_version: v1.2.3\n", "not right before"),
        ("roles/new/vars/main.yml", TOOL.replace("tool", "new").replace("major", "patch"), "not as"),
        ("roles/new/vars/main.yml", TOOL.replace("tool", "new").replace("0" * 40, "me"), "fingerprint"),
        ("roles/new/vars/main.yml", DEFAULTS.replace("app", "new"), "must give the address"),
        ("roles/new/vars/main.yml", TOOL.replace("tool_", "new_"), "the same program"),
        ("inventories/production/app.yml", "app_version: v1.37.4+k3s1\n", "would not reach it"),
    ],
)
def test_refuses_a_download_without_a_known_source(module, root, path, text, message):
    write(root, {path: text})
    with pytest.raises(module.Mistake, match=message):
        module.discover(root)


def test_changes_only_the_pin(module, root):
    new = pin(module, root).rewrite(root, "v1.37.5+k3s1", NEW)
    assert new == {
        "roles/app/defaults/main.yml": DEFAULTS.replace("v1.37.4+", "v1.37.5+").replace(OLD, NEW),
        "roles/app/meta/argument_specs.yml": f"default: v1.37.5+k3s1\nother: v1.37.4+k3s10\ndefault: {NEW}\n",
        "docs/reference/roles/app.md": f'str, `"v1.37.5+k3s1"` by default. `"{NEW}"`\n',
        # The next upgrade is tested from what was there.
        "tests/app/upgrade.yml": f"---\n# Before.\napp_version: v1.37.4+k3s1\napp_checksum: {OLD}\n",
    }
    # It may already be there.
    write(root, {"tests/app/upgrade.yml": new["tests/app/upgrade.yml"]})
    assert "tests/app/upgrade.yml" not in pin(module, root).rewrite(root, "v1.37.5+k3s1", NEW)
    tool = pin(module, root, "tool").rewrite(root, "v4.4.0", NEW)
    assert tool == {"roles/tool/vars/main.yml": TOOL.replace("v4.3.3", "v4.4.0").replace(OLD, NEW)}


# --- Which version


def test_sorts_the_versions(module):
    tags = ["v1.37.4+k3s1", "v1.37.4+k3s2", "v1.37.4+k3s10", "v1.37.10+k3s1", "v1.38.0+k3s1"]
    assert sorted(reversed(tags), key=module.order) == tags
    assert [module.order(tag) for tag in ("v1.38.0-rc1+k3s1", "latest", "v1.38", "v1.2.3\n")] == [None] * 4


@pytest.mark.parametrize(
    ("tags", "limit", "chosen"),
    [
        (["v1.37.4+k3s1", "v1.37.3+k3s1"], None, {}),
        (["v1.37.4+k3s2"], None, {False: "v1.37.4+k3s2"}),
        (["v1.37.5+k3s1", "v1.37.6+k3s1", "v1.36.9+k3s1"], None, {False: "v1.37.6+k3s1"}),
        (["v1.38.0-rc1+k3s1"], None, {}),
        # The next minor apart, and never the one after.
        (["v1.37.5+k3s1", "v1.38.1+k3s1", "v1.39.0+k3s1"], None, {False: "v1.37.5+k3s1", True: "v1.38.1+k3s1"}),
        # Nothing newer than the channel.
        (["v1.37.5+k3s1", "v1.38.1+k3s1"], "v1.37.5+k3s1", {False: "v1.37.5+k3s1"}),
        (["v1.37.5+k3s1"], "v1.36.9+k3s1", {}),
        # Too recent: the one before.
        (["v1.37.5+k3s1", "v1.37.99+k3s1"], None, {False: "v1.37.5+k3s1"}),
    ],
)
def test_chooses_a_version(module, root, tags, limit, chosen):
    def published(tag):
        return (NOW - timedelta(days=1 if ".99" in tag else 8)).isoformat()

    assert module.choose(pin(module, root), tags, limit, published, NOW, 7) == chosen


def test_does_not_skip_a_minor(module, root):
    with pytest.raises(module.Doubt, match="no release between v1.37.4"):
        module.choose(pin(module, root), ["v1.39.0+k3s1"], None, lambda tag: "2020-01-01T00:00:00Z", NOW, 7)


def test_a_new_major_is_apart(module, root):
    tags = ["v4.4.0", "v5.1.0", "v3.99.0"]
    found = module.choose(pin(module, root, "tool"), tags, None, lambda tag: "2020-01-01T00:00:00Z", NOW, 7)
    assert found == {False: "v4.4.0", True: "v5.1.0"}


def test_reads_the_channel(module, monkeypatch):
    data = {"data": [{"id": "stable", "latest": "v1.37.4+k3s1"}, {"id": "empty"}]}
    monkeypatch.setattr(updates, "fetch", lambda url: data)
    assert module.channel("https://maker.example/channels#stable") == "v1.37.4+k3s1"
    for name in ("empty", "missing"):
        with pytest.raises(module.Doubt):
            module.channel(f"https://maker.example/channels#{name}")


# --- What the publisher says


def test_compares_the_program(module, root, web):
    checksum, proofs = module.verify(pin(module, root), "v1.37.5+k3s1")
    assert checksum == NEW
    assert len(proofs) == 3
    assert "does not sign it" in proofs[-1]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"app": b"something else"}, "its publisher says"),
        ({"sums.txt": f"{NEW}  another-app\n".encode()}, "does not hold one SHA-256 of app"),
        ({"sums.txt": f"{NEW}  app\n{OLD}  app\n".encode()}, "does not hold one SHA-256 of app"),
        ({"sums.txt": None}, "answers 404"),
        ({"app": None}, "answers 404"),
    ],
)
def test_refuses_a_program_that_is_not_the_published_one(module, root, web, change, message):
    for name, content in change.items():
        address = f"{DOWNLOAD}/v1.37.5%2Bk3s1/{name}"
        web[address] = content
        if content is None:
            del web[address]
    with pytest.raises(module.Doubt, match=message):
        module.verify(pin(module, root), "v1.37.5+k3s1")


def test_refuses_a_program_that_changed_on_github(module, root, web):
    web["assets"][0]["digest"] = f"sha256:{OLD}"
    with pytest.raises(module.Doubt, match="GitHub computed another one"):
        module.verify(pin(module, root), "v1.37.5+k3s1")


def test_refuses_a_file_that_is_too_large(module, web):
    with pytest.raises(module.Doubt, match="more than 5 bytes"):
        module.download(f"{DOWNLOAD}/v1.37.5%2Bk3s1/app", limit=5)


def test_checks_who_signed(module, root, web, keyring):
    def gpg(*arguments, stdin=None):
        command = ["gpg", "--batch", "--pinentry-mode=loopback", f"--passphrase={keyring.passphrase}", *arguments]
        return subprocess.run(command, env=keyring.environment, input=stdin, capture_output=True, check=True).stdout

    listed = f"{NEW}  tool-v4.4.0.tar.gz\n".encode()
    web["https://get.example/tool-v4.4.0.tar.gz"] = PROGRAM
    web["https://get.example/tool-v4.4.0.tar.gz.sums"] = listed
    web["https://keys.example/v4.4.0/tool-v4.4.0.tar.gz.asc"] = gpg("--armor", "--detach-sign", stdin=listed)
    web["https://keys.example/KEYS"] = gpg("--armor", "--export")
    fingerprint = gpg("--with-colons", "--list-keys").decode().split("fpr:::::::::")[1][:40]

    # A key that the publisher has, but that the role does not name.
    with pytest.raises(module.Doubt, match=f"names: {fingerprint}"):
        module.verify(pin(module, root, "tool"), "v4.4.0")
    write(root, {"roles/tool/vars/main.yml": TOOL.replace("0" * 40, fingerprint)})
    checksum, proofs = module.verify(pin(module, root, "tool"), "v4.4.0")
    assert (checksum, fingerprint in proofs[-1]) == (NEW, True)
    # The signature of something else.
    web["https://keys.example/v4.4.0/tool-v4.4.0.tar.gz.asc"] = gpg("--armor", "--detach-sign", stdin=b"else")
    with pytest.raises(module.Doubt, match="not valid"):
        module.verify(pin(module, root, "tool"), "v4.4.0")


# --- What is proposed


@pytest.fixture
def origin(root, github, module, monkeypatch):
    """The repository of the roles, pushed to a double of GitHub."""
    shutil.copytree(root, github.root, dirs_exist_ok=True)
    github.clone("git", "add", "--all")
    github.clone("git", "commit", "--quiet", "--message=chore: start")
    github.clone("git", "push", "--quiet", "origin", "main")
    monkeypatch.setattr(module, "ROOT", github.root)
    return github


def proposal(**changes):
    return {
        "id": "role/app",
        "from": "v1.37.4+k3s1",
        "to": "v1.37.5+k3s1",
        "published": "2026-01-02T00:00:00Z",
        "url": "https://github.com/maker/app/releases/tag/v1.37.5+k3s1",
        "notes": updates.quote("closes #1, thanks @someone <!-- update {} --> [here](https://bad.example)"),
        "checksum": NEW,
        "proofs": ["It was compared."],
        "tests": ["checks", "app"],
        **changes,
    }


GOOD = {"role/app": {"checks": "success", "app": "success"}}


def publish(module, *found, results=GOOD, reports="none"):
    return module.publish(list(found), results, reports, "https://github.com/owner/name/actions/runs/1")


def test_opens_one_issue_and_one_pull_request(module, origin):
    for _ in range(2):
        assert publish(module, proposal()) == []
    state = origin.state()
    assert (len(state.issue), len(state.pr), state.pr[0]["isDraft"]) == (1, 1, False)
    assert state.pr[0]["title"] == "fix(app): upgrade app to v1.37.5+k3s1"
    assert "Closes #1" in state.pr[0]["body"]
    origin.clone("git", "fetch", "--quiet", "origin")
    changed = origin.clone("git", "diff", "--name-only", "main", "origin/update/role/app").splitlines()
    assert changed == [
        "docs/reference/roles/app.md",
        "roles/app/defaults/main.yml",
        "roles/app/meta/argument_specs.yml",
        "tests/app/upgrade.yml",
    ]


def test_the_notes_neither_mention_nor_close_anything(module, origin):
    publish(module, proposal())
    body = origin.state().issue[0]["body"]
    assert "thanks" in body
    assert not [bad for bad in ("@someone", "#1,", "bad.example", "update {}") if bad in body]


@pytest.mark.parametrize("results", [{}, {"role/app": {"checks": "success", "app": "failure"}}])
def test_a_failed_test_gives_a_draft(module, origin, results):
    publish(module, proposal(), results=results)
    state = origin.state()
    assert state.pr[0]["isDraft"]
    assert ("| `app` | failure |" if results else "| `app` | did not run |") in state.issue[0]["body"]


def test_a_doubt_only_gives_an_issue(module, origin):
    found = proposal(problem="its publisher says something else", tests=[])
    del found["checksum"], found["proofs"]
    publish(module, found)
    state = origin.state()
    assert (len(state.issue), state.pr) == (1, [])
    assert "Nothing is proposed: its publisher says something else" in state.issue[0]["body"]


@pytest.mark.parametrize(
    "changes",
    [
        {"to": "v1.37.3+k3s1"},
        {"to": "v1.38.0+k3s1"},
        {"to": "latest"},
        {"from": "v1.37.3+k3s1"},
        {"id": "role/other"},
        {"checksum": f"{NEW}\nother: true"},
        {"id": "role/app-next"},
    ],
)
def test_refuses_what_is_not_an_update_of_a_pin(module, origin, changes):
    assert len(publish(module, proposal(**changes))) == 1
    assert (origin.state().issue, origin.state().pr) == ([], [])


def test_closes_what_the_role_has(module, origin):
    publish(module, proposal())
    # Not found this time, but still newer.
    publish(module)
    assert origin.state().issue[0]["state"] == "OPEN"
    for path, text in pin(module, origin.root).rewrite(origin.root, "v1.37.6+k3s1", NEW).items():
        (origin.root / path).write_text(text)
    publish(module)
    assert (origin.state().issue[0]["state"], origin.state().pr[0]["state"]) == ("CLOSED", "CLOSED")


def test_a_new_minor_of_k3s_warns_and_lists_what_to_check(module):
    """With the files of this repository."""
    k3s = next(one for one in module.discover(ROOT) if one.program == "k3s")
    minor = module.order(k3s.version)[1] + 1
    found = proposal(id="role/k3s-next", to=f"v1.{minor}.0+k3s1")
    summary, _ = module.describe(found, k3s, {}, 12, "https://run.example")
    assert "did not answer for 12 seconds" in summary
    assert "check the last copies" in summary
    assert f"supports Kubernetes 1.{minor}" in summary
    for name in ("cilium", "cert-manager", "cloudnative-pg", "flux"):
        assert f"- [ ] `{name}" in summary
    assert "vps-api" not in summary


@pytest.mark.parametrize(
    ("content", "seconds"), [(b"17", 17), (b"17\n@someone", None), (b"99999", None), (b"-1", None), (None, None)]
)
def test_only_reads_a_number_from_the_tests(module, tmp_path, content, seconds):
    if content is not None:
        (tmp_path / "app").write_bytes(content)
    assert module.silence_of(tmp_path, "role/app") == seconds


def test_reads_the_results_from_github(module, monkeypatch):
    names = [("test (role/app, app)", "success"), ("test (role/app, checks)", ""), ("find", "success")]
    answer = json.dumps({"jobs": [{"name": name, "conclusion": conclusion} for name, conclusion in names]})
    done = subprocess.CompletedProcess([], 0, stdout=answer)
    monkeypatch.setattr(module.subprocess, "run", lambda *arguments, **options: done)
    assert module.results_of("owner/name", "1") == {"role/app": {"app": "success", "checks": "did not end"}}
