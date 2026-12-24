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
