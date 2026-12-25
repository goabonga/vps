# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

import pytest

from vps_escales.route import Road
from vps_escales.rules import Application, Stops, catalogue
from vps_escales.versions import Version

COVERED = [app for app in catalogue().values() if app.covered]


def road(name: str, *found: str) -> Road:
    return Road.of(catalogue()[name], map(Version.parse, found))


def way(name: str, start: str, target: str, *found: str) -> list[str]:
    hops = road(name, *found).hops(Version.parse(start), Version.parse(target))
    assert hops is not None
    return [start, *(str(hop.to) for hop in hops)]


# The examples that the projects give themselves.
def test_appwrite_goes_through_the_versions_of_its_documentation() -> None:
    assert way("appwrite", "1.5.1", "1.7.5") == ["1.5.1", "1.5.11", "1.6.2", "1.7.5"]
    assert way("appwrite", "1.8.1", "2.8.2") == ["1.8.1", "1.9.5", "1.9.11", "2.8.2"]
    assert way("appwrite", "1.9.6", "2.8.2") == ["1.9.6", "2.8.2"]


def test_gitlab_makes_every_stop_of_its_upgrade_path() -> None:
    assert way("gitlab", "17.3.7", "19.7.0") == [
        *("17.3.7", "17.5.5", "17.8.7", "17.11.7"),
        *("18.2.8", "18.5.7", "18.8.11", "18.11.15"),
        *("19.2.11", "19.5.11", "19.7.0"),
    ]


def test_mongodb_5_goes_through_6_and_7() -> None:
    assert way("mongodb", "5.0.10", "7.0.50") == ["5.0.10", "6.0.30", "7.0.50"]
    assert way("mongodb", "7.0.2", "9.0.9") == ["7.0.2", "8.0.40", "9.0.9"]
    assert way("mongodb", "7.0.2", "8.3.18") == ["7.0.2", "8.0.40", "8.3.18"]


def test_nextcloud_leaves_from_the_last_point_release() -> None:
    assert way("nextcloud", "33.0.1", "35.0.4") == [
        *("33.0.1", "33.0.12", "34.0.7", "35.0.4"),
    ]


def test_paperless_3_only_follows_2_20_15() -> None:
    assert way("paperless-ngx", "2.4.0", "3.6.3") == ["2.4.0", "2.20.15", "3.6.3"]
    assert way("paperless-ngx", "2.20.14", "3.6.3") == ["2.20.14", "2.20.15", "3.6.3"]


def test_immich_starts_once_on_1_132_or_later_before_1_137() -> None:
    [_, first, *_] = way("immich", "1.107.2", "4.0.1")

    assert Version.parse("1.132.0") <= Version.parse(first) < Version.parse("1.137")
    assert way("immich", "1.132.0", "1.137.3") == ["1.132.0", "1.137.3"]


def test_postgresql_may_jump_over_major_versions() -> None:
    assert way("postgresql", "10.4", "18.7") == ["10.4", "18.7"]


def test_a_stop_says_why_it_is_there() -> None:
    hops = road("gitlab").hops(Version.parse("16.7.1"), Version.parse("16.11.10"))
    assert hops is not None
    assert [hop.reasons for hop in hops] == [()]

    hops = road("gitlab").hops(Version.parse("16.7.1"), Version.parse("17.0.8"))
    assert hops is not None
    [first, last] = hops
    assert [rule.id for rule in first.reasons] == ["required-stops"]
    assert last.reasons == ()


def test_a_stop_that_is_not_released_does_not_block() -> None:
    assert way("gitlab", "19.5.11", "19.7.0") == ["19.5.11", "19.7.0"]


def test_a_version_to_avoid_is_never_a_stop() -> None:
    known = road("paperless-ngx", "3.0.1")

    assert Version.parse("3.0.1") not in known.newest


def test_a_release_that_was_found_later_moves_the_stop() -> None:
    assert way("nextcloud", "33.0.1", "34.0.7", "33.0.15")[1] == "33.0.15"


def test_a_new_line_is_known_but_not_read() -> None:
    known = road("immich", "4.1.0", "4.0.2")

    assert known.unread == (Version.parse("4.1.0"),)
    assert known.read[-1] == Version.parse("4.0.2")


def test_there_is_no_way_when_a_stop_is_missing() -> None:
    app = catalogue()["mongodb"]
    assert app.releases
    without = [v for v in app.releases.latest if v.major != 6]
    releases = app.releases.model_copy(update={"latest": without})
    known = Road.of(app.model_copy(update={"releases": releases}))

    assert known.hops(Version.parse("5.0.1"), Version.parse("9.0.9")) is None


@pytest.mark.parametrize("app", COVERED, ids=lambda app: app.id)
def test_every_route_goes_up_and_breaks_no_rule(app: Application) -> None:
    """From every line to the newest one, and from the oldest one to every line."""
    known = Road.of(app)
    starts = {
        start
        for version in known.read
        for start in (version, version.line(app.line_size))
        if app.documented_from and start >= app.documented_from
    }
    for start in starts:
        for target in known.read:
            if target <= start or (start != min(starts) and target != known.read[-1]):
                continue
            hops = known.hops(start, target)
            assert hops, f"no way from {start} to {target}"
            assert hops[0].start == start
            assert hops[-1].to == target
            for hop, following in zip(hops, hops[1:], strict=False):
                assert hop.to == following.start
                assert hop.reasons, "a stop without a reason is not needed"
            for hop in hops:
                assert hop.start < hop.to
                assert not known.broken(hop.start, hop.to)


@pytest.mark.parametrize("app", COVERED, ids=lambda app: app.id)
def test_no_route_jumps_over_a_required_stop(app: Application) -> None:
    known = Road.of(app)
    stops = [
        at for rule in app.constraints if isinstance(rule, Stops) for at in rule.at
    ]
    first, last = known.read[0], known.read[-1]
    hops = known.hops(first, last) or []

    visited = {known.line(version) for hop in hops for version in (hop.start, hop.to)}

    assert {
        at for at in stops if first < at < last and at in map(known.line, known.read)
    } <= visited
