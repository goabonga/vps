# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What a new description does to a team, from the most serious to what it may ignore."""

import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from typing import Any

from vps_api.accroc import words
from vps_api.accroc.compare import BREAKS, CHECK, IGNORED, Change, Comparer, Use
from vps_api.accroc.schema import SENT, Document, Operation

# What a report keeps: enough to read, not enough to fill the database.
MAX_ITEMS = 200
MAX_IGNORED = 120
MAX_NAMES = 60
MAX_WHERE = 12
MAX_THREADS = 1200


def digest(tree: dict[str, Any]) -> str:
    """The same for two descriptions that a machine reads the same way."""
    kept = {key: one for key, one in tree.items() if key != "info"}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()


class _Prints:
    """A print of each operation, with everything that it refers to."""

    def __init__(self, document: Document) -> None:
        self.document = document
        self._known: dict[str, tuple[str, frozenset[str]]] = {}

    def _print(self, node: Any) -> tuple[str, frozenset[str]]:
        found: set[str] = set()
        waiting = [node]
        while waiting:
            one = waiting.pop()
            if isinstance(one, dict):
                if isinstance(one.get("$ref"), str):
                    found.add(one["$ref"])
                waiting.extend(one.values())
            elif isinstance(one, list):
                waiting.extend(one)
        text = json.dumps(node, sort_keys=True)
        return hashlib.sha256(text.encode()).hexdigest(), frozenset(found)

    def of(self, operation: Operation) -> str:
        own = {key: one for key, one in operation.raw.items() if key != "summary"}
        first, waiting = self._print([own, list(operation.shared)])
        seen: set[str] = set()
        left = set(waiting)
        parts = [first]
        while left:
            reference = left.pop()
            if reference in seen:
                continue
            seen.add(reference)
            if reference not in self._known:
                target = self.document.follow({"$ref": reference})
                self._known[reference] = self._print(target)
            mark, more = self._known[reference]
            parts.append(f"{reference} {mark}")
            left |= more - seen
        return hashlib.sha256("\n".join(sorted(parts)).encode()).hexdigest()


def servers_of(document: Document) -> list[str]:
    """The addresses where the API is served."""
    servers = document.tree.get("servers")
    return [
        one["url"].rstrip("/")
        for one in (servers if isinstance(servers, list) else [])
        if isinstance(one, dict) and isinstance(one.get("url"), str)
    ]


def _item(change: Change, operation: str) -> dict[str, Any]:
    before, after = words.shown(change)
    return {
        "code": change.code,
        "direction": change.direction,
        "sentence": words.sentence(change),
        "advice": words.advice(change),
        "reason": words.REASONS.get(change.reason, ""),
        "before": before,
        "after": after,
        "where": [_place(change, operation)],
    }


def _place(change: Change, operation: str) -> dict[str, Any]:
    return {
        "operation": operation,
        "field": words.field(change.address) if "/" in change.address else "",
        # The fields of the team that depend on an object that changed.
        "touches": [
            words.field(one)
            for one in change.touches[:MAX_WHERE]
            if one != change.address and change.address
        ],
    }


def _grouped(found: Iterable[tuple[str, Change]]) -> list[dict[str, Any]]:
    """The same change of a shared schema, said once for all the operations that have it."""
    groups: dict[str, dict[str, Any]] = {}
    for operation, change in found:
        place, *parts = change.address.split("/")
        # The field and the object that holds it, whatever the way that leads there.
        tail = parts[-2:] if len(parts) > 1 and parts[-2] != "*" else parts[-1:]
        sent = change.direction == SENT
        key = repr(
            (
                change.code,
                change.direction,
                place if sent or not tail else "",
                tail or operation,
                change.before,
                change.after,
                change.hint,
                change.reason,
            )
        )
        if key in groups:
            groups[key]["where"].append(_place(change, operation))
        else:
            groups[key] = _item(change, operation)
    for item in groups.values():
        item["places"] = len(item["where"])
        item["where"] = item["where"][:MAX_WHERE]
    return list(groups.values())


def _title(document: Document) -> dict[str, str]:
    info = document.tree.get("info") or {}
    return {key: str(info.get(key) or "") for key in ("title", "version")}


def compare(old: Document, new: Document, uses: list[Use]) -> dict[str, Any]:
    """The report. It holds texts and numbers only, ready to be kept and shown."""
    comparer = Comparer(old, new, len(uses))
    levels: dict[str, list[tuple[str, Change]]] = {BREAKS: [], CHECK: [], IGNORED: []}
    worst: dict[tuple[str, str], str] = {}
    for use in uses:
        operation = Operation(use.method, use.path, {}, ())
        changes = comparer.operation(use)
        for change in changes:
            levels[change.level].append((operation.name, change))
        found = {change.level for change in changes}
        worst[operation.key] = next(
            (level for level in (BREAKS, CHECK, IGNORED) if level in found), "same"
        )
    servers = _moved(old, new)
    if servers and uses:
        levels[servers.level].append(("The whole API", servers))

    before, after = _Prints(old), _Prints(new)
    threads: list[list[str]] = []
    others: dict[str, list[str]] = {"added": [], "removed": [], "changed": []}
    for key, operation in old.operations.items():
        other = new.operations.get(key)
        state = worst.get(key, "")
        if not state:
            if other is None:
                state = "removed"
            elif before.of(operation) != after.of(other):
                state = "changed"
            if state:
                others[state].append(operation.name)
        # An operation that is used has a level, the others have what happened to them.
        threads.append(
            [words.cut(operation.name, 120), state, "used" if key in worst else ""]
        )
    for key, operation in new.operations.items():
        if key not in old.operations:
            others["added"].append(operation.name)

    grouped = {level: _grouped(found) for level, found in levels.items()}
    counts = {level: len(items) for level, items in grouped.items()}
    elsewhere = {name: len(items) for name, items in others.items()}
    return {
        "verdict": BREAKS
        if grouped[BREAKS]
        else CHECK
        if grouped[CHECK]
        else "quiet"
        if grouped[IGNORED] or any(others.values())
        else "same",
        "old": _title(old),
        "new": _title(new),
        "counts": {**counts, **elsewhere, "uses": len(uses)},
        # Some of the fields that the team does not use were not looked at.
        "partial": comparer.partial,
        "breaks": grouped[BREAKS][:MAX_ITEMS],
        "check": grouped[CHECK][:MAX_ITEMS],
        "ignored": grouped[IGNORED][:MAX_IGNORED],
        "others": {
            name: [words.cut(one, 120) for one in items[:MAX_NAMES]]
            for name, items in others.items()
        },
        "reasons": dict(
            Counter(item["reason"] for item in grouped[IGNORED]).most_common()
        ),
        "threads": threads[:MAX_THREADS],
    }


def _moved(old: Document, new: Document) -> Change | None:
    """The address of the API, that every call uses."""
    was, now = servers_of(old), servers_of(new)
    if not was or set(was) <= set(now):
        return None
    level = CHECK if set(was) & set(now) else BREAKS
    return Change("server", level, before=was, after=now)


def as_text(report: dict[str, Any], name: str) -> str:
    """The report for the output of a pipeline."""
    counts = report["counts"]
    versions = " -> ".join(
        one["version"] or "?" for one in (report["old"], report["new"])
    )
    lines = [f"{name}, {versions}"]
    for level, title in ((BREAKS, "BREAKS FOR YOU"), (CHECK, "TO CHECK")):
        if report[level]:
            lines += ["", f"{title} ({counts[level]})"]
        for item in report[level]:
            lines.append(f"- {item['sentence']}")
            lines += [
                f"    {place['operation']} {place['field']}".rstrip()
                for place in item["where"]
            ]
            if item["advice"]:
                lines.append(f"    {item['advice']}")
    if report["verdict"] in {"quiet", "same"}:
        lines += ["", "Nothing breaks in what you declared."]
    elsewhere = sum(counts[one] for one in ("added", "removed", "changed"))
    at_least = "at least " if report["partial"] else ""
    lines += [
        "",
        f"To ignore: {at_least}{words.count(counts[IGNORED], 'change')} in your operations, "
        f"{words.count(elsewhere, 'operation')} that you do not use.",
    ]
    return "\n".join(lines) + "\n"
