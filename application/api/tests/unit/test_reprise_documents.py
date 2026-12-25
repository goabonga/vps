# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests: what is read in the files of the tools, and what is refused."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from vps_api.reprise import documents
from vps_api.reprise.documents import DocumentError, Hit, page_path, read, redact

NOW = datetime(2026, 12, 24, tzinfo=UTC)

AXE: dict[str, Any] = {
    "testEngine": {"name": "axe-core", "version": "4.14.0"},
    "timestamp": "2026-12-01T09:30:00.000Z",
    "url": "https://shop.example/contact?utm_source=letter",
    "violations": [
        {
            "id": "label",
            "impact": "critical",
            "tags": ["cat.forms", "wcag2a", "wcag412", "RGAAv4", "RGAA-11.1.1"],
            "help": "Form elements must have labels",
            "nodes": [{"html": '<input name="tel">', "target": ["form > input"]}],
        }
    ],
    "incomplete": [
        {
            "id": "color-contrast",
            "impact": "serious",
            "tags": ["wcag143", "RGAA-3.2.1"],
            "help": "Contrast",
            "nodes": [{"html": "<p>a</p>", "target": ["#frame", [".host", "p"]]}],
        }
    ],
    "passes": [{"id": "html-has-lang", "tags": ["RGAA-8.3.1"], "nodes": []}],
    "inapplicable": [{"id": "video-caption", "tags": ["RGAA-4.1.1"]}],
}

LIGHTHOUSE = {
    "lighthouseVersion": "13.5.0",
    "fetchTime": "2026-12-02T09:30:00.000Z",
    "finalDisplayedUrl": "https://shop.example/",
    "categories": {
        "accessibility": {
            "auditRefs": [{"id": "label"}, {"id": "image-alt"}, {"id": "tabindex"}]
        }
    },
    "audits": {
        "label": {
            "title": "Form elements do not have associated labels",
            "score": 0,
            "scoreDisplayMode": "binary",
            "details": {
                "debugData": {"impact": "critical", "tags": ["wcag412"]},
                "items": [
                    {
                        "node": {
                            "selector": "body > form > input",
                            "snippet": '<input name="tel">',
                            "nodeLabel": "Phone",
                        }
                    }
                ],
            },
        },
        "image-alt": {"score": 1, "scoreDisplayMode": "binary"},
        "tabindex": {"score": None, "scoreDisplayMode": "notApplicable"},
    },
}

ISSUE = {
    "code": "WCAG2AA.Principle1.Guideline1_4.1_4_3.G18.Fail",
    "type": "error",
    "message": "This element has insufficient contrast",
    "context": '<a class="more" href="/a">Read</a>',
    "selector": "main > a",
    "runner": "htmlcs",
}


def survey(document: object, page: str = "") -> documents.Survey:
    return read(json.dumps(document).encode(), NOW, page)


def refused(document: object, page: str = "") -> str:
    with pytest.raises(DocumentError) as error:
        survey(document, page)
    return error.value.code


def test_a_tool_that_speaks_french_is_read_the_same() -> None:
    (label,) = AXE["violations"]
    french = "Les champs de formulaire doivent avoir une étiquette"
    found = survey({**AXE, "violations": [{**label, "help": french}]})

    (hit, _) = found.pages["/contact"].hits
    assert hit.rule == "axe:label"
    assert found.rules["axe:label"].title == french


def test_axe_says_what_it_refuses_doubts_accepts_and_did_not_find() -> None:
    found = survey(AXE)

    page = found.pages["/contact"]
    assert [(hit.rule, hit.doubt) for hit in page.hits] == [
        ("axe:label", False),
        ("axe:color-contrast", True),
    ]
    assert page.hits[1].element.selector == "#frame >>> .host >>> p"
    assert page.judged == {"axe:label", "axe:color-contrast", "axe:html-has-lang"}
    assert page.nothing == {"axe:video-caption"}
    assert found.tools == {"axe-core 4.14.0"}
    assert found.taken_at == datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
    assert found.rules["axe:label"].wcag == ("4.1.2",)
    assert found.rules["axe:label"].rgaa == ("11.1",)
    assert found.criteria == {"11.1", "3.2", "8.3", "4.1"}


def test_lighthouse_names_the_rules_of_axe() -> None:
    page = survey(LIGHTHOUSE).pages["/"]

    assert [hit.rule for hit in page.hits] == ["axe:label"]
    assert page.hits[0].element.label == "Phone"
    assert page.looked("axe:image-alt")
    assert page.nothing == {"axe:tabindex"}
    assert not page.looked("axe:color-contrast")


def test_pa11y_does_not_say_its_page() -> None:
    notice = {**ISSUE, "type": "notice"}

    assert refused([ISSUE]) == "page_missing"
    found = survey([ISSUE, notice], "/blog/")
    assert [hit.rule for hit in found.pages["/blog"].hits] == [
        f"htmlcs:{ISSUE['code']}"
    ]
    assert found.rules[f"htmlcs:{ISSUE['code']}"].wcag == ("1.4.3",)


def test_pa11y_without_any_issue_looked_at_the_page() -> None:
    page = survey([], "/").pages["/"]

    assert page.hits == []
    assert page.looked("htmlcs:WCAG2AA.Principle1.Guideline1_1.1_1_1.H37")
    assert not page.looked("axe:image-alt")


def test_pa11y_ci_leaves_out_a_page_that_did_not_load() -> None:
    results = {
        "https://shop.example/": [ISSUE],
        "https://shop.example/clean": [],
        "https://shop.example/broken": [{"message": "net::ERR_CONNECTION_REFUSED"}],
    }

    found = survey({"total": 3, "passes": 1, "errors": 2, "results": results})

    assert set(found.pages) == {"/", "/clean"}


def test_several_files_make_one_report() -> None:
    found = survey([AXE, LIGHTHOUSE])

    assert set(found.pages) == {"/", "/contact"}
    assert found.tools == {"axe-core 4.14.0", "Lighthouse 13.5.0"}
    assert found.taken_at and found.taken_at.day == 2


@pytest.mark.parametrize(
    ("address", "path"),
    [
        ("https://shop.example", "/"),
        ("http://127.0.0.1:3000/a/b/?utm_source=x&page=2&token=secret", "/a/b?page=2"),
        ("https://shop.example/blog/index.html", "/blog"),
        ("https://shop.example/#/basket?session=1", "/#/basket"),
        ("https://shop.example/#content", "/"),
        ("contact", "/contact"),
        ("https://shop.example/u/ines@mail.example", "/u/…"),
        ("javascript:alert(1)", ""),
        ("https://[broken", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_a_page_is_known_by_its_path(address: object, path: str) -> None:
    """The test site and the real one have the same pages, and no visitor is kept."""
    assert page_path(address) == path


def test_what_may_be_personal_is_not_kept() -> None:
    snippet = (
        '<input name="mail" value="Ines Moreau" data-csrf-token="a1b2"> '
        '<a href="/u?token=s3cret">ines@mail.example, 06 12 34 56 78</a>'
    )

    text = redact(snippet)

    for secret in ("Ines", "a1b2", "s3cret", "mail.example", "12 34"):
        assert secret not in text
    assert 'name="mail"' in text


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b"", "not_json"),
        (b"\xff\xfe", "not_json"),
        (b"[" * 200_000, "not_json"),
        (b"1" * 5000, "not_json"),
        (b"null", "unknown_format"),
        (b'{"a": 1}', "unknown_format"),
        (b"[[[]]]", "unknown_format"),
        (b"[1, 2]", "unknown_format"),
        (b'{"violations": []}', "page_missing"),
        (b'{"lighthouseVersion": 1, "requestedUrl": "http://a/"}', "no_accessibility"),
        (b'{"total": 0, "results": {}}', "no_page"),
    ],
)
def test_what_is_not_a_report_is_refused(content: bytes, code: str) -> None:
    with pytest.raises(DocumentError) as error:
        read(content, NOW)
    assert error.value.code == code


def test_a_report_full_of_anything_is_read_without_an_error() -> None:
    junk: list[Any] = [None, 1, "x", [], {}, {"id": 3}, {"id": "a b"}, {"id": "ok"}]
    node: list[Any] = [None, {"html": 3, "target": {"a": 1}}, {"target": [[1], None]}]

    found = survey(
        {
            "url": "http://a/",
            "testEngine": [],
            "timestamp": "32",
            "violations": [*junk, {"id": "x", "tags": "wcag", "nodes": node}],
            "incomplete": "no",
            "passes": {"a": 1},
        }
    )

    assert [hit.element.selector for hit in found.pages["/"].hits] == ["", ""]


def test_text_that_postgresql_refuses_is_cleaned() -> None:
    node = {"html": "<p>\x00\ud800</p>", "target": ["p\x00"]}
    found = survey({"url": "/", "violations": [{"id": "x", "nodes": [node]}]})

    assert found.pages["/"].hits == [Hit("axe:x", documents.Element("p", "<p>?</p>"))]


def test_there_is_a_limit_to_what_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents, "MAX_PAGES", 1)
    assert refused([AXE, LIGHTHOUSE]) == "too_many_pages"
    monkeypatch.setattr(documents, "MAX_NODES", 1)
    assert refused(AXE) == "too_many_nodes"
    assert refused({**AXE, "timestamp": "2027-12-01T09:30:00Z"}) == "in_the_future"
