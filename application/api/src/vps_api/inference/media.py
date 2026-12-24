# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sounds and the pictures that a model makes, or reads, in the format of OpenAI.

What is made is marked as made by a machine: see marks.py.
"""

import base64
import json
import secrets
import time
from email.message import Message as Header
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from vps_api.inference import marks
from vps_api.inference.catalogue import CREDIT, Model, price_of
from vps_api.inference.engine import failed
from vps_api.inference.errors import ApiError
from vps_api.inference.v1 import (
    Body,
    Shares,
    Someone,
    check_length,
    cleaned,
    measured,
    received,
)

router = APIRouter()

# What a Space takes, in minutes. Then the least that a minute weighs, in bytes.
LONGEST = 10
MINUTE = 60_000
SIZE = r"^[0-9]{3,4}x[0-9]{3,4}$"
# Said by a Space, then by us.
REASONS = {
    "sexual-content": ("content_policy_violation", "the picture is not allowed here"),
    "person": (
        "content_policy_violation",
        "a picture with a person is not made nor changed here, whoever it is",
    ),
    "unknown-voice": ("unknown_voice", "this model has no such voice"),
    "not-a-sound": ("not_a_sound", "a WAV, FLAC, OGG or MP3 sound is needed"),
    "sound-too-long": ("sound_too_long", f"{LONGEST} minutes of sound at most"),
    "invalid-options": ("invalid_options", "the model does not know these options"),
    "not-a-picture": ("not_a_picture", "a JPEG, PNG or WebP picture is needed"),
    "too-large": ("picture_too_large", "the picture is too large"),
}


def checked(answer: httpx.Response) -> httpx.Response:
    """The answer of a Space, or why it refuses."""
    if answer.status_code == 200:
        return answer
    try:
        code, text = REASONS[answer.json()["code"]]
    except (ValueError, KeyError, TypeError) as error:
        raise failed() from error
    raise ApiError(400, code, f"{text}. Nothing is charged")


def report_of(answer: httpx.Response) -> dict[str, Any]:
    try:
        found = json.loads(answer.headers.get("x-report", "{}"))
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


# The forms, as the libraries of OpenAI send the files.


def parts_of(content: bytes, kind: str) -> dict[str, bytes]:
    """The fields of a form. The files stay in memory: nothing is written on the disk."""
    header = Header()
    header["content-type"] = kind
    boundary = header.get_param("boundary")
    if header.get_content_type() != "multipart/form-data" or not (
        isinstance(boundary, str) and 1 <= len(boundary) <= 70 and boundary.isascii()
    ):
        raise ApiError(400, "invalid_form", "a multipart/form-data form is needed")
    line = b"\r\n--" + boundary.encode()
    pieces = (b"\r\n" + content).split(line, 21)
    if len(pieces) < 3 or not pieces[-1].startswith(b"--"):
        raise ApiError(400, "invalid_form", "this form is cut, or has too many fields")
    fields: dict[str, bytes] = {}
    for piece in pieces[1:-1]:
        head, found, value = piece.partition(b"\r\n\r\n")
        name = name_of(head)
        if not found or not name or name in fields:
            raise ApiError(400, "invalid_form", "a field of this form cannot be read")
        fields[name] = value
    return fields


def name_of(head: bytes) -> str:
    for line in head.decode("utf-8", "replace").split("\r\n"):
        title, _, value = line.partition(":")
        if title.strip().lower() == "content-disposition":
            header = Header()
            header["content-disposition"] = value.strip()
            name = header.get_param("name", header="content-disposition")
            # As some write a list of one.
            return name.removesuffix("[]") if isinstance(name, str) else ""
    return ""


class Form(Body):
    """The fields that are not files."""


def form_of[F: Form](
    kind: type[F], fields: dict[str, bytes], file: str
) -> tuple[F, bytes]:
    content = fields.pop(file, b"")
    if not content:
        raise ApiError(400, "invalid_request", f"{file}: a file is needed", file)
    try:
        values = {name: value.decode() for name, value in fields.items()}
        return kind.model_validate(values), content
    except UnicodeDecodeError as error:
        raise ApiError(400, "invalid_request", "a field is not a text") from error
    except ValidationError as error:
        where = ".".join(map(str, error.errors()[0]["loc"]))
        # The name of a field that is not known comes from the request.
        where = where if where in kind.model_fields else "a field"
        text = f"{where}: {error.errors()[0]['type']}"
        raise ApiError(400, "invalid_request", text, where) from error


def form(kind: type[Form], file: str) -> dict[str, Any]:
    """What the documentation says of a form."""
    schema = kind.model_json_schema()
    schema["properties"][file] = {"type": "string", "format": "binary"}
    schema["required"] = [*schema["required"], file]
    content = {"multipart/form-data": {"schema": schema}}
    return {"requestBody": {"required": True, "content": content}}


# The sounds.


class Transcription(Form):
    language: str = Field(default="", pattern="^([a-z]{2,3})?$")
    response_format: Literal["json", "text"] = "json"


@router.post("/audio/transcriptions", openapi_extra=form(Transcription, "file"))
async def transcriptions(request: Request, engine: Shares, caller: Someone) -> Any:
    """What is said in a sound: WAV, FLAC, OGG or MP3, of ten minutes at most."""
    if engine.pictures.locked():
        raise ApiError(503, "busy", "too many files at once", None, 10)
    async with engine.pictures:
        fields = parts_of(
            await received(request), request.headers.get("content-type", "")
        )
        body, content = form_of(Transcription, fields, "file")
        model, host = engine.model(body.model, "transcription", caller)
        # Until the Space measured it.
        minutes = min(LONGEST, len(content) / MINUTE + 0.1)
        async with (
            engine.bill(caller, model, host, price_of(model, minutes)) as bill,
            measured(engine, host, caller, bill) as lasts,
        ):
            answer = checked(
                await engine.post(
                    host,
                    "/v1/audio/transcriptions",
                    lasts,
                    params={"language": body.language},
                    content=content,
                )
            )
            try:
                text = str(answer.json()["text"])
                seconds = float(answer.json()["duration"])
            except (ValueError, KeyError, TypeError) as error:
                raise failed() from error
            bill.state, bill.amount = "done", price_of(model, seconds / 60)
    if body.response_format == "text":
        return PlainTextResponse(text)
    return {"text": text, "usage": {"type": "duration", "seconds": round(seconds, 2)}}


class Speech(Body):
    input: str = Field(min_length=1, max_length=4096)
    # One of the voices of the model. There is no way to send another one.
    voice: str = Field(max_length=40)
    # OpenAI gives MP3 unless it is asked for something else. Here there is only WAV.
    response_format: Literal["wav"] = "wav"


@router.post(
    "/audio/speech",
    response_class=Response,
    responses={200: {"content": {"audio/wav": {}}}},
)
async def speech(body: Speech, engine: Shares, caller: Someone) -> Response:
    """A text that is read aloud. The file says that a machine speaks."""
    model, host = engine.model(body.model, "speech", caller)
    voices = model.options.get("voices", [])
    if body.voice not in voices:
        text = f"the voices of this model are {', '.join(voices)}"
        raise ApiError(400, "unknown_voice", text, "voice")
    await engine.check(caller, "speech", body.input)
    async with (
        engine.bill(caller, model, host, price_of(model, len(body.input))) as bill,
        measured(engine, host, caller, bill) as lasts,
    ):
        sent = {"input": body.input, "voice": body.voice}
        answer = checked(await engine.post(host, "/v1/audio/speech", lasts, json=sent))
        try:
            content = marks.sound(answer.content, model.name)
        except ValueError as error:
            raise failed() from error
        bill.state, bill.amount = "done", price_of(model, len(body.input))
    return Response(
        content,
        media_type="audio/wav",
        headers={"X-Credits": f"{bill.total / CREDIT:g}", "X-AI-Generated": "true"},
    )


# The pictures.


class Generation(Body):
    prompt: str = Field(min_length=1, max_length=2000)
    n: Literal[1] = 1
    size: str | None = Field(default=None, pattern=SIZE)
    seed: int | None = Field(default=None, ge=0, le=2**31)
    # Nothing is kept: there is no address to give.
    response_format: Literal["b64_json"] = "b64_json"
    output_format: Literal["png"] = "png"


class Edit(Form):
    prompt: str = Field(min_length=1, max_length=2000)
    n: int = Field(default=1, ge=1, le=1)
    seed: int | None = Field(default=None, ge=0, le=2**31)
    response_format: Literal["b64_json"] = "b64_json"
    output_format: Literal["png"] = "png"


def size_of(model: Model, asked: str | None) -> tuple[int, int]:
    """The size that is asked for, when the model draws it."""
    side = int(model.options.get("side", 1024))
    if not asked:
        return side, side
    width, height = map(int, asked.split("x"))
    if (
        width % 16
        or height % 16
        or min(width, height) < 256
        or width * height > side * side
        or max(width, height) > 1536
    ):
        text = (
            f"sides of 256 to 1536, multiples of 16, and {side}x{side} pixels at most"
        )
        raise ApiError(400, "invalid_size", text, "size")
    return width, height


def given(content: bytes, model: Model, changed: bool) -> dict[str, Any]:
    try:
        marked = marks.picture(content, model.name, changed)
    except ValueError as error:
        raise failed() from error
    return {
        "created": int(time.time()),
        "output_format": "png",
        "data": [{"b64_json": base64.b64encode(marked).decode()}],
    }


@router.post("/images/generations")
async def generations(body: Generation, engine: Shares, caller: Someone) -> Any:
    """A picture from a text. It never shows a person, and says that a machine made it."""
    model, host = engine.model(body.model, "generation", caller)
    width, height = size_of(model, body.size)
    await engine.check(caller, "generation", body.prompt)
    seed = secrets.randbelow(2**31) if body.seed is None else body.seed
    async with (
        engine.pictures,
        engine.bill(caller, model, host, price_of(model)) as bill,
        measured(engine, host, caller, bill) as lasts,
    ):
        sent = {
            "prompt": body.prompt,
            "width": width,
            "height": height,
            "seed": seed,
        }
        answer = checked(
            await engine.post(host, "/v1/images/generations", lasts, json=sent)
        )
        result = given(answer.content, model, False)
        bill.state, bill.amount = "done", price_of(model)
    return result


@router.post("/images/edits", openapi_extra=form(Edit, "image"))
async def edits(request: Request, engine: Shares, caller: Someone) -> Any:
    """A picture that is changed as a text says. One with a person is refused."""
    if engine.pictures.locked():
        raise ApiError(503, "busy", "too many pictures at once", None, 10)
    async with engine.pictures:
        fields = parts_of(
            await received(request), request.headers.get("content-type", "")
        )
        body, content = form_of(Edit, fields, "image")
        model, host = engine.model(body.model, "edit", caller)
        await engine.check(caller, "edit", body.prompt)
        picture = await cleaned(content)
        seed = secrets.randbelow(2**31) if body.seed is None else body.seed
        async with (
            engine.bill(caller, model, host, price_of(model)) as bill,
            measured(engine, host, caller, bill) as lasts,
        ):
            answer = checked(
                await engine.post(
                    host,
                    "/v1/images/edits",
                    lasts,
                    params={"prompt": body.prompt, "seed": seed},
                    content=picture.content,
                )
            )
            result = given(answer.content, model, True)
            bill.state, bill.amount = "done", price_of(model)
    return result


# The small models that classify, find or translate.

SEES = {"image-classification", "object-detection"}


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_labels: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(
        min_length=1, max_length=20
    )
    multi_label: bool = False


class Pipeline(Body):
    # Texts, or a picture in a data: address, as the model needs.
    input: (
        Annotated[str, Field(min_length=1)]
        | Annotated[
            list[Annotated[str, Field(min_length=1)]],
            Field(min_length=1, max_length=64),
        ]
        | None
    ) = None
    image: str | None = Field(
        default=None, pattern=r"^data:image/(jpeg|png|webp);base64,"
    )
    parameters: Parameters | None = None


@router.post("/pipelines")
async def pipelines(body: Pipeline, engine: Shares, caller: Someone) -> Any:
    """Asks a small model to classify, to find or to translate."""
    model, host = engine.model(body.model, "pipeline", caller)
    kind = model.options["pipeline"]
    if (kind in SEES) != bool(body.image) or (kind in SEES) == bool(body.input):
        wanted = "image" if kind in SEES else "input"
        raise ApiError(400, "invalid_request", f"this model needs {wanted}", wanted)
    if (kind == "zero-shot-classification") != bool(body.parameters):
        text = "parameters.candidate_labels is for this kind of model, and only for it"
        raise ApiError(400, "invalid_request", text, "parameters")
    path, count = "/v1/pipelines", 1
    sent: dict[str, Any]
    if body.image:
        path += "/picture"
        try:
            content = base64.b64decode(body.image.partition(",")[2], validate=True)
        except ValueError as error:
            raise ApiError(400, "not_a_picture", "this is not base64") from error
        sent = {"content": (await cleaned(content)).content}
    else:
        texts = [body.input] if isinstance(body.input, str) else body.input or []
        count = len(texts)
        check_length(model, texts)
        await engine.check(caller, "pipeline", *texts)
        parameters = body.parameters.model_dump() if body.parameters else {}
        sent = {"json": {"inputs": texts, "parameters": parameters}}
    async with (
        engine.bill(caller, model, host, price_of(model, count)) as bill,
        measured(engine, host, caller, bill) as lasts,
    ):
        answer = checked(await engine.post(host, path, lasts, **sent))
        try:
            outputs = answer.json()["outputs"]
        except (ValueError, KeyError, TypeError) as error:
            raise failed() from error
        bill.state, bill.amount = "done", price_of(model, count)
    return {"object": "list", "model": model.name, "outputs": outputs}
