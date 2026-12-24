# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An example to look around. The product is invented; its components are real packages, and
what is found in them is what OSV really says."""

import json
from dataclasses import dataclass
from datetime import date

NAME = "Example: welcome kiosk"
PRIVATE = ("@example/",)


@dataclass(frozen=True)
class Example:
    name: str
    shipped_on: date
    supported_until: date | None
    customers: int
    purls: tuple[str, ...]

    @property
    def sbom(self) -> bytes:
        components = [
            {"type": "library", "name": purl, "purl": purl} for purl in self.purls
        ]
        document = {"bomFormat": "CycloneDX", "specVersion": "1.6"}
        return json.dumps({**document, "components": components}).encode()


EXAMPLES = (
    Example(
        "1.0",
        date(2023, 3, 14),
        date(2025, 3, 14),
        3,
        (
            "pkg:npm/%40example/display@1.0.0",
            "pkg:npm/axios@0.21.1",
            "pkg:npm/express@4.17.1",
            "pkg:npm/jsonwebtoken@8.5.1",
            "pkg:npm/lodash@4.17.15",
            "pkg:pypi/jinja2@2.11.2",
            "pkg:pypi/requests@2.25.0",
            "pkg:deb/debian/openssl@1.1.1n-0?distro=debian-11",
        ),
    ),
    Example(
        "1.4",
        date(2024, 5, 22),
        date(2027, 5, 22),
        11,
        (
            "pkg:npm/%40example/display@1.4.0",
            "pkg:npm/axios@1.6.8",
            "pkg:npm/express@4.19.2",
            "pkg:npm/jsonwebtoken@9.0.2",
            "pkg:npm/lodash@4.17.21",
            "pkg:pypi/jinja2@3.1.4",
            "pkg:pypi/requests@2.31.0",
            "pkg:deb/debian/openssl@3.0.11-1?distro=debian-12",
        ),
    ),
    Example(
        "2.0",
        date(2025, 11, 4),
        None,
        6,
        (
            "pkg:npm/%40example/display@2.0.0",
            "pkg:npm/axios@1.13.1",
            "pkg:npm/express@5.1.0",
            "pkg:npm/jsonwebtoken@9.0.2",
            "pkg:npm/lodash@4.17.21",
            "pkg:pypi/jinja2@3.1.6",
            "pkg:pypi/requests@2.32.5",
        ),
    ),
)
