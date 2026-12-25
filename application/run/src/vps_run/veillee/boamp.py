# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A small and polite client of the open data of the BOAMP.

It is the only service of the internet that the worker calls: the official bulletin of public
contracts, published by the DILA under the Licence Ouverte 2.0, without a key. The requests ask
for the notices of the whole country, so they tell nothing about who uses them. The standard
library is enough, and it follows no redirection.
"""

import http.client
import json
import time
import zlib
from collections.abc import Callable, Iterator
from typing import Any, Self
from urllib.parse import urlencode, urlsplit

URL = "https://boamp-datadila.opendatasoft.com"
PATH = "/api/explore/v2.1/catalog/datasets/boamp/records"
PAGE = 50
# The API refuses to go further than this into one question.
MAX_RECORDS = 10_000
ATTEMPTS = 3
TIMEOUT = 60
# Seconds between two requests, sent one after the other.
PAUSE = 0.5
MAX_WAIT = 60.0
MAX_BYTES = 32 * 1024 * 1024


class BoampUnavailable(Exception):
    """The BOAMP did not answer, or not as documented: what is known stays as it is."""


def text(value: str) -> str:
    """A value between quotes, in a question."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class Boamp:
    """One connection, reused, to close after use."""

    def __init__(
        self,
        url: str = URL,
        pause: float = PAUSE,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        address = urlsplit(url)
        if address.scheme not in ("http", "https") or not address.hostname:
            raise ValueError("the address of the BOAMP must start with https://")
        secure = address.scheme == "https"
        kind = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        self._connection = kind(address.hostname, address.port, timeout=TIMEOUT)
        self._pause = pause
        self._sleep = sleep

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *error: object) -> None:
        self._connection.close()

    def _send(self, path: str) -> tuple[int, str, bytes]:
        """One request: its status, its Retry-After, and its answer."""
        headers = {"Accept": "application/json", "Accept-Encoding": "gzip"}
        self._connection.request("GET", path, headers=headers)
        response = self._connection.getresponse()
        content = response.read(MAX_BYTES + 1)
        if response.headers.get("Content-Encoding") == "gzip":
            # A small answer must not become a huge one.
            unzip = zlib.decompressobj(zlib.MAX_WBITS | 16)
            content = unzip.decompress(content, MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            self._connection.close()
            raise BoampUnavailable("an answer that is too large")
        return response.status, response.headers.get("Retry-After", ""), content

    def _page(self, path: str) -> list[dict[str, Any]]:
        problem = ""
        wait = 0.0
        for attempt in range(ATTEMPTS):
            self._sleep(wait or self._pause)
            wait = min(MAX_WAIT, 2.0 * 4**attempt)
            try:
                status, retry_after, content = self._send(path)
            except (OSError, http.client.HTTPException, zlib.error) as error:
                self._connection.close()
                problem = type(error).__name__
                continue
            if status == 200:
                try:
                    records = json.loads(content)["results"]
                    if all(isinstance(record, dict) for record in records):
                        return list(records)
                except (ValueError, KeyError, TypeError, RecursionError):
                    pass
                problem = "an answer that is not a list of records"
                continue
            problem = f"status {status}"
            if status < 500 and status != 429:
                break
            if retry_after.isdigit():
                wait = min(MAX_WAIT, float(retry_after) or wait)
        raise BoampUnavailable(problem)

    def records(self, where: str, select: str) -> Iterator[list[dict[str, Any]]]:
        """Every record that answers a question, page by page, the oldest first."""
        for offset in range(0, MAX_RECORDS, PAGE):
            query = {
                "where": where,
                "select": select,
                "order_by": "dateparution, idweb",
                "limit": PAGE,
                "offset": offset,
            }
            page = self._page(f"{PATH}?{urlencode(query)}")
            if page:
                yield page
            if len(page) < PAGE:
                return
        raise BoampUnavailable("too many records")
