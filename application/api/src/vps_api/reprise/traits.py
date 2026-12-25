# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What makes an element the same one, when its markup moved between two reports.

A selector says where an element is, and a snippet how it is written: both change with any
redesign. The traits keep what survives: what the element is for (its name, its text, where it
leads), the names that people gave it, and what is around it.
"""

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from functools import cached_property
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from vps_api.reprise.documents import Element

VERSION = 1
MAX_TOKENS = 12
MAX_TEXTS = 6

# Above SAME, a fault is recognised. Above MAYBE, a person is asked.
SAME = 0.62
MAYBE = 0.42
# How far the best candidate must be from the second one.
MARGIN = 0.08

LANDMARKS = {"header", "nav", "main", "footer", "aside", "form", "dialog", "table"}
STATES = re.compile(
    r"^(?:is|has|js|ng|v)-|^(?:active|open|opened|closed|hover|focus|selected|current|show|shown"
    r"|visible|hidden|disabled|loaded|loading|lazy\w*|first|last|odd|even|collapsed)$"
)
# What the build tools write: Button_primary__x7Ab1, css-1q2w3e, sc-bdVaJa, svelte-1abc, _ngcontent.
MODULE = re.compile(
    r"^(?P<name>[A-Za-z][\w-]*?)_{2,3}(?P<hash>[A-Za-z0-9+/-]{5,8})(?:_\d+)?$"
)
GENERATED = re.compile(
    r"^(?:css|sc|jsx|svelte|astro|emotion|jss|tw)-[A-Za-z0-9]{5,}(?P<label>-[A-Za-z][\w-]+)?$"
    r"|^(?:data-v|_ng\w+|data-astro)-[\w-]+$|^_[A-Za-z0-9]{5,}(?:_\d+)*$"
)
GENERATED_ID = re.compile(
    r"^[:«]?r[\w]{0,4}[:»]?$|radix|headlessui|^(?:mui|ember|yui|react-aria|downshift)-?\W?\d"
    r"|^[0-9a-f]{8}-[0-9a-f]{4}|^:.*:$"
)
ATTRIBUTE = re.compile(r"\[(?P<name>[\w-]+)[$^*~|]?=[\"']?(?P<value>[^\"'\]]*)")
STEP = re.compile(r"\s*(?:>>>|[>+~]|\s)\s*(?![^\[]*\])")
FILE_HASH = re.compile(r"[-._](?=[a-zA-Z0-9]*\d)[a-zA-Z0-9]{6,}(?=\.\w+$)")
WORDS = re.compile(r"[^\W_]+")


def mixed(value: str) -> bool:
    """Whether a word looks drawn at random: letters and digits, or capitals in the middle."""
    return bool(re.search(r"\d", value) and re.search(r"[A-Za-z]", value)) or bool(
        re.search(r"[a-z][A-Z].*[a-z]?[A-Z]", value)
    )


def numberless(value: str) -> str:
    """product-128 and product-9 are the same component."""
    return re.sub(r"(?<![A-Za-z0-9])\d+|\d{3,}", "*", value)


def stable_class(name: str) -> str | None:
    """The part of a class that a person wrote, None when there is none."""
    if STATES.search(name):
        return None
    if found := GENERATED.match(name):
        return (found["label"] or "").strip("-").lower() or None
    if (found := MODULE.match(name)) and mixed(found["hash"]):
        name = found["name"]
    return numberless(re.sub(r"[_\s]+", "-", name)).lower()[:60]


def stable_id(name: str) -> str | None:
    return None if GENERATED_ID.search(name) else numberless(name).lower()[:60]


def words(text: str) -> str:
    return " ".join(WORDS.findall(text.lower()))[:80]


def address(value: str) -> str:
    """Where a link leads, without its host nor what changes at each build."""
    try:
        parts = urlsplit(value)
    except ValueError:
        return ""
    if parts.scheme in ("data", "javascript", "blob"):
        return ""
    path = FILE_HASH.sub("", parts.path).rstrip("/") or parts.path
    if re.search(r"\.(?:avif|gif|jpe?g|png|svg|webp)$", path, re.IGNORECASE):
        # A picture keeps its name when its folder changes.
        return path.rpartition("/")[2].lower()[:120]
    fragment = "" if path or not parts.fragment else f"#{parts.fragment}"
    # The site of another, such as a social network, is known by its name.
    return f"{parts.netloc if not path.strip('/') else ''}{path}{fragment}".lower()[
        :120
    ]


def folder(value: str) -> str:
    """The pictures of a folder, or the links to a kind of page, have the same template."""
    try:
        path = urlsplit(value).path
    except ValueError:
        return ""
    found = path.rpartition("/")[0].strip("/")
    return f"{numberless(found).lower()[:60]}/" if found else ""


class First(HTMLParser):
    """The first element of a snippet, and the text inside."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tag = ""
        self.attributes: dict[str, str] = {}
        self.text: list[str] = []
        self.inside: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.tag:
            self.tag = tag[:40]
            self.attributes = {name: value or "" for name, value in attrs[:40]}
            return
        for name, value in attrs:
            if name in ("alt", "aria-label", "title") and value:
                self.inside.append(value)

    def handle_data(self, data: str) -> None:
        if self.tag and data.strip(" .…"):
            self.text.append(data)


@dataclass(frozen=True)
class Traits:
    """What is known of a component. A list holds what differs between its occurrences."""

    tag: str = ""
    kind: str = ""
    classes: tuple[str, ...] = ()
    # The names that a person chose: data-testid, name, id.
    names: tuple[str, ...] = ()
    around: tuple[str, ...] = ()
    texts: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()
    links: tuple[str, ...] = ()

    def stored(self) -> dict[str, Any]:
        return {"v": VERSION, **{k: v for k, v in asdict(self).items() if v}}

    @classmethod
    def load(cls, stored: dict[str, Any]) -> "Traits":
        lists = {
            name: tuple(stored.get(name, ()))
            for name in cls.__dataclass_fields__
            if name not in ("tag", "kind")
        }
        return cls(tag=stored.get("tag", ""), kind=stored.get("kind", ""), **lists)

    @property
    def told(self) -> tuple[str, ...]:
        """What it may share with another look of the same element."""
        return self.names + self.texts + self.labels + self.links + self.classes

    @cached_property
    def own(self) -> str:
        """What tells this element from its neighbours, when nobody named it."""
        for values in (self.links, self.labels, self.texts):
            if values:
                return values[0]
        return ""

    def key(self, rule: str) -> bytes:
        """The same key in two reports: the same fault, without a doubt."""
        if self.tag in ("html", "head", "title", "body"):
            # A page has only one of them, whatever it holds.
            return hashlib.sha256(f"{rule} {self.tag}".encode()).digest()
        place = () if self.classes and is_about_style(rule) else self.around[-1:]
        own = "" if self.classes or self.names or place else self.own
        parts = [
            rule,
            self.tag,
            self.kind,
            sorted(self.classes),
            self.names,
            place,
            own,
        ]
        return hashlib.sha256(json.dumps(parts).encode()).digest()

    def name(self) -> str:
        """How a developer would call it."""
        if self.classes:
            return f"{self.tag}.{max(self.classes, key=len)}"
        if self.names:
            return f"{self.tag}[{self.names[0]}]"
        place = f"{self.around[-1]} " if self.around else ""
        return f"{place}{self.tag or '?'}"


def is_about_style(rule: str) -> bool:
    """These faults come from a style sheet: the same class is the same cause anywhere."""
    return "contrast" in rule or "target-size" in rule or "1_4_3" in rule


def tokens_of(step: str) -> list[str]:
    """The stable names of one step of a selector, without its position."""
    attributes = [
        found["value"] for found in ATTRIBUTE.finditer(step) if found["name"] == "id"
    ]
    bare = re.sub(r"\[[^\]]*\]|::?[\w-]+(?:\([^)]*\))?", "", step.replace("\\", ""))
    found = []
    for mark, name in re.findall(r"([#.]?)([\w-]+)", bare):
        if mark == "#":
            attributes.append(name)
        elif mark == ".":
            if (stable := stable_class(name)) is not None:
                found.append(f".{stable}")
        elif name.lower() in LANDMARKS:
            found.append(name.lower())
    ids = [f"#{one}" for one in map(stable_id, attributes) if one]
    return ids + found


def traits_of(element: Element) -> Traits:
    parser = First()
    # A snippet that a tool cut in the middle of a tag still gives its first attributes.
    snippet = element.snippet
    if snippet.count("<") == 1 and ">" not in snippet:
        snippet += '">' if snippet.count('"') % 2 else ">"
    parser.feed(snippet)
    parser.close()
    attributes = parser.attributes
    steps = [step for step in STEP.split(element.selector) if step]
    around: list[str] = []
    for step in steps[:-1]:
        around += tokens_of(step)
    tag = parser.tag
    if not tag and steps and (found := re.match(r"[a-z][a-z0-9-]*", steps[-1])):
        tag = found[0]
    classes = {
        one for one in map(stable_class, attributes.get("class", "").split()) if one
    }
    names = [
        f"{name}={numberless(attributes[name]).lower()[:60]}"
        for name in ("data-testid", "data-test", "data-component", "name")
        if attributes.get(name)
    ]
    if attributes.get("id") and (known := stable_id(attributes["id"])):
        names.append(f"id={known}")
    labels = [
        words(attributes.get(name, ""))
        for name in ("aria-label", "alt", "title", "placeholder")
    ]
    links = [address(attributes.get(name, "")) for name in ("href", "src", "action")]
    text = words(" ".join(parser.text))
    label = words(element.label)
    inside = [words(one) for one in parser.inside]
    if not around and (
        place := folder(attributes.get("src") or attributes.get("href", ""))
    ):
        around.append(place)
    kind = "/".join(filter(None, (attributes.get("type"), attributes.get("role"))))
    return Traits(
        tag=tag,
        kind=words(kind),
        classes=tuple(sorted(classes)[:MAX_TOKENS]),
        names=tuple(names[:4]),
        around=tuple(dict.fromkeys(around))[-MAX_TOKENS:],
        texts=unique([text or (label if label not in labels else ""), *inside]),
        labels=unique(labels),
        links=unique(links),
    )


def unique(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(one for one in values if one))[:MAX_TEXTS]


def gather(all_traits: list[Traits]) -> Traits:
    """The traits of a component, from its occurrences."""
    first = all_traits[0]
    return Traits(
        tag=first.tag,
        kind=first.kind,
        classes=first.classes,
        names=first.names,
        around=first.around,
        texts=unique(one for traits in all_traits for one in traits.texts),
        labels=unique(one for traits in all_traits for one in traits.labels),
        links=unique(one for traits in all_traits for one in traits.links),
    )


@dataclass
class Likeness:
    """How much two components look like the same one, and why."""

    score: float = 0.0
    reasons: list[str] = field(default_factory=list)


def overlap(one: Iterable[str], other: Iterable[str]) -> float:
    a, b = set(one), set(other)
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def jaccard(one: Iterable[str], other: Iterable[str]) -> float:
    a, b = set(one), set(other)
    return len(a & b) / len(a | b) if a or b else 0.0


def closest(one: tuple[str, ...], other: tuple[str, ...]) -> float:
    """1 when they share a sentence, less when they only share some words of it."""
    if set(one) & set(other):
        return 1.0
    return max((jaccard(a.split(), b.split()) for a in one for b in other), default=0.0)


def compare(
    old: Traits, new: Traits, old_pages: set[str], new_pages: set[str]
) -> Likeness:
    """Weighs what both have. What only one has counts a little against them."""
    measures = [
        ("name", 4.0, overlap(old.names, new.names), old.names, new.names),
        ("text", 3.0, closest(old.texts, new.texts), old.texts, new.texts),
        ("label", 2.0, closest(old.labels, new.labels), old.labels, new.labels),
        ("link", 3.0, overlap(old.links, new.links), old.links, new.links),
        ("class", 3.0, jaccard(old.classes, new.classes), old.classes, new.classes),
        ("around", 1.5, jaccard(old.around, new.around), old.around, new.around),
    ]
    total = won = 0.0
    reasons = []
    alike: set[str] = set()
    other_than: set[str] = set()
    for reason, weight, value, one, other in measures:
        if not one and not other:
            continue
        if not one or not other:
            total += weight * 0.25
            continue
        # A class or a place that changed is what a redesign does: it says little.
        if reason in ("class", "around") and value < 0.5:
            weight *= 0.4
        total += weight
        won += weight * value
        if value >= 0.5:
            reasons.append(reason)
            alike.add(reason)
        elif value == 0:
            other_than.add(reason)
    for weight, same in ((1.5, old.tag == new.tag), (0.5, old.kind == new.kind)):
        total += weight
        won += weight * same
    pages = overlap(old_pages, new_pages)
    total += 1.5
    won += 1.5 * pages
    if pages:
        reasons.append("page")
    score = won / total
    own = {"name", "text", "label", "link"}
    if not alike & own and given(old) and given(new) and given(old) != given(new):
        # Two fields of a form have the same style, and are not the same field.
        return Likeness(min(score, MAYBE - 0.01), reasons)
    # The same tag on the same page is not enough, nor the same style when what the element is for
    # has changed: a person decides.
    if not alike & own and ("class" not in alike or other_than & own):
        score = min(score, SAME - 0.01)
    return Likeness(score, reasons)


def given(traits: Traits) -> set[str]:
    """The names that say what an element is for. An identifier may only change with a library."""
    return {name for name in traits.names if not name.startswith("id=")}
