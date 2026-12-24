# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

import tomllib
from datetime import date
from importlib.resources import files
from typing import Any

import pytest
from pydantic import ValidationError

from vps_escales.rules import Application, catalogue, find, full_name, parse
from vps_escales.versions import Version, read_tag

COVERED = [app for app in catalogue().values() if app.covered]
FILE = files("vps_escales") / "data" / "nextcloud.toml"


def nextcloud() -> dict[str, Any]:
    return tomllib.loads(FILE.read_text(encoding="utf-8"))


def test_the_catalogue_has_the_applications_that_it_promises() -> None:
    assert {app.id for app in COVERED} == {
        "appwrite",
        "authentik",
        "gitlab",
        "grafana",
        "immich",
        "immich-postgres",
        "mastodon",
        "mongodb",
        "nextcloud",
        "paperless-ngx",
        "postgresql",
    }


@pytest.mark.parametrize("app", COVERED, ids=lambda app: app.id)
def test_every_rule_has_a_recent_date_and_a_source(app: Application) -> None:
    assert app.backup is not None
    for item in (app.backup, *app.rules()):
        assert date(2026, 1, 1) <= item.verified_on
        assert item.source.startswith("https://")


@pytest.mark.parametrize("app", COVERED, ids=lambda app: app.id)
def test_the_releases_are_one_for_each_line_in_order(app: Application) -> None:
    assert app.releases and app.documented_from and app.reviewed_to
    lines = [version.line(app.line_size) for version in app.releases.latest]

    assert lines == sorted(set(lines))
    assert lines[0] <= app.documented_from.line(app.line_size)
    assert lines[-1] == app.reviewed_to


@pytest.mark.parametrize("app", COVERED, ids=lambda app: app.id)
def test_a_rule_is_inside_of_what_was_read(app: Application) -> None:
    assert app.documented_from and app.reviewed_to
    for action in app.actions:
        if action.at:
            assert app.documented_from < action.at
            assert action.at.line(app.line_size) <= app.reviewed_to


def test_what_others_need_is_known() -> None:
    provided = {app.provides for app in catalogue().values()}

    assert {rule.service for app in COVERED for rule in app.requires} <= provided


def test_a_pattern_reads_the_tag_of_its_image() -> None:
    [image] = catalogue()["immich-postgres"].images

    tag = read_tag("14-vectorchord0.4.3-pgvectors0.2.0", image.pattern)

    assert tag.version == Version.parse("14")


@pytest.mark.parametrize(
    ("image", "name"),
    [
        ("postgres", "docker.io/library/postgres"),
        ("grafana/grafana", "docker.io/grafana/grafana"),
        ("docker.io/postgres", "docker.io/postgres"),
        ("index.docker.io/grafana/grafana", "docker.io/grafana/grafana"),
        ("ghcr.io/immich-app/immich-server", "ghcr.io/immich-app/immich-server"),
        ("localhost/postgres", "localhost/postgres"),
        ("registry.example:5000/postgres", "registry.example:5000/postgres"),
    ],
)
def test_the_whole_name_of_an_image(image: str, name: str) -> None:
    assert full_name(image) == name


def test_only_the_official_image_is_recognised() -> None:
    found = find("nextcloud:", catalogue()), find("someone/nextcloud", catalogue())

    assert found == (None, None)
    assert find("nextcloud", catalogue()) is catalogue()["nextcloud"]


def broken(change: str) -> dict[str, Any]:
    file = nextcloud()
    match change:
        case "unknown field":
            file["colour"] = "blue"
        case "no backup":
            del file["backup"]
        case "source of someone else":
            file["actions"][0]["source"] = "https://nextcloud.example/upgrade"
        case "source without https":
            file["actions"][0]["source"] = "http://docs.nextcloud.com/"
        case "no quote":
            del file["actions"][0]["quote"]
        case "id used twice":
            file["actions"][0]["id"] = file["actions"][1]["id"]
        case "interpretation without a reason":
            file["constraints"][0]["confidence"] = "interpreted"
        case "empty text":
            file["actions"][0]["title"] = ""
        case "at and every":
            file["actions"][0]["at"] = "33"
        case "limit without a number":
            del file["requires"][0]["minimum"], file["requires"][0]["maximum"]
        case "version that is not one":
            file["reviewed_to"] = "latest"
    return file


@pytest.mark.parametrize(
    "change",
    [
        "unknown field",
        "no backup",
        "source of someone else",
        "source without https",
        "no quote",
        "id used twice",
        "interpretation without a reason",
        "empty text",
        "at and every",
        "limit without a number",
        "version that is not one",
    ],
)
def test_a_careless_file_is_refused(change: str) -> None:
    Application.model_validate(nextcloud())

    with pytest.raises(ValidationError):
        Application.model_validate(broken(change))


def test_a_file_is_read_from_its_text() -> None:
    assert parse(FILE.read_text(encoding="utf-8")).name == "Nextcloud"


def test_an_application_becomes_json_and_comes_back() -> None:
    for app in catalogue().values():
        assert Application.model_validate_json(app.model_dump_json()) == app
    assert Application.model_json_schema()["type"] == "object"
