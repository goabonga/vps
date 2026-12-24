# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The requests, from the key to the machine and back, and what they are charged."""

import base64
import json
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy import update

from vps_api.chevetre.accounts import now
from vps_api.inference import engine, meter
from vps_bdd.models.chevetre import Account
from vps_bdd.models.inference import Usage
from vps_bdd.spaces import Budget

EMBEDDINGS = "/api/v1/embeddings"
CHAT = "/api/v1/chat/completions"
TEXT = {"model": "qwen3-embedding-0.6b", "input": "a bright flat"}


def said(text: str, **options: Any) -> dict[str, Any]:
    message = {"role": "user", "content": text}
    return {"model": "qwen3-1.7b", "messages": [message], **options}


def code(answer: httpx.Response, status: int) -> str:
    assert answer.status_code == status, answer.text
    error = answer.json()["error"]
    assert set(error) == {"message", "type", "param", "code"}
    return str(error["code"])


def used(gateway: Any, client: httpx.Client | None = None) -> int:
    return sum(usage.amount for usage in gateway.usages())


def test_a_request_starts_the_machine_and_is_charged(gateway: Any) -> None:
    client = gateway.customer()
    answer = client.post(EMBEDDINGS, json={**TEXT, "input": ["one two", "three"]})
    assert answer.status_code == 200, answer.text
    data = answer.json()
    assert data["model"] == "qwen3-embedding-0.6b"
    assert [one["index"] for one in data["data"]] == [0, 1]
    assert data["usage"] == {"prompt_tokens": 3, "total_tokens": 3}
    space = gateway.double.spaces["qwen3-embedding-0.6b"]
    assert (space.starts, space.cut) == (1, 0)
    usage = gateway.usages()[0]
    # A twentieth of a credit for 1000 tokens: at least a thousandth.
    assert (usage.state, usage.amount, usage.input_tokens) == ("done", 1, 3)
    assert usage.waited_ms > 0


def test_the_vectors_have_the_formats_of_openai(gateway: Any) -> None:
    client = gateway.customer()
    asked = {**TEXT, "encoding_format": "base64", "dimensions": 64}
    vector = client.post(EMBEDDINGS, json=asked).json()["data"][0]["embedding"]
    values = struct.unpack("<64f", base64.b64decode(vector))
    assert sum(value * value for value in values) == pytest.approx(1, abs=1e-5)


def test_the_documents_are_ordered(gateway: Any) -> None:
    client = gateway.customer()
    body = {
        "model": "qwen3-reranker-0.6b",
        "query": "the sea",
        "documents": ["a garage", "the sea and the sky", "the car"],
        "top_n": 2,
        "return_documents": True,
    }
    results = client.post("/api/v1/rerank", json=body).json()["results"]
    assert [one["index"] for one in results] == [1, 2]
    assert results[0]["document"]["text"] == "the sea and the sky"


def test_the_chat_answers_at_once_or_as_it_writes(gateway: Any) -> None:
    client = gateway.customer()
    whole = client.post(CHAT, json=said("count", max_tokens=5)).json()
    assert whole["choices"][0]["message"]["content"] == "0 1 2 3 4"
    assert whole["usage"]["total_tokens"] == 6
    options = {"stream": True, "stream_options": {"include_usage": True}}
    answer = client.post(CHAT, json=said("count", max_tokens=5, **options))
    assert answer.headers["content-type"].startswith("text/event-stream")
    lines = [line[6:] for line in answer.text.splitlines() if line]
    assert lines[-1] == "[DONE]"
    chunks = [json.loads(line) for line in lines[:-1]]
    text = "".join(
        choice["delta"].get("content", "")
        for chunk in chunks
        for choice in chunk["choices"]
    )
    assert text == "0 1 2 3 4 "
    assert chunks[-1]["usage"]["total_tokens"] == 6
    assert {chunk["model"] for chunk in chunks} == {"qwen3-1.7b"}
    until_ended(gateway)
    assert [usage.amount for usage in gateway.usages()] == [1, 1]


def test_an_answer_that_the_customer_cuts_is_charged_until_there(gateway: Any) -> None:
    gateway.double.spaces["qwen3-1.7b"].takes = 1.0
    client = gateway.customer()
    with client.stream("POST", CHAT, json=said("count", stream=True)) as answer:
        lines = answer.iter_lines()
        for _ in range(9):
            next(lines)
    usage = until_ended(gateway)
    assert usage.state == "cut"
    assert 5 <= usage.output_tokens <= 9
    # A twentieth of a credit for 1000 tokens: at least a thousandth.
    assert usage.amount == 1
    # The machine is free for the next one.
    assert gateway.waiting() == 0


def until_ended(gateway: Any) -> Usage:
    for _ in range(200):
        usages: list[Usage] = gateway.usages()
        if usages and all(usage.state != "reserved" for usage in usages):
            return usages[-1]
        time.sleep(0.02)
    raise AssertionError("a request never ended")


def test_an_answer_that_the_machine_cuts_is_not_charged(gateway: Any) -> None:
    client = gateway.customer()
    answer = client.post(CHAT, json=said("break", stream=True))
    lines = [line[6:] for line in answer.text.splitlines() if line]
    assert "[DONE]" not in lines
    assert json.loads(lines[-1])["error"]["code"] == "model_failed"
    usage = until_ended(gateway)
    assert (usage.state, usage.amount) == ("failed", 0)


@pytest.mark.parametrize(
    ("change", "param"),
    [
        ({"tools": []}, "tools"),
        ({"n": 2}, "n"),
        ({"max_tokens": 100_000}, "max_tokens"),
        ({"temperature": 9}, "temperature"),
        ({"messages": []}, "messages"),
        ({"messages": [{"role": "robot", "content": "x"}]}, "messages.0.role"),
    ],
)
def test_what_is_not_done_is_refused(
    gateway: Any, change: dict[str, Any], param: str
) -> None:
    client = gateway.customer()
    answer = client.post(CHAT, json={**said("hello"), **change})
    assert code(answer, 400) == "invalid_request"
    assert answer.json()["error"]["param"] == param
    assert gateway.usages() == []


def test_a_text_that_is_too_long_is_refused(gateway: Any) -> None:
    client = gateway.customer()
    body = {**TEXT, "input": "x" * 40_961}
    assert code(client.post(EMBEDDINGS, json=body), 400) == "context_length_exceeded"
    huge = client.post(EMBEDDINGS, content=b"x" * 1_100_000)
    assert code(huge, 413) == "too_large"
    assert code(client.post(CHAT, json=said("too long")), 400) == (
        "context_length_exceeded"
    )
    assert used(gateway) == 0


@pytest.mark.parametrize("kind", ["chat", "embeddings"])
def test_a_model_is_only_called_for_what_it_does(gateway: Any, kind: str) -> None:
    client = gateway.customer()
    path = CHAT if kind == "chat" else EMBEDDINGS
    for name, status, reason in (
        ("gpt-5", 404, "model_not_found"),
        ("\u0000", 404, "model_not_found"),
        ("straighten", 400, "model_lacks_ability"),
        # In the catalogue, and without a machine.
        ("qwen3-4b" if kind == "chat" else "bge-m3", 404, "model_not_open"),
    ):
        body = {**(said("x") if kind == "chat" else TEXT), "model": name}
        assert code(client.post(path, json=body), status) == reason


# Who may call.


def test_a_key_is_needed(gateway: Any) -> None:
    client = gateway.client({})
    assert code(client.post(EMBEDDINGS, json=TEXT), 401) == "no_api_key"
    for wrong in ("llm_wrong", "Bearer", "\u00e9"):
        headers = {"Authorization": f"Bearer {wrong}".encode()}
        answer = client.post(EMBEDDINGS, json=TEXT, headers=headers)
        assert code(answer, 401) == "invalid_api_key"


def test_a_revoked_key_is_refused_at_once(gateway: Any) -> None:
    account = gateway.account("one@customer.example")
    key, secret = gateway.key(account)
    program = gateway.client({"Authorization": f"Bearer {secret}"})
    assert program.post(EMBEDDINGS, json=TEXT).status_code == 200
    other = gateway.browser(gateway.account("two@customer.example"))
    assert code(other.delete(f"/api/inference/keys/{key}"), 404) == "key_not_found"
    page = gateway.browser(account)
    assert page.delete(f"/api/inference/keys/{key}").status_code == 200
    assert code(program.post(EMBEDDINGS, json=TEXT), 401) == "invalid_api_key"


@pytest.mark.parametrize(
    ("about", "expected"),
    [
        ({"plan": ""}, "no_subscription"),
        ({"status": "canceled"}, "no_subscription"),
        ({"status": "past_due"}, "payment_missing"),
        ({"status": "unpaid"}, "payment_missing"),
        ({"plan": "unknown"}, "no_plan"),
    ],
)
def test_only_a_subscription_that_is_paid_opens(
    gateway: Any, about: dict[str, str], expected: str
) -> None:
    client = gateway.customer(**about)
    assert code(client.post(EMBEDDINGS, json=TEXT), 402) == expected
    assert gateway.double.spaces["qwen3-embedding-0.6b"].starts == 0


def test_the_rate_is_the_one_of_the_plan(gateway: Any) -> None:
    small, large = gateway.settings.plans
    plans = (small, replace(large, per_minute=3))
    gateway.settings = replace(gateway.settings, plans=plans)
    client = gateway.customer()
    statuses = [client.post(EMBEDDINGS, json=TEXT).status_code for _ in range(7)]
    # A minute may end in between.
    assert 200 in statuses
    limited = client.post(EMBEDDINGS, json=TEXT)
    if limited.status_code == 429:
        assert code(limited, 429) == "rate_limit_exceeded"
        assert int(limited.headers["Retry-After"]) <= 61
    assert statuses.count(429) >= 1


def test_the_last_credits_are_only_used_once(gateway: Any, photo: bytes) -> None:
    """Credits for five pictures, and twelve of them at once."""
    client = gateway.customer(plan="small")

    def send(_: int) -> int:
        for _attempt in range(200):
            answer = client.post("/api/v1/images/balance", content=photo)
            if answer.status_code != 503:
                return int(answer.status_code)
            assert code(answer, 503) == "busy"
            time.sleep(0.05)
        raise AssertionError("always busy")

    with ThreadPoolExecutor(12) as pool:
        statuses = list(pool.map(send, range(12)))
    assert statuses.count(200) == 5
    assert statuses.count(429) == 7
    assert used(gateway) == 1000
    refused = client.post("/api/v1/images/balance", content=photo)
    assert code(refused, 429) == "insufficient_quota"
    assert "Nothing is charged" in refused.json()["error"]["message"]


def test_a_key_has_a_limit_of_its_own(gateway: Any, photo: bytes) -> None:
    account = gateway.account("one@customer.example")
    _, secret = gateway.key(account, 400)
    client = gateway.client({"Authorization": f"Bearer {secret}"})
    statuses = [
        client.post("/api/v1/images/balance", content=photo).status_code
        for _ in range(3)
    ]
    assert statuses == [200, 200, 429]
    _, other = gateway.key(account)
    client.headers["Authorization"] = f"Bearer {other}"
    assert client.post("/api/v1/images/balance", content=photo).status_code == 200


def test_the_credits_of_a_dead_process_are_given_back(gateway: Any) -> None:
    account = gateway.account("one@customer.example", plan="small")
    with gateway.sessions.begin() as session:
        caller = meter.caller_of(
            session,
            gateway_context(gateway),
            gateway.inference,
            session.get_one(Account, account),
        )
        usage = meter.reserve(session, caller, "balance", 1000)
        old = now() - timedelta(hours=1)
        session.execute(update(Usage).where(Usage.id == usage).values(created_at=old))
    with gateway.sessions.begin() as session:
        assert meter.used(session, account, caller.starts_at) == 1000
        assert meter.sweep(session) == 1
        assert meter.sweep(session) == 0
        assert meter.used(session, account, caller.starts_at) == 0


def gateway_context(gateway: Any) -> Any:
    from vps_api.chevetre.context import context_of

    return context_of(gateway.settings)


# The machines.


def test_many_requests_start_the_machine_once(gateway: Any) -> None:
    gateway.double.spaces["qwen3-embedding-0.6b"].start = 0.5
    client = gateway.customer()
    with ThreadPoolExecutor(10) as pool:
        answers = list(
            pool.map(lambda _: client.post(EMBEDDINGS, json=TEXT), range(10))
        )
    assert {answer.status_code for answer in answers} == {200}
    space = gateway.double.spaces["qwen3-embedding-0.6b"]
    assert space.starts == 1
    # Never more than its places at once.
    assert space.most <= 2


def test_a_crowd_waits_without_an_error(
    gateway: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """More requests than connections. Each one goes on as soon as another one ends."""
    monkeypatch.setattr(engine, "ASK", 5)
    client = gateway.customer()
    assert client.post(EMBEDDINGS, json=TEXT).status_code == 200
    began = time.monotonic()
    with ThreadPoolExecutor(18) as pool:
        answers = pool.map(lambda _: client.post(EMBEDDINGS, json=TEXT), range(54))
        assert {answer.status_code for answer in answers} == {200}
    assert time.monotonic() - began < 15


def test_a_machine_that_is_not_used_stops_but_never_under_a_request(
    gateway: Any,
) -> None:
    space = gateway.double.spaces["qwen3-1.7b"]
    space.takes = 2.5
    client = gateway.customer()
    # Longer than the second after which an idle machine stops.
    assert client.post(CHAT, json=said("count")).status_code == 200
    for _ in range(200):
        if space.look() == "PAUSED" and gateway.space("qwen3-1.7b").state == "stopped":
            break
        time.sleep(0.03)
    assert (space.stage, space.cut, space.starts) == ("PAUSED", 0, 1)
    with gateway.sessions() as session:
        from vps_bdd import spaces

        # A minute that began is counted: one, or two.
        assert spaces.spent(session, now())[1] in (500, 1000)


def test_a_customer_does_not_wait_for_ever(gateway: Any) -> None:
    gateway.inference = replace(gateway.inference, wait=1)
    gateway.double.spaces["qwen3-embedding-0.6b"].start = 60
    answer = gateway.customer().post(EMBEDDINGS, json=TEXT)
    assert code(answer, 503) == "model_starting"
    assert 5 <= int(answer.headers["Retry-After"]) <= 60
    assert used(gateway) == 0
    assert gateway.waiting() == 0


@pytest.mark.parametrize("end", ["RUNTIME_ERROR", "BUILD_ERROR", "PAUSED"])
def test_a_machine_that_does_not_start_is_told_and_stopped(
    gateway: Any, end: str
) -> None:
    gateway.double.spaces["qwen3-embedding-0.6b"].end = end
    answer = gateway.customer().post(EMBEDDINGS, json=TEXT)
    assert code(answer, 503) == "model_unavailable"
    assert used(gateway) == 0
    assert gateway.double.spaces["qwen3-embedding-0.6b"].stage not in (
        "RUNNING",
        "APP_STARTING",
    )


def test_a_machine_that_never_ends_to_start_is_paused(gateway: Any) -> None:
    gateway.rules("qwen3-embedding-0.6b", start=1)
    gateway.double.spaces["qwen3-embedding-0.6b"].start = None
    answer = gateway.customer().post(EMBEDDINGS, json=TEXT)
    assert code(answer, 503) == "model_unavailable"
    for _ in range(100):
        if gateway.double.spaces["qwen3-embedding-0.6b"].stage == "PAUSED":
            return
        time.sleep(0.03)
    raise AssertionError("it was left running")


@pytest.mark.parametrize("status", [401, 402, 403])
def test_a_refusal_of_hugging_face_is_not_asked_again_and_again(
    gateway: Any, status: int
) -> None:
    client = gateway.customer()
    gateway.double.spaces["qwen3-embedding-0.6b"].refuses = status
    answer = client.post(EMBEDDINGS, json=TEXT)
    assert code(answer, 503) == "model_unavailable"


def test_hugging_face_may_be_away_for_a_while(gateway: Any) -> None:
    client = gateway.customer()
    gateway.double.failures = [429, 500, 429]
    assert client.post(EMBEDDINGS, json=TEXT).status_code == 200


def test_another_hardware_than_the_one_that_is_paid_does_not_start(
    gateway: Any,
) -> None:
    space = gateway.double.spaces["qwen3-embedding-0.6b"]
    space.hardware = "l4x1"
    answer = gateway.customer().post(EMBEDDINGS, json=TEXT)
    assert code(answer, 503) == "model_unavailable"
    assert space.starts == 0


def test_a_failure_of_the_machine_is_tried_again_once(gateway: Any) -> None:
    client = gateway.customer()
    space = gateway.double.spaces["qwen3-embedding-0.6b"]
    space.failures = [502]
    assert client.post(EMBEDDINGS, json=TEXT).status_code == 200
    space.failures = [502, 500]
    assert code(client.post(EMBEDDINGS, json=TEXT), 502) == "model_failed"
    assert used(gateway) == 1


def test_a_request_that_takes_too_long_ends_before_its_lease(gateway: Any) -> None:
    gateway.rules("qwen3-embedding-0.6b", lease=11)
    gateway.double.spaces["qwen3-embedding-0.6b"].takes = 5
    answer = gateway.customer().post(EMBEDDINGS, json=TEXT)
    assert code(answer, 504) == "timeout"
    assert used(gateway) == 0


def test_nothing_starts_without_a_budget(gateway: Any, mailbox: Any) -> None:
    gateway.inference = replace(gateway.inference, budget=Budget())
    client = gateway.customer()
    with ThreadPoolExecutor(5) as pool:
        answers = pool.map(lambda _: client.post(EMBEDDINGS, json=TEXT), range(5))
        assert {code(answer, 503) for answer in answers} == {"budget_reached"}
    [message] = mailbox.messages("owner@shop.example")
    assert "qwen3-embedding-0.6b is closed" in mailbox.text(message)
    assert gateway.double.spaces["qwen3-embedding-0.6b"].starts == 0


def test_the_budget_holds_with_every_machine_at_once(gateway: Any) -> None:
    """Enough money for one machine, and requests for three."""
    # A period of ten minutes at three cents an hour.
    gateway.inference = replace(gateway.inference, budget=Budget(*[5000] * 4))
    client = gateway.customer()
    requests = [
        (EMBEDDINGS, TEXT),
        (CHAT, said("count")),
        ("/api/v1/rerank", {
            "model": "qwen3-reranker-0.6b", "query": "a", "documents": ["b"],
        }),
    ]  # fmt: skip
    with ThreadPoolExecutor(3) as pool:
        answers = list(pool.map(lambda one: client.post(one[0], json=one[1]), requests))
    statuses = sorted(answer.status_code for answer in answers)
    starts = sum(space.starts for space in gateway.double.spaces.values())
    assert statuses.count(200) >= 1
    # Another one may start once the first was stopped, and what it did not use given back.
    assert starts == statuses.count(200)
    with gateway.sessions() as session:
        from vps_bdd import spaces

        assert spaces.spent(session, now())[0] <= 5000


def test_the_gateway_that_dies_leaves_no_machine(
    gateway: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Another process finds the machine, and stops it."""
    from vps_bdd import spaces

    monkeypatch.setattr(spaces, "KEEPER_LASTS", timedelta(seconds=1))
    client = gateway.customer()
    assert client.post(EMBEDDINGS, json=TEXT).status_code == 200
    # Its threads stop without a word, as when the process is killed.
    gateway.servers[0].close()
    space = gateway.double.spaces["qwen3-embedding-0.6b"]
    assert space.look() == "RUNNING"
    gateway.start()
    for _ in range(300):
        if space.stage == "PAUSED":
            return
        time.sleep(0.03)
    raise AssertionError("it was left running")


def test_a_machine_that_somebody_starts_by_hand_is_stopped(
    gateway: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from vps_bdd import spaces

    monkeypatch.setattr(spaces, "CHECK", timedelta(seconds=0.1))
    space = gateway.double.spaces["photo"]
    space.move("RUNNING")
    gateway.start()
    for _ in range(300):
        if space.stage == "PAUSED":
            return
        time.sleep(0.03)
    raise AssertionError("it was left running")


def test_two_processes_share_one_machine(gateway: Any) -> None:
    first, second = gateway.start(), gateway.start()
    client = gateway.customer()
    urls = [first.url, second.url] * 6
    with ThreadPoolExecutor(12) as pool:
        statuses = list(
            pool.map(
                lambda url: client.post(url + EMBEDDINGS, json=TEXT).status_code, urls
            )
        )
    assert set(statuses) == {200}
    space = gateway.double.spaces["qwen3-embedding-0.6b"]
    assert (space.starts, space.cut) == (1, 0)
    assert space.most <= 2


def test_a_storm_leaves_nothing_wrong(gateway: Any) -> None:
    """Customers come and go, some hang up, and the machines start and stop many times."""
    client = gateway.customer()
    double = gateway.double
    for space in double.spaces.values():
        space.takes = 0.1
    over = threading.Event()

    def visit(number: int) -> None:
        turn = 0
        while not over.is_set():
            turn += 1
            if (number + turn) % 3 == 0:
                with client.stream(
                    "POST", CHAT, json=said("count", stream=True)
                ) as answer:
                    next(answer.iter_lines(), None)
            else:
                client.post(EMBEDDINGS, json=TEXT)
            if turn % 5 == 0:
                # Long enough for a machine to stop.
                time.sleep(1.3)

    threads = [threading.Thread(target=visit, args=(number,)) for number in range(4)]
    for thread in threads:
        thread.start()
    time.sleep(8)
    over.set()
    for thread in threads:
        thread.join(30)
    for _ in range(400):
        if not any(space.look() != "PAUSED" for space in double.spaces.values()):
            break
        time.sleep(0.03)
    assert {space.stage for space in double.spaces.values()} == {"PAUSED"}
    assert {space.cut for space in double.spaces.values()} == {0}
    assert gateway.waiting() == 0
    assert all(usage.state != "reserved" for usage in gateway.usages())
