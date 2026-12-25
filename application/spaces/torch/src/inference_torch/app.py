# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The routes of the Space. Only the gateway calls them: the Space is private.

Nothing of a request is written, and an error only says its kind.
"""

import io
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import BaseModel, Field

from inference_torch.safety import Refused
from inference_torch.settings import Settings
from inference_torch.sound import SoundError
from inference_torch.workers import WORKERS, Worker

logger = logging.getLogger("uvicorn.error")
MAX_BYTES = 26 * 1024 * 1024
MAX_PIXELS = 24_000_000


class Speech(BaseModel):
    input: str = Field(min_length=1, max_length=4096)
    voice: str


class Drawing(BaseModel):
    prompt: str = Field(min_length=1, max_length=2000)
    width: int = Field(ge=256, le=1536, multiple_of=8)
    height: int = Field(ge=256, le=1536, multiple_of=8)
    seed: int = Field(default=0, ge=0, le=2**31)


class Reading(BaseModel):
    inputs: list[str] = Field(min_length=1, max_length=64)
    parameters: dict[str, Any] = Field(default_factory=dict)


def opened(content: bytes) -> Image.Image:
    try:
        picture = Image.open(io.BytesIO(content), formats=("JPEG", "PNG", "WEBP"))
        if picture.width * picture.height > MAX_PIXELS:
            raise Refused("too-large")
        return picture.convert("RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise Refused("not-a-picture") from error


def fitted(picture: Image.Image, side: int = 1024) -> Image.Image:
    """No larger than what a model draws, with sides that it accepts."""
    scale = min(1.0, side / max(picture.size))
    size = tuple(max(64, round(one * scale / 16) * 16) for one in picture.size)
    return picture.resize((size[0], size[1]), Image.Resampling.LANCZOS)


async def body_of(request: Request) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_BYTES:
            raise Refused("too-large")
    return bytes(content)


def png(picture: Image.Image) -> bytes:
    file = io.BytesIO()
    picture.save(file, "PNG")
    return file.getvalue()


def create_app(load: Callable[[], tuple[str, Any]]) -> FastAPI:
    @asynccontextmanager
    async def loaded(app: FastAPI) -> AsyncIterator[None]:
        # Nothing answers before the model does: this is how the gateway knows.
        app.state.task, inside = await run_in_threadpool(load)
        app.state.worker = Worker(inside)
        yield

    app = FastAPI(
        title="inference-torch",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=loaded,
    )

    async def run(task: str, *arguments: Any) -> Any:
        if app.state.task != task:
            raise Refused("wrong-task")
        return await run_in_threadpool(app.state.worker.run, *arguments)

    @app.exception_handler(Refused)
    @app.exception_handler(SoundError)
    async def refused(request: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"code": str(error)}, 422)

    @app.exception_handler(Exception)
    async def failed(request: Request, error: Exception) -> JSONResponse:
        logger.error("a request failed: %s", type(error).__name__)
        return JSONResponse({"code": "failed"}, 500)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/v1/audio/transcriptions")
    async def transcribe(
        request: Request,
        language: str = "",
    ) -> Any:
        return await run("transcription", await body_of(request), language)

    @app.post("/v1/audio/speech")
    async def speak(asked: Speech) -> Response:
        content, seconds = await run("speech", asked.input, asked.voice)
        headers = {"X-Report": json.dumps({"seconds": seconds})}
        return Response(content, media_type="audio/wav", headers=headers)

    @app.post("/v1/images/generations")
    async def draw(asked: Drawing) -> Response:
        size = (asked.width, asked.height)
        made = await run("generation", asked.prompt, *size, asked.seed)
        return Response(png(made), media_type="image/png")

    @app.post("/v1/images/edits")
    async def edit(request: Request, prompt: str, seed: int = 0) -> Response:
        picture = fitted(opened(await body_of(request)))
        made = await run("edit", prompt, *picture.size, seed, picture)
        return Response(png(made), media_type="image/png")

    @app.post("/v1/pipelines")
    async def read(asked: Reading) -> Any:
        return {"outputs": await run("pipeline", asked.inputs, asked.parameters)}

    @app.post("/v1/pipelines/picture")
    async def look(request: Request) -> Any:
        picture = opened(await body_of(request))
        return {"outputs": await run("pipeline", picture, {})}

    return app


def loading() -> tuple[str, Any]:
    settings = Settings.from_environment()
    return settings.task, WORKERS[settings.task](settings)


app = create_app(loading)
