# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what the emails say, in their two versions."""

import re
import secrets
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path

import pytest

from vps_auth import emails, texts
from vps_auth.emails import Email
from vps_auth.mail import compose
from vps_auth.settings import Settings
from vps_auth.vault import Vault

APPLICATION = Path(__file__).resolve().parents[3]
SITE = "https://auth.test"
LINK = f"{SITE}/link?token=a-secret-of-the-tests"
HOSTILE = '<img src=x onerror="alert(1)">{{ 7*7 }}{% raw %}'
WHAT = "A browser that was not used before signed in: Firefox on Linux, 192.0.2.1."

EMAILS: dict[str, Callable[[Settings], Email]] = {
    "sign_up": lambda settings: texts.sign_up(settings, LINK),
    "known_address": texts.known_address,
    "left_address": lambda settings: texts.left_address(settings, 3),
    "recovery": lambda settings: texts.recovery(settings, LINK, 3),
    "new_address": lambda settings: texts.new_address(settings, LINK),
    "taken_address": texts.taken_address,
    "removed_address": lambda settings: texts.removed_address(
        settings, "24 December 2026 at 10:05 UTC"
    ),
    "closed_address": lambda settings: texts.closed_address(
        settings, "24 December 2026 at 10:05 UTC"
    ),
    "closed_address removed": lambda settings: texts.closed_address(
        settings, "24 December 2026 at 10:05 UTC", removed=True
    ),
    "closed_address by an administrator": lambda settings: texts.closed_address(
        settings, "24 December 2026 at 10:05 UTC", administrator=True
    ),
    "waiting_address": lambda settings: texts.waiting_address(
        settings, "27 December 2026 at 10:05 UTC"
    ),
    "notice waits": lambda settings: texts.notice(
        settings, WHAT, "24 December 2026 at 10:05 UTC", 3, waits=True
    ),
    "notice": lambda settings: texts.notice(
        settings, WHAT, "24 December 2026 at 10:05 UTC", 3
    ),
    "attacked": lambda settings: texts.attacked(
        settings, "24 December 2026 at 10:05 UTC", known=False
    ),
    "attacked known": lambda settings: texts.attacked(
        settings, "24 December 2026 at 10:05 UTC", known=True
    ),
    "administration": lambda settings: texts.administration(
        settings,
        "The application Links (links) was added.",
        "boss@mail.test",
        "24 December 2026 at 10:05 UTC",
        "192.0.2.7",
    ),
    "invitation": lambda settings: texts.invitation(settings, LINK),
    "deleted": texts.deleted,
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


def make_settings(product: str, issuer: str = SITE) -> Settings:
    vault = Vault([secrets.token_bytes(32)])
    return Settings(issuer=issuer, vault=vault, clients={}, product_name=product)


@pytest.fixture
def settings() -> Settings:
    return make_settings("Accounts é")


def test_every_template_is_tested() -> None:
    folder = Path(emails.__file__).parent

    assert {path.stem for path in folder.glob("*.mjml")} == {
        name.split()[0] for name in EMAILS
    }
    assert {path.stem for path in folder.glob("*.txt")} == {
        name.split()[0] for name in EMAILS
    }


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
        assert "Accounts é" in said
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
    settings = make_settings(HOSTILE, f'{SITE}/"><b>')
    email = EMAILS[name](settings)
    page = Page(email.html)

    assert HOSTILE in email.text and HOSTILE in page.text
    assert "<img" not in email.html and "<b>" not in email.html
    assert "49" not in page.text


def test_a_subject_with_two_lines_is_refused() -> None:
    settings = make_settings("Us\r\nBcc: other@mail.test")
    email = texts.sign_up(settings, LINK)

    with pytest.raises(ValueError, match="linefeed"):
        compose("a@auth.test", "b@mail.test", *email, "name", datetime.now(UTC))


def test_a_sentence_about_an_account_stays_text(settings: Settings) -> None:
    """The name of a browser is given by whoever signs in."""
    email = texts.notice(settings, HOSTILE, "now", 3)
    assert HOSTILE in Page(email.html).text
    assert "<img" not in email.html
