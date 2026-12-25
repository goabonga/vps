# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what the emails say, in their two versions."""

import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest

from vps_api.chevetre import emails, texts
from vps_api.chevetre.emails import Email
from vps_api.chevetre.mail import compose
from vps_api.chevetre.settings import Settings, Wording
from vps_api.inference import texts as ours
from vps_bdd.models.chevetre import Order, Subscription

APPLICATION = Path(__file__).resolve().parents[3]
SITE = "https://shop.example"
LINK = f"{SITE}/#/sign-in/a-secret-of-the-tests"
HOSTILE = '<img src=x onerror="alert(1)">{{ 7*7 }}{% raw %}'

MOMENT = datetime(2026, 12, 24, 17, 5, tzinfo=UTC)
ORDER = Order(
    id="order-12",
    amount=2990,
    currency="eur",
    period="month",
    terms_version="2026-12",
    created_at=MOMENT,
)
SUBSCRIPTION = Subscription(id="sub_12", price_id="")
ACCOUNT = f"{SITE}/#/account"

EMAILS: dict[str, Callable[[Settings], Email]] = {
    "sign_in": lambda settings: texts.sign_in(settings, LINK),
    "welcome": lambda settings: texts.welcome(settings, ORDER, ACCOUNT),
    "delivered": lambda settings: texts.delivered(settings, ORDER, MOMENT, ACCOUNT),
    "unpaid": lambda settings: texts.unpaid(settings, MOMENT, ACCOUNT),
    "renewal": lambda settings: texts.renewal(settings, SUBSCRIPTION, MOMENT),
    "cancelled": lambda settings: texts.cancelled(settings, MOMENT, MOMENT, ACCOUNT),
    "withdrawn": lambda settings: texts.withdrawn(settings, ORDER, MOMENT, ACCOUNT),
    "to_refund": lambda settings: texts.to_refund(
        settings, ORDER, SUBSCRIPTION, MOMENT, False
    ),
    "blocked": lambda settings: texts.blocked(settings, SUBSCRIPTION),
    "suspended": lambda settings: ours.suspended(settings, "minors", MOMENT),
    "to_review": lambda settings: ours.report_to_review(settings),
}


class Page(HTMLParser):
    """What a reader shows of an HTML, and the addresses that it holds."""

    def __init__(self, html: str) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.shown: list[str] = []
        self.hidden = ""
        self.feed(html)
        self.close()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))
        if tag in ("head", "style"):
            self.hidden = self.hidden or tag

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden:
            self.hidden = ""

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.shown.append(data)

    @property
    def text(self) -> str:
        return " ".join(" ".join(self.shown).split())

    def values(self, name: str) -> set[str]:
        return {
            attributes[name] or "" for _, attributes in self.tags if name in attributes
        }


def facts(text: str) -> set[str]:
    """The links, codes, dates, times and amounts: each word with a digit, each month."""
    links = set(re.findall(r"https?://[^\s<>]+", text))
    for link in links:
        text = text.replace(link, " ")
    months = r"\d+ (?:January|February|March|April|May|June|July|August|September|October|November|December) \d{4}"
    numbers = re.findall(rf"{months}|[^\s(]*\d[^\s)]*", text)
    return {found.rstrip(".,:") for found in (*links, *numbers)}


@pytest.fixture
def settings() -> Settings:
    return Settings(page_url=SITE, wording=Wording())


def test_every_template_is_tested() -> None:
    folder = Path(emails.__file__).parent

    assert {path.stem for path in folder.glob("*.mjml")} == set(EMAILS)
    assert {path.stem for path in folder.glob("*.txt")} == set(EMAILS)


def test_the_html_is_the_one_of_the_sources() -> None:
    command = [sys.executable, "emails.py", "--check"]
    done = subprocess.run(command, cwd=APPLICATION, capture_output=True, text=True)

    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("name", EMAILS)
def test_both_versions_say_the_same(name: str, settings: Settings) -> None:
    subject, text, html = EMAILS[name](settings)
    page = Page(html)

    assert facts(text) == facts(page.text)
    for said in (text, page.text):
        assert "You receive this email because" in said
        assert "Chevêtre" in said
        assert "<" not in said and "{" not in said
    assert subject in page.text and "\n" not in subject


@pytest.mark.parametrize("name", EMAILS)
def test_the_html_only_links_to_our_address(name: str, settings: Settings) -> None:
    email = EMAILS[name](settings)
    page = Page(email.html)

    assert all(link.startswith(f"{SITE}/") for link in page.values("href"))
    # The address of each link is also written, for who does not trust a button.
    assert all(link in page.text for link in page.values("href"))
    forbidden = {"img", "script", "link", "iframe", "form", "object", "video"}
    assert not forbidden & {tag for tag, _ in page.tags}
    assert not page.values("src") | page.values("background")
    assert not re.search(r"url\(|@import|src=", email.html)


@pytest.mark.parametrize("name", EMAILS)
def test_the_html_is_readable_everywhere(name: str, settings: Settings) -> None:
    email = EMAILS[name](settings)
    page = Page(email.html)

    assert ("html", "en") in {(tag, attrs.get("lang")) for tag, attrs in page.tags}
    assert f"<title>{email.subject}</title>" in email.html
    # The first words that a list of emails shows.
    assert page.shown[0].strip() and page.shown[0] != email.subject
    tables = [attributes for tag, attributes in page.tags if tag == "table"]
    assert all(table.get("role") == "presentation" for table in tables)
    assert set(re.findall(r"max-width:(\d+)px", email.html)) <= {"0", "600"}
    assert "prefers-color-scheme: dark" in email.html
    # Gmail cuts the longer ones.
    assert len(email.html.encode()) < 100_000


@pytest.mark.parametrize("name", EMAILS)
def test_a_value_stays_text(name: str) -> None:
    settings = Settings(page_url=f'{SITE}/"><b>', wording=Wording(brand=HOSTILE))
    email = EMAILS[name](settings)
    page = Page(email.html)

    assert HOSTILE in email.text and HOSTILE in page.text
    assert "<img" not in email.html and "<b>" not in email.html
    assert "49" not in page.text


def test_a_subject_with_two_lines_is_refused() -> None:
    settings = Settings(wording=Wording(brand="Shop\r\nBcc: other@customer.example"))
    email = texts.sign_in(settings, LINK)

    with pytest.raises(ValueError, match="linefeed"):
        compose("shop@shop.example", "you@customer.example", *email)
