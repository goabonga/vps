# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The journey of a customer of Chevetre, in a real browser: from the page to the zip.

The double of Stripe takes the payment and sends its webhooks by itself. The emails are read
where the api of the tests writes them.
"""

import io
import os
import re
import shutil
import subprocess
import sys
import uuid
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from playwright.sync_api import Browser, Page, expect, sync_playwright

DEMO = Path(__file__).with_name("demo.py")
# To look at what the browser showed.
SCREENSHOTS = os.environ.get("SCREENSHOTS")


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


@pytest.fixture
def email() -> str:
    return f"{uuid.uuid4().hex[:12]}@customer.example"


@pytest.fixture(scope="module", autouse=True)
def catalogue(stack: Any) -> None:
    subprocess.run([sys.executable, str(DEMO), stack.api_url], check=True)


def look(page: Page, name: str) -> None:
    if SCREENSHOTS:
        page.screenshot(path=Path(SCREENSHOTS) / f"{name}.png", full_page=True)


def link_of(stack: Any, email: str) -> str:
    """The link of the last email of an address."""
    found: list[str] = []

    def came() -> bool:
        found[:] = re.findall(r"http\S+/#/sign-in/[\w-]+", stack.emails(email))
        return bool(found)

    assert stack.eventually(came), "no link came"
    return found[-1]


def sign_in(page: Page, stack: Any, email: str) -> str:
    page.get_by_label("Email address").fill(email)
    page.get_by_role("button", name="Send me a link").click()
    expect(page.get_by_role("heading", name="Check your email")).to_be_visible()
    link = link_of(stack, email)
    page.goto("about:blank")
    page.goto(link)
    page.get_by_role("button", name="Sign in").click()
    return link


def subscribe(page: Page, stack: Any, email: str, period: str = "year") -> str:
    """From the home page to the open subscription. Returns the link that signed in."""
    page.goto("/#/subscribe/" + period)
    link = sign_in(page, stack, email)
    expect(page.get_by_role("heading", name="Subscribe")).to_be_visible()
    page.get_by_label("as a consumer").check()
    page.get_by_label("I have read and accept").check()
    look(page, "order")
    page.get_by_role("button", name="Order with obligation to pay").click()
    page.get_by_role("button", name="Pay without money").click()
    done = page.get_by_role("heading", name="Your subscription is open")
    expect(done).to_be_visible(timeout=20_000)
    page.get_by_role("link", name="See your solutions").click()
    expect(page.get_by_role("heading", name="Subscription open")).to_be_visible()
    return link


def saved(page: Page, button: Any) -> bytes:
    with page.expect_download() as download:
        button.click()
    return Path(download.value.path()).read_bytes()


def test_a_customer_subscribes_downloads_and_leaves(
    page: Page, stack: Any, email: str
) -> None:
    page.goto("/")
    expect(page.get_by_role("heading", name="The catalogue")).to_be_visible()
    look(page, "home")
    link = subscribe(page, stack, email)
    assert "Keep this message" in stack.emails(email)

    # The first paid file asks for the agreement that ends the right to withdraw.
    mine = page.get_by_role("listitem").filter(has_text="k3s on one server")
    expect(page.get_by_role("link", name="Withdraw from contract here")).to_have_count(
        2
    )
    page.goto("/#/solution/k3s-single-node")
    page.get_by_role("button", name="Download 1.0.0").click()
    dialog = page.get_by_role("dialog")
    look(page, "delivery")
    dialog.get_by_label("I ask for the delivery now").check()
    content = saved(page, dialog.get_by_role("button", name="Deliver now"))
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        assert any(name.endswith("/MANIFEST.json") for name in package.namelist())
    look(page, "versions")

    page.goto("/#/account")
    expect(page.get_by_role("link", name="Withdraw from contract here")).to_have_count(
        1
    )
    mine.get_by_role("link", name="Documentation").click()
    expect(page.get_by_role("heading", name="First steps")).to_be_visible()
    expect(page.get_by_text("An example of documentation, for")).to_be_visible()
    look(page, "documentation")

    # What came out after the version of the customer is explained.
    page.goto("/#/account")
    expect(mine.get_by_text("New")).to_be_visible()
    expect(mine.get_by_text("Read the page “Update”")).to_be_visible()

    # A script follows the updates with a token.
    page.get_by_label("Name of the token").fill("ci")
    page.get_by_role("button", name="Create a token").click()
    token = page.get_by_label("Your token").inner_text().strip()
    look(page, "account")
    answer = httpx.get(
        f"{stack.api_url}/api/chevetre/updates/k3s-single-node?have=1.0.0",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert answer.json()["newer"]

    # Cancelling takes two clicks, and what was paid stays open.
    page.get_by_role("link", name="Cancel your contract").first.click()
    look(page, "cancellation")
    page.get_by_role("button", name="Notify the cancellation").click()
    expect(
        page.get_by_role("heading", name="Your contract is cancelled")
    ).to_be_visible()
    page.goto("/#/account")
    expect(page.get_by_role("heading", name="Subscription cancelled")).to_be_visible()

    # The end came: the files stay with the customer, the new ones do not.
    page.get_by_role("button", name="Card, invoices").click()
    page.get_by_role("button", name="Play the end").click()
    page.get_by_role("link", name="Back to the site").click()

    def ended() -> bool:
        page.reload()
        title = page.get_by_role("heading", level=2).first
        return title.inner_text() == "Subscription ended"

    assert stack.eventually(ended)
    expect(mine.get_by_role("link", name="Subscribe to download it")).to_be_visible()

    # The link of the email is worth nothing any more.
    page.get_by_role("button", name="Sign out", exact=True).click()
    expect(page.get_by_role("heading", name="The catalogue")).to_be_visible()
    page.goto(link)
    page.get_by_role("button", name="Sign in").click()
    expect(
        page.get_by_text("This link was already used, or has expired")
    ).to_be_visible()


def test_a_customer_withdraws_then_deletes_the_account(
    page: Page, stack: Any, email: str
) -> None:
    subscribe(page, stack, email, "month")

    page.get_by_role("link", name="Withdraw from contract here").first.click()
    look(page, "withdrawal")
    page.get_by_role("button", name="Confirm withdrawal").click()
    done = page.get_by_role("heading", name="Your withdrawal is recorded")
    expect(done).to_be_visible()

    page.goto("/#/account")
    page.get_by_role("button", name="Delete my account").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("To confirm").fill(email)
    dialog.get_by_role("button", name="Delete my account").click()
    expect(page.get_by_role("heading", name="The catalogue")).to_be_visible()
    page.goto("/#/account")
    expect(page.get_by_role("heading", name="Sign in")).to_be_visible()


def test_a_visitor_opens_the_free_solution_without_an_account(
    page: Page, stack: Any, tmp_path: Path
) -> None:
    page.goto("/")
    page.get_by_role("link", name="Open the free solution").click()
    expect(page.get_by_role("heading", name="Hardened Ubuntu server")).to_be_visible()
    look(page, "solution")
    content = saved(page, page.get_by_role("link", name="Download 1.0.0"))
    (tmp_path / "ubuntu-server-1.0.0.zip").write_bytes(content)

    # The commands of the page are enough to check who made it.
    page.get_by_text("Contents and verification of the zip").click()
    script = page.get_by_label("Check version 1.0.0").inner_text()
    checked = subprocess.run(
        ["sh", "-c", script], cwd=tmp_path, capture_output=True, text=True, check=False
    )
    assert checked.stdout.startswith('Good "chevetre" signature'), checked.stderr

    page.get_by_role("link", name="Installation").click()
    expect(page.get_by_role("heading", name="What if I am locked out")).to_be_visible()

    # The one of a paid solution is not.
    page.goto("/#/solution/k3s-single-node/1.0.0/first-steps")
    expect(page.get_by_text("for subscribers")).to_be_visible()
