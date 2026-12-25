# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The pictures that a program sends one by one."""

from typing import Any

import httpx
import pytest


def code(answer: httpx.Response, status: int) -> str:
    assert answer.status_code == status, answer.text
    return str(answer.json()["error"]["code"])


def test_a_picture_comes_back_with_its_report(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    answer = client.post("/api/v1/images/sky?sky=clear&note=true", content=photo)
    assert answer.status_code == 200, answer.text
    assert answer.headers["content-type"] == "image/jpeg"
    assert answer.headers["x-credits"] == "0.5"
    assert '"done":' in answer.headers["x-report"].replace(" ", "")


def test_a_picture_that_did_not_change_is_free(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    straight = photo.replace(b"JFIF\0", b"JFIF\0").replace(
        b"\x12\xff\0\x34", b"straight", 1
    )
    answer = client.post("/api/v1/images/straighten", content=straight)
    assert answer.headers["x-credits"] == "0"
    assert [usage.amount for usage in gateway.usages()] == [0]


def test_a_refusal_of_the_model_is_told_and_free(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    without = photo.replace(b"\x12\xff\0\x34", b"no sky", 1)
    assert code(client.post("/api/v1/images/sky", content=without), 400) == "no_sky"
    assert [usage.amount for usage in gateway.usages()] == [0]


@pytest.mark.parametrize(
    ("path", "content", "expected"),
    [
        ("sky?sky=pink", None, "invalid_request"),
        ("sky?url=http://169.254.169.254/", None, "invalid_request"),
        ("upscale?scale=9", None, "invalid_request"),
        ("balance", b"<svg/>", "not_a_picture"),
        ("balance", b"", "not_a_picture"),
    ],
)
def test_a_wrong_request_starts_nothing(
    gateway: Any, photo: bytes, path: str, content: bytes | None, expected: str
) -> None:
    client = gateway.customer()
    sending = photo if content is None else content
    answer = client.post(f"/api/v1/images/{path}", content=sending)
    assert code(answer, 400) == expected
    assert gateway.double.spaces["photo"].starts == 0


def test_a_model_with_a_risk_is_not_sold_before_it_is_accepted(
    gateway: Any, photo: bytes
) -> None:
    client = gateway.customer()
    path = "/api/v1/images/background"
    assert code(client.post(path, content=photo), 404) == "model_not_open"
    names = {one["id"] for one in client.get("/api/v1/models").json()["data"]}
    assert "background" not in names
    assert "straighten" in names
