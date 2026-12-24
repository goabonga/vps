# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

"""The registers of the ISMS name each other: every name must exist."""

import documents
import pytest
import soa
from ruamel.yaml import YAML


def load(name: str) -> dict:
    return YAML(typ="safe").load((documents.HOME / "data" / f"{name}.yaml").read_text())


def names(items: list[dict]) -> set[str]:
    found = [item["id"] for item in items]
    assert len(found) == len(set(found))
    return set(found)


def test_the_assets_are_noted_from_1_to_4():
    assets = load("assets")["assets"]
    assert names(assets)
    assert all(item[need] in range(1, 5) for item in assets for need in "cid")


@pytest.mark.parametrize("risk", load("risks")["risks"], ids=lambda risk: risk["id"])
def test_a_risk_names_what_exists_and_does_not_grow(risk):
    data = load("risks")
    assert set(risk["assets"]) <= names(load("assets")["assets"])
    assert set(risk["actions"]) <= names(data["actions"])
    assert set(risk["controls"]) <= set(soa.EXPECTED)
    assert risk["likelihood"] in range(1, 5)
    assert risk["impact"] in range(1, 5)
    assert risk["residual"]["likelihood"] <= risk["likelihood"]
    assert risk["residual"]["impact"] <= risk["impact"]


def test_every_action_serves_a_risk_or_a_nonconformity():
    used = {name for risk in load("risks")["risks"] for name in risk["actions"]}
    used |= {
        name for item in load("nonconformities")["nonconformities"] for name in item["actions"]
    }
    assert names(load("risks")["actions"]) == used


def test_a_nonconformity_names_what_exists_and_closes_with_a_proof():
    register = load("nonconformities")["nonconformities"]
    assert names(register)
    for item in register:
        assert set(item["actions"]) <= names(load("risks")["actions"]), item["id"]
        assert item["severity"] in ("major", "minor", "observation"), item["id"]
        assert item["status"] != "closed" or item.get("evidence"), item["id"]


def test_every_indicator_serves_an_objective():
    data = load("objectives")
    assert names(data["indicators"])
    assert {item["objective"] for item in data["indicators"]} == names(data["objectives"])
