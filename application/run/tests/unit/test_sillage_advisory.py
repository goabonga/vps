# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what is kept of an advisory: its severity, its source, its fixes."""

from datetime import UTC, datetime
from typing import Any

import pytest

from vps_run.sillage.advisory import Advisory, Source, package_key, read_advisory
from vps_run.sillage.cvss import base_score, rating

LOG4SHELL = "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H"


def read(**record: Any) -> Advisory:
    advisory = read_advisory({"id": "GHSA-1", **record})
    assert advisory
    return advisory


@pytest.mark.parametrize(
    ("vector", "score", "word"),
    [
        (LOG4SHELL, 10.0, "critical"),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8, "critical"),
        ("CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N", 7.5, "high"),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N", 6.1, "medium"),
        ("CVSS:3.0/AV:N/AC:L/PR:L/UI:N/S:C/C:L/I:L/A:N", 6.4, "medium"),
        ("CVSS:3.0/AV:N/AC:H/PR:N/UI:R/S:U/C:L/I:N/A:N", 3.1, "low"),
        ("CVSS:3.1/AV:P/AC:H/PR:H/UI:R/S:U/C:N/I:N/A:N", 0.0, "none"),
        ("CVSS:3.1/AV:N/AC:L/PR:H/UI:N/S:U/C:L/I:L/A:L/E:P", 4.7, "medium"),
    ],
)
def test_the_score_of_a_vector(vector: str, score: float, word: str) -> None:
    assert base_score(vector) == score
    assert rating(score) == word


@pytest.mark.parametrize(
    "vector",
    ["", "7.5", "CVSS:3.1/AV:N", "CVSS:3.1/" + "AV:X/" * 9, "CVSS:4.0/AV:N/AC:L"],
)
def test_another_vector_has_no_score(vector: str) -> None:
    assert base_score(vector) is None


def test_the_word_of_the_source_comes_first() -> None:
    advisory = read(
        severity=[{"type": "CVSS_V3", "score": LOG4SHELL}],
        database_specific={"severity": "MODERATE"},
    )

    assert (advisory.severity, advisory.severity_origin) == ("medium", "source")
    assert (advisory.score, advisory.vector) == (10.0, LOG4SHELL)


def test_a_vector_gives_the_severity_when_the_source_says_nothing() -> None:
    severity = [{"type": "CVSS_V4", "score": "CVSS:4.0/AV:N"}, {"score": LOG4SHELL}]

    advisory = read(severity=severity)

    assert (advisory.severity, advisory.severity_origin) == ("critical", "cvss")


@pytest.mark.parametrize("severity", [None, 3, [{"score": 9}], [{"score": "high"}]])
def test_a_severity_is_never_invented(severity: Any) -> None:
    advisory = read(severity=severity, database_specific={"severity": "terrible"})

    assert (advisory.severity, advisory.severity_origin) == ("unknown", "")
    assert advisory.score is None


def test_a_malicious_package_is_critical() -> None:
    advisory = read(id="MAL-2024-1")

    assert (advisory.severity, advisory.severity_origin) == ("critical", "malicious")


def test_the_source_and_its_licence_are_kept() -> None:
    advisory = read(
        id="RUSTSEC-2020-0071", summary=" Two\nlines ", aliases=["CVE-1", 3]
    )

    assert advisory.source == Source("Rust Advisory Database", "CC0-1.0")
    assert advisory.summary == "Two lines"
    assert advisory.aliases == ["CVE-1"]


def test_a_text_without_a_known_licence_is_not_kept() -> None:
    advisory = read(id="CGA-1", summary="all rights reserved")

    assert advisory.source == Source("OSV.dev", "")
    assert advisory.summary == ""


def test_a_long_text_is_cut() -> None:
    assert len(read(details="word " * 1000).summary) == 300


def test_the_fixes_are_kept_by_package() -> None:
    events = [{"introduced": "0"}, {"fixed": "1.2"}, {"fixed": "1.2"}]
    package = {"ecosystem": "PyPI", "name": "Flask_Login"}
    commits = {"type": "GIT", "events": [{"fixed": "c0ffee"}]}
    advisory = read(
        published="2021-12-10T00:40:56Z",
        affected=[
            {"package": package, "ranges": [{"type": "ECOSYSTEM", "events": events}]},
            {"package": package, "ranges": [commits]},
            {"package": {"ecosystem": "Debian:12", "name": "x"}, "ranges": [{}]},
            {"package": None},
        ],
    )

    assert advisory.fixed == {package_key("pypi", "flask.login"): ["1.2"]}
    assert advisory.published == datetime(2021, 12, 10, 0, 40, 56, tzinfo=UTC)


@pytest.mark.parametrize("identifier", [None, "", "a/b", "x" * 200])
def test_a_record_without_identifier_is_ignored(identifier: Any) -> None:
    assert read_advisory({"id": identifier}) is None
