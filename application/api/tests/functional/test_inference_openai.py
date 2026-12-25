# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The official library of OpenAI works as it is, with another address and another key."""

import base64
import io
import wave
from typing import Any

import openai
import pytest


@pytest.fixture
def client(gateway: Any) -> openai.OpenAI:
    _, secret = gateway.key(gateway.account("one@customer.example"))
    return openai.OpenAI(base_url=f"{gateway.url}/api/v1", api_key=secret)


def test_the_models_and_the_texts(client: openai.OpenAI) -> None:
    assert "qwen3-1.7b" in {model.id for model in client.models.list()}
    vectors = client.embeddings.create(model="qwen3-embedding-0.6b", input=["a", "b"])
    # The library asks for base64, and reads it.
    assert vectors.data[1].embedding[:2] == pytest.approx([0.6, 0.8])


def test_a_chat_its_stream_and_its_tools(client: openai.OpenAI) -> None:
    messages: Any = [{"role": "user", "content": "count"}]
    whole = client.chat.completions.create(model="qwen3-1.7b", messages=messages)
    assert (whole.choices[0].message.content or "").startswith("0 1 2")
    pieces = client.chat.completions.create(
        model="qwen3-1.7b", messages=messages, stream=True
    )
    text = "".join(piece.choices[0].delta.content or "" for piece in pieces)
    assert text.startswith("0 1 2")
    tools: Any = [{"type": "function", "function": {"name": "f", "parameters": {}}}]
    asked = client.chat.completions.create(
        model="qwen3-1.7b", messages=messages, tools=tools
    )
    message = asked.choices[0].message
    assert message.tool_calls
    messages += [
        message,
        {"role": "tool", "tool_call_id": message.tool_calls[0].id, "content": "1"},
    ]
    last = client.chat.completions.create(
        model="qwen3-1.7b", messages=messages, tools=tools
    )
    assert last.choices[0].finish_reason == "stop"


def test_the_sounds_and_the_pictures(client: openai.OpenAI, photo: bytes) -> None:
    said = client.audio.speech.create(
        model="pocket-tts-english",
        voice="anna",
        input="Good morning",
        response_format="wav",
    ).read()
    with wave.open(io.BytesIO(said)) as sound:
        assert sound.getframerate() == 16_000
    heard = client.audio.transcriptions.create(
        model="whisper-base", file=("said.wav", said)
    )
    assert heard.text == "invented words"
    drawn = client.images.generate(model="z-image-turbo", prompt="a lighthouse")
    assert drawn.data
    assert base64.b64decode(drawn.data[0].b64_json or "").startswith(b"\x89PNG")
    changed = client.images.edit(
        model="qwen-image-edit", image=("a.jpg", photo), prompt="make it snow"
    )
    assert changed.data


def test_the_errors_are_the_ones_of_the_library(client: openai.OpenAI) -> None:
    with pytest.raises(openai.BadRequestError) as refused:
        client.images.generate(model="qwen3-1.7b", prompt="a lighthouse")
    assert refused.value.code == "model_lacks_ability"
    with pytest.raises(openai.NotFoundError) as closed:
        client.embeddings.create(model="bge-m3", input="a")
    assert closed.value.code == "model_not_open"
    wrong = client.with_options(api_key="llm_wrong")
    with pytest.raises(openai.AuthenticationError):
        wrong.embeddings.create(model="qwen3-embedding-0.6b", input="a")
