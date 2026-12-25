# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The forms that bring files, as the library of OpenAI sends them."""

import httpx
import pytest

from vps_api.inference.errors import ApiError
from vps_api.inference.media import parts_of


def test_a_form_gives_its_fields_as_they_are() -> None:
    content = b"\r\n--\r\n\0\xff--"
    request = httpx.Request(
        "POST",
        "http://test",
        data={"model": "whisper-base"},
        files={"file": ('a "name".wav', content, "audio/wav")},
    )
    fields = parts_of(request.read(), request.headers["content-type"])
    assert fields == {"model": b"whisper-base", "file": content}


@pytest.mark.parametrize(
    ("content", "kind"),
    [
        (b"", "multipart/form-data; boundary=x"),
        (b"--x\r\n", "multipart/form-data; boundary=x"),
        (b"--x\r\nno header\r\n--x--", "multipart/form-data; boundary=x"),
        (b"--x--", "multipart/form-data"),
        (b"{}", "application/json"),
        (b"--x\r\n" * 100, "multipart/form-data; boundary=x"),
        (b"\xff" * 100, 'multipart/form-data; boundary="'),
        (
            b'--x\r\nContent-Disposition: form-data; name="a"\r\n\r\n1\r\n' * 2
            + b"--x--",
            "multipart/form-data; boundary=x",
        ),
    ],
)
def test_a_wrong_form_is_refused(content: bytes, kind: str) -> None:
    with pytest.raises(ApiError):
        parts_of(content, kind)
