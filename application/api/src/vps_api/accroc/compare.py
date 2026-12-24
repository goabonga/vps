# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Compares two descriptions of an operation, from the side of a client.

A request and an answer go in opposite directions. What a client sends must still be accepted: a
request breaks when the API takes less than before. What a client reads must still be expected: an
answer breaks when the API gives more than before, such as a null. One function, `escapes`, says
what one schema lets through and the other does not; each direction calls it its own way round.
"""

import re
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from typing import Any

from vps_api.accroc.schema import (
    BOUNDS,
    ITEM,
    PLACES,
    READ,
    SENT,
    Document,
    Operation,
    TooComplex,
    View,
    join,
    outside,
)

BREAKS = "breaks"
CHECK = "check"
IGNORED = "ignored"

# How many fields are looked at in one operation, and in all, beyond the ones of the team.
MAX_OTHER_FIELDS = 1500
MAX_ALL_OTHER_FIELDS = 40_000
# In a whole comparison: pairs of fields, and names compared to guess a new name.
MAX_PAIRS = 200_000
MAX_GUESSES = 20_000


@dataclass(frozen=True)
class Change:
    """One difference. `code` names it, `before` and `after` show it."""

    code: str
    level: str
    direction: str = ""
    address: str = ""
    before: Any = None
    after: Any = None
    # The name of a field that may have taken the place of this one.
    hint: str = ""
    # The fields of the team that it reaches.
    touches: tuple[str, ...] = ()
    # Why a change is ignored.
    reason: str = ""


@dataclass(frozen=True)
class Use:
    """What a team uses of one operation."""

    method: str
    path: str
    sends: frozenset[str] = frozenset()
    reads: frozenset[str] = frozenset()
    # The values that it sends in a field that has a list of them, when it said so.
    values: tuple[tuple[str, tuple[Any, ...]], ...] = ()

    def of(self, direction: str) -> frozenset[str]:
        return self.sends if direction == SENT else self.reads

    def reaches(self, direction: str, address: str) -> tuple[str, ...]:
        """The used fields that depend on this one."""
        used = self.of(direction)
        below = address + "/"
        if address in used or any(one.startswith(below) for one in used):
            return tuple(sorted(o for o in used if o == address or o.startswith(below)))
        # A whole object is used when none of its fields is named.
        parent = address
        while "/" in parent:
            parent = parent.rpartition("/")[0]
            inside = parent + "/"
            if parent in used:
                named = any(one.startswith(inside) for one in used)
                return () if named else (parent,)
        return ()

    def sends_object(self, address: str) -> bool:
        """Whether the requests of the team hold this object."""
        if address in PLACES:
            return True
        return bool(self.reaches(SENT, address))


# One schema.


def shape_of(view: View) -> dict[str, Any]:
    """What the sentences say of a schema."""
    kinds = sorted(view.kinds) if view.kinds is not None else []
    return {"types": kinds, "null": view.nullable, "format": view.format}


# The formats whose values are all valid in the other one.
WIDER = {("int32", "int64"), ("float", "double"), ("uri", "uri-reference")}


def escapes(given: View, expected: View, direction: str) -> Iterator[Change]:
    """What `given` lets through and `expected` does not.

    The level is the one of a client: `breaks` when it depends on nobody, `check` when it depends
    on the values that travel or on the code that reads them.
    """
    request = direction == SENT
    old, new = (given, expected) if request else (expected, given)
    if given.unknown or expected.unknown:
        # Neither a problem nor an approval: compare() says that it does not know.
        return
    if expected.kinds is not None:
        if given.kinds is None:
            yield Change(
                "type", CHECK, direction, before=shape_of(old), after=shape_of(new)
            )
            return
        extra = given.kinds - expected.kinds
        if "number" in expected.kinds:
            extra -= {"integer"}
        if extra:
            yield Change(
                "type", BREAKS, direction, before=shape_of(old), after=shape_of(new)
            )
            return
        if given.nullable and not expected.nullable:
            yield Change(
                "null",
                CHECK if request else BREAKS,
                direction,
                before=old.nullable,
                after=new.nullable,
            )
    if expected.enum is not None:
        allowed = expected.enum
        if given.enum is None:
            yield Change(
                "enum_open" if not request else "enum_closed",
                CHECK,
                direction,
                before=_values(old),
                after=_values(new),
            )
        else:
            if outside(given.enum, (*allowed, None)):
                yield Change(
                    "enum",
                    BREAKS if request else CHECK,
                    direction,
                    before=_values(old),
                    after=_values(new),
                )
    if expected.format and expected.format != given.format:
        wider = (given.format, expected.format) in WIDER
        if not wider:
            both = bool(given.format)
            narrowed = (expected.format, given.format) in WIDER
            yield Change(
                "format",
                BREAKS if both and not narrowed else CHECK,
                direction,
                before=old.format or None,
                after=new.format or None,
            )
    if expected.pattern and expected.pattern != given.pattern:
        yield Change(
            "pattern",
            CHECK,
            direction,
            before=old.pattern or None,
            after=new.pattern or None,
        )
    for name, grows in BOUNDS.items():
        limit = expected.bounds.get(name)
        if limit is None:
            continue
        value = given.bounds.get(name)
        if value is None or (value > limit if grows else value < limit):
            yield Change(
                "bound",
                CHECK,
                direction,
                before=old.bounds.get(name),
                after=new.bounds.get(name),
                hint=name,
            )
    if given.forms and expected.forms:
        added = given.forms - expected.forms
        if added:
            yield Change(
                "form",
                CHECK,
                direction,
                before=sorted(old.forms),
                after=sorted(new.forms),
            )


def _values(view: View) -> list[Any] | None:
    if view.enum is None:
        return None
    return [one for one in view.enum if one is not None]


def differences(old: View, new: View, direction: str) -> list[Change]:
    """Every difference between two schemas, the harmless ones included."""
    if old.unknown and new.unknown:
        return []
    if old.unknown or new.unknown:
        return [Change("unknown", CHECK, direction)]
    given, expected = (old, new) if direction == SENT else (new, old)
    changes = list(escapes(given, expected, direction))
    seen = {(one.code, one.hint) for one in changes}
    # The other way round, a difference opens what was closed.
    for one in escapes(expected, given, direction):
        code = {"enum_open": "enum_closed", "enum_closed": "enum_open"}.get(
            one.code, one.code
        )
        if (code, one.hint) not in seen:
            changes.append(
                replace(
                    one,
                    code=code,
                    level=IGNORED,
                    before=one.after,
                    after=one.before,
                    reason="wider",
                )
            )
    if new.deprecated and not old.deprecated:
        changes.append(Change("deprecated", CHECK, direction))
    return changes


# The fields.


def _words(name: str) -> list[str]:
    return [one.lower() for one in re.findall(r"[A-Z]?[a-z]+|[A-Z]+|\d+", name)]


class Comparer:
    """Two descriptions, and what changes from one to the other."""

    def __init__(self, old: Document, new: Document, uses: int = 1) -> None:
        self.old = old
        self.new = new
        # The operations share what is looked at beyond the fields of the team.
        self.others = min(MAX_OTHER_FIELDS, MAX_ALL_OTHER_FIELDS // max(uses, 1))
        # Whether some fields, that the team did not name, were not looked at.
        self.partial = False
        self.pairs = MAX_PAIRS
        self.guesses = MAX_GUESSES

    def _closest(self, name: str, others: Iterable[str], least: float) -> str:
        """The name that looks the most like this one, when one does."""
        best, score = "", 0.0
        words = set(_words(name))
        for other in others:
            self.guesses -= 1
            if self.guesses < 0:
                return ""
            ratio = SequenceMatcher(None, name.lower(), other.lower()).ratio()
            theirs = set(_words(other))
            if words and theirs and (words <= theirs or theirs <= words):
                ratio = max(ratio, 0.8)
            if ratio > score:
                best, score = other, ratio
        return best if score >= least else ""

    def objects(
        self, address: str, old_raw: Any, new_raw: Any, direction: str
    ) -> Iterator[Change]:
        """The fields that come, go, or change of duty in one object."""
        old, new = self.old.view(old_raw), self.new.view(new_raw)
        before = self.old.fields(old_raw, direction)
        after = self.new.fields(new_raw, direction)
        added = {
            name: self.new.view(raw)
            for name, raw in after.items()
            if name not in before
        }
        for name, raw in before.items():
            place = join(address, name)
            needed, was_needed = name in new.required, name in old.required
            if name not in after:
                hidden = name in new.properties
                if (
                    not hidden
                    and new.items is not None
                    and new.kinds != frozenset({"array"})
                ):
                    # The name is gone, but the map still takes any name.
                    yield Change("undocumented", CHECK, direction, place)
                    continue
                yield Change(
                    "hidden" if hidden else "removed",
                    BREAKS,
                    direction,
                    place,
                    hint=self._closest(
                        name,
                        (
                            other
                            for other, view in added.items()
                            if view.kinds == self.old.view(raw).kinds
                        ),
                        0.6,
                    ),
                )
            elif needed and not was_needed:
                if direction == SENT:
                    yield Change("became_required", BREAKS, direction, place)
                else:
                    yield Change(
                        "became_required", IGNORED, direction, place, reason="wider"
                    )
            elif was_needed and not needed:
                if direction == READ:
                    yield Change("became_optional", BREAKS, direction, place)
                else:
                    yield Change(
                        "became_optional", IGNORED, direction, place, reason="wider"
                    )
            if name in after and direction == SENT:
                was, now = (
                    self.old.view(raw).default,
                    self.new.view(after[name]).default,
                )
                if was != now and was and now:
                    yield Change(
                        "default", CHECK, direction, place, before=was[0], after=now[0]
                    )
        for name in added:
            required = direction == SENT and name in new.required
            yield Change(
                "required_added" if required else "added",
                BREAKS if required else IGNORED,
                direction,
                join(address, name),
                after=shape_of(added[name]),
                reason="" if required else "added",
            )
        # A name that must be there, and that no property describes.
        if direction == SENT:
            for name in sorted(new.required - set(new.properties) - old.required):
                yield Change("required_added", BREAKS, direction, join(address, name))

    def fields(
        self,
        old_roots: dict[str, Any],
        new_roots: dict[str, Any],
        direction: str,
        expand: Callable[[str], bool] = lambda address: True,
        most: int | None = None,
    ) -> Iterator[Change]:
        """Follows the two schemas together, for the roots that both have.

        expand: whether to look inside of a field. most: how many fields to look at.
        """
        waiting: deque[tuple[str, Any, Any, tuple[Any, ...]]] = deque(
            (address, raw, new_roots[address], ())
            for address, raw in old_roots.items()
            if address in new_roots
        )
        count = 0
        while waiting:
            address, old_raw, new_raw, above = waiting.popleft()
            count += 1
            self.pairs -= 1
            if self.pairs < 0:
                raise TooComplex
            if most is not None and count > most:
                self.partial = True
                return
            old, new = self.old.view(old_raw), self.new.view(new_raw)
            changes = differences(old, new, direction)
            if address not in PLACES:
                yield from (replace(one, address=address) for one in changes)
            pair = (id(self.old.follow(old_raw)), id(self.new.follow(new_raw)))
            broken = any(one.code in {"type", "unknown"} for one in changes) and (
                old.kinds is None or new.kinds is None or not old.kinds & new.kinds
            )
            # Without a limit, only the fields that were named are followed: they have an end.
            turns = most is not None and above.count(pair) > 1
            if broken or not expand(address) or turns:
                continue
            path = (*above, pair)
            yield from self.objects(address, old_raw, new_raw, direction)
            after = self.new.fields(new_raw, direction)
            for name, raw in self.old.fields(old_raw, direction).items():
                if name in after:
                    waiting.append((join(address, name), raw, after[name], path))
            if old.items is not None and new.items is not None:
                waiting.append((f"{address}/{ITEM}", old.items, new.items, path))
            elif old.items is not None and old.kinds == frozenset({"object"}):
                yield Change("removed", BREAKS, direction, f"{address}/{ITEM}")

    # An operation.

    def _answers(self, old: Operation, new: Operation) -> tuple[Any, Any, list[Change]]:
        """The schemas of the answers of the same status, and the statuses that go."""
        was, now = self.old.answers(old), self.new.answers(new)
        before = self.old.read(old)
        changes: list[Change] = []
        paired: dict[str, Any] = {}
        # The statuses that stand for another one: a 2XX for a 200.
        taken: set[str] = set()
        wins = sorted(one for one in now if one.startswith("2"))
        new_wins = [one for one in wins if one not in was]
        for status in was:
            same = status
            if status not in now:
                span = f"{status[:1]}XX"
                same = span if span in now else ""
                if not same and "default" in now and not wins:
                    same = "default"
            if not same:
                gone_win = status.startswith("2")
                hint = new_wins[0] if gone_win and new_wins else ""
                level = BREAKS if gone_win else IGNORED
                reason = "" if gone_win else "error_status"
                changes.append(
                    Change(
                        "status_removed", level, READ, status, hint=hint, reason=reason
                    )
                )
                continue
            taken.add(same)
            if status in before:
                kind = self.old.media(was[status].get("content"))[0]
                other, schema = self.new.media(now[same].get("content"), kind)
                if other:
                    paired[status] = {} if schema is None else schema
                    if other != kind:
                        both = "json" in kind and "json" in other
                        level = CHECK if both else BREAKS
                        changes.append(
                            Change("media", level, READ, status, kind, other)
                        )
                else:
                    changes.append(Change("body_removed", BREAKS, READ, status))
        for status in now:
            if status in was or status in taken:
                continue
            if status.startswith("2") and not any(
                one.hint == status for one in changes
            ):
                changes.append(Change("status_added", CHECK, READ, status))
            elif not status.startswith("2"):
                changes.append(
                    Change("status_added", IGNORED, READ, status, reason="error_status")
                )
        return before, paired, changes

    def _requests(self, old: Operation, new: Operation) -> Iterator[Change]:
        """What a request is made of, apart from its fields."""
        was, now = self.old.sent(old), self.new.sent(new)
        for place in PLACES:
            if place in was and place not in now:
                for name in was[place]["properties"]:
                    yield Change("removed", BREAKS, SENT, join(place, name))
            if place in now and place not in was:
                for name in now[place]["properties"]:
                    needed = name in now[place]["required"]
                    yield Change(
                        "required_added" if needed else "added",
                        BREAKS if needed else IGNORED,
                        SENT,
                        join(place, name),
                        after=shape_of(self.new.view(now[place]["properties"][name])),
                        reason="" if needed else "added",
                    )
        if "body" in was and "body" not in now:
            yield Change("body_removed", BREAKS, SENT, "body")
        elif "body" in now and "body" not in was:
            needed = self.new.body_required(new)
            yield Change(
                "body_added",
                BREAKS if needed else IGNORED,
                SENT,
                "body",
                reason="" if needed else "added",
            )
        elif "body" in now:
            kinds = self.old.body_kinds(old)
            accepted = self.new.body_kinds(new)
            if kinds[0] not in accepted and not _covers(accepted, kinds[0]):
                yield Change(
                    "media", BREAKS, SENT, "body", before=kinds[0], after=accepted[0]
                )
            if self.new.body_required(new) and not self.old.body_required(old):
                yield Change("body_required", BREAKS, SENT, "body")
        old_parameters = self.old.parameters(old)
        for key, one in self.new.parameters(new).items():
            if key in old_parameters and key[0] != "path":
                before, after = _style(old_parameters[key]), _style(one)
                schema = self.new.view(one.get("schema"))
                many = schema.kinds is None or schema.kinds & {"array", "object"}
                if before != after and many:
                    yield Change("style", BREAKS, SENT, join(*key), before, after)

    def _access(self, old: Operation, new: Operation) -> Iterator[Change]:
        """Whether the way that a client proves who it is still works."""
        was, now = _ways(self.old, old), _ways(self.new, new)
        if not was:
            if now and frozenset() not in now:
                yield Change("access_added", BREAKS, after=_say(now))
            return
        kept = [
            way
            for way in was
            if not now
            or any(
                # The same proofs or fewer, each one with the same rights or fewer.
                all(
                    any(name == mine and scopes <= rights for mine, rights in way)
                    for name, scopes in other
                )
                for other in now
            )
        ]
        if len(kept) < len(was):
            proofs = [{name for name, _ in way} for way in was]
            same = any(
                {name for name, _ in way} <= mine for way in now for mine in proofs
            )
            # The same proof with more rights: the team may already have them.
            level = CHECK if kept or same else BREAKS
            yield Change("access", level, before=_say(was), after=_say(now))

    def operation(self, use: Use) -> list[Change]:
        """Every change of an operation, with what it does to the team."""
        old = self.old.find(use.method, use.path)
        new = self.new.find(use.method, use.path)
        if old is None:
            return [Change("not_in_reference", CHECK)]
        if new is None:
            return [
                Change(
                    "operation_removed",
                    BREAKS,
                    hint=self._replacement(old),
                    touches=tuple(sorted(use.sends | use.reads)),
                )
            ]
        changes: list[Change] = list(self._access(old, new))
        if new.raw.get("deprecated") is True and old.raw.get("deprecated") is not True:
            sunset = new.raw.get("x-sunset")
            when = str(sunset)[:40] if isinstance(sunset, str) else None
            changes.append(Change("operation_deprecated", CHECK, after=when))
        before, after, answers = self._answers(old, new)
        kinds = self.old.body_kinds(old)
        sent_before = self.old.sent(old)
        sent_after = self.new.sent(new, kinds[0] if kinds else "")
        changes += [*self._requests(old, new), *answers]
        for direction, one, other in (
            (SENT, sent_before, sent_after),
            (READ, before, after),
        ):
            used = use.of(direction)
            ways = {
                "/".join(parts[:size])
                for parts in (address.split("/") for address in used)
                for size in range(1, len(parts) + 1)
            }
            tops = tuple(f"{top}/" for top in used)

            def inside(
                address: str, ways: set[str] = ways, tops: tuple[str, ...] = tops
            ) -> bool:
                return address in ways or f"{address}/".startswith(tops)

            # The fields of the team first, however deep they are, then what they hold when they
            # are whole objects, then the others.
            changes += self.fields(one, other, direction, ways.__contains__)
            before_whole, self.partial = self.partial, False
            changes += self.fields(one, other, direction, inside, self.others)
            if self.partial:
                # Never safe because it is too big: the team is asked to name its fields.
                changes += [
                    Change("too_wide", CHECK, direction, address)
                    for address in used
                    if not any(o.startswith(f"{address}/") for o in used)
                    and self.old.view(self.old.at(one, address, direction)).properties
                ]
            self.partial = before_whole
            changes += self.fields(one, other, direction, most=self.others)
        always = self.old.body_required(old)
        judged = [self._judge(one, use, always) for one in changes]
        # The fields of the team were seen more than once.
        return list({repr(one): one for one in judged}.values())

    def _judge(self, change: Change, use: Use, body_always: bool) -> Change:
        """The filter: a change that reaches nothing that the team uses is ignored."""
        address = change.address
        if change.level == IGNORED or not address:
            return change
        touches = use.reaches(change.direction, address)
        root = "/" not in address
        parent = address.rpartition("/")[0]
        in_sent = use.sends_object(parent) or (parent == "body" and body_always)
        if change.direction == SENT:
            if change.code in {"required_added", "became_required"}:
                if address in use.sends or any(
                    one.startswith(address + "/") for one in use.sends
                ):
                    # It is sent, but perhaps not each time.
                    return replace(change, level=CHECK, touches=touches)
                if in_sent:
                    return change
                return replace(change, level=IGNORED, reason="object_not_sent")
            if change.code == "default":
                if touches:
                    return replace(change, level=IGNORED, reason="value_sent")
                if in_sent:
                    return change
                return replace(change, level=IGNORED, reason="object_not_sent")
            if change.code == "body_added":
                return change
            if change.code == "body_required":
                if use.reaches(SENT, "body"):
                    return replace(change, level=CHECK)
                return change
            if address.startswith("path/"):
                # Every call fills the path.
                return change
            if change.code == "enum" and touches:
                told = dict(use.values).get(address)
                if told:
                    kept = tuple(change.after or ())
                    lost = outside(told, kept)
                    if not lost:
                        return replace(change, level=IGNORED, reason="other_values")
                    return replace(change, touches=touches, hint=str(lost[0])[:80])
        elif root and change.code in {"status_removed", "status_added"}:
            # Even a client that reads no field looks at the status.
            reads = {one.partition("/")[0] for one in use.reads}
            if reads and address not in reads and change.code == "status_removed":
                return replace(change, level=IGNORED, reason="not_read")
            return replace(change, touches=touches)
        if not touches:
            reason = "not_sent" if change.direction == SENT else "not_read"
            return replace(change, level=IGNORED, reason=reason)
        return replace(change, touches=touches)

    def _replacement(self, old: Operation) -> str:
        """A new operation that looks like the one that is gone."""
        paths = [
            one.path
            for key, one in self.new.operations.items()
            if key not in self.old.operations and one.method == old.method
        ]
        path = self._closest(old.path, paths, 0.75)
        return f"{old.method.upper()} {path}" if path else ""


def _covers(accepted: list[str], kind: str) -> bool:
    main = kind.partition("/")[0]
    return "*/*" in accepted or f"{main}/*" in accepted


def _style(parameter: dict[str, Any]) -> str:
    """How a list is written in a parameter."""
    place = parameter.get("in")
    usual = "form" if place in {"query", "cookie"} else "simple"
    style = parameter.get("style")
    style = style if isinstance(style, str) else usual
    explode = parameter.get("explode")
    explode = explode if isinstance(explode, bool) else style == "form"
    return f"{style}, {'explode' if explode else 'no explode'}"


Way = frozenset[tuple[str, frozenset[str]]]


def _ways(document: Document, operation: Operation) -> list[Way]:
    """The ways to prove who one is, each with its proofs. The names of the author do not count."""
    declared = operation.raw.get("security", document.tree.get("security"))
    components = document.tree.get("components")
    schemes = components.get("securitySchemes") if isinstance(components, dict) else {}
    schemes = schemes if isinstance(schemes, dict) else {}
    ways: list[Way] = []
    for choice in declared if isinstance(declared, list) else []:
        if not isinstance(choice, dict):
            continue
        proofs = []
        for name, scopes in choice.items():
            scheme = document.follow(schemes.get(name))
            scheme = scheme if isinstance(scheme, dict) else {"type": name}
            said = [scheme.get(key) for key in ("type", "scheme", "in", "name")]
            label = " ".join(str(one) for one in said if isinstance(one, str))
            rights = scopes if isinstance(scopes, list) else []
            proofs.append((label, frozenset(str(one) for one in rights)))
        ways.append(frozenset(proofs))
    return ways


def _say(ways: list[Way]) -> list[str]:
    return [
        " + ".join(
            f"{name} ({', '.join(sorted(scopes))})" if scopes else name
            for name, scopes in sorted(way, key=lambda one: one[0])
        )
        or "anonymous"
        for way in ways
    ][:6]
