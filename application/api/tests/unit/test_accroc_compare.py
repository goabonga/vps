# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The comparison, case by case: what breaks a client that uses a field, and what does not.

A request and an answer go in opposite directions, so most cases are read both ways.
"""

from typing import Any

import pytest

from vps_api.accroc.compare import Change, Comparer, Use
from vps_api.accroc.schema import READ, SENT, Document

TEXT = {"type": "string"}
NUMBER = {"type": "number"}
WHOLE = {"type": "integer"}


def described(operation: dict[str, Any], **more: Any) -> Document:
    tree = {"openapi": "3.1.0", "paths": {"/things": {"post": operation}}, **more}
    return Document(tree)


def thing(schema: Any, required: bool = True) -> dict[str, Any]:
    """An object with one field, `x`, of this schema."""
    needed = ["x"] if required else []
    return {"type": "object", "properties": {"x": schema}, "required": needed}


def body(schema: Any) -> dict[str, Any]:
    return {"content": {"application/json": {"schema": schema}}}


def operation(sent: Any = None, read: Any = None) -> dict[str, Any]:
    made: dict[str, Any] = {"responses": {"200": body(read) if read else {}}}
    if sent:
        made["requestBody"] = {"required": True, **body(sent)}
    return made


def compare(old: Document, new: Document, use: Use) -> list[Change]:
    return Comparer(old, new).operation(use)


def one_way(
    direction: str, old: Any, new: Any, use: Use | None = None, **more: Any
) -> dict[str, str]:
    """The code and the level of each change of an object that travels in one direction."""
    sent = direction == SENT
    default = (
        Use("post", "/things", sends=frozenset({"body/x"}))
        if sent
        else Use("post", "/things", reads=frozenset({"200/x"}))
    )
    documents = [
        described(operation(sent=one) if sent else operation(read=one), **more)
        for one in (old, new)
    ]
    changes = compare(documents[0], documents[1], use or default)
    return {one.code: one.level for one in changes}


def enum(*values: Any) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


# The schema of the used field before and after, then what happens when the team sends it and
# when it reads it. Nothing: the change is only listed among the ignored ones.
SCHEMAS: list[tuple[str, Any, Any, str, str]] = [
    ("nothing", TEXT, TEXT, "", ""),
    ("another type", TEXT, WHOLE, "type breaks", "type breaks"),
    ("a list instead of one", TEXT, {"type": "array"}, "type breaks", "type breaks"),
    ("a number loses its decimals", NUMBER, WHOLE, "type breaks", ""),
    ("a whole number gets decimals", WHOLE, NUMBER, "", "type breaks"),
    ("one more type", TEXT, {"type": ["string", "integer"]}, "", "type breaks"),
    ("one type less", {"type": ["string", "integer"]}, TEXT, "type breaks", ""),
    ("the type is not said any more", TEXT, {}, "", "type check"),
    ("the type is said at last", {}, TEXT, "type check", ""),
    ("null appears", TEXT, {"type": ["string", "null"]}, "", "null breaks"),
    ("null disappears", {"type": ["string", "null"]}, TEXT, "null check", ""),
    ("a value less", enum("a", "b"), enum("a"), "enum breaks", ""),
    ("a value more", enum("a"), enum("a", "b"), "", "enum check"),
    ("other values", enum("a"), enum("b"), "enum breaks", "enum check"),
    ("a list of values appears", TEXT, enum("a"), "enum_closed check", ""),
    ("a list of values disappears", enum("a"), TEXT, "", "enum_open check"),
    (
        "one constant for another",
        {"const": "a"},
        {"const": "b"},
        "enum breaks",
        "enum check",
    ),
    (
        "a format for another",
        {"type": "string", "format": "date-time"},
        {"type": "string", "format": "date"},
        "format breaks",
        "format breaks",
    ),
    (
        "a longer integer",
        {"type": "integer", "format": "int32"},
        {"type": "integer", "format": "int64"},
        "",
        "format check",
    ),
    (
        "a shorter integer",
        {"type": "integer", "format": "int64"},
        {"type": "integer", "format": "int32"},
        "format check",
        "",
    ),
    (
        "a format appears",
        TEXT,
        {"type": "string", "format": "uuid"},
        "format check",
        "",
    ),
    (
        "a format disappears",
        {"type": "string", "format": "uuid"},
        TEXT,
        "",
        "format check",
    ),
    (
        "a shorter text",
        {"type": "string", "maxLength": 80},
        {"type": "string", "maxLength": 40},
        "bound check",
        "",
    ),
    (
        "a longer text",
        {"type": "string", "maxLength": 40},
        {"type": "string", "maxLength": 80},
        "",
        "bound check",
    ),
    ("a limit appears", WHOLE, {"type": "integer", "maximum": 9}, "bound check", ""),
    (
        "a higher minimum",
        {"type": "integer", "minimum": 1},
        {"type": "integer", "minimum": 5},
        "bound check",
        "",
    ),
    (
        "a lower minimum",
        {"type": "integer", "minimum": 5},
        {"type": "integer", "minimum": 1},
        "",
        "bound check",
    ),
    (
        "a pattern for another",
        {"type": "string", "pattern": "^a"},
        {"type": "string", "pattern": "^b"},
        "pattern check",
        "pattern check",
    ),
    (
        "a pattern appears",
        TEXT,
        {"type": "string", "pattern": "a"},
        "pattern check",
        "",
    ),
    (
        "one more form",
        {"oneOf": [{"title": "Card", **thing(TEXT)}, {"title": "Cash", **thing(TEXT)}]},
        {
            "oneOf": [
                {"title": "Card", **thing(TEXT)},
                {"title": "Cash", **thing(TEXT)},
                {"title": "Coin", **thing(TEXT)},
            ]
        },
        "",
        "form check",
    ),
    (
        "announced as gone soon",
        TEXT,
        {"type": "string", "deprecated": True},
        "deprecated check",
        "deprecated check",
    ),
    (
        "the same thing, written another way",
        {"allOf": [{"type": "string"}, {"maxLength": 5}]},
        {"type": "string", "maxLength": 5},
        "",
        "",
    ),
    (
        "null, written another way",
        {"type": ["string", "null"]},
        {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "",
        "",
    ),
]


@pytest.mark.parametrize("direction", [SENT, READ])
@pytest.mark.parametrize(
    ("old", "new", "sent", "read"),
    [case[1:] for case in SCHEMAS],
    ids=[case[0] for case in SCHEMAS],
)
def test_a_used_field(old: Any, new: Any, sent: str, read: str, direction: str) -> None:
    found = one_way(direction, thing(old), thing(new))

    told = [f"{code} {level}" for code, level in found.items() if level != "ignored"]
    expected = sent if direction == SENT else read
    assert told == ([expected] if expected else [])


@pytest.mark.parametrize(
    ("old", "new"), [case[1:3] for case in SCHEMAS], ids=[case[0] for case in SCHEMAS]
)
def test_the_same_change_never_reaches_a_team_that_does_not_use_the_field(
    old: Any, new: Any
) -> None:
    for direction in (SENT, READ):
        others = Use("post", "/things", frozenset({"body/y"}), frozenset({"200/y"}))
        before, after = thing(old, required=False), thing(new, required=False)
        for one in (before, after):
            one["properties"]["y"] = TEXT
        assert set(one_way(direction, before, after, others).values()) <= {"ignored"}


NARROWINGS = [case for case in SCHEMAS if case[0] != "announced as gone soon"]


@pytest.mark.parametrize(
    ("old", "new"),
    [case[1:3] for case in NARROWINGS],
    ids=[case[0] for case in NARROWINGS],
)
def test_a_request_is_an_answer_that_goes_back(old: Any, new: Any) -> None:
    """What disturbs a sender disturbs a reader when the same change is undone."""

    def disturbed(direction: str, one: Any, other: Any) -> set[str]:
        same = {"enum_open": "enum", "enum_closed": "enum"}
        found = one_way(direction, thing(one), thing(other))
        return {same.get(c, c) for c, level in found.items() if level != "ignored"}

    assert disturbed(SENT, old, new) == disturbed(READ, new, old)
    assert disturbed(READ, old, new) == disturbed(SENT, new, old)


EMPTY = {"type": "object", "properties": {}}
WITH_Y = {
    "type": "object",
    "properties": {"x": TEXT, "y": TEXT},
    "required": ["x"],
}
NEEDS_Y = {**WITH_Y, "required": ["x", "y"]}


@pytest.mark.parametrize(
    ("direction", "old", "new", "expected"),
    [
        (SENT, thing(TEXT), EMPTY, {"removed": "breaks"}),
        (READ, thing(TEXT), EMPTY, {"removed": "breaks"}),
        # A required field that the team never declared breaks its requests all the same.
        (SENT, thing(TEXT), NEEDS_Y, {"required_added": "breaks"}),
        (SENT, WITH_Y, NEEDS_Y, {"became_required": "breaks"}),
        (READ, thing(TEXT), NEEDS_Y, {"added": "ignored"}),
        (READ, WITH_Y, NEEDS_Y, {"became_required": "ignored"}),
        (SENT, thing(TEXT), WITH_Y, {"added": "ignored"}),
        (READ, thing(TEXT), WITH_Y, {"added": "ignored"}),
        # The field that it sends becomes required: does it send it each time?
        (SENT, thing(TEXT, False), thing(TEXT), {"became_required": "check"}),
        (READ, thing(TEXT, False), thing(TEXT), {"became_required": "ignored"}),
        (SENT, thing(TEXT), thing(TEXT, False), {"became_optional": "ignored"}),
        (READ, thing(TEXT), thing(TEXT, False), {"became_optional": "breaks"}),
        # Only one of the two directions still sees it.
        (
            SENT,
            thing(TEXT),
            thing({"type": "string", "readOnly": True}),
            {"hidden": "breaks"},
        ),
        (READ, thing(TEXT), thing({"type": "string", "readOnly": True}), {}),
        (SENT, thing(TEXT), thing({"type": "string", "writeOnly": True}), {}),
        (
            READ,
            thing(TEXT),
            thing({"type": "string", "writeOnly": True}),
            {"hidden": "breaks"},
        ),
        # The map still takes any name.
        (
            READ,
            thing(TEXT),
            {"type": "object", "additionalProperties": TEXT},
            {"undocumented": "check"},
        ),
        # A field that is read only is never asked in a request.
        (
            SENT,
            thing(TEXT),
            {
                "type": "object",
                "properties": {"x": TEXT, "id": {"type": "string", "readOnly": True}},
                "required": ["x", "id"],
            },
            {},
        ),
        # Required, but described nowhere.
        (
            SENT,
            thing(TEXT),
            {**thing(TEXT), "required": ["x", "z"]},
            {"required_added": "breaks"},
        ),
    ],
)
def test_the_fields_of_an_object(
    direction: str, old: Any, new: Any, expected: dict[str, str]
) -> None:
    assert one_way(direction, old, new) == expected


def test_a_default_only_matters_to_who_does_not_send_the_field() -> None:
    before = {
        "type": "object",
        "properties": {"x": TEXT, "y": {"type": "integer", "default": 100}},
    }
    after = {
        "type": "object",
        "properties": {"x": TEXT, "y": {"type": "integer", "default": 20}},
    }
    both = Use("post", "/things", sends=frozenset({"body/x", "body/y"}))

    assert one_way(SENT, before, after) == {"default": "check"}
    assert one_way(SENT, before, after, both) == {"default": "ignored"}


@pytest.mark.parametrize(
    ("values", "level"), [((), "breaks"), (("a",), "ignored"), (("a", "b"), "breaks")]
)
def test_the_values_that_the_team_sends_decide(
    values: tuple[str, ...], level: str
) -> None:
    use = Use("post", "/things", frozenset({"body/x"}), values=(("body/x", values),))

    found = one_way(SENT, thing(enum("a", "b")), thing(enum("a")), use)

    assert found == {"enum": level}


ADDRESS = {
    "type": "object",
    "properties": {"city": TEXT, "zip": TEXT},
    "required": ["city", "zip"],
}
NEW_ADDRESS = {
    "type": "object",
    "properties": {"city": TEXT, "zip": TEXT, "country": TEXT},
    "required": ["city", "zip", "country"],
}


@pytest.mark.parametrize(
    ("sends", "expected"),
    [
        ({"body/x/city"}, "breaks"),
        ({"body/x"}, "breaks"),
        # The object is optional, and the team never sends it.
        ({"body/y"}, "ignored"),
    ],
)
def test_a_new_required_field_only_matters_in_an_object_that_is_sent(
    sends: set[str], expected: str
) -> None:
    before, after = thing(ADDRESS, False), thing(NEW_ADDRESS, False)
    for one in (before, after):
        one["properties"]["y"] = TEXT

    found = one_way(SENT, before, after, Use("post", "/things", frozenset(sends)))

    assert found == {"required_added": expected}


def test_a_client_that_sends_a_required_body_needs_its_new_field() -> None:
    """Even when it did not say which fields it sends."""
    found = one_way(SENT, thing(TEXT), NEEDS_Y, Use("post", "/things"))

    assert found == {"required_added": "breaks"}


@pytest.mark.parametrize(
    ("reads", "touches"),
    [
        ({"200/x/city"}, ("200/x/city",)),
        ({"200/x/city", "200/x/zip"}, ("200/x/city", "200/x/zip")),
        ({"200/x"}, ("200/x",)),
    ],
)
def test_what_happens_to_an_object_happens_to_its_fields(
    reads: set[str], touches: tuple[str, ...]
) -> None:
    old = described(operation(read=thing(ADDRESS)))
    new = described(operation(read=thing({**ADDRESS, "type": ["object", "null"]})))

    (change,) = compare(old, new, Use("post", "/things", reads=frozenset(reads)))

    assert (change.code, change.level, change.address) == ("null", "breaks", "200/x")
    assert change.touches == touches


def test_a_whole_object_is_used_when_none_of_its_fields_is_named() -> None:
    before = thing(ADDRESS)
    after = thing(
        {"type": "object", "properties": {"city": TEXT}, "required": ["city"]}
    )
    whole = Use("post", "/things", reads=frozenset({"200/x"}))
    named = Use("post", "/things", reads=frozenset({"200/x/city"}))

    assert one_way(READ, before, after, whole) == {"removed": "breaks"}
    assert one_way(READ, before, after, named) == {"removed": "ignored"}


def test_lists_and_maps_are_followed() -> None:
    def nested(schema: Any) -> Any:
        items = {"type": "array", "items": thing(schema)}
        return thing({"type": "object", "additionalProperties": items})

    use = Use("post", "/things", reads=frozenset({"200/x/*/*/x"}))
    old, new = nested(TEXT), nested(WHOLE)

    (change,) = compare(
        described(operation(read=old)), described(operation(read=new)), use
    )

    assert (change.code, change.address) == ("type", "200/x/*/*/x")


@pytest.mark.parametrize(
    ("gone", "new", "hint"),
    [
        ("customerName", "customer_name", "customer_name"),
        ("email", "email_address", "email_address"),
        ("email", "postcode", ""),
    ],
)
def test_a_new_name_is_guessed(gone: str, new: str, hint: str) -> None:
    old = described(operation(read={"type": "object", "properties": {gone: TEXT}}))
    after = {"type": "object", "properties": {new: TEXT, "n": NUMBER}}
    use = Use("post", "/things", reads=frozenset({f"200/{gone}"}))

    changes = compare(old, described(operation(read=after)), use)

    (removed,) = (one for one in changes if one.code == "removed")
    assert removed.hint == hint


# What is not a field.


def parameter(name: str, place: str = "query", **more: Any) -> dict[str, Any]:
    return {"name": name, "in": place, "schema": TEXT, **more}


PLAIN = operation(read=thing(TEXT))
READS = Use("post", "/things", reads=frozenset({"200/x"}))
SENDS_Q = Use("post", "/things", frozenset({"query/q"}), frozenset({"200/x"}))
MANY = {"type": "array", "items": TEXT}


@pytest.mark.parametrize(
    ("old", "new", "use", "expected"),
    [
        # Parameters.
        (
            {"parameters": [parameter("q")]},
            {},
            SENDS_Q,
            {"removed": "breaks"},
        ),
        ({"parameters": [parameter("q")]}, {}, READS, {"removed": "ignored"}),
        (
            {},
            {"parameters": [parameter("k", required=True)]},
            READS,
            {"required_added": "breaks"},
        ),
        ({}, {"parameters": [parameter("k")]}, READS, {"added": "ignored"}),
        (
            {"parameters": [parameter("q")]},
            {"parameters": [parameter("q", required=True)]},
            READS,
            {"became_required": "breaks"},
        ),
        (
            {"parameters": [parameter("q")]},
            {"parameters": [parameter("q", "header")]},
            SENDS_Q,
            {"removed": "breaks", "added": "ignored"},
        ),
        (
            {"parameters": [parameter("q", schema=MANY)]},
            {"parameters": [parameter("q", schema=MANY, explode=False)]},
            SENDS_Q,
            {"style": "breaks"},
        ),
        # The way a single value is written does not change.
        (
            {"parameters": [parameter("q")]},
            {"parameters": [parameter("q", explode=False)]},
            SENDS_Q,
            {},
        ),
        # The names of headers have no case.
        (
            {"parameters": [parameter("X-Trace", "header")]},
            {"parameters": [parameter("x-trace", "header")]},
            Use("post", "/things", frozenset({"header/x-trace"})),
            {},
        ),
        # Statuses.
        (
            {},
            {"responses": {"201": body(thing(TEXT))}},
            READS,
            {"status_removed": "breaks"},
        ),
        ({}, {"responses": {"2XX": body(thing(TEXT))}}, READS, {}),
        ({}, {"responses": {"default": body(thing(TEXT))}}, READS, {}),
        (
            {},
            {"responses": {"200": body(thing(TEXT)), "202": {}}},
            READS,
            {"status_added": "check"},
        ),
        (
            {},
            {"responses": {"200": body(thing(TEXT)), "409": {}}},
            READS,
            {"status_added": "ignored"},
        ),
        ({}, {"responses": {"200": {}}}, READS, {"body_removed": "breaks"}),
        # What the bodies are written in.
        (
            {},
            {"responses": {"200": {"content": {"text/csv": {"schema": thing(TEXT)}}}}},
            READS,
            {"media": "breaks"},
        ),
        (
            {},
            {
                "responses": {
                    "200": {
                        "content": {
                            "text/csv": {},
                            "application/json; charset=utf-8": {"schema": thing(TEXT)},
                        }
                    }
                }
            },
            READS,
            {},
        ),
        (
            {"requestBody": body(thing(TEXT))},
            {
                "requestBody": {
                    "content": {"multipart/form-data": {"schema": thing(TEXT)}}
                }
            },
            Use("post", "/things", frozenset({"body/x"})),
            {"media": "breaks"},
        ),
        (
            {},
            {"requestBody": {"required": True, **body(thing(TEXT))}},
            READS,
            {"body_added": "breaks"},
        ),
        ({}, {"requestBody": body(thing(TEXT))}, READS, {"body_added": "ignored"}),
        (
            {"requestBody": body(thing(TEXT, False))},
            {"requestBody": {"required": True, **body(thing(TEXT, False))}},
            READS,
            {"body_required": "breaks"},
        ),
        # The operation itself.
        ({}, {"deprecated": True}, READS, {"operation_deprecated": "check"}),
        ({"deprecated": True}, {"deprecated": True}, READS, {}),
    ],
)
def test_the_rest_of_an_operation(
    old: Any, new: Any, use: Use, expected: dict[str, str]
) -> None:
    changes = compare(described({**PLAIN, **old}), described({**PLAIN, **new}), use)

    assert {one.code: one.level for one in changes} == expected


KEY = {"type": "apiKey", "in": "header", "name": "X-Key"}
OAUTH = {"type": "oauth2"}


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ([{"key": []}], [{"key": []}], ""),
        ([{"key": []}], [{"renamed": []}], ""),
        ([{"key": []}], [{"key": []}, {"oauth": []}], ""),
        ([{"key": []}], [], ""),
        ([{"key": []}], [{"oauth": []}], "access breaks"),
        ([{"key": []}], [{"key": [], "oauth": []}], "access breaks"),
        ([{"key": []}, {"oauth": []}], [{"oauth": []}], "access check"),
        ([{"oauth": ["read"]}], [{"oauth": ["read", "write"]}], "access check"),
        ([{"oauth": ["read", "write"]}], [{"oauth": ["read"]}], ""),
        ([], [{"key": []}], "access_added breaks"),
        ([], [{}, {"key": []}], ""),
    ],
)
def test_the_way_to_prove_who_one_is(old: Any, new: Any, expected: str) -> None:
    schemes = {"key": KEY, "renamed": KEY, "oauth": OAUTH}
    shared = {"components": {"securitySchemes": schemes}}

    changes = compare(
        described({**PLAIN, "security": old}, **shared),
        described({**PLAIN, "security": new}, **shared),
        READS,
    )

    assert [f"{one.code} {one.level}" for one in changes] == (
        [expected] if expected else []
    )


def test_an_operation_that_is_gone_names_the_one_that_looks_like_it() -> None:
    old = Document({"paths": {"/v1/orders/{id}": {"get": PLAIN}}})
    new = Document({"paths": {"/v2/orders/{id}": {"get": PLAIN}}})

    (change,) = compare(old, new, Use("get", "/v1/orders/{id}"))

    assert (change.code, change.level) == ("operation_removed", "breaks")
    assert change.hint == "GET /v2/orders/{id}"


def test_the_names_in_a_path_do_not_count() -> None:
    def one(name: str) -> Document:
        given = parameter(name, "path", required=True)
        operation = {**PLAIN, "parameters": [given]}
        return Document({"paths": {f"/orders/{{{name}}}": {"get": operation}}})

    assert compare(one("id"), one("order_id"), Use("get", "/orders/{id}")) == []


def test_a_schema_that_contains_itself() -> None:
    def tree(value: Any) -> dict[str, Any]:
        node = {
            "type": "object",
            "properties": {
                "value": value,
                "next": {"$ref": "#/components/schemas/Node"},
                "all": {
                    "type": "array",
                    "items": {"$ref": "#/components/schemas/Node"},
                },
            },
        }
        return {"components": {"schemas": {"Node": node}}}

    root = operation(read={"$ref": "#/components/schemas/Node"})
    deep = Use("post", "/things", reads=frozenset({"200/next/next/next/next/value"}))

    old, new = described(root, **tree(TEXT)), described(root, **tree(WHOLE))
    relevant = [one for one in compare(old, new, deep) if one.level != "ignored"]

    assert relevant, "a field deep in a recursive schema must be found"


def test_a_schema_that_is_only_itself_is_unknown_rather_than_safe() -> None:
    schemas = {"Loop": {"allOf": [{"$ref": "#/components/schemas/Loop"}]}}
    shared: dict[str, Any] = {"components": {"schemas": schemas}}
    loop = thing({"$ref": "#/components/schemas/Loop"})

    assert one_way(READ, thing(TEXT), loop, **shared) == {"unknown": "check"}


def test_a_reference_that_leads_nowhere_is_unknown_rather_than_safe() -> None:
    nowhere = thing({"$ref": "#/components/schemas/Missing"})

    assert one_way(READ, thing(TEXT), nowhere) == {"unknown": "check"}


def test_a_whole_object_that_is_too_big_is_not_called_safe() -> None:
    many = {f"f{i}": TEXT for i in range(2000)}
    huge = described(operation(read=thing({"type": "object", "properties": many})))

    changes = compare(huge, huge, Use("post", "/things", reads=frozenset({"200/x"})))
    named = Use("post", "/things", reads=frozenset({"200/x/f1999"}))

    assert [(one.code, one.level) for one in changes] == [("too_wide", "check")]
    assert compare(huge, huge, named) == []
