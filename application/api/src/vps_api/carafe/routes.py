# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""The routes of carafe. They only read, and need no account."""

from collections.abc import Iterable
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Path, Query, Request
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from vps_api.carafe import demo, towns
from vps_api.carafe.copies import Copies, Copy, Make, State
from vps_api.carafe.hubeau import HubEau, Link, Step
from vps_api.carafe.sheet import Sheet

router = APIRouter(prefix="/api/carafe", tags=["carafe"])

FOUND = 12

TownCode = Annotated[str, Path(pattern=r"^([0-9][0-9AB][0-9]{3}|example)$")]
NetworkCode = Annotated[str, Path(pattern=r"^[0-9A-Z]{9}$")]


class FoundTown(BaseModel):
    code: str
    name: str
    department: str


class Found(BaseModel):
    count: int
    towns: list[FoundTown]


class Network(BaseModel):
    code: str
    name: str
    districts: list[str]


class Answer(BaseModel):
    """state is the one of the last question to the public service.

    ready: the copy is recent. pending: it is being asked. failed: it did not answer. off: this
    server does not ask it. busy: too many questions at once, try later. An older copy may come
    with each of them, made at fetched_at.
    """

    state: State
    fetched_at: datetime | None = None
    done: int = 0
    total: int = 0
    example: bool = False


class TownAnswer(Answer):
    code: str
    name: str
    department: str
    # None while nothing is known. Empty: the service publishes no network for the town.
    networks: list[Network] | None = None


class SheetAnswer(Answer):
    # None with "ready": the service publishes no result for the network.
    sheet: Sheet | None = None


class Problem(BaseModel):
    detail: str


UNKNOWN: dict[int | str, dict[str, Any]] = {
    404: {"model": Problem, "description": "No such town, or no such network in it"},
    503: {"model": Problem, "description": "The database does not answer"},
}


def grouped(links: Iterable[Link]) -> list[Network]:
    """The networks of a town, with the districts of each. "-" is the whole town."""
    networks: dict[str, Network] = {}
    for link in links:
        network = networks.setdefault(
            link.code, Network(code=link.code, name=link.name, districts=[])
        )
        if link.district.strip("- "):
            network.districts.append(link.district.lstrip("- "))
    return sorted(networks.values(), key=lambda network: network.name)


def copy_of(request: Request, key: str, make: Make) -> Copy:
    copies: Copies = request.app.state.copies
    try:
        return copies.read(key, make)
    except SQLAlchemyError as error:
        raise HTTPException(503, "the database does not answer") from error


def status(copy: Copy) -> dict[str, Any]:
    return {
        "state": copy.state,
        "fetched_at": copy.fetched_at,
        "done": copy.done,
        "total": copy.total,
    }


@router.get("/towns")
def find_towns(q: Annotated[str, Query(min_length=1, max_length=80)]) -> Found:
    """The towns whose name has these words, or the one of this INSEE code."""
    count, found = towns.search(q, FOUND)
    return Found(
        count=count,
        towns=[
            FoundTown(code=town.code, name=town.name, department=town.department)
            for town in found
        ],
    )


@router.get("/towns/{town}", responses=UNKNOWN)
def read_town(request: Request, town: TownCode) -> TownAnswer:
    """The networks that serve a town: a town may have several, whose water differs."""
    if town == demo.TOWN:
        return TownAnswer(
            code=town,
            name=demo.NAME,
            department="",
            networks=grouped(demo.LINKS),
            state="ready",
            fetched_at=datetime.now(UTC),
            example=True,
        )
    listed = towns.every().get(town)
    if listed is None:
        raise HTTPException(404, "no published network serves a town of this code")

    def make(source: HubEau, step: Step) -> dict[str, Any]:
        links = source.links(town, date.today().year)
        return {"networks": [network.model_dump() for network in grouped(links)]}

    copy = copy_of(request, f"town:{town}", make)
    return TownAnswer(
        code=town,
        name=listed.name,
        department=listed.department,
        networks=[Network(**known) for known in copy.body["networks"]]
        if copy.body
        else None,
        **status(copy),
    )


@router.get("/towns/{town}/networks/{network}", responses=UNKNOWN)
def read_sheet(request: Request, town: TownCode, network: NetworkCode) -> SheetAnswer:
    """The sheet of a network. Ask again while it is pending."""
    answer = read_town(request, town)
    if answer.networks is None:
        # Which networks serve the town is still to be known.
        return SheetAnswer(state=answer.state)
    if network not in {known.code for known in answer.networks}:
        raise HTTPException(404, "this network does not serve this town")
    if town == demo.TOWN:
        return SheetAnswer(
            state="ready",
            fetched_at=datetime.now(UTC),
            example=True,
            sheet=demo.sheet(network, date.today()),
        )

    def make(source: HubEau, step: Step) -> dict[str, Any] | None:
        sheet = source.sheet(network, step)
        return sheet.model_dump(mode="json") if sheet else None

    copy = copy_of(request, f"network:{network}", make)
    # A sheet of an older version of the code may have another form: it is made again.
    try:
        sheet = copy.body and Sheet.model_validate(copy.body)
    except ValueError:
        sheet = None
    return SheetAnswer(sheet=sheet or None, **status(copy))
