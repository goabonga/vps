# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Looks at a description as a client does: operations, and the fields that they exchange.

A field has an address: where it travels, then the names that lead to it, such as
`body/lines/*/sku` or `200/customer/email`. `*` is any item of a list, or any key of a map.
"""

import re
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from typing import Any

from vps_api.accroc.reading import METHODS

# What one comparison may look at: a description can be small and describe a huge tree.
MAX_VIEWS = 150_000
MAX_CHAIN = 40
MAX_FIELD_DEPTH = 9

SENT = "sent"
READ = "read"
PLACES = ("path", "query", "header", "cookie")
ITEM = "*"

BOUNDS = {
    # The keyword, and whether a larger value lets more through.
    "minimum": False,
    "maximum": True,
    "exclusiveMinimum": False,
    "exclusiveMaximum": True,
    "minLength": False,
    "maxLength": True,
    "minItems": False,
    "maxItems": True,
    "minProperties": False,
    "maxProperties": True,
}


class TooComplex(Exception):
    """The description would take too long to compare."""


def join(address: str, name: str) -> str:
    """The address of a field in another one. `*`, as a name, is not any item."""
    escaped = name.replace("~", "~0").replace("/", "~1")
    if escaped == ITEM:
        escaped = "~2"
    return f"{address}/{escaped}"


def names(address: str) -> list[str]:
    """The names of an address, as the author wrote them. `*` stays any item."""
    return [
        name
        if name == ITEM
        else name.replace("~2", "*").replace("~1", "/").replace("~0", "~")
        for name in address.split("/")
    ]


@dataclass(frozen=True)
class View:
    """A schema once its references and its combinations are followed. None is "anything"."""

    types: frozenset[str] | None = None
    enum: tuple[Any, ...] | None = None
    format: str = ""
    pattern: str = ""
    bounds: dict[str, float] = field(default_factory=dict)
    properties: dict[str, Any] = field(default_factory=dict)
    required: frozenset[str] = frozenset()
    # The schema of the items of a list, or of the values of a map.
    items: Any = None
    closed: bool = False
    # The forms of a choice, by their name.
    forms: frozenset[str] = frozenset()
    default: tuple[Any, ...] = ()
    read_only: bool = False
    write_only: bool = False
    deprecated: bool = False
    # Nothing can be said: a reference that leads nowhere, or that turns in circles.
    unknown: bool = False

    @property
    def nullable(self) -> bool:
        return self.types is not None and "null" in self.types

    @property
    def kinds(self) -> frozenset[str] | None:
        """The types, without null."""
        return None if self.types is None else self.types - {"null"}


ANYTHING = View()
UNKNOWN = View(unknown=True)


@dataclass(frozen=True)
class Operation:
    method: str
    path: str
    raw: dict[str, Any]
    shared: tuple[Any, ...]

    @property
    def key(self) -> tuple[str, str]:
        """Two operations are the same one when only the names in their path differ."""
        return self.method, re.sub(r"\{[^{}]*\}", "{}", self.path).rstrip("/") or "/"

    @property
    def name(self) -> str:
        return f"{self.method.upper()} {self.path}"


class Document:
    """A description, whose schemas are only looked at when somebody asks."""

    def __init__(self, tree: dict[str, Any]) -> None:
        self.tree = tree
        self.old_nullable = str(tree.get("openapi", "")).startswith("3.0")
        self.left = MAX_VIEWS
        self._views: dict[int, View] = {}
        # The schemas made here must live as long as the views, which know them by their id.
        self._made: list[Any] = []
        self.operations = self._operations()

    def _operations(self) -> dict[tuple[str, str], Operation]:
        found: dict[tuple[str, str], Operation] = {}
        for path, raw in self.tree["paths"].items():
            item = self.follow(raw)
            if not isinstance(item, dict) or not path.startswith("/"):
                continue
            shared = item.get("parameters")
            more = item.get("additionalOperations")
            methods = [(name, item.get(name)) for name in METHODS]
            if isinstance(more, dict):
                methods += [(str(name).lower(), one) for name, one in more.items()]
            for method, operation in methods:
                named = method.isascii() and method.isalpha() and len(method) <= 20
                if named and isinstance(operation, dict):
                    parameters = tuple(shared) if isinstance(shared, list) else ()
                    one = Operation(method, path, operation, parameters)
                    found.setdefault(one.key, one)
        return found

    def find(self, method: str, path: str) -> Operation | None:
        return self.operations.get(Operation(method.lower(), path, {}, ()).key)

    # References.

    def follow(self, raw: Any) -> Any:
        """What a reference leads to, or None."""
        for _ in range(MAX_CHAIN):
            if not isinstance(raw, dict) or not isinstance(raw.get("$ref"), str):
                return raw
            raw = self._at(raw["$ref"])
        return None

    def _at(self, reference: str) -> Any:
        if not reference.startswith("#/"):
            return None
        node: Any = self.tree
        for part in reference[2:].split("/"):
            name = part.replace("%7B", "{").replace("%7D", "}").replace("%24", "$")
            name = name.replace("~1", "/").replace("~0", "~")
            if isinstance(node, list) and name.isascii() and name.isdigit():
                node = node[int(name[:9])] if int(name[:9]) < len(node) else None
            elif isinstance(node, dict):
                node = node.get(name)
            else:
                return None
        return node

    # Schemas.

    def view(self, raw: Any) -> View:
        view, _ = self._view(raw, ())
        return view

    def _view(self, raw: Any, chain: tuple[int, ...]) -> tuple[View, bool]:
        """The view, and whether it is whole: not when it met one of the schemas of its chain."""
        if raw is None or raw is True:
            return ANYTHING, True
        if raw is False:
            return View(types=frozenset()), True
        if not isinstance(raw, dict):
            return UNKNOWN, True
        key = id(raw)
        if key in self._views:
            return self._views[key], True
        if key in chain or len(chain) > MAX_CHAIN:
            return UNKNOWN, False
        self.left -= 1
        if self.left < 0:
            raise TooComplex
        chain = (*chain, key)
        parts: list[View] = []
        whole = True

        def look(one: Any) -> View:
            nonlocal whole
            view, complete = self._view(one, chain)
            whole = whole and complete
            return view

        if isinstance(raw.get("$ref"), str):
            target = self._at(raw["$ref"])
            parts.append(UNKNOWN if target is None else look(target))
        own = self._own(raw)
        if own != ANYTHING:
            parts.append(own)
        if isinstance(raw.get("allOf"), list):
            parts += [look(one) for one in raw["allOf"]]
        for keyword in ("oneOf", "anyOf"):
            if isinstance(raw.get(keyword), list) and raw[keyword]:
                forms = [(self._name(one), look(one)) for one in raw[keyword]]
                parts.append(self._either(forms))
        view = parts[0] if len(parts) == 1 else self._all(parts) if parts else ANYTHING
        if raw.get("nullable") is True and self.old_nullable and view.types is not None:
            # Beside a reference in an allOf too: not what 3.0 says, but what authors mean.
            view = replace(view, types=view.types | {"null"})
        if whole or len(chain) == 1:
            self._views[key] = view
        return view, whole

    def _name(self, raw: Any) -> str:
        """How to call a form of a choice."""
        if not isinstance(raw, dict):
            return ""
        if isinstance(raw.get("$ref"), str):
            return str(raw["$ref"]).rpartition("/")[2]
        return raw["title"] if isinstance(raw.get("title"), str) else ""

    def _own(self, raw: dict[str, Any]) -> View:
        """What the keywords of the schema itself say."""
        declared = raw.get("type")
        types: frozenset[str] | None = None
        if isinstance(declared, str):
            types = frozenset({declared})
        elif isinstance(declared, list):
            types = frozenset(one for one in declared if isinstance(one, str))
        properties = raw.get("properties")
        properties = dict(properties) if isinstance(properties, dict) else {}
        if types is None and properties:
            types = frozenset({"object"})
        elif types is None and "items" in raw:
            types = frozenset({"array"})
        enum = raw.get("enum")
        if "const" in raw:
            enum = [raw["const"]]
        bounds: dict[str, float] = {}
        for name in BOUNDS:
            value = raw.get(name)
            if value is True and name.startswith("exclusive"):
                # Before 3.1, a flag beside the bound.
                value = raw.get(name.replace("exclusiveM", "m"))
            if isinstance(value, int | float) and not isinstance(value, bool):
                bounds[name] = value
        required = raw.get("required")
        more = raw.get("additionalProperties")
        items = raw.get("items")
        if items is None and isinstance(more, dict):
            items = more
        return View(
            types=types,
            enum=tuple(enum) if isinstance(enum, list) else None,
            format=raw["format"] if isinstance(raw.get("format"), str) else "",
            pattern=raw["pattern"] if isinstance(raw.get("pattern"), str) else "",
            bounds=bounds,
            properties=properties,
            required=frozenset(one for one in required if isinstance(one, str))
            if isinstance(required, list)
            else frozenset(),
            items=items,
            closed=more is False,
            default=(raw["default"],) if "default" in raw else (),
            read_only=raw.get("readOnly") is True,
            write_only=raw.get("writeOnly") is True,
            deprecated=raw.get("deprecated") is True,
        )

    def _make(self, keyword: str, schemas: list[Any]) -> Any:
        """One schema out of several."""
        kept = list({id(one): one for one in schemas}.values())
        if len(kept) == 1:
            return kept[0]
        made = {keyword: kept}
        self._made.append(made)
        return made

    def _all(self, parts: list[View]) -> View:
        """What every part accepts."""
        types: frozenset[str] | None = None
        enum: tuple[Any, ...] | None = None
        bounds: dict[str, float] = {}
        properties: dict[str, list[Any]] = {}
        for part in parts:
            types = _common(types, part.types)
            if part.enum is not None:
                given = part.enum
                enum = (
                    given
                    if enum is None
                    else tuple(outside(enum, outside(enum, given)))
                )
            for name, value in part.bounds.items():
                pick = min if BOUNDS[name] else max
                bounds[name] = pick(bounds.get(name, value), value)
            for name, raw in part.properties.items():
                properties.setdefault(name, []).append(raw)
        items = [part.items for part in parts if part.items is not None]
        return View(
            types=types,
            enum=enum,
            format=next((one.format for one in parts if one.format), ""),
            pattern=next((one.pattern for one in parts if one.pattern), ""),
            bounds=bounds,
            properties={
                name: self._make("allOf", raws) for name, raws in properties.items()
            },
            required=frozenset().union(*(part.required for part in parts)),
            items=self._make("allOf", items) if items else None,
            closed=any(part.closed for part in parts),
            forms=frozenset().union(*(part.forms for part in parts)),
            default=next((one.default for one in parts if one.default), ()),
            read_only=any(part.read_only for part in parts),
            write_only=any(part.write_only for part in parts),
            deprecated=any(part.deprecated for part in parts),
            unknown=any(part.unknown for part in parts),
        )

    def _either(self, forms: list[tuple[str, View]]) -> View:
        """What one of the forms accepts, at least."""
        views = [view for _, view in forms]
        filled = [view for view in views if view.types != frozenset({"null"})] or views
        types: frozenset[str] | None = frozenset()
        for view in views:
            types = None if types is None or view.types is None else types | view.types
        enum: tuple[Any, ...] | None = ()
        for view in filled:
            if enum is None or view.enum is None:
                enum = None
            else:
                enum += tuple(outside(view.enum, enum))
        bounds: dict[str, float] = {}
        for name, grows in BOUNDS.items():
            values = [view.bounds[name] for view in filled if name in view.bounds]
            if len(values) == len(filled):
                bounds[name] = max(values) if grows else min(values)
        objects = [view for view in filled if view.properties]
        properties: dict[str, list[Any]] = {}
        for view in objects:
            for name, raw in view.properties.items():
                properties.setdefault(name, []).append(raw)
        items = [view.items for view in filled if view.items is not None]
        formats = {view.format for view in filled}
        patterns = {view.pattern for view in filled}
        names = {name for (name, view) in forms if name and view in filled}
        return View(
            types=types,
            enum=enum,
            format=formats.pop() if len(formats) == 1 else "",
            pattern=patterns.pop() if len(patterns) == 1 else "",
            bounds=bounds,
            properties={
                name: self._make("anyOf", raws) for name, raws in properties.items()
            },
            required=frozenset.intersection(*(view.required for view in objects))
            if objects
            else frozenset(),
            items=self._make("anyOf", items) if items else None,
            closed=all(view.closed for view in objects) if objects else False,
            forms=frozenset(names) if len(filled) > 1 else frozenset(),
            read_only=all(view.read_only for view in filled),
            write_only=all(view.write_only for view in filled),
            deprecated=all(view.deprecated for view in filled),
            unknown=any(view.unknown for view in filled),
        )

    def fields(self, raw: Any, direction: str) -> dict[str, Any]:
        """The fields of an object that travel in this direction."""
        shown: dict[str, Any] = {}
        for name, one in self.view(raw).properties.items():
            view = self.view(one)
            hidden = view.read_only if direction == SENT else view.write_only
            if not hidden:
                shown[name] = one
        return shown

    def at(self, roots: dict[str, Any], address: str, direction: str) -> Any:
        """The schema of a field, or False when this description has no such field."""
        place, *parts = address.split("/")
        raw = roots.get(place, False)
        for part in parts:
            if part == ITEM:
                items = self.view(raw).items
                raw = False if items is None else items
            else:
                raw = self.fields(raw, direction).get(names(part)[0], False)
        return raw

    # Operations.

    def parameters(self, operation: Operation) -> dict[tuple[str, str], dict[str, Any]]:
        """By place and by name. A name in the path only counts by its position."""
        own = operation.raw.get("parameters")
        positions = re.findall(r"\{([^{}]*)\}", operation.path)
        found: dict[tuple[str, str], dict[str, Any]] = {}
        for raw in (*operation.shared, *(own if isinstance(own, list) else ())):
            one = self.follow(raw)
            if not isinstance(one, dict):
                continue
            place, name = one.get("in"), one.get("name")
            if place not in PLACES or not isinstance(name, str):
                continue
            if place == "path":
                if name not in positions:
                    continue
                name = str(positions.index(name) + 1)
            elif place == "header":
                name = name.lower()
                if name in {"accept", "content-type", "authorization"}:
                    continue
            found[place, name] = one
        return found

    def sent(self, operation: Operation, like: str = "") -> dict[str, Any]:
        """The schema of each place of a request: the parameters are the fields of an object."""
        places: dict[str, dict[str, Any]] = {
            place: {"type": "object", "properties": {}, "required": []}
            for place in PLACES
        }
        for (place, name), one in self.parameters(operation).items():
            schema = one.get("schema")
            if schema is None:
                schema = self.media(one.get("content"))[1]
            if one.get("deprecated") is True:
                schema = {"allOf": [schema or {}], "deprecated": True}
            places[place]["properties"][name] = {} if schema is None else schema
            if one.get("required") is True or place == "path":
                places[place]["required"].append(name)
        self._made.append(places)
        found: dict[str, Any] = {
            place: one for place, one in places.items() if one["properties"]
        }
        body = self.follow(operation.raw.get("requestBody"))
        if isinstance(body, dict):
            kind, schema = self.media(body.get("content"), like)
            if kind:
                found["body"] = {} if schema is None else schema
        return found

    def body_required(self, operation: Operation) -> bool:
        body = self.follow(operation.raw.get("requestBody"))
        return isinstance(body, dict) and body.get("required") is True

    def body_kinds(self, operation: Operation) -> list[str]:
        body = self.follow(operation.raw.get("requestBody"))
        return _kinds(body.get("content")) if isinstance(body, dict) else []

    def read(self, operation: Operation) -> dict[str, Any]:
        """The schema of each answer that has one, by its status."""
        found: dict[str, Any] = {}
        for status, answer in self.answers(operation).items():
            kind, schema = self.media(answer.get("content"))
            if kind:
                found[status] = {} if schema is None else schema
        return found

    def answers(self, operation: Operation) -> dict[str, dict[str, Any]]:
        raw = operation.raw.get("responses")
        found: dict[str, dict[str, Any]] = {}
        for status, one in raw.items() if isinstance(raw, dict) else ():
            answer = self.follow(one)
            if isinstance(answer, dict) and "/" not in status:
                found[status.upper() if status != "default" else status] = answer
        return found

    def media(self, content: Any, like: str = "") -> tuple[str, Any]:
        """The type that a client uses, JSON when there is some, and its schema.

        like: the type that it already uses, which it keeps as long as it can.
        """
        kinds = _kinds(content)
        if not kinds:
            return "", None
        kind = like if like in kinds else kinds[0]
        one = next(media for name, media in content.items() if _kind(name) == kind)
        one = self.follow(one)
        return kind, one.get("schema") if isinstance(one, dict) else None


def walk(
    document: Document, roots: dict[str, Any], direction: str
) -> Iterator[tuple[str, View, bool]]:
    """The fields under the roots, the nearest first, and whether each one is required.

    A schema that contains itself is followed twice: enough to read a parent, not a genealogy.
    """
    waiting: deque[tuple[str, Any, bool, tuple[int, ...]]] = deque(
        (address, raw, True, ()) for address, raw in roots.items()
    )
    while waiting:
        address, raw, required, above = waiting.popleft()
        view = document.view(raw)
        yield address, view, required
        target = id(document.follow(raw))
        if above.count(target) > 1 or address.count("/") >= MAX_FIELD_DEPTH:
            continue
        above = (*above, target)
        for name, one in document.fields(raw, direction).items():
            waiting.append((join(address, name), one, name in view.required, above))
        if view.items is not None:
            waiting.append((f"{address}/{ITEM}", view.items, True, above))


def _kind(name: str) -> str:
    return name.partition(";")[0].strip().lower()


def _kinds(content: Any) -> list[str]:
    """The media types, the one that a client most likely uses first."""
    if not isinstance(content, dict):
        return []

    def order(kind: str) -> int:
        if kind == "application/json":
            return 0
        if kind.endswith("+json"):
            return 1
        return 2 if "form" in kind else 3

    return sorted(dict.fromkeys(_kind(name) for name in content), key=order)


def outside(values: Iterable[Any], allowed: Iterable[Any]) -> list[Any]:
    """The values that are not allowed. 1 and true are not the same one."""
    known = {repr(one) for one in allowed}
    return [one for one in values if repr(one) not in known]


def _common(
    one: frozenset[str] | None, other: frozenset[str] | None
) -> frozenset[str] | None:
    if one is None or other is None:
        return one if other is None else other
    common = one & other
    if "integer" in one ^ other and "number" in one | other:
        common |= {"integer"}
    return common
