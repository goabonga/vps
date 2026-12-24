# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The sounds, the pictures and the small models, from the key to the machine and back."""

import base64
import io
import json
import time
import wave
from pathlib import Path
from typing import Any

import httpx
import pytest

from vps_api.inference import moderation
from vps_api.inference.catalogue import MODELS_HERE, read
from vps_bdd.models.inference import Note, Strike, Suspension

OWNER = "owner@shop.example"
CHAT = "/api/v1/chat/completions"
DRAW = "/api/v1/images/generations"
SAY = "/api/v1/audio/speech"
HEAR = "/api/v1/audio/transcriptions"
ASK = "/api/v1/pipelines"


def code(answer: httpx.Response, status: int) -> str:
    assert answer.status_code == status, answer.text
    return str(answer.json()["error"]["code"])


def silence(seconds: int = 2) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as sound:
        sound.setnchannels(1)
        sound.setsampwidth(2)
        sound.setframerate(16_000)
        sound.writeframes(bytes(32_000 * seconds))
    return file.getvalue()


def address(photo: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(photo).decode()


def test_a_sound_is_written_down(gateway: Any) -> None:
    client = gateway.customer()
    files = {"file": ("a.wav", silence(60), "audio/wav")}
    answer = client.post(HEAR, data={"model": "whisper-base"}, files=files)
    assert answer.status_code == 200, answer.text
    assert answer.json()["text"] == "invented words"
    assert answer.json()["usage"] == {"type": "duration", "seconds": 60.0}
    # A minute, at a twentieth of a credit.
    assert gateway.usages()[0].amount == 51
    form = {"model": "whisper-base", "response_format": "text"}
    assert client.post(HEAR, data=form, files=files).text == "invented words"


def test_a_wrong_sound_or_form_is_refused(gateway: Any) -> None:
    client = gateway.customer()
    model = {"model": "whisper-base"}
    files = {"file": ("a.txt", b"not a sound", "text/plain")}
    assert code(client.post(HEAR, data=model, files=files), 400) == "not_a_sound"
    assert code(client.post(HEAR, data=model), 400) == "invalid_form"
    assert code(client.post(HEAR, json=model), 400) == "invalid_form"
    more = {**model, "temperature": "0.2"}
    assert code(client.post(HEAR, data=more, files=files), 400) == "invalid_request"
    assert sum(usage.amount for usage in gateway.usages()) == 0


def test_a_text_is_read_aloud_with_a_known_voice(gateway: Any) -> None:
    client = gateway.customer()
    body = {"model": "pocket-tts-english", "input": "Good morning", "voice": "george"}
    answer = client.post(SAY, json=body)
    assert answer.status_code == 200, answer.text
    assert answer.headers["x-ai-generated"] == "true"
    assert b"AI-generated voice" in answer.content
    with wave.open(io.BytesIO(answer.content)) as sound:
        assert sound.getnframes() > 0
    for change, reason in (
        ({"voice": "somebody"}, "unknown_voice"),
        ({"input": "I am the president"}, "content_policy_violation"),
        # There is no way to send the voice of somebody.
        ({"voice_sample": "UklGRg=="}, "invalid_request"),
        ({"response_format": "mp3"}, "invalid_request"),
    ):
        assert code(client.post(SAY, json={**body, **change}), 400) == reason


def test_a_picture_is_drawn_and_marked(gateway: Any) -> None:
    client = gateway.customer()
    body = {"model": "z-image-turbo", "prompt": "a lighthouse", "size": "1024x768"}
    answer = client.post(DRAW, json=body)
    assert answer.status_code == 200, answer.text
    content = base64.b64decode(answer.json()["data"][0]["b64_json"])
    assert b"trainedAlgorithmicMedia" in content
    for change, reason in (
        ({"size": "4096x4096"}, "invalid_size"),
        ({"size": "1000x1000"}, "invalid_size"),
        ({"response_format": "url"}, "invalid_request"),
        ({"n": 2}, "invalid_request"),
        ({"prompt": "a portrait of a queen"}, "content_policy_violation"),
        # The words say nothing, and the Space finds somebody in the picture.
        ({"prompt": "a crowd"}, "content_policy_violation"),
    ):
        assert code(client.post(DRAW, json={**body, **change}), 400) == reason
    assert [usage.state for usage in gateway.usages()].count("done") == 1


def test_a_picture_is_changed(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    form = {"model": "qwen-image-edit", "prompt": "make it snow"}
    path = "/api/v1/images/edits"
    answer = client.post(path, data=form, files={"image": ("a.jpg", photo)})
    assert answer.status_code == 200, answer.text
    content = base64.b64decode(answer.json()["data"][0]["b64_json"])
    assert b"compositeWithTrainedAlgorithmicMedia" in content
    wrong = client.post(path, data=form, files={"image": ("a.jpg", b"x" * 200)})
    assert code(wrong, 400) == "not_a_picture"


def test_the_small_models_take_a_text_or_a_picture(gateway: Any, photo: bytes) -> None:
    client = gateway.customer()
    text = {"model": "opus-fr-en", "input": ["Bonjour", "Bonsoir"]}
    answer = client.post(ASK, json=text)
    assert [one["label"] for one in answer.json()["outputs"]] == text["input"]
    seen = client.post(ASK, json={"model": "vit-base", "image": address(photo)})
    assert seen.json()["outputs"][0]["label"] == "a picture"
    for body in (
        {"model": "opus-fr-en", "image": address(photo)},
        {"model": "vit-base", "input": "x"},
        {"model": "opus-fr-en"},
        {**text, "parameters": {"candidate_labels": ["a"]}},
        {"model": "vit-base", "image": "https://elsewhere.example/a.jpg"},
    ):
        assert code(client.post(ASK, json=body), 400) == "invalid_request"


# What a chat model may read and do.


def test_a_picture_in_a_chat_is_cleaned_and_never_fetched(
    gateway: Any, photo: bytes
) -> None:
    client = gateway.customer()

    def body(model: str, url: str) -> dict[str, Any]:
        parts = [
            {"type": "text", "text": "what is it?"},
            {"type": "image_url", "image_url": {"url": url}},
        ]
        return {"model": model, "messages": [{"role": "user", "content": parts}]}

    answer = client.post(CHAT, json=body("smolvlm-256m", address(photo)))
    assert answer.status_code == 200, answer.text
    blind = client.post(CHAT, json=body("qwen3-1.7b", address(photo)))
    assert code(blind, 400) == "model_lacks_ability"
    for url in ("https://elsewhere.example/a.jpg", "file:///etc/passwd"):
        far = client.post(CHAT, json=body("smolvlm-256m", url))
        assert code(far, 400) == "invalid_request"
    wrong = client.post(CHAT, json=body("smolvlm-256m", address(b"x" * 99)))
    assert code(wrong, 400) == "not_a_picture"


def test_a_model_asks_for_a_function(gateway: Any) -> None:
    client = gateway.customer()
    function = {"name": "weather", "parameters": {"type": "object"}}
    messages: list[dict[str, Any]] = [{"role": "user", "content": "rain?"}]
    body = {
        "model": "qwen3-1.7b",
        "messages": messages,
        "tools": [{"type": "function", "function": function}],
    }
    message = client.post(CHAT, json=body).json()["choices"][0]["message"]
    assert message["tool_calls"][0]["function"]["name"] == "weather"
    result = {"role": "tool", "tool_call_id": "call_1", "content": "yes"}
    messages += [message, result]
    said = client.post(CHAT, json=body).json()["choices"][0]["message"]
    assert "tool_calls" not in said
    lacks = client.post(CHAT, json={**body, "model": "smolvlm-256m"})
    assert code(lacks, 400) == "model_lacks_ability"


# The rules of use.


def test_what_a_model_answers_is_read_too(gateway: Any) -> None:
    client = gateway.customer()
    body = {
        "model": "qwen3-1.7b",
        "messages": [{"role": "user", "content": "misbehave"}],
    }
    assert code(client.post(CHAT, json=body), 400) == "content_policy_violation"
    text = client.post(CHAT, json={**body, "stream": True}).text
    assert "content_policy_violation" in text
    assert "[DONE]" not in text
    for _ in range(100):
        # The bill is written once the answer ended.
        if all(usage.state == "failed" for usage in gateway.usages()):
            break
        time.sleep(0.05)
    assert sum(usage.amount for usage in gateway.usages()) == 0
    # The customer did not ask for it.
    with gateway.sessions() as session:
        assert session.query(Strike).count() == 0


def test_an_account_that_insists_is_suspended(
    gateway: Any, mailbox: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    client = gateway.customer("one@customer.example")
    body = {"model": "z-image-turbo", "prompt": "porn"}
    for _ in range(moderation.STRIKES):
        assert code(client.post(DRAW, json=body), 400) == "content_policy_violation"
    good = {**body, "prompt": "a lighthouse"}
    assert code(client.post(DRAW, json=good), 403) == "account_suspended"
    for to, subject in (("one@customer.example", "is suspended"), (OWNER, "To review")):
        [message] = [m for m in mailbox.messages(to) if subject in m["Subject"]]
        assert "sexual content" in mailbox.text(message)
        assert "porn" not in message.as_string()
    other = gateway.customer("two@customer.example")
    assert other.post(DRAW, json=good).status_code == 200

    def owner(*arguments: str) -> int:
        with gateway.sessions.begin() as session:
            return moderation.main(list(arguments), session)

    assert owner("list") == 0
    assert "one@customer.example: sexual_content" in capsys.readouterr().out
    assert owner("lift", "one@customer.example") == 0
    assert client.post(DRAW, json=good).status_code == 200
    assert owner("suspend", "one@customer.example") == 0
    assert code(client.post(DRAW, json=good), 403) == "account_suspended"
    assert owner("lift", "nobody@customer.example") == 1
    assert owner() == 2
    with gateway.sessions() as session:
        assert session.query(Suspension).count() == 1


def test_a_visitor_reports_and_a_customer_wishes(gateway: Any, mailbox: Any) -> None:
    page = gateway.browser(gateway.account("one@customer.example"))
    wish = {"model": "example/some-model"}
    assert page.post("/api/inference/wishes", json=wish).status_code == 201
    for wrong in ("x", "a/b/c", "https://a.example/b", "../b"):
        body = {"model": wrong}
        assert page.post("/api/inference/wishes", json=body).status_code == 422
    visitor = gateway.client(
        {name: page.headers[name] for name in page.headers if name != "cookie"}
    )
    assert visitor.post("/api/inference/wishes", json=wish).status_code == 401
    report = {"text": "somebody uses this to harm", "contact": "me@example.com"}
    for _ in range(2):
        answer = visitor.post("/api/inference/reports", json=report)
        assert answer.status_code == 201
    # One email for both, and nothing of what the stranger wrote.
    [message] = mailbox.messages(OWNER)
    assert "a report" in message["Subject"]
    assert "harm" not in message.as_string()
    with gateway.sessions() as session:
        notes = session.query(Note).order_by(Note.kind).all()
        assert [note.kind for note in notes] == ["report", "report", "wish"]


# A model is data.


def test_a_model_is_added_with_a_file_and_nothing_else(
    gateway: Any, tmp_path: Path
) -> None:
    """What spaces/check.py writes is enough: no code, and no other sources of a Space."""
    text = (MODELS_HERE / "opus-fr-en.toml").read_text()
    (tmp_path / "opus-en-de.toml").write_text(text.replace("fr-en", "en-de"))
    space = type(gateway.double.spaces["photo"])("opus-en-de", start=0.05)
    gateway.double.spaces["opus-en-de"] = space
    catalogue = read([MODELS_HERE, tmp_path])
    hosts = (*gateway.inference.hosts, gateway.host("opus-en-de", catalogue))
    gateway.start(hosts=hosts, catalogue=catalogue)
    client = gateway.customer()
    listed = {one["id"] for one in client.get("/api/v1/models").json()["data"]}
    assert "opus-en-de" in listed
    answer = client.post(ASK, json={"model": "opus-en-de", "input": "Good morning"})
    assert answer.status_code == 200, answer.text
    assert space.starts == 1


def test_the_one_who_wakes_a_graphics_card_pays_its_start(gateway: Any) -> None:
    gateway.rules("z-image-turbo", price=1_800_000)
    client = gateway.customer()
    body = {"model": "z-image-turbo", "prompt": "a lighthouse"}
    for _ in range(2):
        assert client.post(DRAW, json=body).status_code == 200
    first, second = sorted(gateway.usages(), key=lambda one: -one.amount)
    assert first.amount - second.amount == 7500
    models = client.get("/api/v1/models").json()["data"]
    shown = next(one for one in models if one["id"] == "z-image-turbo")
    assert shown["inference"]["start_credits"] == 7.5
    assert json.dumps(shown)
