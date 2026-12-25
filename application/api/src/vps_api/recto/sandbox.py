# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Reads a file in a process of its own, that has little time, little memory and no secret.

python -m vps_api.recto.sandbox < invoice > report.json
"""

import asyncio
import contextlib
import json
import os
import resource
import sys
from typing import Any

SECONDS = 15
CPU_SECONDS = 5
# An ordinary invoice takes half of it. The limit of the pod in the chart leaves room for one.
MEMORY = 160 * 1024 * 1024
MAX_REPORT = 24 * 1024 * 1024
MAX_FILE = 5 * 1024 * 1024


class SandboxError(Exception):
    """The process was stopped, or fell: the file is not one that we can read."""


async def inspect(content: bytes) -> dict[str, Any]:
    """The report on a file. The process does not get the variables of the api."""
    names = ("PATH", "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "LANG")
    environment = {name: os.environ[name] for name in names if name in os.environ}
    process = await asyncio.create_subprocess_exec(
        *(sys.executable, "-m", "vps_api.recto.sandbox"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env=environment,
    )
    try:
        async with asyncio.timeout(SECONDS):
            answer = await _talk(process, content)
            status = await process.wait()
    except TimeoutError as error:
        raise SandboxError("too slow") from error
    finally:
        # Also when the client leaves.
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if status:
        raise SandboxError(f"status {status}")
    report: dict[str, Any] = json.loads(answer)
    return report


async def _talk(process: asyncio.subprocess.Process, content: bytes) -> bytes:
    if not process.stdin or not process.stdout:
        raise SandboxError("no pipe")
    with contextlib.suppress(BrokenPipeError, ConnectionResetError):
        process.stdin.write(content)
        await process.stdin.drain()
        process.stdin.close()
    answer = bytearray()
    while piece := await process.stdout.read(64 * 1024):
        answer += piece
        if len(answer) > MAX_REPORT:
            raise SandboxError("the report is too long")
    return bytes(answer)


def _limit() -> None:
    for kind, value in (
        (resource.RLIMIT_AS, MEMORY),
        (resource.RLIMIT_CPU, CPU_SECONDS),
        (resource.RLIMIT_FSIZE, 0),
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_NPROC, 0),
    ):
        resource.setrlimit(kind, (value, value))


def main() -> None:
    _limit()
    # Not before: PDFium is loaded under the limits.
    from vps_api.recto.report import report_on

    content = sys.stdin.buffer.read(MAX_FILE + 1)
    try:
        report = report_on(content)
    except (MemoryError, RecursionError):
        sys.exit(3)
    sys.stdout.write(json.dumps(report))


if __name__ == "__main__":
    main()
