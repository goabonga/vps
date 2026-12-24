# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Says a change in a sentence that somebody can act on."""

from collections.abc import Iterable
from typing import Any

from vps_api.accroc.compare import CHECK, IGNORED, Change
from vps_api.accroc.schema import SENT, names

TYPES = {
    "string": "text",
    "integer": "whole number",
    "number": "number",
    "boolean": "true/false",
    "array": "list",
    "object": "object",
}
PLACES = {
    "path": "in the address",
    "query": "parameter",
    "header": "header",
    "cookie": "cookie",
    "body": "body",
}
BOUNDS = {
    "minimum": "the minimum",
    "maximum": "the maximum",
    "exclusiveMinimum": "the excluded minimum",
    "exclusiveMaximum": "the excluded maximum",
    "minLength": "the minimum length",
    "maxLength": "the maximum length",
    "minItems": "the minimum number of items",
    "maxItems": "the maximum number of items",
    "minProperties": "the minimum number of fields",
    "maxProperties": "the maximum number of fields",
}
REASONS = {
    "not_read": "you do not read this field",
    "not_sent": "you do not send it",
    "object_not_sent": "you do not send the object that holds it",
    "value_sent": "you already send this field",
    "other_values": "you do not send the removed values",
    "wider": "what you do is still valid",
    "added": "it is an addition",
    "error_status": "it is not the answer that you read",
}


# Why a description is refused, by the code of a ReadingError.
REFUSALS = {
    "too_large": "The file is larger than {}.",
    "yaml_too_large": "A YAML file cannot be larger than {}. Send it in JSON.",
    "not_text": "This file is not UTF-8 text.",
    "empty": "The file is empty.",
    "bad_json": "This JSON file is malformed (line {}).",
    "bad_yaml": "This YAML file is malformed (line {}).",
    "many_documents": "This YAML file holds several documents.",
    "too_deep": "This file has more than {} nested levels.",
    "too_many_nodes": "This file has more than {} elements, repetitions included.",
    "name_too_long": "The name of a field is longer than {} characters.",
    "not_openapi": "This is not an OpenAPI 3 description.",
    "swagger_2": "This description is in Swagger 2.0: convert it to OpenAPI 3.",
    "no_operation": "This description holds no operation.",
    "external_ref": "This description refers to another file ({}). "
    "Accroc opens no address: put everything in one file.",
}


def refusal(code: str, detail: str) -> str:
    return REFUSALS[code].format(cut(detail) or "unknown")


def cut(text: str, size: int = 80) -> str:
    return text if len(text) <= size else text[: size - 1] + "…"


def count(number: int, name: str) -> str:
    return f"{number} {name}" if number == 1 else f"{number} {name}s"


def field(address: str) -> str:
    """`body/lines/*/sku` is written `lines[].sku`."""
    place, *parts = names(address)
    raw = address.split("/")[1:]
    written = ""
    for part, escaped in zip(parts, raw, strict=True):
        if escaped == "*":
            written += "[]"
        else:
            written += f".{part}" if written else part
    return cut(written or place, 120)


def shape(value: Any) -> str:
    """A type, in words."""
    if not isinstance(value, dict):
        return ""
    kinds = [TYPES.get(one, cut(one, 20)) for one in value["types"][:4]]
    text = " or ".join(kinds) or "not stated"
    if value["format"]:
        text += f" ({cut(value['format'], 30)})"
    return f"{text} or null" if value["null"] else text


def values(given: Iterable[Any] | None) -> str:
    if given is None:
        return "any value"
    listed = [cut(value(one), 40) for one in given]
    more = f" and {len(listed) - 8} more" if len(listed) > 8 else ""
    return ", ".join(listed[:8]) + more


def value(one: Any) -> str:
    if one is None:
        return "none"
    if isinstance(one, bool):
        return "true" if one else "false"
    return cut(str(one)) or '""'


def _lost(change: Change) -> tuple[list[Any], list[Any]]:
    """The values that go, and the ones that come."""
    before, after = list(change.before or ()), list(change.after or ())
    old, new = {repr(one) for one in before}, {repr(one) for one in after}
    return (
        [one for one in before if repr(one) not in new],
        [one for one in after if repr(one) not in old],
    )


def shown(change: Change) -> tuple[str, str]:
    """Before and after, for the eye."""
    code, before, after = change.code, change.before, change.after
    match code:
        case "type":
            return shape(before), shape(after)
        case "enum" | "enum_open" | "enum_closed":
            return values(before), values(after)
        case "form":
            return values(before), values(after)
        case "null":
            always, maybe = "never null", "may be null"
            return (maybe if before else always), (maybe if after else always)
        case "became_optional":
            return "always present", "may be missing"
        case "became_required":
            return "optional", "required"
        case "removed" | "operation_removed" | "status_removed":
            return "present", "absent"
        case "hidden":
            other = "answers" if change.direction == SENT else "requests"
            return "present", f"only in {other}"
        case "required_added":
            return "absent", f"required, {shape(after) or 'not described'}"
        case "added":
            return "absent", shape(after) or "present"
        case "access":
            return cut(" / ".join(before), 300), cut(" / ".join(after), 300) or "none"
        case "access_added":
            return "none", cut(" / ".join(after), 300)
        case "server":
            return values(before), values(after) if after else "not stated"
        case "format":
            return before or "no format", after or "no format"
        case "bound" | "default" | "pattern" | "media" | "style":
            return value(before), value(after)
        case _:
            return "", ""


def sentence(change: Change) -> str:
    """What happens, seen from the client."""
    name = f"`{field(change.address)}`" if change.address else ""
    sent = change.direction == SENT
    before, after = shown(change)
    match change.code:
        case "operation_removed":
            return "This operation is gone."
        case "operation_deprecated":
            when = f" before {after_date(change)}" if change.after else ""
            return f"This operation is marked as deprecated{when}."
        case "not_in_reference":
            return "This operation is not in the reference description."
        case "access":
            if change.level == CHECK:
                return "The permissions or the ways to authenticate change."
            return "The way you authenticate is no longer accepted."
        case "access_added":
            return "You must now authenticate."
        case "server":
            return "The address of the API changes."
        case "removed" if change.address.startswith("query/"):
            return f"The parameter {name} is gone."
        case "removed" if sent:
            return f"The API no longer takes the field {name}."
        case "removed":
            return f"The field {name} is no longer in the answer."
        case "undocumented":
            return f"The field {name} is no longer described, but still possible."
        case "hidden":
            if sent:
                return f"The field {name} can no longer be sent, only read."
            return f"The field {name} is no longer returned, only accepted."
        case "required_added":
            return f"{name} is new and required in your requests."
        case "became_required":
            if sent:
                return f"{name} becomes required in your requests."
            return f"{name} will always be in the answer."
        case "became_optional":
            if sent:
                return f"{name} becomes optional in your requests."
            return f"{name} may now be missing from the answer."
        case "added":
            where = "requests" if sent else "the answer"
            return f"{name} is new in {where}."
        case "default":
            return f"Without {name}, the API will use {after} instead of {before}."
        case "type":
            return f"{name} changes type: {before} becomes {after}."
        case "null":
            if after == "never null":
                return (
                    f"{name} no longer accepts null."
                    if sent
                    else f"{name} will no longer be null."
                )
            return f"{name} accepts null." if sent else f"{name} may now be null."
        case "enum":
            lost, come = _lost(change)
            if lost and (sent or not come):
                end = "is no longer accepted" if sent else "will no longer come"
                many = "are no longer accepted" if sent else "will no longer come"
                one = len(lost) == 1
                return (
                    f"{name}: the {'value' if one else 'values'} {values(lost)} "
                    f"{end if one else many}."
                )
            verb = "also accepts" if sent else "may also be"
            return f"{name} {verb} {values(come)}."
        case "enum_open":
            return f"{name} is no longer limited to a list of values."
        case "enum_closed":
            return f"{name} is now limited to these values: {after}."
        case "format":
            return f"{name} changes format: {before} becomes {after}."
        case "pattern":
            return f"{name} no longer follows the same pattern."
        case "bound":
            limit = BOUNDS[change.hint]
            return f"{name}: {limit} goes from {before} to {after}."
        case "form":
            return f"{name}: the possible forms change."
        case "deprecated":
            return f"{name} is marked as deprecated."
        case "unknown":
            return f"{name} cannot be compared: its description is incomplete."
        case "too_wide":
            return f"{name} is too large to be compared in full."
        case "status_removed":
            if change.hint:
                return f"Success now has the status {change.hint}, no longer {name}."
            return f"The answer {name} is gone."
        case "status_added":
            return f"An answer {name} is possible."
        case "media" if sent:
            return f"The body is sent as {after}, no longer as {before}."
        case "media":
            return f"The answer {name} comes as {after}, no longer as {before}."
        case "body_removed" if sent:
            return "The API no longer takes a request body."
        case "body_removed":
            return f"The answer {name} no longer has a described content."
        case "body_added":
            return "A request body is now expected."
        case "body_required":
            return "The request body becomes required."
        case "style":
            return f"The list {name} is no longer written the same way."
    return change.code


def after_date(change: Change) -> str:
    return cut(str(change.after), 40)


def advice(change: Change) -> str:
    """What to look at in the code. Nothing for a change that is ignored."""
    if change.level == IGNORED:
        return ""
    sent = change.direction == SENT
    match change.code:
        case "operation_removed" if change.hint:
            return f"`{cut(change.hint, 120)}` looks like it: compare the two."
        case "operation_removed":
            return "Ask the provider what replaces it."
        case "removed" if change.hint:
            return f"A new field looks like it: `{cut(change.hint)}`. To be confirmed."
        case "removed" | "undocumented" | "hidden" if sent:
            return "It will be refused or ignored: look for what depends on it."
        case "removed" | "undocumented" | "hidden" | "body_removed":
            return "Look for where your code reads it."
        case "required_added":
            return "Without it, your calls will be refused."
        case "became_required" if change.level == CHECK:
            return "You send it: check that every call does."
        case "became_required":
            return "You do not send it: your calls will be refused."
        case "became_optional" | "null" if not sent:
            return "Handle this case where you read it."
        case "null":
            return "Check that you never send null."
        case "default":
            return "To keep the current behaviour, send the value yourself."
        case "enum" if sent and change.hint:
            return f"You send {cut(change.hint)}."
        case "enum" if sent:
            return "Check the values that you send."
        case "enum" | "enum_open" | "form":
            return "Check what your code does with an unknown case."
        case "bound" | "pattern" | "enum_closed" | "format" if sent:
            return "Check that your values are still accepted."
        case "bound":
            return "Check that you have room for this value."
        case "type" | "format" | "pattern":
            return (
                "Check how you read this value."
                if not sent
                else ("Check what you send.")
            )
        case "status_removed" | "status_added":
            return "Check how your code tests the status of the answer."
        case "operation_deprecated" | "deprecated":
            return "Nothing breaks today: plan the replacement."
        case "access" | "access_added":
            return "Check your key and its permissions before the switch."
        case "server":
            return "Check the address that your code calls."
        case "too_wide":
            return "Tick the fields that you use inside it instead."
        case "unknown":
            return "To be checked by hand."
        case "media" | "style" | "body_required" | "body_added":
            what = "builds this request" if sent else "reads this answer"
            return f"Check how your code {what}."
    return "To be checked in your code."
