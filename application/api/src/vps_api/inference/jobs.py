# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The jobs: up to twenty pictures for one operation, without waiting for the answer.

The evening of a series needs one: the light of every picture is measured first, and they are
all brought to the one in the middle. A process that dies leaves its job to another one, which
goes on at the first picture that is not done.
"""

import asyncio
import json
import logging
from collections.abc import Sequence
from datetime import timedelta
from statistics import median
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Path, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, load_only

from vps_api.chevetre.accounts import now
from vps_api.chevetre.context import Context
from vps_api.inference import meter
from vps_api.inference.catalogue import price_of
from vps_api.inference.engine import Engine
from vps_api.inference.errors import ApiError
from vps_api.inference.meter import Caller
from vps_api.inference.settings import Host, Settings
from vps_api.inference.v1 import (
    OPTIONS,
    PICTURE,
    Options,
    Shares,
    Someone,
    charge,
    cleaned,
    parameters,
    received,
    retouch,
)
from vps_bdd import spaces
from vps_bdd.models.chevetre import Account
from vps_bdd.models.inference import Job, JobPicture

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/jobs")

PICTURES = 20
# The jobs of an account that are not over, and what they all may hold in the database.
OPEN = 5
MAX_STORED = 400 * 1024 * 1024
MAX_STORED_ACCOUNT = 100 * 1024 * 1024
# How long the pictures of a job may take to come.
UPLOADS = timedelta(hours=1)
RUNNER_LASTS = timedelta(seconds=60)
# The Space of the operations on pictures: see models/.
MACHINE = "photo"
# The budgets only look at this month.
SPENDING = timedelta(days=62)

Number = Annotated[int, Path(ge=1, le=PICTURES)]


class NewJob(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: str = Field(max_length=20)
    options: dict[str, bool | int | str] = Field(default_factory=dict, max_length=10)


def shown(session: Session, job: Job) -> dict[str, Any]:
    query = select(JobPicture).where(JobPicture.job_id == job.id)
    light = load_only(
        JobPicture.position, JobPicture.state, JobPicture.error, JobPicture.report
    )
    return {
        "id": str(job.id),
        "object": "job",
        "operation": job.operation,
        "options": job.options,
        "state": job.state,
        "created_at": job.created_at.isoformat(),
        "expires_at": job.expires_at.isoformat(),
        "pictures": [
            {
                "number": one.position,
                "state": one.state,
                "error": one.error or None,
                "report": one.report,
            }
            for one in session.scalars(
                query.options(light).order_by(JobPicture.position)
            )
        ],
    }


def job_of(session: Session, caller: Caller, job_id: UUID, lock: bool = False) -> Job:
    """A job of this account. The one of another account does not exist."""
    query = select(Job).where(Job.id == job_id, Job.account_id == caller.account)
    job = session.scalars(query.with_for_update() if lock else query).one_or_none()
    if not job:
        raise ApiError(404, "job_not_found", "there is no such job")
    return job


@router.post("", status_code=201)
async def create(body: NewJob, engine: Shares, caller: Someone) -> dict[str, Any]:
    """Opens a job. Then send its pictures, and start it."""
    engine.model(body.operation, "images", caller)
    try:
        options: Options = OPTIONS[body.operation].model_validate(body.options)
        flat = options.output == "jpeg" or options.note
        if flat and body.operation == "background" and not body.options.get("colour"):
            raise ApiError(400, "needs_colour", "a JPEG or a note needs a colour")
    except ValidationError as error:
        text = f"these options are not the ones of {body.operation}"
        raise ApiError(400, "invalid_options", text, "options") from error

    def add(session: Session) -> dict[str, Any]:
        session.get(Account, caller.account, with_for_update=True)
        alive = (
            select(func.count())
            .select_from(Job)
            .where(Job.account_id == caller.account, Job.state.in_(("open", "queued")))
        )
        if (session.scalar(alive) or 0) >= OPEN:
            raise ApiError(409, "too_many_jobs", f"{OPEN} jobs at once at most")
        job = Job(
            id=uuid4(),
            account_id=caller.account,
            key_id=caller.key,
            operation=body.operation,
            options=parameters(options),
            created_at=now(),
            expires_at=now() + UPLOADS,
        )
        session.add(job)
        session.flush()
        return shown(session, job)

    return await engine.db(add)


@router.put("/{job_id}/pictures/{number}", openapi_extra=PICTURE)
async def send(
    job_id: UUID, number: Number, request: Request, engine: Shares, caller: Someone
) -> dict[str, Any]:
    """A picture of the job, in the body of the request. A second one replaces it."""
    if engine.pictures.locked():
        raise ApiError(503, "busy", "too many pictures at once", None, 10)
    async with engine.pictures:
        picture = await cleaned(await received(request))
        await engine.db(
            store, caller, job_id, number, picture.content, picture.media_type
        )
    return {"number": number, "width": picture.width, "height": picture.height}


def store(
    session: Session,
    caller: Caller,
    job_id: UUID,
    number: int,
    content: bytes,
    media_type: str,
) -> None:
    job = job_of(session, caller, job_id, lock=True)
    if job.state != "open":
        raise ApiError(409, "job_started", "this job was started already")
    session.execute(
        delete(JobPicture).where(
            JobPicture.job_id == job_id, JobPicture.position == number
        )
    )
    size = func.coalesce(func.sum(JobPicture.size), 0)
    mine = select(size).join(Job).where(Job.account_id == caller.account)
    if (session.scalar(mine) or 0) + len(content) > MAX_STORED_ACCOUNT:
        raise ApiError(409, "too_many_pictures", "delete a job first: 100 MB at most")
    if (session.scalar(select(size)) or 0) + len(content) > MAX_STORED:
        raise ApiError(503, "busy", "too many pictures are waiting", None, 600)
    session.add(
        JobPicture(
            job_id=job_id,
            position=number,
            content=content,
            size=len(content),
            media_type=media_type,
        )
    )


@router.post("/{job_id}/start")
async def start(job_id: UUID, engine: Shares, caller: Someone) -> dict[str, Any]:
    """Starts the job. It takes no other picture."""

    def run(session: Session) -> dict[str, Any]:
        job = job_of(session, caller, job_id, lock=True)
        if job.state != "open":
            raise ApiError(409, "job_started", "this job was started already")
        has = select(JobPicture.position).where(JobPicture.job_id == job_id).limit(1)
        if session.scalar(has) is None:
            raise ApiError(409, "no_picture", "send a picture first")
        job.state = "queued"
        # A series may have to wait for a machine twice, or for other jobs.
        job.expires_at = now() + timedelta(hours=6)
        session.flush()
        return shown(session, job)

    return await engine.db(run)


@router.get("/{job_id}")
async def show(job_id: UUID, engine: Shares, caller: Someone) -> dict[str, Any]:
    """The state of a job and of its pictures."""

    def run(session: Session) -> dict[str, Any]:
        return shown(session, job_of(session, caller, job_id))

    return await engine.db(run)


@router.get(
    "/{job_id}/pictures/{number}",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}},
)
async def give(
    job_id: UUID, number: Number, engine: Shares, caller: Someone
) -> Response:
    """A picture that is done, until the job expires."""

    def run(session: Session) -> tuple[bytes, str]:
        job_of(session, caller, job_id)
        picture = session.get(JobPicture, (job_id, number))
        if not picture or picture.state != "done" or picture.content is None:
            raise ApiError(404, "picture_not_ready", "this picture is not done")
        return picture.content, picture.media_type

    content, media_type = await engine.db(run)
    return Response(content, media_type=media_type)


@router.delete("/{job_id}")
async def remove(job_id: UUID, engine: Shares, caller: Someone) -> dict[str, Any]:
    """Deletes the job and its pictures now. The picture that is being done is charged."""

    def run(session: Session) -> dict[str, Any]:
        session.delete(job_of(session, caller, job_id, lock=True))
        return {"id": str(job_id), "object": "job", "deleted": True}

    return await engine.db(run)


# What works on them.


class Runner:
    """Takes the jobs one by one. Each process of the api has one."""

    def __init__(self, engine: Engine, shared: Context) -> None:
        self.engine = engine
        self.shared = shared
        self.name = uuid4().hex

    async def run(self) -> None:
        """Until it is cancelled."""
        turns = 0
        while True:
            try:
                if turns % 60 == 0:
                    await self.engine.db(self.sweep)
                turns += 1
                if job := await self.engine.db(self.claim):
                    await self.work(job)
                    continue
            except SQLAlchemyError as error:
                logger.warning("the database does not answer: %s", type(error).__name__)
            except Exception:
                # The next jobs must not wait for the api to start again.
                logger.exception("a job failed")
            await asyncio.sleep(1)

    def sweep(self, session: Session) -> None:
        session.execute(delete(Job).where(Job.expires_at < now()))
        if count := meter.sweep(session):
            logger.warning("%s requests were lost, their credits are given back", count)
        spaces.forget(session, now() - SPENDING)

    def claim(self, session: Session) -> UUID | None:
        """The oldest job that nobody works on."""
        query = (
            select(Job)
            .where(
                Job.state == "queued",
                Job.runner_until.is_(None) | (Job.runner_until < now()),
            )
            .order_by(Job.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        job = session.scalars(query).one_or_none()
        if job:
            job.runner, job.runner_until = self.name, now() + RUNNER_LASTS
        return job.id if job else None

    def beat(self, session: Session, job: UUID) -> bool:
        """Keeps the job. False when it was deleted, or taken over."""
        kept = (
            update(Job)
            .where(Job.id == job, Job.runner == self.name, Job.state == "queued")
            .values(runner_until=now() + RUNNER_LASTS)
            .returning(Job.id)
        )
        return session.scalar(kept) is not None

    async def beats(self, job: UUID) -> None:
        while True:
            await asyncio.sleep(RUNNER_LASTS.total_seconds() / 4)
            await self.engine.db(self.beat, job)

    async def work(self, job_id: UUID) -> None:
        beating = asyncio.create_task(self.beats(job_id))
        try:
            job = await self.engine.db(self.job, job_id)
            host = self.engine.settings.host(MACHINE)
            if not job or not host:
                return
            waiting = await self.engine.db(self.waiting, job_id)
            if job.operation == "balance" and len(waiting) > 1:
                await self.measure(job, host, waiting)
            for number in waiting:
                if not await self.engine.db(self.beat, job_id):
                    return
                await self.one(job, host, number)
            await self.engine.db(self.finish, job_id)
        finally:
            beating.cancel()

    def job(self, session: Session, job_id: UUID) -> Job | None:
        """The job, to read after the transaction."""
        job = session.get(Job, job_id)
        if job:
            session.expunge(job)
        return job

    def waiting(self, session: Session, job: UUID) -> Sequence[int]:
        query = select(JobPicture.position).where(
            JobPicture.job_id == job, JobPicture.state == "waiting"
        )
        return session.scalars(query.order_by(JobPicture.position)).all()

    def picture(self, session: Session, job: UUID, number: int) -> bytes | None:
        picture = session.get(JobPicture, (job, number))
        return picture.content if picture else None

    async def measure(self, job: Job, host: Host, waiting: Sequence[int]) -> None:
        """The light of each picture, which is not charged by itself."""
        for number in waiting:
            async with self.engine.pictures:
                content = await self.engine.db(self.picture, job.id, number)
                if content is None:
                    continue
                try:
                    async with self.engine.turn(
                        host, job.account_id, host.rules.start
                    ) as lasts:
                        answer = await self.engine.post(
                            host, "/measure", lasts, content=content
                        )
                    light = answer.json() if answer.status_code == 200 else None
                except (ApiError, ValueError):
                    # It is evened alone, or fails by itself in its turn.
                    light = None
            await self.engine.db(self.write, job.id, number, {"light": light})

    async def one(self, job: Job, host: Host, number: int) -> None:
        """A picture of the job, that is charged as if it had come alone."""
        model = self.engine.settings.catalogue[job.operation]
        try:
            caller = await self.engine.db(
                caller_again, self.shared, self.engine.settings, job
            )
            async with self.engine.pictures:
                content = await self.engine.db(self.picture, job.id, number)
                if content is None:
                    return
                options = dict(job.options)
                if job.operation == "balance":
                    options |= await self.engine.db(common_light, job.id)
                async with (
                    self.engine.bill(caller, model, host, price_of(model)) as bill,
                    self.engine.turn(host, job.account_id, host.rules.start) as lasts,
                ):
                    answer = await retouch(
                        self.engine, host, job.operation, options, content, lasts
                    )
                    charge(bill, model, answer)
            values = {
                "state": "done",
                "content": answer.content,
                "size": len(answer.content),
                "media_type": answer.headers["content-type"],
                "report": json.loads(answer.headers.get("x-report", "{}")),
            }
        except ApiError as error:
            values = {
                "state": "failed",
                "content": None,
                "size": 0,
                "error": error.code,
            }
        await self.engine.db(self.write, job.id, number, values)

    def write(
        self, session: Session, job: UUID, number: int, values: dict[str, Any]
    ) -> None:
        # Only while the job is still the one of this process: another one may do it again.
        mine = select(Job.id).where(Job.id == job, Job.runner == self.name)
        session.execute(
            update(JobPicture)
            .where(JobPicture.job_id.in_(mine), JobPicture.position == number)
            .values(**values)
        )

    def finish(self, session: Session, job_id: UUID) -> None:
        keep = timedelta(minutes=self.engine.settings.keep)
        session.execute(
            update(Job)
            .where(Job.id == job_id, Job.runner == self.name)
            .values(state="done", expires_at=now() + keep)
        )


def caller_again(
    session: Session, shared: Context, settings: Settings, job: Job
) -> Caller:
    """Whose job it is, as things are now: the subscription may have ended since."""
    account = session.get(Account, job.account_id)
    if not account:
        raise ApiError(404, "job_not_found", "there is no such job")
    return meter.caller_of(session, shared, settings, account)


def common_light(session: Session, job: UUID) -> dict[str, str]:
    """The light in the middle of the series: one picture that failed does not move it."""
    query = select(JobPicture.light).where(JobPicture.job_id == job)
    lights = [light for light in session.scalars(query) if light]
    if len(lights) < 2:
        return {}
    names = ("level", "red", "green", "blue")
    middle = [median(light[name] for light in lights) for name in names]
    return {"aim": ",".join(f"{value:.6f}" for value in middle)}
