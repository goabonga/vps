# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The public api, in the format of OpenAI where it has one: models, texts, chat, pictures.

The sounds and the pictures that a model makes are in media.py.
"""

import base64
import json
import logging
import struct
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AsyncExitStack
from typing import Annotated, Any, Literal, cast

import anyio
import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from starlette.types import Receive, Scope, Send

from vps_api.chevetre import accounts
from vps_api.chevetre.context import Shared
from vps_api.inference import meter, pictures, policy, status
from vps_api.inference.catalogue import CREDIT, Model, price_of
from vps_api.inference.engine import Engine, failed
from vps_api.inference.errors import ApiError
from vps_api.inference.keeper import call_headers
from vps_api.inference.meter import Bill, Caller
from vps_api.inference.settings import Host

logger = logging.getLogger("uvicorn.error")
router = APIRouter()

# The same routes for the browser that is signed in: it needs no key to try a model.
TRY = "/api/inference/try"
# What a request may hold for a model that does not say it, in tokens. A token has about four
# characters.
CONTEXT = 8192
MAX_CHARACTERS = 250_000
# What a picture takes in a chat, in tokens and at most. Then how many a request holds.
PICTURE_TOKENS = 1500
MAX_PICTURES = 4
# How much of an answer is read again with each new word, in characters.
SEEN = 500
# How long a picture may take to come, in seconds.
UPLOAD = 60


def engine_of(request: Request) -> Engine:
    return cast(Engine, cast(FastAPI, request.app).state.inference)


Shares = Annotated[Engine, Depends(engine_of)]


async def called(
    request: Request,
    engine: Shares,
    shared: Shared,
    authorization: Annotated[str, Header(max_length=300)] = "",
) -> Caller:
    """The account of the key, which did not send too many requests."""

    def visitor(session: Session) -> Caller:
        account = accounts.signed_in(request, session)
        return meter.caller_of(session, shared, engine.settings, account)

    if request.url.path.startswith(TRY):
        accounts.from_the_page(request, shared)
        caller = await engine.db(visitor)
    else:
        caller = await engine.db(
            meter.authenticate, shared, engine.settings, authorization
        )
    await engine.db(meter.count_call, caller)
    return caller


Someone = Annotated[Caller, Depends(called)]


class Body(BaseModel):
    # What is not done is refused, rather than ignored in silence.
    model_config = ConfigDict(extra="forbid")

    model: str = Field(max_length=60)
    # Accepted as OpenAI does, and neither used nor kept.
    user: str | None = Field(default=None, max_length=200)


@router.get("/models")
async def models(engine: Shares) -> dict[str, Any]:
    """The models that are open, their price, their licence and the state of their machine."""
    return {"object": "list", "data": await engine.db(status.models, engine.settings)}


def tokens_at_most(*texts: str) -> int:
    """More than what most texts hold: a token is about four characters."""
    return sum(len(text.encode("utf-8", "replace")) for text in texts) // 2 + 16


def answer_of(answer: httpx.Response) -> dict[str, Any]:
    """The JSON of a Space that serves a language model."""
    try:
        data = answer.json()
        if answer.status_code == 200 and isinstance(data, dict):
            return data
        kind = data["error"].get("type", "")
        if "context length" in str(data["error"].get("message")):
            kind = "exceed_context_size_error"
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise failed() from error
    raise refusal(kind)


def refusal(kind: str) -> ApiError:
    if kind == "exceed_context_size_error":
        text = "the text is too long for what this model holds, with the answer"
        return ApiError(400, "context_length_exceeded", text)
    # As llama.cpp says it, then vLLM.
    if kind in ("invalid_request_error", "BadRequestError"):
        return ApiError(400, "invalid_request", "the model does not take this request")
    return failed()


# The texts.


class Embeddings(Body):
    input: (
        Annotated[str, Field(min_length=1)]
        | Annotated[
            list[Annotated[str, Field(min_length=1)]],
            Field(min_length=1, max_length=64),
        ]
    )
    encoding_format: Literal["float", "base64"] = "float"
    # The first numbers of the vector hold the most, for the models that were made for this.
    dimensions: int | None = Field(default=None, ge=32, le=8192)


@router.post("/embeddings")
async def embeddings(body: Embeddings, engine: Shares, caller: Someone) -> Any:
    """Vectors for one or several texts."""
    model, host = engine.model(body.model, "embeddings", caller)
    texts = [body.input] if isinstance(body.input, str) else body.input
    check_length(model, texts)
    await engine.check(caller, "embeddings", *texts)
    at_most = price_of(model, tokens_at_most(*texts))
    async with (
        engine.bill(caller, model, host, at_most) as bill,
        measured(engine, host, caller, bill) as lasts,
    ):
        sent = {"model": "model", "input": texts, "encoding_format": "float"}
        data = answer_of(await engine.post(host, "/v1/embeddings", lasts, json=sent))
        try:
            vectors = [one["embedding"] for one in data["data"]]
            tokens = int(data["usage"]["prompt_tokens"])
        except (KeyError, TypeError, ValueError) as error:
            raise failed() from error
        done(bill, model, tokens, 0)
    return {
        "object": "list",
        "model": model.name,
        "data": [
            {
                "object": "embedding",
                "index": index,
                "embedding": shaped(vector, body.dimensions, body.encoding_format),
            }
            for index, vector in enumerate(vectors)
        ],
        "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
    }


def check_length(model: Model, texts: list[str]) -> None:
    limit = min(MAX_CHARACTERS, 5 * (model.context or CONTEXT))
    if sum(map(len, texts)) > limit:
        text = f"{limit} characters at most in a request to this model"
        raise ApiError(400, "context_length_exceeded", text)


def shaped(
    vector: list[float], dimensions: int | None, encoding: str
) -> list[float] | str:
    if dimensions and dimensions < len(vector):
        vector = vector[:dimensions]
        length = sum(value * value for value in vector) ** 0.5 or 1.0
        vector = [value / length for value in vector]
    if encoding == "float":
        return vector
    return base64.b64encode(struct.pack(f"<{len(vector)}f", *vector)).decode()


class Rerank(Body):
    query: str = Field(min_length=1, max_length=4000)
    documents: list[Annotated[str, Field(min_length=1)]] = Field(
        min_length=1, max_length=64
    )
    top_n: int | None = Field(default=None, ge=1)
    return_documents: bool = False


@router.post("/rerank")
async def rerank(body: Rerank, engine: Shares, caller: Someone) -> Any:
    """The documents, from the one that answers the question best to the worst."""
    model, host = engine.model(body.model, "rerank", caller)
    # The question is read again with each document.
    texts = [*body.documents, body.query * len(body.documents)]
    check_length(model, texts)
    await engine.check(caller, "rerank", body.query, *body.documents)
    # The instructions of the model come with each document too.
    at_most = price_of(model, tokens_at_most(*texts) + 100 * len(body.documents))
    async with (
        engine.bill(caller, model, host, at_most) as bill,
        measured(engine, host, caller, bill) as lasts,
    ):
        sent = {"model": "model", "query": body.query, "documents": body.documents}
        data = answer_of(await engine.post(host, "/v1/rerank", lasts, json=sent))
        try:
            found = [
                (int(one["index"]), float(one["relevance_score"]))
                for one in data["results"]
            ]
            tokens = int(data["usage"]["prompt_tokens"])
            results = [
                {"index": index, "relevance_score": score}
                | (
                    {"document": {"text": body.documents[index]}}
                    if body.return_documents
                    else {}
                )
                for index, score in sorted(found, key=lambda one: -one[1])
            ]
        except (KeyError, TypeError, ValueError, IndexError) as error:
            raise failed() from error
        done(bill, model, tokens, 0)
    return {
        "object": "list",
        "model": model.name,
        "results": results[: body.top_n],
        "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
    }


# The chat.


class Strict(BaseModel):
    # What is not done is refused, rather than ignored in silence.
    model_config = ConfigDict(extra="forbid")


class Text(Strict):
    type: Literal["text"]
    text: str


class Address(Strict):
    # The picture itself, in a data: address. Nothing is fetched for a customer.
    url: str = Field(pattern=r"^data:image/(jpeg|png);base64,")
    detail: Literal["auto", "low", "high"] = "auto"


class Picture(Strict):
    type: Literal["image_url"]
    image_url: Address


class Called(Strict):
    name: str = Field(max_length=100)
    arguments: str


class ToolCall(Strict):
    id: str = Field(max_length=100)
    type: Literal["function"] = "function"
    function: Called


Part = Annotated[Text | Picture, Field(discriminator="type")]


class Message(Strict):
    role: Literal["system", "developer", "user", "assistant", "tool"]
    content: str | Annotated[list[Part], Field(min_length=1, max_length=50)] | None = (
        None
    )
    tool_calls: list[ToolCall] | None = Field(default=None, max_length=32)
    tool_call_id: str | None = Field(default=None, max_length=100)

    @property
    def text(self) -> str:
        if self.content is None or isinstance(self.content, str):
            return self.content or ""
        return "\n".join(one.text for one in self.content if isinstance(one, Text))

    @property
    def pictures(self) -> list[Picture]:
        if not isinstance(self.content, list):
            return []
        return [one for one in self.content if isinstance(one, Picture)]


class Function(Strict):
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    description: str = Field(default="", max_length=4000)
    parameters: dict[str, Any] = Field(default_factory=dict)
    strict: bool | None = None


class Tool(Strict):
    type: Literal["function"]
    function: Function


class Schema(Strict):
    name: str = Field(max_length=64)
    description: str | None = Field(default=None, max_length=4000)
    # "schema" is taken by pydantic.
    wanted: dict[str, Any] = Field(alias="schema")
    strict: bool | None = None


class Shape(Strict):
    type: Literal["text", "json_object", "json_schema"]
    json_schema: Schema | None = None


class StreamOptions(Strict):
    include_usage: bool = False


Stop = Annotated[str, Field(min_length=1, max_length=100)]


class Chat(Body):
    messages: list[Message] = Field(min_length=1, max_length=100)
    max_tokens: int | None = Field(default=None, ge=1, le=4096)
    max_completion_tokens: int | None = Field(default=None, ge=1, le=4096)
    temperature: float = Field(default=0.7, ge=0, le=2)
    top_p: float = Field(default=0.8, gt=0, le=1)
    seed: int | None = Field(default=None, ge=0, le=2**31)
    stop: Stop | Annotated[list[Stop], Field(max_length=4)] | None = None
    tools: list[Tool] | None = Field(default=None, min_length=1, max_length=32)
    tool_choice: Literal["none", "auto", "required"] | None = None
    response_format: Shape | None = None
    stream: bool = False
    stream_options: StreamOptions | None = None

    @property
    def abilities(self) -> list[str]:
        """What the model must know for this request."""
        shaped = self.response_format and self.response_format.type != "text"
        asked = {
            "stream": self.stream,
            "tools": bool(self.tools),
            "json": bool(shaped),
            "vision": any(message.pictures for message in self.messages),
        }
        return [name for name, one in asked.items() if one]


async def written(message: Message) -> dict[str, Any]:
    """A message for the model. Its pictures lost what they said about their owner."""
    kept = message.model_dump(exclude_none=True, exclude={"content"})
    if message.role == "developer":
        kept["role"] = "system"
    if not message.pictures:
        return {**kept, "content": message.text}
    parts: list[dict[str, Any]] = []
    for one in cast("list[Part]", message.content):
        if isinstance(one, Text):
            parts.append(one.model_dump())
            continue
        try:
            content = base64.b64decode(
                one.image_url.url.partition(",")[2], validate=True
            )
        except ValueError as error:
            raise ApiError(400, "not_a_picture", "this is not base64") from error
        picture = await cleaned(content)
        said = base64.b64encode(picture.content).decode()
        url = f"data:{picture.media_type};base64,{said}"
        parts.append({"type": "image_url", "image_url": {"url": url}})
    return {**kept, "content": parts}


def words_of(body: Chat) -> list[str]:
    """All that the model reads as text."""
    texts = [message.text for message in body.messages]
    for message in body.messages:
        texts += [one.function.arguments for one in message.tool_calls or []]
    # The tools and the format are written in the prompt, or read with it.
    texts += [one.model_dump_json() for one in body.tools or []]
    if body.response_format:
        texts.append(body.response_format.model_dump_json(by_alias=True))
    return texts


@router.post("/chat/completions")
async def chat(body: Chat, engine: Shares, caller: Someone) -> Any:
    """An answer of a chat model, at once or as it is written."""
    model, host = engine.model(body.model, "chat", caller, *body.abilities)
    texts = words_of(body)
    check_length(model, texts)
    count = sum(len(message.pictures) for message in body.messages)
    if count > MAX_PICTURES:
        raise ApiError(400, "too_many_pictures", f"{MAX_PICTURES} pictures at most")
    await engine.check(caller, "chat", *texts)
    limit = body.max_completion_tokens or body.max_tokens or 512
    prompt = tokens_at_most(*texts) + 8 * len(texts) + PICTURE_TOKENS * count
    at_most = price_of(model, min(model.context, prompt) + limit)
    sent: dict[str, Any] = {
        "model": "model",
        "messages": [await written(message) for message in body.messages],
        "max_tokens": limit,
        "temperature": body.temperature,
        "top_p": body.top_p,
        # The answer, without what some models think aloud before it.
        "chat_template_kwargs": {"enable_thinking": False},
    }
    if model.engine == "llama":
        # Nothing of a request is kept for the next one.
        sent["cache_prompt"] = False
    for name in ("seed", "stop", "tool_choice"):
        if (value := getattr(body, name)) is not None:
            sent[name] = value
    if body.tools:
        sent["tools"] = [one.model_dump(exclude_none=True) for one in body.tools]
    if body.response_format:
        shape = body.response_format.model_dump(exclude_none=True, by_alias=True)
        sent["response_format"] = shape
    if body.stream:
        include = bool(body.stream_options and body.stream_options.include_usage)
        guess = prompt // 2
        return await stream(engine, host, caller, model, sent, at_most, guess, include)
    async with (
        engine.bill(caller, model, host, at_most) as bill,
        measured(engine, host, caller, bill) as lasts,
    ):
        data = answer_of(
            await engine.post(host, "/v1/chat/completions", lasts, json=sent)
        )
        try:
            usage = {
                name: int(data["usage"][name])
                for name in ("prompt_tokens", "completion_tokens", "total_tokens")
            }
            choice = data["choices"][0]
            message = {"role": "assistant", "content": choice["message"].get("content")}
            if calls := choice["message"].get("tool_calls"):
                message["tool_calls"] = calls
            result = {
                "id": str(data["id"]),
                "object": "chat.completion",
                "created": int(data["created"]),
                "model": model.name,
                "choices": [
                    {
                        "index": 0,
                        "message": message,
                        "finish_reason": choice["finish_reason"],
                    }
                ],
                "usage": usage,
            }
        except (KeyError, TypeError, ValueError, IndexError, AttributeError) as error:
            raise failed() from error
        if reason := policy.reason_of(str(message["content"] or ""), "chat"):
            raise policy.refused(reason)
        done(bill, model, usage["prompt_tokens"], usage["completion_tokens"])
    return result


class Held(StreamingResponse):
    """An answer that holds a lease and credits: they are given back however it ends."""

    def __init__(
        self, content: AsyncIterator[bytes], held: AsyncExitStack[Any]
    ) -> None:
        super().__init__(content, media_type="text/event-stream")
        self.held = held

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self.held.aclose()


async def stream(
    engine: Engine,
    host: Host,
    caller: Caller,
    model: Model,
    sent: dict[str, Any],
    at_most: int,
    prompt: int,
    include_usage: bool,
) -> Response:
    """The answer begins once the model does: before, an error still has its status.

    When the customer hangs up, the model stops, and what it wrote until then is charged. When
    the model fails, nothing is.
    """
    sent |= {"stream": True, "stream_options": {"include_usage": True}}
    async with AsyncExitStack() as stack:
        bill = await stack.enter_async_context(
            engine.bill(caller, model, host, at_most)
        )
        lasts = await stack.enter_async_context(measured(engine, host, caller, bill))
        end = time.monotonic() + lasts
        url = f"{host.url}/v1/chat/completions"
        headers = call_headers(engine.settings, host)
        request = engine.client.build_request("POST", url, headers=headers, json=sent)
        try:
            with anyio.fail_after(lasts):
                answer = await engine.client.send(request, stream=True)
        except (httpx.HTTPError, TimeoutError) as error:
            raise failed() from error
        stack.push_async_callback(answer.aclose)
        if answer.status_code != 200:
            with anyio.fail_after(10):
                await answer.aread()
            answer_of(answer)
            raise failed()
        return Held(
            relay(answer, bill, model, prompt, end, include_usage), stack.pop_all()
        )


async def relay(
    answer: httpx.Response,
    bill: Bill,
    model: Model,
    # A guess, until the model counted them.
    prompt: int,
    end: float,
    include_usage: bool,
) -> AsyncIterator[bytes]:
    written = 0
    bill.state = "cut"
    # The end of what was said: a word may come in several pieces.
    said = ""
    try:
        with anyio.fail_after(max(0.1, end - time.monotonic())):
            async for line in answer.aiter_lines():
                if not line.startswith("data: "):
                    continue
                if line == "data: [DONE]":
                    bill.state = "done"
                    yield b"data: [DONE]\n\n"
                    return
                chunk = json.loads(line[6:])
                if "error" in chunk:
                    raise failed()
                if usage := chunk.get("usage"):
                    prompt = int(usage["prompt_tokens"])
                    written = int(usage["completion_tokens"])
                deltas = [one["delta"] for one in chunk["choices"]]
                if any(set(delta) - {"role"} for delta in deltas):
                    # The model sends them one by one, thoughts included.
                    written += 1
                new = "".join(str(delta.get("content") or "") for delta in deltas)
                said = said[-SEEN:] + new
                if new and (reason := policy.reason_of(said, "chat")):
                    raise policy.refused(reason)
                # Should the customer leave now, this is what is charged.
                done(bill, model, prompt, written, "cut")
                if chunk["choices"] or include_usage:
                    kept = {
                        "id": chunk["id"],
                        "object": "chat.completion.chunk",
                        "created": chunk["created"],
                        "model": model.name,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {
                                    name: value
                                    for name, value in one["delta"].items()
                                    if name in ("role", "content", "tool_calls")
                                },
                                "finish_reason": one.get("finish_reason"),
                            }
                            for one in chunk["choices"]
                        ],
                    }
                    if include_usage:
                        kept["usage"] = usage
                    yield b"data: " + json.dumps(kept).encode() + b"\n\n"
        raise failed()
    except ApiError as error:
        bill.state, bill.amount, bill.error = "failed", 0, error.code
        yield b"data: " + json.dumps(error.body).encode() + b"\n\n"
    except (
        TimeoutError,
        httpx.HTTPError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        logger.warning("an answer was cut by its model: %s", type(error).__name__)
        bill.state, bill.amount, bill.error = "failed", 0, "model_failed"
        yield b"data: " + json.dumps(failed().body).encode() + b"\n\n"


# The pictures.


class Options(BaseModel):
    """What may be asked for each operation. The others are refused."""

    model_config = ConfigDict(extra="forbid")

    output: Literal["jpeg", "png"] | None = None
    # A line under the picture that says what was done.
    note: bool = False


class Sky(Options):
    sky: Literal["clear", "scattered", "veiled"] = "scattered"


class Background(Options):
    # Behind the subject. Without it, the background is transparent.
    colour: str | None = Field(default=None, pattern="^[0-9a-fA-F]{6}$")


class Upscale(Options):
    scale: int = Field(default=2, ge=2, le=4)


OPTIONS: dict[str, type[Options]] = {
    "straighten": Options,
    "balance": Options,
    "sky": Sky,
    "background": Background,
    "upscale": Upscale,
}
# The reasons of the Space, which are for the customer.
REASONS = {
    "not-a-picture": "a JPEG, PNG or WebP picture is needed",
    "too-large": "the picture, or what it would become, is too large",
    "too-small": "each side needs 64 pixels",
    "no-sky": "no clear sky was found in this picture",
    "night": "an evening or night sky is not replaced",
    "unsure": "the sky cannot be told apart well enough: the picture is left as it is",
    "no-subject": "no subject stands out of this picture",
    "needs-colour": "a JPEG or a note needs a colour behind the subject",
}

PICTURE = {
    "requestBody": {
        "required": True,
        "content": {
            kind: {"schema": {"type": "string", "format": "binary"}}
            for kind in ("image/jpeg", "image/png", "image/webp")
        },
    }
}


def parameters(options: Options) -> dict[str, str]:
    values = options.model_dump(exclude_none=True)
    return {name: str(value).lower() for name, value in values.items()}


async def received(request: Request) -> bytes:
    """The body. A client that sends it drop by drop must not hold a place for long."""
    try:
        with anyio.fail_after(UPLOAD):
            return await request.body()
    except TimeoutError as error:
        raise ApiError(408, "too_slow", "the picture took too long to come") from error


async def cleaned(content: bytes) -> pictures.Clean:
    try:
        return await anyio.to_thread.run_sync(pictures.clean, content)
    except pictures.PictureError as error:
        raise ApiError(400, error.code, str(error)) from error


async def retouch(
    engine: Engine,
    host: Host,
    operation: str,
    options: dict[str, str],
    content: bytes,
    lasts: float,
) -> httpx.Response:
    """The answer of the Space for a picture that was cleaned."""
    answer = await engine.post(
        host, f"/{operation}", lasts, params=options, content=content
    )
    if answer.status_code == 200:
        return answer
    try:
        code = answer.json()["code"]
        raise ApiError(400, code.replace("-", "_"), REASONS[code])
    except (ValueError, KeyError, TypeError) as error:
        raise failed() from error


def charge(bill: Bill, model: Model, answer: httpx.Response) -> None:
    """A picture that is given back as it was costs nothing."""
    bill.state = "done"
    bill.amount = price_of(model)
    if json.loads(answer.headers.get("x-report", "{}")).get("changed") is False:
        bill.amount = 0


def route(operation: str) -> Callable[..., Awaitable[Response]]:
    async def run(
        request: Request,
        engine: Shares,
        caller: Someone,
        options: Annotated[Options, Query()],
    ) -> Response:
        return await picture(request, engine, caller, operation, options)

    run.__annotations__["options"] = Annotated[OPTIONS[operation], Query()]
    return run


async def picture(
    request: Request,
    engine: Engine,
    caller: Caller,
    operation: str,
    options: Options,
) -> Response:
    model, host = engine.model(operation, "images", caller)
    if engine.pictures.locked():
        raise ApiError(503, "busy", "too many pictures at once", None, 10)
    async with engine.pictures:
        sent = await cleaned(await received(request))
        async with (
            engine.bill(caller, model, host, price_of(model)) as bill,
            measured(engine, host, caller, bill) as lasts,
        ):
            answer = await retouch(
                engine, host, operation, parameters(options), sent.content, lasts
            )
            charge(bill, model, answer)
        return Response(
            answer.content,
            media_type=answer.headers["content-type"],
            headers={
                "X-Report": answer.headers.get("x-report", "{}"),
                "X-Credits": f"{bill.amount / CREDIT:g}",
            },
        )


SUMMARIES = {
    "straighten": "Straighten the walls of a building.",
    "balance": "Even the exposure and the white balance. A job does it for a series.",
    "sky": "Replace a grey sky. Experimental.",
    "background": "Remove the background of a product. Experimental.",
    "upscale": "Enlarge, without adding detail.",
}
for name, summary in SUMMARIES.items():
    router.add_api_route(
        f"/images/{name}",
        route(name),
        methods=["POST"],
        name=name,
        summary=summary,
        response_class=Response,
        responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}},
        openapi_extra=PICTURE,
    )


# What the bill needs to know.


class Measured:
    """The turn of a request, whose wait and work are written in its bill."""

    def __init__(self, engine: Engine, host: Host, caller: Caller, bill: Bill) -> None:
        self.turn = engine.turn(host, caller.account, bill=bill)
        self.bill = bill
        self.began = time.monotonic()

    async def __aenter__(self) -> float:
        lasts = await self.turn.__aenter__()
        begins = time.monotonic()
        self.bill.waited_ms = round(1000 * (begins - self.began))
        self.began = begins
        return lasts

    async def __aexit__(self, *error: Any) -> None:
        self.bill.took_ms = round(1000 * (time.monotonic() - self.began))
        await self.turn.__aexit__(*error)


measured = Measured


def done(
    bill: Bill, model: Model, prompt: int, written: int, state: str = "done"
) -> None:
    bill.state = state
    bill.input_tokens, bill.output_tokens = prompt, written
    bill.amount = price_of(model, prompt + written)
