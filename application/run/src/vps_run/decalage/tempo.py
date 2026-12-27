# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads the colours of the Tempo days, which RTE publishes and Jour Tempo gathers in one file
(Licence Ouverte 2.0).

It is the only address of the internet that the worker calls. It asks for the same file as
everybody, and says nothing of who asks. The file is not trusted: it is refused as a whole when
anything in it is not as expected, and the days already known stay.
"""

import csv
import http.client
import re
from datetime import date, timedelta
from urllib.parse import urlsplit

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_bdd.models.decalage import Summary, TempoDay

URL = "https://jourtempo.fr/api/v1/tempo-historique.csv"
TIMEOUT = 30
MAX_BYTES = 2_000_000
# The words of the file, which is in French.
COLOURS = {"bleu": "blue", "blanc": "white", "rouge": "red"}
# A bill of a year, that may be two years old.
KEPT = timedelta(days=3 * 366)

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class TempoUnavailable(Exception):
    """The file did not come, or is not as documented."""


def download(url: str = URL) -> str:
    """The file, in one request that follows no redirection."""
    address = urlsplit(url)
    if address.scheme not in ("http", "https") or not address.hostname:
        raise ValueError("the address of the tempo days must start with https://")
    secure = address.scheme == "https"
    kind = http.client.HTTPSConnection if secure else http.client.HTTPConnection
    connection = kind(address.hostname, address.port, timeout=TIMEOUT)
    try:
        connection.request("GET", address.path, headers={"Accept": "text/csv"})
        response = connection.getresponse()
        content = response.read(MAX_BYTES + 1)
        if response.status != 200:
            raise TempoUnavailable(f"status {response.status}")
        if len(content) > MAX_BYTES:
            raise TempoUnavailable("the file is too large")
        return content.decode("utf-8-sig")
    except (OSError, http.client.HTTPException, UnicodeDecodeError) as error:
        raise TempoUnavailable(type(error).__name__) from error
    finally:
        connection.close()


def parse(text: str, today: date) -> dict[date, str]:
    """The days that a bill may need. Each one follows the previous one."""
    lines = csv.reader(text.splitlines())
    if next(lines, [])[:2] != ["date", "couleur"]:
        raise TempoUnavailable("the columns are not the expected ones")
    days: dict[date, str] = {}
    previous: date | None = None
    for line in lines:
        if len(line) < 2 or not _DATE.fullmatch(line[0]) or line[1] not in COLOURS:
            raise TempoUnavailable("a line is not a day and its colour")
        try:
            day = date.fromisoformat(line[0])
        except ValueError as error:
            raise TempoUnavailable("a date does not exist") from error
        if previous is not None and day != previous + timedelta(days=1):
            raise TempoUnavailable("a day is missing")
        previous = day
        if line[1] == "rouge" and (day.weekday() > 4 or 3 < day.month < 11):
            raise TempoUnavailable("a day cannot be red")
        if day > today - KEPT:
            days[day] = COLOURS[line[1]]
    if previous is None or not today - KEPT < previous <= today + timedelta(days=7):
        raise TempoUnavailable("the last day is not a recent one")
    return days


def store(session: Session, days: dict[date, str]) -> None:
    """Writes the days, over the ones that were corrected."""
    rows = [{"day": day, "colour": colour} for day, colour in days.items()]
    query = insert(TempoDay).values(rows)
    session.execute(
        query.on_conflict_do_update(
            index_elements=[TempoDay.day], set_={"colour": query.excluded.colour}
        )
    )


def purge(session: Session) -> None:
    """Deletes the summaries that can no longer be read."""
    session.execute(delete(Summary).where(Summary.expires_on <= func.current_date()))
