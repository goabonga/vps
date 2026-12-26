# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris

import copy

import pytest
import soa


@pytest.fixture
def statement() -> dict:
    return copy.deepcopy(soa.load())


def control(statement: dict, state: str) -> dict:
    return next(item for item in statement["controls"] if item["state"] == state)


def test_the_statement_has_the_93_controls_and_true_proofs(statement):
    assert len(soa.EXPECTED) == 93
    assert soa.check(statement) == []


def test_a_missing_or_doubled_control_is_refused(statement):
    first = statement["controls"].pop(0)
    assert soa.check(statement) == [f"{first['id']}: missing"]
    statement["controls"] += [first, first]
    assert soa.check(statement) == [f"{first['id']}: twice"]


def test_in_place_needs_a_proof(statement):
    control(statement, "in place")["proofs"] = []
    assert len(soa.check(statement)) == 1


@pytest.mark.parametrize(
    "proof", [{"path": "no/such/file"}, {"path": "README.md", "contains": "never written there"}]
)
def test_a_false_proof_is_refused(statement, proof):
    control(statement, "in place")["proofs"].append(proof)
    assert len(soa.check(statement)) == 1


def test_a_gap_must_be_said_and_an_exclusion_must_agree(statement):
    del control(statement, "partial")["gap"]
    control(statement, "not applicable")["applicable"] = True
    assert len(soa.check(statement)) == 2


def test_a_commit_that_the_clone_does_not_hold_is_refused(statement):
    statement["code"]["commit"] = "0" * 40
    assert "needs the whole history" in soa.check(statement)[0]
