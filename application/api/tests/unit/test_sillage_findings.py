# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the vulnerabilities of a version."""

from datetime import UTC, datetime, timedelta
from typing import Any

from vps_api.sillage.findings import Affected, Choice, Found, Known, find, merge

DAY = datetime(2026, 12, 24, tzinfo=UTC)
LODASH = Affected(1, "npm", "lodash", "4.17.15")


def known(identifier: str, *aliases: str, **more: Any) -> Known:
    values: dict[str, Any] = {
        "source": "source of " + identifier,
        "licence": "CC-BY-4.0",
        "summary": "",
        "severity": "unknown",
        "severity_origin": "",
        "score": None,
        "vector": "",
        "published": None,
        "fixed": {},
        "previous_severity": None,
        "severity_changed_at": None,
    }
    return Known(identifier, aliases, **{**values, **more})


def choice(number: int, name: str, status: str = "investigating") -> Choice:
    return Choice(number, name, status, "", "", "", "", DAY)


def test_the_names_of_a_vulnerability_are_one() -> None:
    merged = merge(
        [
            known("GHSA-b", "CVE-1", severity="high", severity_origin="source"),
            known("PYSEC-1", "CVE-1", summary="text", published=DAY),
            known("PYSEC-1", "CVE-1", severity="critical", severity_origin="cvss"),
            known("GHSA-a"),
        ]
    )

    vulnerability = merged["PYSEC-1"]
    assert vulnerability is merged["GHSA-b"]
    assert vulnerability.key == "CVE-1"
    assert vulnerability.identifiers == ["GHSA-b", "PYSEC-1", "CVE-1"]
    # The word of a source comes before a computed one, even a worse one.
    assert vulnerability.severity == "high"
    assert vulnerability.told.summary == "text"
    assert vulnerability.published == DAY
    assert merged["GHSA-a"].key == "GHSA-a"


def test_advisories_that_share_no_alias_directly_are_joined() -> None:
    merged = merge([known("A-1", "B-1"), known("B-1", "C-1"), known("C-1", "D-1")])

    assert len({id(one) for one in merged.values()}) == 1


def test_a_vulnerability_is_one_line_with_its_components() -> None:
    other = Affected(2, "npm", "lodash-es", "4.17.15")
    merged = merge([known("GHSA-1", "CVE-1"), known("OSV-1", "CVE-1"), known("GHSA-2")])

    findings = find(
        [
            Found(other, "GHSA-1", DAY),
            Found(LODASH, "GHSA-1", DAY + timedelta(days=1)),
            Found(LODASH, "OSV-1", DAY + timedelta(days=2)),
            Found(LODASH, "GHSA-2", DAY, gone_at=DAY),
        ],
        merged,
        [],
    )

    first, second = findings
    assert first.vulnerability.key == "CVE-1"
    assert first.components == [LODASH, other]
    assert first.found_at == DAY
    assert first.is_open
    assert second.gone_at == DAY
    assert not second.is_open


def test_the_worst_vulnerabilities_come_first() -> None:
    advisories = [
        known("A-1", severity="low"),
        known("B-1", severity="critical", score=9.1),
        known("C-1", severity="critical", score=9.8),
        known("D-1"),
    ]

    findings = find(
        [Found(LODASH, one.id, DAY) for one in advisories], merge(advisories), []
    )

    assert [one.vulnerability.key for one in findings] == ["C-1", "B-1", "A-1", "D-1"]


def test_a_decision_follows_a_vulnerability_that_gets_a_cve() -> None:
    found = [Found(LODASH, "GHSA-1", DAY)]
    choices = [choice(1, "GHSA-1"), choice(3, "CVE-1", "fixed"), choice(2, "CVE-2")]

    (before,) = find(found, merge([known("GHSA-1")]), choices)
    (after,) = find(found, merge([known("GHSA-1", "CVE-1")]), choices)

    assert (before.vulnerability.key, before.status) == ("GHSA-1", "investigating")
    assert before.is_open
    assert (after.vulnerability.key, after.status) == ("CVE-1", "fixed")
    assert [one.id for one in after.history] == [3, 1]
    assert not after.is_open


def test_the_fixes_are_the_ones_of_the_component() -> None:
    advisories = [
        known("A-1", "B-1", fixed={"npm/lodash": ["4.17.19"], "npm/other": ["9"]}),
        known("B-1", fixed={"npm/lodash": ["4.17.19", "4.17.20"]}),
    ]

    (finding,) = find([Found(LODASH, "A-1", DAY)], merge(advisories), [])

    assert finding.fixes(LODASH) == ["4.17.19", "4.17.20"]
