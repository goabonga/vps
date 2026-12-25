# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads the XML of an invoice, which may be hostile.

A document type is refused before anything of it is used: there is then no entity to expand and
no address to call. Each element keeps the line where it starts, to tell people where to look.
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, NoReturn
from xml.parsers import expat

MAX_ELEMENTS = 100_000
MAX_DEPTH = 60

RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
RAM = (
    "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
)
UDT = "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
CBC = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
CAC = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
INVOICE = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
CREDIT_NOTE = "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"

PREFIXES = {"rsm": RSM, "ram": RAM, "udt": UDT, "cbc": CBC, "cac": CAC}


class XmlError(Exception):
    """Why the XML cannot be read: a code, and the line."""

    def __init__(self, code: str, line: int = 0) -> None:
        super().__init__(code)
        self.code = code
        self.line = line


@dataclass
class Node:
    namespace: str
    name: str
    line: int
    attributes: dict[str, str] = field(default_factory=dict)
    children: list["Node"] = field(default_factory=list)
    text: str = ""

    def find(self, step: str) -> "Node | None":
        """The first child of a name such as "ram:ID"."""
        return next(self.find_all(step), None)

    def find_all(self, step: str) -> Iterator["Node"]:
        prefix, _, name = step.partition(":")
        namespace = PREFIXES[prefix]
        return (
            child
            for child in self.children
            if child.name == name and child.namespace == namespace
        )


class _Builder:
    def __init__(self, parser: Any) -> None:
        self.parser = parser
        self.root: Node | None = None
        self.stack: list[Node] = []
        self.pieces: list[list[str]] = []
        self.elements = 0

    def fail(self, code: str) -> XmlError:
        return XmlError(code, self.parser.CurrentLineNumber)

    def refuse(self, *_: object) -> NoReturn:
        raise self.fail("xml_doctype")

    def start(self, name: str, attributes: dict[str, str]) -> None:
        self.elements += 1
        if self.elements > MAX_ELEMENTS or len(self.stack) >= MAX_DEPTH:
            raise self.fail("xml_too_large")
        namespace, _, local = name.rpartition(" ")
        node = Node(namespace, local, self.parser.CurrentLineNumber, attributes)
        if self.stack:
            self.stack[-1].children.append(node)
        else:
            self.root = node
        self.stack.append(node)
        self.pieces.append([])

    def data(self, text: str) -> None:
        if self.pieces:
            self.pieces[-1].append(text)

    def end(self, _: str) -> None:
        self.stack.pop().text = "".join(self.pieces.pop()).strip()


def read_xml(content: bytes) -> Node:
    """The root of the document, or an XmlError."""
    parser = expat.ParserCreate(namespace_separator=" ")
    parser.buffer_text = True
    builder = _Builder(parser)
    parser.StartDoctypeDeclHandler = builder.refuse
    parser.EntityDeclHandler = builder.refuse
    parser.ExternalEntityRefHandler = builder.refuse
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    try:
        parser.Parse(content, True)
    except expat.ExpatError as error:
        raise XmlError("xml_broken", error.lineno) from error
    except (LookupError, ValueError) as error:
        # An encoding that does not exist, or that is not one byte for each character.
        raise XmlError("xml_broken") from error
    if builder.root is None:
        raise XmlError("xml_broken")
    return builder.root
