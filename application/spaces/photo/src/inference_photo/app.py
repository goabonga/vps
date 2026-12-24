# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The Space: a picture comes in the body of a request, and the answer is a picture.

Nothing is written on a disk nor in the logs. The Space is private: Hugging Face only lets in
the requests that carry a token of its owner, and the gateway is the only one to have it.
"""

import threading
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from inference_photo import cutout, enlarge, geometry, light, pictures
from inference_photo.pictures import PictureError, Pixels

app = FastAPI(title="inference-photo", docs_url=None, redoc_url=None)

# One picture at a time: the memory of the machine is counted for one.
one = threading.Lock()

# What the picture says about itself (the list of the IPTC).
ENHANCED = "algorithmicallyEnhanced"
COMPOSED = "compositeCapture"

Output = Literal["jpeg", "png"]
Done = tuple[Pixels, str, str, dict[str, Any]]


async def body(request: Request) -> bytes:
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > pictures.MAX_BYTES:
            raise PictureError("too-large", "the picture must weigh 15 MB at most")
    return bytes(content)


@app.exception_handler(PictureError)
async def refused(request: Request, error: PictureError) -> JSONResponse:
    return JSONResponse({"code": error.code, "message": str(error)}, 422)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/skies")
def skies() -> list[str]:
    return cutout.skies()


async def retouch(
    request: Request,
    work: Callable[[Pixels], Done],
    output: Output,
    note: bool,
) -> Response:
    content = await body(request)

    def run() -> Response:
        with one:
            start = time.monotonic()
            pixels = pictures.read(content).pixels
            result, done, source, report = work(pixels)
            if note:
                result = pictures.note(result, done)
            file = pictures.write(result, done, source, output)
            report["done"] = done
            report["seconds"] = round(time.monotonic() - start, 2)
        headers = {"X-Report": pictures.report(report)}
        return Response(file, media_type=f"image/{output}", headers=headers)

    return await run_in_threadpool(run)


@app.post("/straighten")
async def straighten(
    request: Request, output: Output = "jpeg", note: bool = False
) -> Response:
    def work(pixels: Pixels) -> Done:
        result = geometry.straighten(pixels)
        report = {
            "changed": result.changed,
            "reason": result.reason,
            "tilt": round(result.tilt, 2),
            "roll": round(result.roll, 2),
            "kept": round(result.kept, 3),
        }
        done = "Perspective corrected" if result.changed else "Not changed"
        return result.pixels, done, ENHANCED, report

    return await retouch(request, work, output, note)


@app.post("/measure")
async def measure(request: Request) -> dict[str, float]:
    """The light of a picture. The gateway takes the middle of a series of them."""
    content = await body(request)

    def run() -> dict[str, float]:
        with one:
            return vars(light.measure(pictures.read(content).pixels))

    return await run_in_threadpool(run)


@app.post("/balance")
async def balance(
    request: Request,
    aim: Annotated[
        str | None, Query(pattern=r"^[0-9.]{1,12}(,[0-9.]{1,12}){3}$")
    ] = None,
    output: Output = "jpeg",
    note: bool = False,
) -> Response:
    try:
        common = light.Light(*(float(one) for one in aim.split(","))) if aim else None
    except ValueError as error:
        raise HTTPException(422, "aim holds four numbers") from error
    if common and min(vars(common).values()) <= 0:
        raise HTTPException(422, "aim holds four numbers above zero")

    def work(pixels: Pixels) -> Done:
        result, report = light.balance(pixels, common)
        done = "Exposure and white balance corrected"
        return result, done, ENHANCED, dict(report)

    return await retouch(request, work, output, note)


@app.post("/sky")
async def sky(
    request: Request,
    sky: Annotated[str, Query(max_length=40)] = "scattered",
    output: Output = "jpeg",
    note: bool = False,
) -> Response:
    if sky not in cutout.skies():
        raise PictureError("bad-sky", f"the skies are {', '.join(cutout.skies())}")

    def work(pixels: Pixels) -> Done:
        result, report = cutout.replace_sky(pixels, sky)
        return result, "The sky was replaced", COMPOSED, dict(report)

    return await retouch(request, work, output, note)


@app.post("/background")
async def background(
    request: Request,
    colour: Annotated[str | None, Query(pattern=r"^[0-9a-fA-F]{6}$")] = None,
    output: Output = "png",
    note: bool = False,
) -> Response:
    if colour is None and (output == "jpeg" or note):
        raise PictureError("needs-colour", "a JPEG or a note needs a colour behind")

    def work(pixels: Pixels) -> Done:
        result, report = cutout.remove_background(pixels)
        if colour is not None:
            red, green, blue = bytes.fromhex(colour)
            result = cutout.on_colour(result, (red, green, blue))
        return result, "The background was removed", ENHANCED, dict(report)

    return await retouch(request, work, output, note)


@app.post("/upscale")
async def upscale(
    request: Request,
    scale: Annotated[int, Query(ge=2, le=enlarge.MOST)] = 2,
    output: Output = "jpeg",
    note: bool = False,
) -> Response:
    def work(pixels: Pixels) -> Done:
        result = enlarge.enlarge(pixels, scale)
        return result, f"Enlarged {scale} times", ENHANCED, {"scale": scale}

    return await retouch(request, work, output, note)
