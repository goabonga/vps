# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of Quatorze.

The secret of a kitchen is only in the Authorization header: neither in an address nor in a
log.
"""

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from vps_api.database import DatabaseSession
from vps_api.quatorze import catalogue, store
from vps_api.quatorze.errors import Refused
from vps_api.quatorze.example import create_example
from vps_api.quatorze.limits import BodyLimit, Limits, visitor
from vps_api.quatorze.schemas import (
    Approval,
    CatalogueEntry,
    IngredientIn,
    IngredientName,
    KitchenIn,
    KitchenName,
    MenuIn,
    MenuName,
    NewRecipe,
    Opened,
    PublicSheet,
    RecipeIn,
    Seen,
    SheetOut,
    Whole,
)
from vps_api.quatorze.store import Pantry

logger = logging.getLogger("uvicorn.error")


def count(request: Request) -> None:
    limits: Limits = request.app.state.quatorze_limits
    limits.calls.take(visitor(request.client.host if request.client else None))


def count_creation(request: Request) -> None:
    limits: Limits = request.app.state.quatorze_limits
    limits.creations.take(visitor(request.client.host if request.client else None))
    limits.all_creations.take("")


router = APIRouter(
    prefix="/api/quatorze", tags=["quatorze"], dependencies=[Depends(count)]
)


def secret_of(authorization: Annotated[str, Header()] = "") -> str:
    scheme, _, secret = authorization.partition(" ")
    if scheme.lower() != "bearer" or not secret:
        raise Refused(401, "no_secret")
    return secret


Secret = Annotated[str, Depends(secret_of)]


def open_to_change(session: DatabaseSession, secret: Secret) -> Pantry:
    return Pantry.of(session, store.find_kitchen(session, secret, lock=True))


Mine = Annotated[Pantry, Depends(open_to_change)]


def saved(pantry: Pantry) -> Whole:
    pantry.session.flush()
    answer = pantry.whole()
    pantry.session.commit()
    return answer


@router.get("/catalogue")
def read_catalogue(response: Response) -> list[CatalogueEntry]:
    """The starter list: only suggestions."""
    response.headers["Cache-Control"] = "public, max-age=3600"
    return [
        CatalogueEntry(name=e.name, contains=list(e.contains), read_label=e.read_label)
        for e in catalogue.ENTRIES
    ]


@router.get("/public/{code}")
def read_public(session: DatabaseSession, code: str, response: Response) -> PublicSheet:
    """The page behind the QR code of a menu."""
    response.headers["Cache-Control"] = "no-store"
    return store.public_sheet(session, code)


@router.post("/kitchens", status_code=201, dependencies=[Depends(count_creation)])
def create_kitchen(session: DatabaseSession, new: KitchenIn) -> Opened:
    _, secret = store.create_kitchen(session, new.name, new.menu)
    session.commit()
    return Opened(secret=secret)


@router.post("/examples", status_code=201, dependencies=[Depends(count_creation)])
def create_an_example(session: DatabaseSession) -> Opened:
    """An invented kitchen, to look around."""
    secret = create_example(session)
    session.commit()
    return Opened(secret=secret)


@router.get("/kitchen")
def read_kitchen(session: DatabaseSession, secret: Secret, response: Response) -> Whole:
    response.headers["Cache-Control"] = "no-store"
    return store.open_kitchen(session, secret).whole()


@router.put("/kitchen")
def rename_kitchen(pantry: Mine, new: KitchenName) -> Whole:
    pantry.kitchen.name = new.name
    return saved(pantry)


@router.post("/kitchen/secret")
def change_secret(pantry: Mine) -> Opened:
    """A new link. The previous one stops working."""
    secret = store.change_secret(pantry.kitchen)
    pantry.session.commit()
    return Opened(secret=secret)


@router.delete("/kitchen", status_code=204)
def delete_kitchen(pantry: Mine) -> None:
    """With its ingredients, its recipes, its menus and its sheets."""
    pantry.session.delete(pantry.kitchen)
    pantry.session.commit()


@router.post("/ingredients", status_code=201)
def create_ingredient(pantry: Mine, new: IngredientName) -> Whole:
    pantry.add_ingredient(new.name)
    return saved(pantry)


@router.put("/ingredients/{id}")
def change_ingredient(pantry: Mine, id: UUID, new: IngredientIn) -> Whole:
    pantry.change_ingredient(id, new)
    return saved(pantry)


@router.delete("/ingredients/{id}")
def delete_ingredient(pantry: Mine, id: UUID) -> Whole:
    pantry.delete_ingredient(id)
    return saved(pantry)


@router.post("/recipes", status_code=201)
def create_recipe(pantry: Mine, new: NewRecipe) -> Whole:
    pantry.add_recipe(new)
    return saved(pantry)


@router.put("/recipes/{id}")
def change_recipe(pantry: Mine, id: UUID, new: RecipeIn) -> Whole:
    pantry.change_recipe(id, new)
    return saved(pantry)


@router.post("/recipes/{id}/approve")
def approve_recipe(pantry: Mine, id: UUID, seen: Seen) -> Whole:
    pantry.approve_recipe(id, seen)
    return saved(pantry)


@router.delete("/recipes/{id}")
def delete_recipe(pantry: Mine, id: UUID) -> Whole:
    pantry.delete_recipe(id)
    return saved(pantry)


@router.post("/menus", status_code=201)
def create_menu(pantry: Mine, new: MenuName) -> Whole:
    pantry.new_menu(new.name, new.event_date)
    return saved(pantry)


@router.put("/menus/{id}")
def change_menu(pantry: Mine, id: UUID, new: MenuIn) -> Whole:
    pantry.change_menu(id, new)
    return saved(pantry)


@router.post("/menus/{id}/copy", status_code=201)
def copy_menu(pantry: Mine, id: UUID, new: MenuName) -> Whole:
    """The same dishes, with a page and a history of their own."""
    pantry.new_menu(new.name, new.event_date, pantry.menu(id))
    return saved(pantry)


@router.delete("/menus/{id}")
def delete_menu(pantry: Mine, id: UUID) -> Whole:
    """With its public page and its history."""
    pantry.delete_menu(id)
    return saved(pantry)


@router.post("/menus/{id}/publish")
def publish_menu(pantry: Mine, id: UUID, approval: Approval) -> Whole:
    pantry.publish(id, approval.digest)
    return saved(pantry)


@router.get("/menus/{id}/sheets/{number}")
def read_sheet(
    session: DatabaseSession, secret: Secret, id: UUID, number: int
) -> SheetOut:
    return store.open_kitchen(session, secret).sheet(id, number)


def refused(_: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, Refused):
        raise error
    detail = {"code": error.code, **error.details}
    return JSONResponse({"detail": detail}, error.status)


def unavailable(_: Request, error: Exception) -> JSONResponse:
    logger.warning("the database does not answer: %s", type(error).__name__)
    return JSONResponse({"detail": {"code": "unavailable"}}, 503)


def install(app: FastAPI) -> None:
    """Adds Quatorze to the api."""
    app.state.quatorze_limits = Limits()
    app.include_router(router)
    app.add_middleware(BodyLimit)
    app.add_exception_handler(Refused, refused)
    app.add_exception_handler(OperationalError, unavailable)
    app.add_exception_handler(PoolTimeoutError, unavailable)
