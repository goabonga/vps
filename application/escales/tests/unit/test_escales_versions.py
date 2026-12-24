# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>

import pytest

from vps_escales.versions import Tag, Version, read_tag


@pytest.mark.parametrize(
    ("older", "newer"),
    [("9.9", "9.10"), ("1.137.3", "2.0"), ("2025.12.6", "2026.2.0"), ("18", "18.0.1")],
)
def test_the_numbers_are_compared_and_not_the_text(older: str, newer: str) -> None:
    assert Version.parse(older) < Version.parse(newer)


def test_a_missing_number_is_a_zero() -> None:
    assert Version.parse("3") == Version.parse("3.0.0")
    assert len({Version.parse("3"), Version.parse("3.0.0")}) == 1


@pytest.mark.parametrize(
    "text", ["", "v1", "1.", "1.x", "latest", "1.2.3.4.5", "9" * 99]
)
def test_what_is_not_a_version_is_refused(text: str) -> None:
    with pytest.raises(ValueError, match="not a version"):
        Version.parse(text)


@pytest.mark.parametrize(
    ("text", "version", "suffix"),
    [
        ("v4.0.1", "4.0.1", ""),
        ("29.0.4-fpm-alpine", "29.0.4", "-fpm-alpine"),
        ("17.3.1-ce.0", "17.3.1", "-ce.0"),
        ("16", "16", ""),
        ("2025.10", "2025.10", ""),
    ],
)
def test_the_version_of_a_tag(text: str, version: str, suffix: str) -> None:
    tag = read_tag(text)

    assert tag.version == Version.parse(version)
    assert tag.suffix == suffix
    assert not tag.prerelease


@pytest.mark.parametrize(
    "text", ["latest", "release", "stable-fpm", "main", "sha-1f2e"]
)
def test_a_tag_that_moves_has_no_version(text: str) -> None:
    assert read_tag(text) == Tag(text)


@pytest.mark.parametrize(
    "text", ["v4.0.0-rc.1", "3.0.0-beta1", "5.0.0-alpha.2", "19beta1"]
)
def test_a_trial_version_is_not_taken_for_a_release(text: str) -> None:
    tag = read_tag(text)

    assert tag.version is None or tag.prerelease


def test_alpine_is_not_alpha() -> None:
    assert not read_tag("16-alpine").prerelease


@pytest.mark.parametrize(
    ("text", "to", "expected"),
    [
        ("v1.120.1", "4.0.1", "v4.0.1"),
        ("31.0.2-apache", "32.0.15", "32.0.15-apache"),
        ("17.3.1-ce.0", "17.5.5", "17.5.5-ce.0"),
        ("16-alpine", "18.7", "18-alpine"),
        ("2.10", "3.6.3", "3.6"),
        ("latest", "4.0.1", None),
        ("v4.0.0-rc.1", "4.0.1", None),
        # Three numbers were asked for, and only two are known.
        ("14.1.2", "19.0", None),
    ],
)
def test_the_new_tag_is_like_the_old_one(
    text: str, to: str, expected: str | None
) -> None:
    assert read_tag(text).moved_to(Version.parse(to)) == expected


def test_a_tag_that_says_more_than_a_version_is_not_rewritten() -> None:
    tag = read_tag("14-vectorchord0.4.3", r"(?P<version>\d+)-vectorchord.*")

    assert tag.version == Version.parse("14")
    assert tag.moved_to(Version.parse("19")) is None
