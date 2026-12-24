# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The movements as an Atom feed, for the readers of feeds and the robots."""

from datetime import UTC, datetime
from xml.etree.ElementTree import Element, SubElement, tostring

from vps_api.greffier.schemas import Event

ATOM = "http://www.w3.org/2005/Atom"


def moment(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def sentence(event: Event) -> str:
    """It says what happened, never why: a tag may move for a good reason."""
    if event.event == "deleted":
        return f"{event.tag} was deleted. It pointed to {event.before}."
    if event.event == "returned":
        return (
            f"{event.tag} came back after it was deleted. It points to {event.after}."
        )
    return f"{event.tag} moved from {event.before} to {event.after}."


def atom(events: list[Event], title: str, address: str, page: str) -> bytes:
    """`address` is the one of the feed, `page` the one of the web page."""
    feed = Element("feed", {"xmlns": ATOM})
    SubElement(feed, "title").text = title
    SubElement(feed, "id").text = address
    SubElement(feed, "link", {"rel": "self", "href": address})
    SubElement(feed, "link", {"href": page})
    author = SubElement(feed, "author")
    SubElement(author, "name").text = "Greffier"
    # A feed without any entry has no date of its own.
    last = events[0].at if events else datetime(1970, 1, 1, tzinfo=UTC)
    SubElement(feed, "updated").text = moment(last)
    for event in events:
        verb = {"moved": "moved", "deleted": "was deleted", "returned": "came back"}
        entry = SubElement(feed, "entry")
        text = f"{event.action}: {event.tag} {verb[event.event]}"
        SubElement(entry, "title").text = text
        SubElement(entry, "id").text = f"{address.partition('/feed')[0]}/log/entries/{event.position}"  # fmt: skip
        SubElement(entry, "link", {"href": f"{page}#/actions/{event.action}"})
        SubElement(entry, "updated").text = moment(event.at)
        SubElement(entry, "category", {"term": event.kind})
        since = event.previous_read_at
        between = f" It happened between {moment(since)} and {moment(event.at)}." if since else ""  # fmt: skip
        SubElement(entry, "summary").text = sentence(event) + between
    content: bytes = tostring(feed, encoding="utf-8", xml_declaration=True)
    return content
