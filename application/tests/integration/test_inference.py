# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The journey of a customer of the inference, in a real browser: from the catalogue to a program.

The doubles of Stripe and of Hugging Face answer. Nothing is paid and no model computes.
"""

import os
import re
import shutil
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright

HUB = os.environ.get("HUB_URL", "http://127.0.0.1:8003")
ADMIN = {"Authorization": "Bearer hf_test_admin"}


@pytest.fixture(scope="module")
def browser(stack: Any) -> Iterator[Browser]:
    path = next(filter(None, map(shutil.which, stack.browsers)), None)
    assert path, f"one of {', '.join(stack.browsers)} is needed"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=path)
        yield browser
        browser.close()


@pytest.fixture
def page(browser: Browser, stack: Any) -> Iterator[Page]:
    context = browser.new_context(
        base_url=stack.page_url, locale="en-GB", viewport={"width": 1280, "height": 900}
    )
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    yield page
    context.close()
    assert errors == []


def link_of(stack: Any, email: str) -> str:
    """The link of the email that an address received."""
    found: list[str] = []

    def came() -> bool:
        found[:] = re.findall(r"http\S+/#/sign-in/[\w-]+", stack.emails(email))
        return bool(found)

    assert stack.eventually(came), "no link came"
    return found[-1]


def test_a_customer_subscribes_and_calls_a_model(page: Page, stack: Any) -> None:
    email = f"{uuid.uuid4().hex[:12]}@customer.example"
    page.goto("/#/subscribe/starter")
    page.get_by_label("Email address").fill(email)
    page.get_by_role("button", name="Send me a link").click()
    expect(page.get_by_role("heading", name="Check your email")).to_be_visible()
    page.goto("about:blank")
    page.goto(link_of(stack, email))
    page.get_by_role("button", name="Sign in").click()

    page.get_by_label("as a consumer").check()
    page.get_by_label("I have read and accept").check()
    page.get_by_role("button", name="Order with obligation to pay").click()
    page.get_by_role("button", name="Pay without money").click()
    done = page.get_by_role("heading", name="Your subscription is open")
    expect(done).to_be_visible(timeout=20_000)
    page.get_by_role("link", name="Start the service").click()
    page.get_by_label("I ask for the service to start now").check()
    page.get_by_role("button", name="Start now").click()
    expect(page.get_by_text("0 of 100 credits")).to_be_visible()

    page.get_by_label("Name of the key").fill("shop")
    page.get_by_role("button", name="Create a key").click()
    secret = page.get_by_label("Your key", exact=True).inner_text()

    # The machine sleeps, or almost: the page waits for it.
    page.get_by_role("link", name="Models", exact=True).click()
    page.get_by_label("Search").fill("qwen3-1.7b")
    page.get_by_role("list").get_by_role("link", name=re.compile("Qwen3 1.7B")).click()
    page.get_by_label("Your message").fill("count")
    page.get_by_role("button", name="Send").click()
    expect(page.get_by_text("0 1 2 3")).to_be_visible(timeout=90_000)
    page.goto("/#/models/z-image-turbo")
    page.get_by_label("What to draw").fill("a lighthouse")
    page.get_by_role("button", name="Send").click()
    drawn = page.get_by_role("img", name="What the model drew")
    expect(drawn).to_be_visible(timeout=90_000)
    assert drawn.evaluate("(picture) => picture.naturalWidth") == 256

    program = httpx.Client(
        base_url=f"{stack.api_url}/api/v1",
        headers={"Authorization": f"Bearer {secret}"},
        timeout=90,
    )
    message = {"role": "user", "content": "count"}
    asked = {"model": "qwen3-1.7b", "messages": [message], "stream": True}
    answer = program.post("/chat/completions", json=asked)
    assert answer.text.rstrip().endswith("data: [DONE]"), answer.text

    page.get_by_role("link", name="My account").click()
    page.get_by_role("button", name="Revoke shop").click()
    expect(page.get_by_text("Revoked")).to_be_visible()
    text = {"model": "qwen3-embedding-0.6b", "input": "a flat"}
    assert program.post("/embeddings", json=text).status_code == 401


def test_a_machine_that_somebody_starts_by_hand_is_paused(stack: Any) -> None:
    """By the api, or by the watchdog: nobody uses it."""
    space = f"{HUB}/api/spaces/example/whisper-base"
    httpx.post(f"{space}/restart", headers=ADMIN).raise_for_status()

    def paused() -> bool:
        runtime = httpx.get(f"{space}/runtime", headers=ADMIN).json()
        return bool(runtime["stage"] == "PAUSED")

    assert stack.eventually(paused, 150)
