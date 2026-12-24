# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A small and polite client of the API of OSV (https://google.github.io/osv.dev/api/).

It is the only service of the internet that the worker calls. It learns the package URLs of
the components, and nothing about who uses them: the requests do not say who sends them. The
standard library is enough, and it follows no redirection.
"""

import http.client
import json
import re
import time
from collections.abc import Callable, Sequence
from typing import Any, Self
from urllib.parse import quote, urlsplit

URL = "https://api.osv.dev"
# The most that OSV accepts.
BATCH = 1000
ATTEMPTS = 3
TIMEOUT = 30
# Seconds between two requests, sent one after the other.
PAUSE = 0.05
MAX_WAIT = 60.0
MAX_BYTES = 32 * 1024 * 1024
MAX_PAGES = 20

_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,99}")


def is_identifier(value: object) -> bool:
    """Whether an identifier of OSV can be kept, and put in an address."""
    return isinstance(value, str) and _IDENTIFIER.fullmatch(value) is not None


class OsvUnavailable(Exception):
    """OSV did not answer, or not as documented: nothing can be said of the components."""


class OsvRefused(Exception):
    """OSV says that the request is wrong: sending it again is useless."""


class Osv:
    """One connection, reused, to close after use."""

    def __init__(
        self,
        url: str = URL,
        pause: float = PAUSE,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        address = urlsplit(url)
        if address.scheme not in ("http", "https") or not address.hostname:
            raise ValueError("the address of OSV must start with https://")
        secure = address.scheme == "https"
        kind = http.client.HTTPSConnection if secure else http.client.HTTPConnection
        self._connection = kind(address.hostname, address.port, timeout=TIMEOUT)
        self._pause = pause
        self._sleep = sleep
        self.requests = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *error: object) -> None:
        self._connection.close()

    def _send(
        self, method: str, path: str, body: bytes | None
    ) -> tuple[int, str, bytes]:
        """One request: its status, its Retry-After, and its answer."""
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        self.requests += 1
        self._connection.request(method, path, body, headers)
        response = self._connection.getresponse()
        content = response.read(MAX_BYTES + 1)
        if len(content) > MAX_BYTES:
            self._connection.close()
            raise OsvUnavailable("the answer of OSV is too large")
        return response.status, response.headers.get("Retry-After", ""), content

    def _call(self, method: str, path: str, body: object = None) -> dict[str, Any]:
        encoded = None if body is None else json.dumps(body).encode()
        problem = ""
        wait = 0.0
        for attempt in range(ATTEMPTS):
            self._sleep(wait or self._pause)
            wait = min(MAX_WAIT, 2.0 * 4**attempt)
            try:
                status, retry_after, content = self._send(method, path, encoded)
            except (OSError, http.client.HTTPException) as error:
                self._connection.close()
                problem = type(error).__name__
                continue
            if status == 200:
                try:
                    answer = json.loads(content)
                except (ValueError, RecursionError):
                    answer = None
                if isinstance(answer, dict):
                    return answer
                problem = "an answer that is not a JSON object"
                continue
            if status in (400, 404):
                raise OsvRefused(f"status {status}")
            problem = f"status {status}"
            if retry_after.isdigit():
                wait = min(MAX_WAIT, float(retry_after) or wait)
        raise OsvUnavailable(f"OSV did not answer: {problem}")

    def _batch(self, queries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        answer = self._call("POST", "/v1/querybatch", {"queries": queries})
        results = answer.get("results")
        if not isinstance(results, list) or len(results) != len(queries):
            raise OsvUnavailable("OSV did not answer every query")
        return [result if isinstance(result, dict) else {} for result in results]

    def _query(self, purls: Sequence[str]) -> dict[str, dict[str, str]]:
        found: dict[str, dict[str, str]] = {purl: {} for purl in purls}
        pending = [(purl, "") for purl in purls]
        for _ in range(MAX_PAGES):
            queries = [
                {"package": {"purl": purl}, **({"page_token": page} if page else {})}
                for purl, page in pending
            ]
            following = []
            for (purl, _page), result in zip(
                pending, self._batch(queries), strict=True
            ):
                for item in result.get("vulns") or []:
                    if is_identifier(item.get("id")):
                        found[purl][item["id"]] = str(item.get("modified", ""))[:40]
                if result.get("next_page_token"):
                    following.append((purl, str(result["next_page_token"])))
            if not following:
                return found
            pending = following
        raise OsvUnavailable("OSV has too many pages")

    def query(self, purls: Sequence[str]) -> dict[str, dict[str, str] | None]:
        """The advisories of each package URL: their identifiers, and when they changed.

        None for a package URL that OSV refuses. It refuses the whole batch for one of
        them: the batch is then cut in two, until the wrong one is alone.
        """
        found: dict[str, dict[str, str] | None] = {}
        batches = [
            list(purls[start : start + BATCH]) for start in range(0, len(purls), BATCH)
        ]
        while batches:
            batch = batches.pop()
            try:
                found.update(self._query(batch))
            except OsvRefused:
                if len(batch) == 1:
                    found[batch[0]] = None
                    continue
                half = len(batch) // 2
                batches += [batch[:half], batch[half:]]
        return found

    def advisory(self, identifier: str) -> dict[str, Any] | None:
        """The whole advisory, nothing when OSV does not have it any more."""
        if not is_identifier(identifier):
            return None
        try:
            return self._call("GET", f"/v1/vulns/{quote(identifier, safe='')}")
        except OsvRefused:
            return None
