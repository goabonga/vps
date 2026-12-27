# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The colours of the Tempo days: the ones that the package holds, then the ones that the worker
wrote in the database.
"""

import logging
from datetime import date, timedelta
from functools import cache
from importlib.resources import files

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from vps_api.decalage.grid import Strict
from vps_bdd.models.decalage import TempoDay

logger = logging.getLogger("uvicorn.error")

SOURCE = "RTE, via Jour Tempo"
SOURCE_URL = "https://www.data.gouv.fr/datasets/historique-des-couleurs-tempo-depuis-2014-jours-bleus-blancs-et-rouges"


class TempoDays(Strict):
    """Every day from the first one to the last one is known: the others are blue."""

    first: date
    last: date
    white: list[date]
    red: list[date]
    source: str = SOURCE
    source_url: str = SOURCE_URL
    licence: str = "Licence Ouverte 2.0"


@cache
def shipped() -> TempoDays:
    text = files(__package__).joinpath("tempo.json").read_text()
    return TempoDays.model_validate_json(text)


def merge(known: TempoDays, newer: dict[date, str]) -> TempoDays:
    """Adds the days that follow each other: a hole would pass for blue days."""
    white = {day for day in known.white if day not in newer}
    red = {day for day in known.red if day not in newer}
    last = known.last
    while last + timedelta(days=1) in newer:
        last += timedelta(days=1)
    for day, colour in newer.items():
        if known.first <= day <= last and colour != "blue":
            (white if colour == "white" else red).add(day)
    return known.model_copy(
        update={"last": last, "white": sorted(white), "red": sorted(red)}
    )


def tempo_days(session: Session) -> TempoDays:
    known = shipped()
    try:
        rows = session.execute(
            select(TempoDay.day, TempoDay.colour).where(TempoDay.day >= known.first)
        )
        return merge(known, {day: colour for day, colour in rows})
    except SQLAlchemyError as error:
        # The page can do without the last days.
        logger.warning("the tempo days are the shipped ones: %s", type(error).__name__)
        return known
