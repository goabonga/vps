# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of what the worker reads from the projects. Nothing leaves this machine."""

import json
import re
from email.message import Message
from io import BytesIO
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPSHandler, OpenerDirector, Request
from urllib.response import addinfourl

import pytest

from vps_escales.rules import catalogue
from vps_escales.versions import Version
from vps_run import releases
from vps_run.app import SCHEDULE, create_app
from vps_run.releases import Answer, FeedError

FED = [app for app in catalogue().values() if app.feed]


def github(*names: str, prerelease: bool = False) -> list[dict[str, Any]]:
    return [{"tag_name": name, "prerelease": prerelease} for name in names]


def versions(application: str, content: Any) -> list[str]:
    return [str(v) for v in releases.read(catalogue()[application], content)]


@pytest.mark.parametrize("app", FED, ids=lambda app: app.id)
def test_every_address_is_on_the_list(app: Any) -> None:
    parts = urlsplit(releases.address(app.feed))

    assert parts.scheme == "https"
    assert parts.netloc in releases.HOSTS


def test_the_network_policy_of_the_chart_has_the_same_hosts() -> None:
    chart = Path(__file__).parents[2] / "charts/vps-run/values.yaml"

    assert set(re.findall(r"matchName: (\S+)", chart.read_text())) == releases.HOSTS


def test_each_source_has_its_own_words() -> None:
    assert versions("immich", github("v4.0.1", "v3.4.3")) == ["4.0.1", "3.4.3"]
    assert versions("authentik", github("version/2026.11.1")) == ["2026.11.1"]
    tags = [{"name": "v19.7.0-ee"}, {"name": "v19.7.0-rc42-ee"}, {"name": "v19.7.0"}]
    assert versions("gitlab", tags) == ["19.7.0"]
    lines = [{"major": "9.6", "latestMinor": "24"}, {"major": "18", "latestMinor": "7"}]
    assert versions("postgresql", lines) == ["18.7"]
    mongodb = [
        {"version": "9.0.9", "production_release": True},
        {"version": "9.1.0-rc0", "production_release": False},
        {"version": "4.4.32", "production_release": True},
    ]
    assert versions("mongodb", {"versions": mongodb}) == ["9.0.9"]


def test_a_release_candidate_is_not_a_release() -> None:
    content = [*github("v4.1.0"), *github("v4.2.0", prerelease=True)]
    content += github("v4.2.0-rc.1", "not-a-version")

    assert versions("immich", content) == ["4.1.0"]


@pytest.mark.parametrize(
    "content",
    [[], {}, "hello", None, [{"name": "v4.0.1"}], {"message": "rate limited"}, [None]],
)
def test_an_answer_that_is_not_understood_is_an_error(content: Any) -> None:
    with pytest.raises(FeedError):
        versions("immich", content)


def test_what_did_not_change_is_not_read() -> None:
    asked = []

    def ask(url: str, etag: str | None) -> Answer:
        asked.append((url, etag))
        return Answer(None, etag)

    assert releases.look(catalogue()["immich"], "abc", ask) == (None, "abc")
    assert asked == [
        ("https://api.github.com/repos/immich-app/immich/releases?per_page=30", "abc")
    ]


@pytest.mark.parametrize(
    "url",
    [
        "http://api.github.com/",
        "https://api.github.com.evil.test/",
        "https://user@api.github.com/",
        "https://api.github.com:8443/",
        "https://169.254.169.254/latest",
        "file:///etc/passwd",
    ],
)
def test_another_address_is_never_called(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(OpenerDirector, "open", lambda *_, **__: pytest.fail("called"))
    with pytest.raises(FeedError, match="not on the list"):
        releases.fetch(url, None)


class Server:
    """Answers instead of the network, below the redirections and the errors."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.requests: list[Request] = []
        self.code = 200
        self.body = b"[]"
        self.headers = Message()
        monkeypatch.setattr(HTTPSHandler, "https_open", lambda _, r: self.answer(r))

    def answer(self, request: Request) -> Any:
        self.requests.append(request)
        response = addinfourl(
            BytesIO(self.body), self.headers, request.full_url, self.code
        )
        response.msg = "message"  # type: ignore[attr-defined]
        return response


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    for name in ("https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(name, raising=False)
    return Server(monkeypatch)


GITHUB = "https://api.github.com/"


def test_the_etag_is_sent_and_kept(server: Server) -> None:
    server.body = json.dumps(github("v4.0.1")).encode()
    server.headers["ETag"] = 'W/"two"'

    answer = releases.fetch(GITHUB, 'W/"one"')

    assert answer == Answer(github("v4.0.1"), 'W/"two"')
    assert server.requests[0].get_header("If-none-match") == 'W/"one"'
    server.code = 304
    assert releases.fetch(GITHUB, 'W/"two"') == Answer(None, 'W/"two"')


def test_a_redirection_is_not_followed(server: Server) -> None:
    server.code = 302
    server.headers["Location"] = "https://evil.test/"

    with pytest.raises(FeedError, match="answers 302"):
        releases.fetch(GITHUB, None)
    assert len(server.requests) == 1


@pytest.mark.parametrize("code", [403, 404, 429, 500])
def test_a_refusal_is_an_error(server: Server, code: int) -> None:
    server.code = code

    with pytest.raises(FeedError, match=str(code)) as caught:
        releases.fetch(GITHUB, None)
    assert isinstance(caught.value.__cause__, HTTPError)


def test_an_answer_that_is_too_large_is_refused(
    server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(releases, "LIMIT", 10)
    server.body = b"[" + b" " * 100 + b"]"

    with pytest.raises(FeedError, match="more than"):
        releases.fetch(GITHUB, None)


def test_what_is_not_json_is_an_error(server: Server) -> None:
    server.body = b"<html>"

    with pytest.raises(FeedError, match="does not answer"):
        releases.fetch(GITHUB, None)


def test_a_dead_network_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise URLError("no route")

    monkeypatch.setattr(OpenerDirector, "open", refuse)
    with pytest.raises(FeedError, match="no route"):
        releases.fetch(GITHUB, None)


def test_the_schedule_names_tasks_that_exist() -> None:
    app = create_app({})
    app.loader.import_default_modules()

    assert {entry["task"] for entry in SCHEDULE.values()} <= set(app.tasks)


def test_a_version_from_before_the_rules_is_left_out() -> None:
    assert versions("nextcloud", github("v35.0.4", "v20.0.1")) == ["35.0.4"]
    assert Version.parse("26") == catalogue()["nextcloud"].documented_from
