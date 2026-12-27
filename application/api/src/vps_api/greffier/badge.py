# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A badge for a README: how a tag did since it is followed."""

from xml.etree.ElementTree import Element, SubElement, tostring

from vps_api.greffier.schemas import TagState

# The mean width of a letter of 11 px, in the fonts that browsers use there.
LETTER = 6.6
PADDING = 12
MAX_NAME = 40


def message(tag: TagState) -> tuple[str, str]:
    """What the badge says, and its colour. Moving is what a floating tag is made for."""
    if tag.commit is None:
        return f"deleted {tag.changed_at:%Y-%m-%d}", "#a3283b"
    if tag.movements == 0:
        return f"not moved since {tag.first_seen_at:%Y-%m-%d}", "#2c6e49"
    text = f"moved {tag.changed_at:%Y-%m-%d}"
    return text, "#a3283b" if tag.kind == "exact" else "#4a3f8f"


def badge(tag: TagState) -> bytes:
    text, colour = message(tag)
    name = tag.name if len(tag.name) <= MAX_NAME else f"{tag.name[:MAX_NAME]}…"
    left, right = (round(len(part) * LETTER) + PADDING for part in (name, text))
    label = f"{name}: {text}"
    size = {"width": str(left + right), "height": "20"}
    svg = Element(
        "svg",
        {**size, "xmlns": "http://www.w3.org/2000/svg", "role": "img", "aria-label": label},
    )  # fmt: skip
    SubElement(svg, "title").text = label
    SubElement(svg, "rect", {**size, "rx": "2", "fill": "#2b2b33"})
    SubElement(
        svg, "rect", {"x": str(left), "width": str(right), "height": "20", "rx": "2", "fill": colour}
    )  # fmt: skip
    style = {"fill": "#fff", "font-family": "Verdana,DejaVu Sans,sans-serif", "font-size": "11", "text-anchor": "middle"}  # fmt: skip
    group = SubElement(svg, "g", style)
    SubElement(group, "text", {"x": str(left / 2), "y": "14"}).text = name
    SubElement(group, "text", {"x": str(left + right / 2), "y": "14"}).text = text
    content: bytes = tostring(svg, encoding="utf-8")
    return content
