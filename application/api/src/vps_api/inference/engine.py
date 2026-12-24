# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Takes a request to the Space that computes it: its turn, the call, and one more try.

While it waits, a request only holds a row of the database, that it touches every second: no
thread, and no connection. Its body stays in the memory of this process, and nowhere else.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Concatenate, ParamSpec, TypeVar
from uuid import UUID

import anyio
import httpx
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, sessionmaker

from vps_api.chevetre.context import Context, context_of
from vps_api.chevetre.emails import Email
from vps_api.chevetre.settings import Settings as Shop
from vps_api.inference import meter, moderation, policy, texts
from vps_api.inference.catalogue import TASKS, Model, start_price
from vps_api.inference.errors import ApiError, missing_model
from vps_api.inference.keeper import call_headers, now
from vps_api.inference.meter import Bill, Caller
from vps_api.inference.settings import Host, Settings
from vps_bdd import spaces
from vps_bdd.spaces import Refused

logger = logging.getLogger("uvicorn.error")

P = ParamSpec("P")
T = TypeVar("T")

# How often a request asks for its turn, in seconds, when nothing ends in this process.
ASK = 1.0
# How many connections to the database the requests share. The others are for the page and for
# the keepers: a crowd waits here, in place of finding none left.
CONNECTIONS = 3
# The call is given up this long before the end of its lease.
SAFETY = 10
# How many pictures this process holds at once. Its memory is small.
PICTURES = 4
# The largest answer of a Space.
MAX_ANSWER = 40 * 1024 * 1024
# What a start takes while none was measured, in seconds.
START = 60
LACKS = {
    "vision": "it does not read pictures",
    "tools": "it does not call functions",
    "json": "it does not promise a format",
    "stream": "it answers at once, without a stream",
}


@dataclass
class Engine:
    """What the routes of the inference share."""

    sessions: sessionmaker[Session]
    settings: Settings
    client: httpx.AsyncClient
    clock: Callable[[], datetime] = now
    pictures: asyncio.Semaphore = field(
        default_factory=lambda: asyncio.Semaphore(PICTURES)
    )
    connections: asyncio.Semaphore = field(
        default_factory=lambda: asyncio.Semaphore(CONNECTIONS)
    )
    # Set when a request ends, for the ones that wait for the same Space in this process.
    ends: dict[str, asyncio.Event] = field(default_factory=dict)
    # What sends the emails, the ones that leave, and the day of the last one on each budget.
    shop: Context = field(default_factory=lambda: context_of(Shop()))
    emails: set[asyncio.Task[None]] = field(default_factory=set)
    told: dict[str, date] = field(default_factory=dict)

    async def db(
        self,
        work: Callable[Concatenate[Session, P], T],
        *args: P.args,
        **kwargs: P.kwargs,
    ) -> T:
        """A short transaction, in a thread."""

        def run() -> T:
            with self.sessions.begin() as session:
                return work(session, *args, **kwargs)

        async with self.connections:
            return await run_in_threadpool(run)

    async def end(self, name: str) -> None:
        """Waits until a request ends, for a second at most."""
        event = self.ends.setdefault(name, asyncio.Event())
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(ASK):
                await event.wait()

    def model(
        self, name: str, task: str, caller: Caller, *abilities: str
    ) -> tuple[Model, Host]:
        """A model that this caller may use, and that does what is asked."""
        model = self.settings.catalogue.get(name)
        if not model:
            raise missing_model()
        if model.task != task:
            text = f"{name} is not made for this: call {TASKS[model.task][0]}"
            raise ApiError(400, "model_lacks_ability", text, "model")
        for ability in abilities:
            if ability not in model.abilities:
                text = f"{name} cannot do this: {LACKS[ability]}"
                raise ApiError(400, "model_lacks_ability", text, "model")
        host = self.settings.host(model.machine)
        if not host or not caller.owner and not self.settings.sold(name):
            text = f"{name} is not open yet: ask for it in your account"
            raise ApiError(404, "model_not_open", text, "model")
        return model, host

    def tell(self, to: str, email: Email) -> None:
        """Sends an email, and does not make the request wait for it."""
        if to:
            task = asyncio.create_task(
                run_in_threadpool(self.shop.mailer.send, to, *email)
            )
            self.emails.add(task)
            task.add_done_callback(self.emails.discard)

    async def check(self, caller: Caller, task: str, *said: str) -> None:
        """Refuses what the rules of use forbid, and counts it."""
        reason = await run_in_threadpool(policy.reason_of, "\n".join(said), task)
        if not reason:
            return
        if reason in moderation.SERIOUS:
            email = await self.db(moderation.strike, caller.account, reason)
            if email:
                shop = self.shop.settings
                self.tell(email, texts.suspended(shop, reason, self.clock()))
                self.tell(shop.mail_owner, texts.account_to_review(shop, reason))
        raise policy.refused(reason)

    @asynccontextmanager
    async def turn(
        self,
        host: Host,
        account: UUID,
        wait: float | None = None,
        bill: Bill | None = None,
    ) -> AsyncIterator[float]:
        """Waits for the Space, and holds a lease on it. Gives how long it may be used.

        The bill receives the price of the start, when this customer caused it.
        """
        rules, budget = host.rules, self.settings.budget
        limit = self.settings.wait if wait is None else wait
        try:
            ticket = await self.db(spaces.enter, rules, account, budget, self.clock())
        except Refused as refused:
            raise self.refusal(refused, host) from refused
        began = time.monotonic()
        try:
            while True:
                try:
                    turn = await self.db(
                        spaces.ask, rules, ticket, budget, self.clock()
                    )
                except Refused as refused:
                    raise self.refusal(refused, host) from refused
                if turn.lease_until:
                    if bill and turn.woke:
                        bill.start = start_price(rules.price)
                    break
                if time.monotonic() - began >= limit:
                    if turn.state == "ready":
                        raise ApiError(503, "busy", "too many requests wait", None, 15)
                    text = "the machine of this model is starting, send it again soon"
                    left = await self.db(self.start_left, host)
                    raise ApiError(503, "model_starting", text, None, left)
                await self.end(rules.name)
            yield max(1.0, rules.lease - SAFETY)
        finally:
            with anyio.CancelScope(shield=True):
                await self.db(spaces.leave, rules.name, ticket, self.clock())
                if event := self.ends.pop(rules.name, None):
                    event.set()

    def start_left(self, session: Session, host: Host) -> int:
        """How many seconds a start still takes, as far as the last one tells."""
        space = spaces.show(session, host.rules.name)
        if not space or space.state != "starting":
            return START
        passed = (self.clock() - space.state_since).total_seconds()
        return max(5, round((space.start_seconds or START) - passed))

    def refusal(self, refused: Refused, host: Host) -> ApiError:
        if refused.code == "budget":
            name, today = host.rules.name, self.clock().date()
            logger.warning("no money is left for the space %s", name)
            if self.told.get(name) != today:
                self.told[name] = today
                shop = self.shop.settings
                self.tell(shop.mail_owner, texts.out_of_budget(shop, name))
            text = "this model is closed for now: its budget is used up. Nothing is charged"
            return ApiError(503, "budget_reached", text, None, 3600)
        if refused.code == "failed":
            text = "the machine of this model does not start. Nothing is charged"
            return ApiError(503, "model_unavailable", text, None, 120)
        return ApiError(503, "busy", "too many requests wait for this model", None, 15)

    async def post(
        self, host: Host, path: str, lasts: float, **options: Any
    ) -> httpx.Response:
        """Calls the Space, twice when it did not answer. The caller holds a lease."""
        end = time.monotonic() + lasts
        url, headers = host.url + path, call_headers(self.settings, host)
        for attempt in (1, 2):
            left = end - time.monotonic()
            try:
                async with asyncio.timeout(max(0.1, left)):
                    async with self.client.stream(
                        "POST", url, headers=headers, **options
                    ) as answer:
                        content = bytearray()
                        async for chunk in answer.aiter_bytes():
                            content += chunk
                            if len(content) > MAX_ANSWER:
                                raise ApiError(
                                    502, "model_failed", "too long an answer"
                                )
                if answer.status_code < 500:
                    return httpx.Response(
                        answer.status_code,
                        headers={
                            name: value
                            for name, value in answer.headers.items()
                            if name in ("content-type", "x-report")
                        },
                        content=bytes(content),
                    )
                problem = str(answer.status_code)
            except TimeoutError as error:
                logger.warning("the space %s took too long", host.rules.name)
                text = "the model took too long. Nothing is charged"
                raise ApiError(504, "timeout", text) from error
            except httpx.HTTPError as error:
                problem = type(error).__name__
            logger.warning(
                "the space %s: %s, try %s", host.rules.name, problem, attempt
            )
            if attempt == 1:
                await asyncio.sleep(min(1.0, ASK))
        raise failed()

    @asynccontextmanager
    async def bill(
        self, caller: Caller, model: Model, host: Host, at_most: int
    ) -> AsyncIterator[Bill]:
        """Sets the credits aside, then charges what the block wrote in the bill.

        Nothing is charged for a block that fails.
        """
        at_most += start_price(host.rules.price)
        usage = await self.db(meter.reserve, caller, model.name, at_most)
        bill = Bill()
        try:
            yield bill
        except ApiError as error:
            bill.state, bill.error = "failed", error.code
            raise
        except BaseException:
            bill.state, bill.error = "failed", "internal"
            raise
        finally:
            with anyio.CancelScope(shield=True):
                await self.db(meter.settle, usage, bill)


def failed() -> ApiError:
    text = "the model failed. Nothing is charged, you may try again"
    return ApiError(502, "model_failed", text, None, 5)
