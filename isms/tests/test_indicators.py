# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

import subprocess

import indicators
import pytest
from ruamel.yaml import YAML


def runs(*conclusions: str | None) -> list[dict]:
    return [{"conclusion": conclusion} for conclusion in conclusions]


def test_a_cancelled_run_is_not_counted():
    found = runs("success", "success", "cancelled", None, "failure", "success")
    assert indicators.succeeded(found) == "75% (3 of 4)"
    assert indicators.succeeded(runs("cancelled")) == "no data"


def test_an_action_or_an_image_without_a_digest_counts_against(monkeypatch):
    commit = "a" * 40
    text = f"- uses: x/y@{commit} # v1\n- uses: x/z@v1\n- uses: ./.github/actions/local\n"
    monkeypatch.setattr(indicators, "files", lambda *_: [text])
    assert indicators.pinned_actions({}) == "50% (1 of 2)"
    text = "image: ghcr.io/x/y:1@sha256:abc\nimage: docker.io/x/z:1\n"
    monkeypatch.setattr(indicators, "files", lambda *_: [text])
    assert indicators.pinned_images({}) == "50% (1 of 2)"


@pytest.mark.parametrize(("status", "error", "expected"), [(0, "", "4 of 4"), (1, "gh: Not Found (HTTP 404)", "3 of 4")])
def test_the_alerts_of_dependabot_are_counted_and_not_its_updates(monkeypatch, status, error, expected):
    settings = {
        "secret_scanning": {"status": "enabled"},
        "secret_scanning_push_protection": {"status": "enabled"},
        "dependabot_security_updates": {"status": "disabled"},
    }
    monkeypatch.setattr(indicators, "api", lambda _: {"security_and_analysis": settings, "enabled": True})
    done = subprocess.CompletedProcess([], status, "", error)
    monkeypatch.setattr(indicators.subprocess, "run", lambda *_, **__: done)
    assert indicators.github_protections() == expected


def test_an_answer_that_says_nothing_of_the_alerts_is_an_error(monkeypatch):
    done = subprocess.CompletedProcess([], 1, "", "gh: Forbidden (HTTP 403)")
    monkeypatch.setattr(indicators.subprocess, "run", lambda *_, **__: done)
    with pytest.raises(SystemExit, match="403"):
        indicators.vulnerability_alerts()


def test_every_measure_of_an_indicator_was_recorded():
    data = YAML(typ="safe").load((indicators.DATA / "objectives.yaml").read_text())
    asked = {item["measure"] for item in data["indicators"]} - {None}
    for measure in YAML(typ="safe").load(indicators.RECORD.read_text())["measures"]:
        assert asked == set(measure["values"])
