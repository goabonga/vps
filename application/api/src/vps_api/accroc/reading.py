# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads an OpenAPI description that a stranger sent.

Only what a comparison needs is kept: no example, no prose, no vendor extension. Nothing is ever
fetched: a description that refers to another file is refused.
"""

import json
from typing import Any

import yaml

MAX_BYTES = 10 * 1024 * 1024
# YAML is read by Python code, slower than JSON.
MAX_YAML_BYTES = 8 * 1024 * 1024
MAX_NODES = 400_000
MAX_DEPTH = 80
MAX_NAME = 500

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace", "query")

# Under these keywords, the keys are names chosen by the author, not keywords.
NAMES = frozenset(
    {
        "properties",
        "patternProperties",
        "$defs",
        "definitions",
        "schemas",
        "responses",
        "parameters",
        "requestBodies",
        "securitySchemes",
        "headers",
        "content",
        "pathItems",
        "paths",
        "variables",
        "scopes",
        "encoding",
        "additionalOperations",
    }
)
# What a machine does not read, or what is not compared.
LEFT_OUT = frozenset(
    {
        "description",
        "example",
        "examples",
        "externalDocs",
        "callbacks",
        "links",
        "tags",
        "webhooks",
        "xml",
        "headers",
        "contact",
        "license",
        "termsOfService",
        "$comment",
        "$schema",
    }
)
# Any value, that no keyword is looked for in.
VALUES = frozenset({"default", "enum", "const", "required", "security", "scopes"})


class ReadingError(ValueError):
    """The description is refused: `code` says why, `detail` where."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = clean(detail)[:200]


def clean(text: str) -> str:
    """A text that a database accepts."""
    return text.encode("utf-8", "replace").decode().replace("\0", "")


def read(body: bytes) -> dict[str, Any]:
    """The description, in JSON or in YAML, without what is not compared."""
    if len(body) > MAX_BYTES:
        raise ReadingError("too_large", f"{MAX_BYTES // 2**20} MB")
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ReadingError("not_text") from error
    start = text.lstrip()[:1]
    if not start:
        raise ReadingError("empty")
    tree = _json(text) if start in "{[" else _yaml(text)
    # Up to four times the size of the file, and the tree is copied below.
    del text
    if not isinstance(tree, dict):
        raise ReadingError("not_openapi")
    if "swagger" in tree:
        raise ReadingError("swagger_2")
    version = tree.get("openapi")
    if not isinstance(version, str) or not version.startswith("3."):
        raise ReadingError("not_openapi")
    if not isinstance(tree.get("paths"), dict):
        raise ReadingError("no_operation")
    kept = {key: tree[key] for key in ("openapi", "security") if key in tree}
    for key in ("servers", "paths", "components"):
        if key in tree:
            kept[key] = _keep(tree[key], key, 1)
    info = tree["info"] if isinstance(tree.get("info"), dict) else {}
    kept["info"] = {
        key: clean(str(info.get(key) or ""))[:120] for key in ("title", "version")
    }
    if "security" in kept:
        kept["security"] = _value(kept["security"], 1)
    return kept


def _json(text: str) -> Any:
    # Before the tree exists: a small file can hold millions of empty lists.
    if sum(text.count(mark) for mark in ",[{") > MAX_NODES:
        raise ReadingError("too_many_nodes", str(MAX_NODES))

    def refuse(_: str) -> None:
        raise ValueError

    try:
        return json.loads(text, parse_constant=refuse)
    except RecursionError as error:
        raise ReadingError("too_deep", str(MAX_DEPTH)) from error
    except ValueError as error:
        line = getattr(error, "lineno", 0)
        raise ReadingError("bad_json", str(line or "")) from error


def _scalar(text: str) -> Any:
    """A plain scalar, by the rules of YAML 1.2: `no` is a word, not a boolean."""
    if text in {"", "~", "null", "Null", "NULL"}:
        return None
    if text in {"true", "True", "TRUE"}:
        return True
    if text in {"false", "False", "FALSE"}:
        return False
    # The words that float() knows, such as "nan" or "infinity", stay words.
    if text[-1] in "0123456789." and len(text) < 40 and "_" not in text:
        for number in (int, float):
            try:
                value = number(text)
            except ValueError:
                continue
            if value in (float("inf"), float("-inf")):
                return text
            return value
    return text


def _line(mark: Any) -> str:
    return str(mark.line + 1) if mark else ""


class _Builder:
    """Makes the tree from the events of the parser, and counts what the aliases repeat."""

    def __init__(self) -> None:
        self.nodes = 0
        self.anchors: dict[str, tuple[Any, int]] = {}

    def count(self, more: int) -> None:
        self.nodes += more
        if self.nodes > MAX_NODES:
            raise ReadingError("too_many_nodes", str(MAX_NODES))

    def build(self, events: Any) -> Any:
        root: list[Any] = []
        # The containers that are open: their content, their anchor, the count before them.
        stack: list[tuple[list[Any], bool, str | None, int]] = [(root, False, None, 0)]
        documents = 0
        for event in events:
            if isinstance(event, yaml.DocumentStartEvent):
                documents += 1
                if documents > 1:
                    raise ReadingError("many_documents")
            elif isinstance(event, yaml.AliasEvent):
                if event.anchor not in self.anchors:
                    raise ReadingError("bad_yaml", _line(event.start_mark))
                value, size = self.anchors[event.anchor]
                self.count(size)
                stack[-1][0].append(value)
            elif isinstance(event, yaml.ScalarEvent):
                self.count(1)
                # Not between quotes, and without a tag.
                plain = event.implicit[0]
                value = _scalar(event.value) if plain else event.value
                stack[-1][0].append(value)
                if event.anchor:
                    self.anchors[event.anchor] = (value, 1)
            elif isinstance(event, yaml.CollectionStartEvent):
                if len(stack) > MAX_DEPTH:
                    raise ReadingError("too_deep", str(MAX_DEPTH))
                self.count(1)
                is_map = isinstance(event, yaml.MappingStartEvent)
                stack.append(([], is_map, event.anchor, self.nodes))
            elif isinstance(event, yaml.CollectionEndEvent):
                items, is_map, anchor, before = stack.pop()
                value = self.mapping(items) if is_map else items
                stack[-1][0].append(value)
                if anchor:
                    self.anchors[anchor] = (value, self.nodes - before + 1)
        return root[0] if root else None

    @staticmethod
    def mapping(items: list[Any]) -> dict[str, Any]:
        made: dict[str, Any] = {}
        merged: list[Any] = []
        for key, value in zip(items[::2], items[1::2], strict=True):
            if isinstance(key, dict | list):
                raise ReadingError("bad_yaml")
            if key == "<<":
                merged += value if isinstance(value, list) else [value]
            elif isinstance(key, bool) or key is None:
                made[json.dumps(key)] = value
            else:
                made[str(key)] = value
        for source in merged:
            if isinstance(source, dict):
                made = {**source, **made}
        return made


def _yaml(text: str) -> Any:
    if len(text) > MAX_YAML_BYTES:
        raise ReadingError("yaml_too_large", f"{MAX_YAML_BYTES // 2**20} MB")
    try:
        return _Builder().build(yaml.parse(text, Loader=yaml.CSafeLoader))
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        raise ReadingError("bad_yaml", _line(mark)) from error


def _value(value: Any, depth: int) -> Any:
    if depth > MAX_DEPTH:
        raise ReadingError("too_deep", str(MAX_DEPTH))
    if isinstance(value, str):
        return clean(value)
    if isinstance(value, dict):
        return {clean(key): _value(one, depth + 1) for key, one in value.items()}
    if isinstance(value, list):
        return [_value(one, depth + 1) for one in value]
    return value


def _keep(node: Any, name: str, depth: int, named: bool = True) -> Any:
    """What a comparison needs of a node. named: its keys are names, when `name` says so."""
    if depth > MAX_DEPTH:
        raise ReadingError("too_deep", str(MAX_DEPTH))
    if isinstance(node, list):
        return [_keep(one, "", depth + 1) for one in node]
    if not isinstance(node, dict):
        return clean(node) if isinstance(node, str) else node
    if any(len(key) > MAX_NAME for key in node):
        raise ReadingError("name_too_long", str(MAX_NAME))
    if named and name in NAMES:
        return {
            clean(key): _keep(one, key, depth + 1, named=False)
            for key, one in node.items()
        }
    kept: dict[str, Any] = {}
    for key, one in node.items():
        if key in LEFT_OUT or (key.startswith("x-") and key != "x-sunset"):
            continue
        if key == "$ref" and isinstance(one, str) and not one.startswith("#"):
            raise ReadingError("external_ref", one)
        kept[clean(key)] = (
            _value(one, depth + 1) if key in VALUES else _keep(one, key, depth + 1)
        )
    return kept
