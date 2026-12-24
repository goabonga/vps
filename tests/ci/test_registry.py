# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""Tests of scripts/registry.py, with registries that only exist here."""

import json

import pytest
from registries import Registries
from registry import GitHub, Registry, Tag, Unreachable, compare, newer

IMAGE = "docker.io/library/app"


@pytest.fixture
def registries():
    return Registries()


@pytest.fixture
def waits():
    return []


@pytest.fixture
def registry(registries, waits):
    return Registry(registries.open, waits.append)


@pytest.mark.parametrize(
    ("current", "tags", "expected"),
    [
        ("1.9.0", ["1.10.0", "1.9.1", "1.9.0", "1.8.9"], ["1.9.1", "1.10.0"]),
        ("v1.2.0", ["1.3.0", "v1.3.0", "V1.4.0"], ["v1.3.0"]),
        ("v1.2.0-distroless", ["v1.3.0", "v1.3.0-distroless", "v1.3.0-distroless-debug"], ["v1.3.0-distroless"]),
        ("8.2.1-alpine", ["8.4.0-alpine3.22", "8.4-alpine", "8.4.0-rc1-alpine", "8.4.0-alpine"], ["8.4.0-alpine"]),
        ("1.0.0", ["1.1.0-rc.1", "1.1.0-beta", "1.1.0-arm64", "latest", "main", "1.1", "2"], []),
        ("18.7-minimal-trixie", ["18-minimal-trixie", "18.8-202612010000-minimal-trixie", "19.0-minimal-trixie"], ["19.0-minimal-trixie"]),
        ("13.4.1", ["13.4.1-security-01", "13.4.1-ubuntu", "13.4.2"], ["13.4.1-security-01", "13.4.2"]),
        ("13.4.1-security-01", ["13.4.1", "13.4.1-security-02"], ["13.4.1-security-02"]),
        ("latest", ["1.0.0"], []),
    ],
)
def test_the_newer_tags_look_like_the_current_one(current, tags, expected):
    assert [tag.text for tag in newer(current, tags)] == expected


def test_a_tag_knows_its_version():
    assert Tag.parse("v1.12.0-distroless").version == "1.12.0"
    assert Tag.parse("13.4.1-security-01").version == "13.4.1-security-01"
    assert Tag.parse("nonroot") is None


def test_every_page_of_tags_is_read(registries, registry):
    for number in range(7):
        registries.push(IMAGE, f"1.{number}.0")
    assert registry.tags(IMAGE) == [f"1.{number}.0" for number in range(7)]


def test_the_digest_is_the_one_of_all_the_platforms(registries, registry):
    pushed = registries.push(IMAGE, "1.0.0")
    assert registry.digest(IMAGE, "1.0.0") == pushed
    assert "manifests" in registry.manifest(IMAGE, pushed)
    assert registry.platform(IMAGE, "1.0.0") not in (pushed, registry.platform(IMAGE, "1.0.0", "linux/arm64"))
    with pytest.raises(Unreachable, match="nothing for linux/s390x"):
        registry.platform(IMAGE, "1.0.0", "linux/s390x")


def test_a_chart_has_no_platform(registries, registry):
    pushed = registries.push("ghcr.io/project/charts/app", "1.0.0", platforms=())
    assert registry.platform("ghcr.io/project/charts/app", "1.0.0") == pushed


def test_the_configuration_of_an_image_is_read(registries, registry):
    registries.push(IMAGE, "1.0.0", {"created": "2026-12-01T00:00:00Z"})
    assert registry.image(IMAGE, "1.0.0")["created"] == "2026-12-01T00:00:00Z"


def test_a_tag_that_moved_is_seen(registries, registry):
    first = registries.push(IMAGE, "1.0.0", {"build": 1})
    assert registry.moved(IMAGE, "1.0.0", first) is None
    second = registries.push(IMAGE, "1.0.0", {"build": 2})
    assert registry.moved(IMAGE, "1.0.0", first) == second


def test_a_content_that_is_not_the_one_of_its_digest_is_refused(registries, registry):
    pushed = registries.push(IMAGE, "1.0.0", layers=[b"a file"])
    content = registries.repositories[IMAGE]["content"]
    file = next(name for name, value in content.items() if value == b"a file")
    content[file] = b"another file"
    with pytest.raises(Unreachable, match="another content"):
        registry.blob(IMAGE, file)
    content[pushed] = b"{}"
    for reference in ("1.0.0", pushed):
        with pytest.raises(Unreachable, match="not the one of"):
            registry.digest(IMAGE, reference)


def test_a_busy_registry_is_asked_again(registries, registry, waits):
    pushed = registries.push(IMAGE, "1.0.0")
    registries.failures = [429, 503, TimeoutError("too slow")]
    assert registry.digest(IMAGE, "1.0.0") == pushed
    assert len(waits) == 3


@pytest.mark.parametrize("failure", [503, 429, ConnectionResetError("closed")])
def test_a_registry_that_is_down_is_an_error(registries, registry, waits, failure):
    registries.failures = [failure] * 10
    with pytest.raises(Unreachable):
        registry.tags(IMAGE)
    assert len(waits) == 4


def test_a_repository_that_does_not_exist_is_an_error_at_once(registry, waits):
    with pytest.raises(Unreachable, match="404"):
        registry.tags(IMAGE)
    assert waits == []


def test_the_token_stays_with_its_registry(registries, registry):
    """The files are often on another server, which must not receive it."""
    registries.push(IMAGE, "1.0.0")
    registry.digest(IMAGE, "1.0.0")
    assert "Authorization" not in registries.asked[-1].headers
    assert registries.asked[-1].unredirected_hdrs["Authorization"] == "Bearer for anyone"


def test_nothing_is_read_in_clear(registry):
    with pytest.raises(Unreachable, match="not an HTTPS address"):
        registry.request("http://registry.test/v2/", {})


def test_the_releases_and_the_commits_of_a_project_are_read(registries):
    release = {"tag_name": "v1.0.0", "published_at": "2026-12-01T00:00:00Z", "prerelease": False, "draft": False}
    api = "https://api.github.com/repos/owner/app"
    registries.pages = {
        f"{api}/releases?per_page=100": [{**release, "body": None, "html_url": "https://github.com/owner/app"}],
        f"{api}/commits/refs%2Ftags%2Fv1.0.0": {"sha": "a" * 40},
    }
    github = GitHub("a token", registries.open)
    assert github.releases("owner/app")[0]["tag"] == "v1.0.0"
    assert github.releases("owner/app")[0]["notes"] == ""
    assert github.commit("owner/app", "v1.0.0") == "a" * 40
    assert registries.asked[0].unredirected_hdrs["Authorization"] == "Bearer a token"
    registries.failures = [401]
    with pytest.raises(Unreachable, match="401"):
        github.releases("owner/app")


def test_the_vulnerabilities_of_two_images_are_compared():
    def report(*found):
        items = [{"VulnerabilityID": name, "PkgName": package, "Severity": severity} for name, package, severity in found]
        return json.loads(json.dumps({"Results": [{"Vulnerabilities": items}, {"Target": "nothing found"}]}))

    old = report(("CVE-1", "openssl", "HIGH"), ("CVE-2", "zlib", "LOW"))
    new = report(("CVE-2", "zlib", "LOW"), ("CVE-3", "curl", "MEDIUM"), ("CVE-4", "curl", "CRITICAL"))
    found = compare(old, new)
    assert [item["id"] for item in found["corrected"]] == ["CVE-1"]
    assert [item["id"] for item in found["added"]] == ["CVE-4", "CVE-3"]
    assert [item["id"] for item in found["left"]] == ["CVE-2"]
    assert compare({}, {"Results": None}) == {"corrected": [], "added": [], "left": []}
