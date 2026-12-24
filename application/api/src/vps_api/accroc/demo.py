# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The example: an invented shop, and the invented carrier that it calls."""

from functools import lru_cache
from pathlib import Path

from vps_api.accroc.compare import Use
from vps_api.accroc.reading import read
from vps_api.accroc.schema import Document

SPACE = "Boutique Mirabelle (example)"
API = "Zéphyrine Express (invented carrier)"

USES = [
    Use(
        "post",
        "/shipments",
        frozenset(
            {
                "body/recipient/name",
                "body/recipient/city",
                "body/recipient/postcode",
                "body/parcel/weight",
                "body/service",
            }
        ),
        frozenset({"201/id", "201/tracking_url"}),
        (("body/service", ("standard",)),),
    ),
    Use(
        "get",
        "/shipments/{id}",
        frozenset(),
        frozenset({"200/status", "200/delivered_at", "200/recipient/name"}),
    ),
    Use(
        "get",
        "/shipments",
        frozenset({"query/created_after"}),
        frozenset({"200/data/*/id", "200/data/*/status"}),
    ),
    Use(
        "get",
        "/quotes",
        frozenset({"query/postcode", "query/weight"}),
        frozenset({"200/price", "200/currency"}),
    ),
]


@lru_cache(maxsize=1)
def descriptions() -> tuple[Document, Document]:
    folder = Path(__file__).parent / "demo"
    before, after = (
        Document(read((folder / name).read_bytes()))
        for name in ("before.yaml", "after.yaml")
    )
    return before, after
