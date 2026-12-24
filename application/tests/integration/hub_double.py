# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""A double of Hugging Face, for the tests: what the api calls of it, and nothing more.

It is written from the documentation of the Spaces and from huggingface_hub 2.8.0: the routes,
the states, the tokens, the refusals, and the minutes that are billed. A Space either gives
invented answers, or passes the requests to a real worker of this machine.

    python tests/integration/hub_double.py <port> [name=http://127.0.0.1:8325 ...]
"""

import asyncio
import io
import json
import math
import struct
import sys
import time
import wave
import zlib
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

ADMIN = "hf_test_admin"
CALL = "hf_test_call"
OWNER = "example"
# Dollars an hour.
PRICES = {"cpu-basic": 0.0, "cpu-upgrade": 0.03, "t4-small": 0.4, "l4x1": 0.8}
# One Space for each model. "photo" holds the operations on pictures.
NAMES = (
    "photo",
    "qwen3-1.7b",
    "smolvlm-256m",
    "qwen3-embedding-0.6b",
    "qwen3-reranker-0.6b",
    "whisper-base",
    "pocket-tts-english",
    "opus-fr-en",
    "vit-base",
    "z-image-turbo",
    "qwen-image-edit",
)
BILLED = {"RUNNING", "APP_STARTING", "RUNNING_APP_STARTING", "RUNNING_BUILDING"}


@dataclass
class Space:
    """A private Space with a container of its own."""

    name: str
    hardware: str = "cpu-upgrade"
    # The worker that really computes. Empty: the answers are invented.
    worker: str = ""
    stage: str = "PAUSED"
    sleeps_after: int | None = None
    # How long a start takes, in seconds. None: it never ends.
    start: float | None = 0.05
    # What a start leads to.
    end: str = "RUNNING"
    since: float = 0.0
    billed: float = 0.0
    starts: int = 0
    pauses: int = 0
    # How many times it was paused while a request was running: it must stay at zero.
    cut: int = 0
    running: int = 0
    most: int = 0
    calls: list[str] = field(default_factory=list)
    # What the tests change: a status for the next calls, and how long they take.
    failures: list[int] = field(default_factory=list)
    # A status for all that is asked about it.
    refuses: int = 0
    takes: float = 0.0

    def move(self, stage: str) -> None:
        now = time.monotonic()
        if self.stage in BILLED:
            self.billed += now - self.since
        self.stage, self.since = stage, now

    def look(self) -> str:
        """The stage now: a start ends by itself."""
        if (
            self.stage == "APP_STARTING"
            and self.start is not None
            and time.monotonic() >= self.since + self.start
        ):
            self.move(self.end)
        return self.stage

    @property
    def runtime(self) -> dict[str, Any]:
        stage = self.look()
        return {
            "stage": stage,
            "hardware": {
                "current": self.hardware if stage in BILLED else None,
                "requested": self.hardware,
            },
            "storage": None,
            "gcTimeout": self.sleeps_after,
            "replicas": {"requested": 1},
        }

    def cost(self) -> float:
        """In dollars, by the minute that began."""
        more = time.monotonic() - self.since if self.stage in BILLED else 0
        return math.ceil((self.billed + more) / 60) * PRICES[self.hardware] / 60


class Double:
    def __init__(self, workers: dict[str, str] | None = None) -> None:
        self.spaces = {
            name: Space(name, worker=(workers or {}).get(name, ""))
            for name in (*NAMES, *(workers or {}))
        }
        # A status for the next requests about the Spaces themselves.
        self.failures: list[int] = []
        self.away = False


def refusal(status: int, message: str, **headers: str) -> JSONResponse:
    return JSONResponse({"error": message}, status, headers=headers)


def create_app(double: Double) -> Starlette:
    client = httpx.AsyncClient(timeout=600, trust_env=False)

    def bearer(request: Request) -> str:
        return request.headers.get("Authorization", "").removeprefix("Bearer ")

    async def administer(request: Request) -> Response:
        """/api/spaces/{owner}/{name}/{action}"""
        if double.away:
            await asyncio.sleep(0.05)
            return refusal(504, "Gateway Timeout")
        if double.failures:
            status = double.failures.pop(0)
            return refusal(status, "refused by the test", RateLimit='"api";r=0;t=5')
        if bearer(request) not in (ADMIN, CALL):
            return refusal(401, "Invalid credentials in Authorization header")
        space = double.spaces.get(request.path_params["name"])
        if not space or request.path_params["owner"] != OWNER:
            return refusal(404, "Repository not found")
        if space.refuses:
            return refusal(space.refuses, "refused by the test")
        action = request.path_params["action"]
        if request.method == "GET" and action == "runtime":
            return JSONResponse(space.runtime)
        if bearer(request) != ADMIN:
            return refusal(403, "You don't have the rights to do this")
        match action:
            case "restart":
                space.look()
                space.starts += 1
                space.move("APP_STARTING")
            case "pause":
                space.look()
                space.pauses += 1
                space.cut += bool(space.running)
                space.move("PAUSED")
            case "sleeptime":
                if space.hardware == "cpu-basic":
                    return refusal(400, "Sleep time cannot be set on cpu-basic")
                space.sleeps_after = (await request.json())["seconds"]
            case _:
                return refusal(404, "Not Found")
        return JSONResponse(space.runtime)

    async def run(request: Request) -> Response:
        """/run/{name}/{path}: what https://<owner>-<name>.hf.space answers."""
        space = double.spaces.get(request.path_params["name"])
        if not space or bearer(request) not in (ADMIN, CALL):
            # A private Space says no more.
            return Response("Sorry, we can't find the page you are looking for.", 404)
        if space.look() != "RUNNING":
            return Response("Your space is not running", 503)
        path = "/" + request.path_params["path"]
        body = await request.body()
        if path in ("/health", "/healthz") and not space.worker:
            return JSONResponse({"status": "ok"})
        if path not in ("/health", "/healthz"):
            space.calls.append(path)
            if space.failures:
                return Response("failed by the test", space.failures.pop(0))
        space.running += 1
        space.most = max(space.most, space.running)
        if space.worker:
            sent = client.build_request(
                request.method,
                space.worker + path,
                params=request.query_params,
                content=body,
                headers={"Content-Type": request.headers.get("Content-Type", "")},
            )
            answer = await client.send(sent, stream=True)

            async def passed() -> AsyncIterator[bytes]:
                try:
                    async for chunk in answer.aiter_raw():
                        yield chunk
                finally:
                    space.running -= 1
                    await answer.aclose()

            kept = {
                name: value
                for name, value in answer.headers.items()
                if name in ("content-type", "x-report", "content-encoding")
            }
            return StreamingResponse(passed(), answer.status_code, headers=kept)
        try:
            await asyncio.sleep(space.takes)
            answered = invented(path, body, space)
            if isinstance(answered, StreamingResponse):
                source = answered.body_iterator

                async def counted() -> AsyncIterator[Any]:
                    space.running += 1
                    try:
                        async for chunk in source:
                            yield chunk
                    finally:
                        space.running -= 1

                answered.body_iterator = counted()
            return answered
        finally:
            space.running -= 1

    return Starlette(
        routes=[
            Route(
                "/api/spaces/{owner}/{name}/{action}",
                administer,
                methods=["GET", "POST"],
            ),
            Route("/run/{name}/{path:path}", run, methods=["GET", "POST"]),
        ]
    )


def words(text: str) -> int:
    return max(1, len(text.split()))


def invented(path: str, body: bytes, space: Space) -> Response:
    """The format of the real workers, with nothing true in it."""
    makers: dict[str, Callable[[dict[str, Any]], Response]] = {
        "/v1/embeddings": embeddings,
        "/v1/rerank": rerank,
        "/v1/chat/completions": lambda data: chat(data, space),
        "/v1/audio/speech": speech,
        "/v1/images/generations": lambda data: drawn(data["prompt"]),
        "/v1/pipelines": lambda data: JSONResponse(
            {"outputs": [{"label": one, "score": 0.9} for one in data["inputs"]]}
        ),
    }
    if maker := makers.get(path):
        return maker(json.loads(body))
    if path == "/v1/audio/transcriptions":
        if body[:4] != b"RIFF":
            return JSONResponse({"code": "not-a-sound"}, 422)
        return JSONResponse({"text": "invented words", "duration": len(body) / 32000})
    if path == "/v1/images/edits":
        return drawn(body.decode("latin-1"))
    if path == "/v1/pipelines/picture":
        return JSONResponse({"outputs": [{"label": "a picture", "score": 0.9}]})
    if path == "/measure":
        level = body[-3] / 255 if len(body) > 3 else 0.5
        return JSONResponse({"level": level, "red": 1.0, "green": 1.0, "blue": 1.0})
    if b"no sky" in body:
        return JSONResponse({"code": "no-sky", "message": "no sky"}, 422)
    report = {"changed": b"straight" not in body, "done": path[1:], "seconds": 0.1}
    return Response(
        body, media_type="image/jpeg", headers={"X-Report": json.dumps(report)}
    )


def speech(data: dict[str, Any]) -> Response:
    """Silence: a second for ten characters."""
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(16_000)
        sound.writeframes(bytes(3200 * len(data["input"])))
    return Response(file.getvalue(), media_type="audio/wav")


def drawn(asked: str) -> Response:
    """A grey picture. "crowd" makes the Space find a person in it."""
    if "crowd" in asked:
        return JSONResponse({"code": "person"}, 422)

    def chunk(kind: bytes, data: bytes) -> bytes:
        check = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + check

    rows = zlib.compress((b"\0" + b"\x80" * 256) * 256)
    size = struct.pack(">IIBBBBB", 256, 256, 8, 0, 0, 0, 0)
    content = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size) + chunk(b"IDAT", rows)
    return Response(content + chunk(b"IEND", b""), media_type="image/png")


def embeddings(data: dict[str, Any]) -> Response:
    texts = data["input"]
    tokens = sum(words(text) for text in texts)
    return JSONResponse(
        {
            "object": "list",
            "model": "embeddings",
            "data": [
                {"object": "embedding", "index": index, "embedding": [0.6, 0.8] * 512}
                for index in range(len(texts))
            ],
            "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
        }
    )


def rerank(data: dict[str, Any]) -> Response:
    asked = set(data["query"].split())
    tokens = sum(words(text) for text in data["documents"])
    return JSONResponse(
        {
            "results": [
                {"index": index, "relevance_score": len(asked & set(text.split()))}
                for index, text in enumerate(data["documents"])
            ],
            "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
        }
    )


def chat(data: dict[str, Any], space: Space) -> Response:
    """Counts up to max_tokens. "break" in the last message makes it fail in the middle."""

    def text_of(content: Any) -> str:
        if isinstance(content, str):
            return content
        return " ".join(one.get("text", "(a picture)") for one in content)

    asked = text_of(data["messages"][-1]["content"])
    prompt = sum(words(text_of(message["content"])) for message in data["messages"])
    if "too long" in asked:
        error = {
            "code": 400,
            "type": "exceed_context_size_error",
            "message": "too long",
        }
        return JSONResponse({"error": error}, 400)
    count = min(data["max_tokens"], 20)
    about = {"id": "chatcmpl-1", "created": 1, "model": "chat"}
    usage = {
        "prompt_tokens": prompt,
        "completion_tokens": count,
        "total_tokens": prompt + count,
    }
    if not data.get("stream"):
        said = "porn" if "misbehave" in asked else " ".join(map(str, range(count)))
        message: dict[str, Any] = {"role": "assistant", "content": said}
        if "tools" in data and data["messages"][-1]["role"] != "tool":
            function = {"name": data["tools"][0]["function"]["name"], "arguments": "{}"}
            call = {"id": "call_1", "type": "function", "function": function}
            message |= {"content": None, "tool_calls": [call]}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        return JSONResponse({**about, "choices": [choice], "usage": usage})

    async def chunks() -> AsyncIterator[str]:
        for number in range(count):
            if "break" in asked and number == count // 2:
                raise RuntimeError("the worker of the test dies")
            piece = ("po", "rn ")[number % 2] if "misbehave" in asked else f"{number} "
            choice: dict[str, Any] = {"index": 0, "delta": {"content": piece}}
            choice["finish_reason"] = None
            yield f"data: {json.dumps({**about, 'choices': [choice]})}\n\n"
            await asyncio.sleep(space.takes / 10)
        last = {"index": 0, "delta": {}, "finish_reason": "stop"}
        yield f"data: {json.dumps({**about, 'choices': [last]})}\n\n"
        yield f"data: {json.dumps({**about, 'choices': [], 'usage': usage})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(chunks(), media_type="text/event-stream")


if __name__ == "__main__":
    given = dict(argument.split("=", 1) for argument in sys.argv[2:])
    double = Double(given)
    for one in double.spaces.values():
        one.start = 5.0
    uvicorn.run(create_app(double), host="0.0.0.0", port=int(sys.argv[1]))  # noqa: S104
