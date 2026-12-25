# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What is read of a description, and what is refused: it comes from strangers."""

import json
from typing import Any

import pytest

from vps_api.accroc import reading
from vps_api.accroc.reading import ReadingError, read

SMALL: dict[str, Any] = {
    "openapi": "3.0.3",
    "info": {"title": "Shop", "version": "1", "description": "prose"},
    "paths": {
        "/a": {
            "get": {
                "summary": "Read",
                "description": "prose",
                "x-internal": {"secret": 1},
                "responses": {
                    "200": {
                        "description": "ok",
                        "content": {
                            "application/json": {
                                "example": {"token": "secret"},
                                "schema": {
                                    "type": "object",
                                    "description": "prose",
                                    "properties": {
                                        "description": {"type": "string"},
                                        "example": {"type": "integer"},
                                        "x-name": {"type": "boolean"},
                                        "properties": {"type": "string"},
                                    },
                                },
                            }
                        },
                    }
                },
            }
        }
    },
}


def test_only_what_is_compared_is_kept() -> None:
    tree = read(json.dumps(SMALL).encode())

    assert "prose" not in str(tree)
    assert "secret" not in str(tree)
    operation = tree["paths"]["/a"]["get"]
    assert operation["summary"] == "Read"
    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    # These are names of fields here, not keywords.
    assert set(schema["properties"]) == {
        "description",
        "example",
        "x-name",
        "properties",
    }


def test_yaml_and_json_give_the_same_tree() -> None:
    text = b"""
openapi: 3.0.3
info: {title: Shop, version: '1'}
paths:
  /a:
    get:
      summary: Read
      responses:
        200:
          content:
            application/json:
              schema:
                type: object
                properties:
                  description: {type: string}
                  example: {type: integer}
                  x-name: {type: boolean}
                  properties: {type: string}
"""
    assert read(text) == read(json.dumps(SMALL).encode())


def test_the_scalars_follow_yaml_1_2() -> None:
    text = b"""
openapi: 3.1.0
paths:
  /a:
    get:
      x: &no {enum: [no, on, 010, 1.5, true, null, "true", 2026-01-01, nan, 1e999, ~]}
      responses: {}
      requestBody: *no
"""
    kept = read(text)["paths"]["/a"]["get"]

    values = [
        "no",
        "on",
        10,
        1.5,
        True,
        None,
        "true",
        "2026-01-01",
        "nan",
        "1e999",
        None,
    ]
    assert kept["requestBody"]["enum"] == values


def test_a_merge_key_does_not_replace_what_is_written() -> None:
    text = b"""
openapi: 3.1.0
paths:
  /a: &a {get: {summary: one}, put: {summary: two}}
  /b: {<<: *a, get: {summary: three}}
"""
    paths = read(text)["paths"]

    assert paths["/b"] == {"get": {"summary": "three"}, "put": {"summary": "two"}}


def bomb(levels: int) -> bytes:
    lines = ["a0: &a0 [x, x]"]
    lines += [
        f"a{n}: &a{n} [*a{n - 1}, *a{n - 1}, *a{n - 1}]" for n in range(1, levels)
    ]
    return "\n".join(lines).encode()


@pytest.mark.parametrize(
    ("body", "code"),
    [
        (b"", "empty"),
        (b" \n", "empty"),
        (b"\xff\xfe", "not_text"),
        (b"{", "bad_json"),
        (b'{"a": NaN}', "bad_json"),
        (b'{"a": ' + b"9" * 5000 + b"}", "bad_json"),
        (b"[" * 100_000, "too_deep"),
        (b"[" + b"[]," * 500_000 + b"[]]", "too_many_nodes"),
        (b"[1]", "not_openapi"),
        (b"a: b: c", "bad_yaml"),
        (b"a: *missing", "bad_yaml"),
        (b"&a [*a]", "bad_yaml"),
        (b"{? {a: b} : c}", "bad_json"),
        (b"? {a: b}\n: c", "bad_yaml"),
        (b"a: \x07", "bad_yaml"),
        (b"- " * 200 + b"a", "too_deep"),
        (b"a: 1\n---\na: 2", "many_documents"),
        (bomb(40), "too_many_nodes"),
        (b"swagger: '2.0'", "swagger_2"),
        (b"openapi: 3.0.0", "no_operation"),
        (b"openapi: 4.0.0\npaths: {}", "not_openapi"),
        (b"openapi: 3.0.0\npaths: {/a: {$ref: other.yaml}}", "external_ref"),
        (
            b"openapi: 3.0.0\npaths: {/a: {$ref: 'http://169.254.169.254/'}}",
            "external_ref",
        ),
        (b"openapi: 3.0.0\npaths: {/" + b"a" * 600 + b": {}}", "name_too_long"),
    ],
)
def test_a_description_is_refused_with_a_reason(body: bytes, code: str) -> None:
    with pytest.raises(ReadingError) as refused:
        read(body)

    assert refused.value.code == code


def test_a_file_is_not_read_when_it_is_too_large() -> None:
    with pytest.raises(ReadingError, match="^too_large$"):
        read(b" " * (reading.MAX_BYTES + 1))
    with pytest.raises(ReadingError, match="yaml_too_large"):
        read(b"a" * (reading.MAX_YAML_BYTES + 1))


def test_a_tag_of_yaml_makes_no_object() -> None:
    text = b"openapi: 3.0.0\npaths: {/a: !!python/object/apply:os.system ['true']}"

    assert read(text)["paths"] == {"/a": ["true"]}


def test_an_example_may_talk_about_another_file() -> None:
    tree = {**SMALL, "paths": {"/a": {"get": {"example": {"$ref": "other.yaml"}}}}}

    assert read(json.dumps(tree).encode())["paths"] == {"/a": {"get": {}}}


def test_no_text_can_disturb_the_database() -> None:
    body = json.dumps(
        {
            "openapi": "3.0.0",
            "info": {"title": "a\0b\ud800"},
            "paths": {"/\0\ud800": {"get": {"summary": "\ud800\0"}}},
        }
    ).encode()

    text = json.dumps(read(body), ensure_ascii=False)
    assert "\\u0000" not in text
    assert text.encode()
