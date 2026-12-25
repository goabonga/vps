# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

from datetime import date, timedelta

import pytest

from vps_escales.plan import Plan, Service, is_old, make_plan
from vps_escales.rules import catalogue, full_name
from vps_escales.versions import Version

TODAY = date(2026, 12, 24)


def plan(*services: str, found: dict[str, list[str]] | None = None) -> Plan:
    """A stack, one image:tag for each service."""
    pairs = (service.split(":") for service in services)
    return make_plan(
        [Service(image=full_name(image), tag=tag) for image, tag in pairs],
        catalogue(),
        TODAY,
        {key: [Version.parse(v) for v in all_] for key, all_ in (found or {}).items()},
    )


def order(result: Plan) -> list[str]:
    return [
        f"{step.id.partition(':')[0]}:{step.start}>{step.to}" for step in result.steps
    ]


@pytest.mark.parametrize(
    ("service", "status"),
    [
        ("nextcloud:31.0.2", "route"),
        ("nextcloud:35.0.4", "up-to-date"),
        ("nextcloud:35", "up-to-date"),
        ("nextcloud:latest", "needs-version"),
        ("ghcr.io/immich-app/immich-server:v4", "needs-version"),
        ("ghcr.io/immich-app/immich-server:v4.0.0-rc.1", "prerelease"),
        ("nextcloud:25.0.13", "too-old"),
        ("nextcloud:36.0.0", "ahead"),
        ("nextcloud:35.0.9", "ahead"),
        ("mariadb:10.6", "not-covered"),
        ("redis:7", "not-covered"),
    ],
)
def test_what_is_said_of_a_service(service: str, status: str) -> None:
    result = plan(service)

    assert result.services[0].status == status
    assert bool(result.steps) == (status == "route")


def test_a_version_given_by_hand_replaces_a_tag_that_moves() -> None:
    service = Service(
        image="docker.io/library/nextcloud",
        tag="latest",
        version=Version.parse("34.0.1"),
    )
    result = make_plan([service], catalogue(), TODAY)

    assert order(result) == ["nextcloud:34.0.1>34.0.7", "nextcloud:34.0.7>35.0.4"]
    assert {step.new_tag for step in result.steps} == {None}


def test_every_step_has_a_backup_first() -> None:
    result = plan("nextcloud:31.0.2", "postgres:13", "gitlab/gitlab-ce:16.0.1-ce.0")

    assert len(result.steps) > 5
    assert all(step.backup.source and step.backup.text for step in result.steps)


def test_an_action_belongs_to_the_step_that_goes_through_its_version() -> None:
    result = plan("ghcr.io/immich-app/immich-server:v3.4.3")
    [step] = result.steps

    assert [action.id for action in step.before] == [
        "version-variable",
        "vectorchord-0-4",
        "mobile-app-4",
    ]


def test_an_action_for_each_line_is_not_repeated_for_a_patch() -> None:
    [patch, major] = plan("nextcloud:34.0.1").steps

    assert not patch.new_line and major.new_line
    assert patch.before == [] and patch.after == []
    assert {action.id for action in major.after} == {
        "background-jobs",
        "missing-indices",
    }


def test_a_database_waits_until_an_application_needs_it() -> None:
    result = plan("nextcloud:31.0.14", "postgres:13-alpine")

    assert order(result) == [
        "nextcloud:31.0.14>32.0.15",
        "postgresql:13>18.7",
        "nextcloud:32.0.15>33.0.12",
        "nextcloud:33.0.12>34.0.7",
        "nextcloud:34.0.7>35.0.4",
    ]
    [need] = result.steps[2].needs
    assert (need.rule.id, need.state, need.found) == (
        "postgresql-33",
        "met",
        Version.parse("18.7"),
    )


def test_a_database_does_not_go_further_than_an_application_knows() -> None:
    """PostgreSQL 19 is out, and Nextcloud 35 stops at 18."""
    result = plan("nextcloud:35.0.4", "postgres:13.2")

    assert result.services[1].target == Version.parse("18.7")
    assert result.services[1].choice == "needed"


def test_a_database_that_works_stays_where_it_is() -> None:
    result = plan("nextcloud:34.0.7", "postgres:16.3")

    assert result.services[1].choice == "kept"
    assert order(result) == ["nextcloud:34.0.7>35.0.4", "postgresql:16.3>16.16"]


def test_a_database_that_is_not_maintained_moves_after_the_applications() -> None:
    result = plan("ghcr.io/paperless-ngx/paperless-ngx:3.0.5", "postgres:14.9")

    assert result.services[1].choice == "end-of-life"
    assert order(result) == ["paperless-ngx:3.0.5>3.6.3", "postgresql:14.9>16.16"]


def test_a_broken_version_of_a_database_is_left_first() -> None:
    """Mastodon 4.3 refuses PostgreSQL 14.0 to 14.3."""
    result = plan("ghcr.io/mastodon/mastodon:v4.2.10", "postgres:14.2")

    assert order(result)[0].startswith("postgresql:14.2>")


def test_a_database_that_was_asked_too_new_is_told() -> None:
    services = [
        Service(image="docker.io/library/nextcloud", tag="34.0.7"),
        Service(
            image="docker.io/library/postgres",
            tag="16.3",
            target=Version.parse("19.0"),
        ),
    ]
    result = make_plan(services, catalogue(), TODAY)

    assert all(step.conflict for step in result.steps[1:])
    assert [n.state for step in result.steps for n in step.needs].count("unmet") <= 1
    assert order(result) == ["nextcloud:34.0.7>35.0.4", "postgresql:16.3>19.0"]


def test_an_application_that_needs_an_unknown_version_says_so() -> None:
    result = plan("ghcr.io/mastodon/mastodon:v4.7.10", "redis:latest", "postgres:17")
    [need] = [need for step in result.steps for need in step.needs]

    assert (need.rule.id, need.state) == ("redis-5-0", "ambiguous")


def test_a_redis_that_is_too_old_is_told_even_without_a_route_for_it() -> None:
    result = plan(
        "ghcr.io/mastodon/mastodon:v4.7.10", "redis:7.0-alpine", "postgres:17"
    )
    [need] = [need for step in result.steps for need in step.needs]

    assert (need.rule.id, need.state, need.found) == (
        "redis-5-0",
        "unmet",
        Version.parse("7.0"),
    )


def test_a_service_that_is_missing_is_told_once() -> None:
    result = plan("nextcloud:32.0.15")
    states = [[need.state for need in step.needs] for step in result.steps]

    assert states == [["absent", "absent"], [], ["absent", "absent", "absent"]]


def test_two_databases_that_fit_are_not_confused() -> None:
    result = plan("nextcloud:32.0.15", "postgres:16.3", "postgres:11.2")
    needs = {need.rule.id: need.state for need in result.steps[0].needs}

    assert needs == {"postgresql-33": "ambiguous"}


def test_the_database_of_immich_is_not_the_one_of_nextcloud() -> None:
    result = plan(
        "nextcloud:34.0.7",
        "postgres:17",
        "ghcr.io/immich-app/postgres:14-vectorchord0.4.3-pgvectors0.2.0",
    )

    assert result.services[2].status == "up-to-date"
    assert [n.state for step in result.steps for n in step.needs] == ["met"]


def test_two_copies_of_an_application_have_steps_of_their_own() -> None:
    result = plan("nextcloud:34.0.7", "nextcloud:34.0.7")

    assert order(result) == ["nextcloud:34.0.7>35.0.4", "nextcloud-2:34.0.7>35.0.4"]


def test_a_new_patch_does_not_change_the_id_of_a_step() -> None:
    before = plan("nextcloud:33.0.1")
    after = plan("nextcloud:33.0.1", found={"nextcloud": ["33.0.20", "34.0.20"]})

    assert order(before) != order(after)
    assert [step.id for step in before.steps] == [step.id for step in after.steps]


def test_the_ids_of_the_steps_are_all_different() -> None:
    result = plan("appwrite/appwrite:1.9.2", "appwrite/appwrite:1.9.2")
    ids = [step.id for step in result.steps]

    assert ids[:2] == ["appwrite:1.9>1.9", "appwrite:1.9>1.9-2"]
    assert len(ids) == len(set(ids)) == 6


def test_a_target_goes_no_further_than_what_was_read() -> None:
    result = make_plan(
        [
            Service(
                image="docker.io/library/nextcloud",
                tag="35.0.1",
                target=Version.parse("36.0.0"),
            )
        ],
        catalogue(),
        TODAY,
        {"nextcloud": [Version.parse("36.0.0")]},
    )

    assert result.services[0].target == Version.parse("35.0.4")
    assert result.services[0].unread == [Version.parse("36.0.0")]


def test_an_older_target_is_refused() -> None:
    service = Service(
        image="docker.io/library/nextcloud",
        tag="35.0.4",
        target=Version.parse("34.0.7"),
    )
    result = make_plan([service], catalogue(), TODAY)

    assert result.services[0].status == "backwards"
    assert result.steps == []


def test_a_new_patch_seen_by_the_worker_is_used() -> None:
    result = plan("nextcloud:35.0.4", found={"nextcloud": ["35.0.9"]})

    assert order(result) == ["nextcloud:35.0.4>35.0.9"]


def test_a_rule_gets_old() -> None:
    assert not is_old(TODAY - timedelta(days=180), TODAY)
    assert is_old(TODAY - timedelta(days=181), TODAY)
