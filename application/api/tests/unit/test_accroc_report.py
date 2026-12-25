# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What the team reads: the sentences, their order, and the example."""

import re
from pathlib import Path
from typing import Any

import pytest

from vps_api.accroc import compare, demo, reading, report, words
from vps_api.accroc.compare import Change, Use
from vps_api.accroc.schema import READ, SENT, Document


def example() -> dict[str, Any]:
    return report.compare(*demo.descriptions(), demo.USES)


def sentences(found: dict[str, Any], level: str) -> list[str]:
    return [item["sentence"] for item in found[level]]


def test_the_example_says_what_it_should() -> None:
    found = example()

    assert found["verdict"] == "breaks"
    assert sentences(found, "breaks") == [
        "`parcel.weight_unit` is new and required in your requests.",
        "The field `recipient.name` is no longer in the answer.",
        "`delivered_at` may now be null.",
    ]
    assert sentences(found, "check") == [
        "`status` may also be held_at_customs.",
        "Without `limit`, the API will use 25 instead of 100.",
    ]
    assert found["breaks"][1]["advice"] == (
        "A new field looks like it: `full_name`. To be confirmed."
    )
    assert found["others"] == {
        "added": ["POST /returns/requests", "POST /labels/batch"],
        "removed": ["POST /returns"],
        "changed": [
            "GET /pickup-points",
            "GET /pickup-points/{id}",
            "GET /invoices",
            "GET /invoices/{id}",
        ],
    }


def test_a_change_of_a_shared_schema_is_said_once() -> None:
    status = example()["check"][0]

    assert [(one["operation"], one["field"]) for one in status["where"]] == [
        ("GET /shipments/{id}", "status"),
        ("GET /shipments", "data[].status"),
    ]
    assert (status["before"], status["after"]) == (
        "created, in_transit, delivered, lost",
        "created, in_transit, held_at_customs, delivered, lost",
    )


def test_a_value_that_is_not_sent_is_ignored_with_its_reason() -> None:
    (service,) = (
        item
        for item in example()["ignored"]
        if item["sentence"].startswith("`service`")
    )

    assert service["sentence"] == "`service`: the value eco is no longer accepted."
    assert service["reason"] == "you do not send the removed values"


def test_the_same_description_changes_nothing() -> None:
    before, _ = demo.descriptions()

    found = report.compare(before, Document(before.tree), demo.USES)

    assert found["verdict"] == "same"
    assert not (found["breaks"] or found["check"] or found["ignored"])


def test_the_text_of_a_pipeline() -> None:
    text = report.as_text(example(), "Zéphyrine")

    assert text.startswith("Zéphyrine, 4.2 -> 4.3\n\nBREAKS FOR YOU (3)\n- `parcel")
    assert "    GET /shipments/{id} delivered_at\n" in text
    assert text.endswith("7 operations that you do not use.\n")


def test_the_address_of_the_api_counts() -> None:
    before, _ = demo.descriptions()
    moved = Document({**before.tree, "servers": [{"url": "https://new.example"}]})
    more = Document(
        {
            **before.tree,
            "servers": [*before.tree["servers"], {"url": "https://new.example"}],
        }
    )

    assert sentences(report.compare(before, moved, demo.USES), "breaks") == [
        "The address of the API changes."
    ]
    assert report.compare(before, more, demo.USES)["breaks"] == []


def test_an_unused_operation_changes_with_the_schemas_it_refers_to() -> None:
    def tree(kind: str) -> Document:
        schemas = {
            "A": {"properties": {"b": {"$ref": "#/components/schemas/B"}}},
            "B": {"type": kind, "items": {"$ref": "#/components/schemas/A"}},
        }
        content = {"application/json": {"schema": {"$ref": "#/components/schemas/A"}}}
        operation = {"responses": {"200": {"content": content}}}
        paths = {"/a": {"get": operation}, "/b": {"get": {"responses": {}}}}
        return Document({"paths": paths, "components": {"schemas": schemas}})

    found = report.compare(tree("array"), tree("object"), [])

    assert found["others"]["changed"] == ["GET /a"]
    assert found["verdict"] == "quiet"


@pytest.mark.parametrize(
    ("address", "written"),
    [
        ("200/data/*/name", "data[].name"),
        ("200/*/id", "[].id"),
        ("body", "body"),
        ("query/a~1b", "a/b"),
        ("body/~2/c~0d", "*.c~d"),
    ],
)
def test_a_field_is_written_as_developers_do(address: str, written: str) -> None:
    assert words.field(address) == written


def codes() -> list[str]:
    source = Path(compare.__file__).read_text()
    source += Path(report.__file__).read_text()
    found = set(re.findall(r'Change\(\s*"(\w+)"', source))
    return sorted(found | {"required_added", "added", "hidden", "enum_open"})


@pytest.mark.parametrize("direction", [SENT, READ])
@pytest.mark.parametrize("code", codes())
def test_every_change_has_a_sentence(code: str, direction: str) -> None:
    kind = {"types": ["string"], "null": False, "format": ""}
    given: dict[str, tuple[Any, Any]] = {
        "type": (kind, kind),
        "enum": (["a"], ["b"]),
        "form": (["a"], ["b"]),
        "server": (["a"], ["b"]),
        "access": (["a"], []),
        "access_added": (None, ["a"]),
    }
    before, after = given.get(code, (None, None))
    hint = "maxLength" if code == "bound" else ""
    change = Change(code, "breaks", direction, "body/x", before, after, hint)

    said = words.sentence(change)
    assert said.endswith(".")
    assert said != code
    assert words.advice(change).endswith(".")


def test_every_refusal_has_a_sentence() -> None:
    source = Path(reading.__file__).read_text()

    assert set(re.findall(r'ReadingError\("(\w+)"', source)) == set(words.REFUSALS)
    for code in words.REFUSALS:
        assert words.refusal(code, "").endswith(".")


def test_a_report_stays_small() -> None:
    names = [f"n{i}" for i in range(3000)]

    def tree(kind: str) -> Document:
        properties = {name: {"type": kind} for name in names}
        content = {"application/json": {"schema": {"properties": properties}}}
        return Document(
            {"paths": {"/a": {"get": {"responses": {"200": {"content": content}}}}}}
        )

    use = Use("get", "/a", reads=frozenset(f"200/{name}" for name in names[:400]))
    found = report.compare(tree("string"), tree("integer"), [use])

    assert found["counts"]["breaks"] == 400
    assert len(found["breaks"]) == report.MAX_ITEMS
    assert len(found["ignored"]) == report.MAX_IGNORED
    assert found["partial"]
