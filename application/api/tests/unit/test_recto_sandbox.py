# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the process that reads a file."""

import asyncio
import zlib
from typing import Any

import pytest

from vps_api.recto import sandbox
from vps_api.recto.example import Sheet, example, pdf


def test_a_file_is_read_in_another_process() -> None:
    report = asyncio.run(sandbox.inspect(example("workshop-corrected.pdf")))

    assert (report["kind"], report["errors"]) == ("factur-x", 0)


def test_an_attached_file_that_unfolds_is_stopped() -> None:
    """Three hundred million letters, in a file of 300 KB."""
    packer = zlib.compressobj(9)
    bomb = b"".join(packer.compress(b"a" * 10_000_000) for _ in range(30))
    bomb += packer.flush()
    small = zlib.compress(b"a")
    file = pdf(Sheet(), b"a").replace(small, bomb)
    file = file.replace(
        b"/Length %d /Params" % len(small), b"/Length %d /Params" % len(bomb)
    )

    with pytest.raises(sandbox.SandboxError):
        asyncio.run(sandbox.inspect(file))


def test_a_reading_that_lasts_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sandbox, "SECONDS", 0.001)

    with pytest.raises(sandbox.SandboxError, match="too slow"):
        asyncio.run(sandbox.inspect(b"<a/>"))


def test_the_process_does_not_know_the_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    given: dict[str, Any] = {}

    async def start(*_: str, **options: Any) -> Any:
        given.update(options)
        raise sandbox.SandboxError("not started")

    monkeypatch.setenv("DATABASE_URL", "postgresql://secret")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", start)

    with pytest.raises(sandbox.SandboxError):
        asyncio.run(sandbox.inspect(b""))
    assert "DATABASE_URL" not in given["env"]
