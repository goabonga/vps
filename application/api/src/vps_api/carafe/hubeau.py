# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Asks Hub'Eau, the public service that publishes the official results, and nothing else.

Its pages are not stable: a result may be on two of them, and another on none. So this asks for
periods short enough to hold in one answer, and splits the ones that do not.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

import httpx

from vps_api.carafe.sheet import Results, Sheet, Unreadable, make_sheet, words

ADDRESS = "https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable"

# The most results that the service gives in one answer, and what this asks for.
ANSWER = 5000
WANTED = 2000
# No network is allowed to keep a thread or the memory busy for long.
ROWS = 40_000
HISTORY_ROWS = 10_000
BYTES = 16 * 1024 * 1024
SECONDS = 60
CALLS = 60

PERIOD = timedelta(days=365)
HISTORY = timedelta(days=5 * 365)
# The service takes at most 20 codes.
CODES = 20

FIELDS = ",".join(
    (
        "code_prelevement",
        "date_prelevement",
        "code_parametre_se",
        "libelle_parametre",
        "code_lieu_analyse",
        "resultat_alphanumerique",
        "resultat_numerique",
        "libelle_unite",
        "limite_qualite_parametre",
        "reference_qualite_parametre",
        "nom_commune",
        "nom_distributeur",
        "conclusion_conformite_prelevement",
        "conformite_limites_bact_prelevement",
        "conformite_limites_pc_prelevement",
        "conformite_references_bact_prelevement",
        "conformite_references_pc_prelevement",
        "code_installation_amont",
        "nom_installation_amont",
        "reseaux",
    )
)


class SourceError(Exception):
    """The service did not answer, or not as expected."""


@dataclass(frozen=True)
class Link:
    """A network that serves a town, or some districts of it."""

    code: str
    name: str
    district: str
    since: str


Step = Callable[[int, int], None]


def no_step(done: int, total: int) -> None:
    """Nobody follows the progress."""


class HubEau:
    """One of these makes one sheet: it counts its questions."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        # No redirect is followed, and no proxy is taken from the environment.
        self.http = httpx.Client(
            base_url=ADDRESS,
            transport=transport,
            timeout=httpx.Timeout(20, connect=5),
            trust_env=False,
        )
        self.calls = 0

    def close(self) -> None:
        self.http.close()

    def ask(self, path: str, parameters: dict[str, str | int]) -> tuple[int, list[Any]]:
        """The number of answers that exist, and the ones of the first page."""
        self.calls += 1
        if self.calls > CALLS:
            raise SourceError("too many questions for one sheet")
        deadline = time.monotonic() + SECONDS
        body = bytearray()
        try:
            with self.http.stream("GET", path, params=parameters) as response:
                # 206: there are more pages.
                if response.status_code not in (200, 206):
                    raise SourceError(f"status {response.status_code}")
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > BYTES:
                        raise SourceError("the answer is too large")
                    if time.monotonic() > deadline:
                        raise SourceError("the answer is too slow")
            answer = json.loads(body)
        except httpx.HTTPError as error:
            raise SourceError(type(error).__name__) from error
        except (ValueError, RecursionError) as error:
            raise SourceError("the answer is not JSON") from error
        if not isinstance(answer, dict):
            raise SourceError("the answer is not an object")
        count, data = answer.get("count"), answer.get("data")
        if not isinstance(count, int) or not isinstance(data, list):
            raise SourceError("the answer has no results")
        return count, data

    def links(self, town: str, year: int) -> list[Link]:
        """The networks that serve a town, in the most recent year that is published."""
        years = f"{year},{year - 1},{year - 2}"
        _, rows = self.ask(
            "/communes_udi", {"code_commune": town, "annee": years, "size": 500}
        )
        found: dict[str, list[Link]] = {}
        try:
            for row in rows:
                if not isinstance(row, dict):
                    raise Unreadable("a network is not an object")
                link = Link(
                    code=words(row, "code_reseau", 20),
                    name=words(row, "nom_reseau"),
                    district=words(row, "nom_quartier"),
                    since=words(row, "debut_alim", 10),
                )
                found.setdefault(words(row, "annee", 4), []).append(link)
        except Unreadable as error:
            raise SourceError(str(error)) from error
        return found[max(found)] if found else []

    def read(
        self,
        results: Results,
        first: date,
        last: date,
        rows: int,
        step: Step = no_step,
        codes: str = "",
    ) -> date:
        """Adds what was published between two days, the most recent first.

        Gives the first day that was reached: rows may be spent before the end.
        """

        def about(
            start: date, end: date, fields: str, size: int
        ) -> dict[str, str | int]:
            asked: dict[str, str | int] = {
                "code_reseau": results.network,
                "date_min_prelevement": start.isoformat(),
                "date_max_prelevement": end.isoformat(),
                "fields": fields,
                "size": size,
            }
            return {**asked, "code_parametre_se": codes} if codes else asked

        path = "/resultats_dis"
        total, _ = self.ask(path, about(first, last, "code_prelevement", 1))
        if not total:
            return first
        days = max(1, (last - first).days // (total // WANTED + 1))
        done, end = 0, last
        while end >= first:
            start = max(first, end - timedelta(days=days))
            count, found = self.ask(path, about(start, end, FIELDS, ANSWER))
            if count > len(found):
                if start == end:
                    raise SourceError("too many results in one day")
                days = (end - start).days // 2
                continue
            try:
                results.add(found)
            except Unreadable as error:
                raise SourceError(str(error)) from error
            done += count
            step(done, total)
            if done >= rows:
                return start
            end = start - timedelta(days=1)
            if count < WANTED:
                # A quieter time of the year: fewer questions are enough.
                days *= 2
        return first

    def sheet(self, network: str, step: Step = no_step) -> Sheet | None:
        """The sheet of a network: a year of results, and older ones of what exceeded."""
        _, newest = self.ask(
            "/resultats_dis",
            {
                "code_reseau": network,
                "size": 1,
                "sort": "desc",
                "fields": "date_prelevement",
            },
        )
        if not newest:
            return None
        try:
            last = date.fromisoformat(words(newest[0], "date_prelevement", 10))
        except (AttributeError, ValueError) as error:
            raise SourceError("the last sample has no date") from error
        results = Results(network)
        reached = (0, 0)

        def moved(done: int, total: int) -> None:
            nonlocal reached
            reached = (done, total)
            step(done, total)

        first = self.read(results, last - PERIOD, last, ROWS, moved)
        searched, before = first, first - timedelta(days=1)
        # What went out of a threshold: since when? What nobody looked for: ever?
        asked = [results.beyond()[:CODES], results.unwatched()[:CODES]]
        for codes in filter(None, asked):
            start = self.read(
                results,
                last - HISTORY,
                before,
                HISTORY_ROWS,
                # The progress stays the one of the year, but says that this goes on.
                lambda *_: step(*reached),
                ",".join(codes),
            )
            searched = start if searched == first else max(searched, start)
        return make_sheet(results, first, searched)
