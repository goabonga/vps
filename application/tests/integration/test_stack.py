# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Integration tests: the api, the page, the web app and the worker, together."""

import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from vps_bdd.engine import create_engine, create_sessions
from vps_run.app import create_app
from vps_run.tasks import VERSION

ALEMBIC = Path(__file__).resolve().parents[2] / "bdd" / "alembic.ini"


def shown(page: str, name: str) -> str | None:
    found = re.search(rf'data-testid="{name}">([^<]*)<', page)
    return found and found[1]


def test_the_page_shows_what_the_api_answers(
    stack: Any, versions: dict[str, str], tmp_path: Path
) -> None:
    page = stack.shown(tmp_path)

    assert shown(page, "api-health") == "healthy"
    assert shown(page, "api-version") == versions["api"]
    assert shown(page, "web-version") == versions["web"]
    assert shown(page, "ssr-version") == versions["ssr"]


@pytest.mark.usefixtures("without_api")
def test_the_page_says_that_the_api_is_away(stack: Any, tmp_path: Path) -> None:
    page = stack.shown(tmp_path)

    assert shown(page, "api-health") == "unavailable"
    assert shown(page, "api-version") == "unknown"


def test_the_page_may_only_call_the_api(stack: Any) -> None:
    policy = httpx.get(stack.page_url).headers["content-security-policy"]

    assert f"connect-src 'self' {stack.api_url}" in policy.split("; ")
    assert "default-src 'self'" in policy.split("; ")


@pytest.mark.parametrize(
    ("origin", "allowed"),
    [("http://127.0.0.1:8001", True), ("https://other.example", False)],
)
def test_the_api_only_accepts_the_page(stack: Any, origin: str, allowed: bool) -> None:
    url = f"{stack.api_url}/api/version"
    response = httpx.get(url, headers={"Origin": origin})

    given = response.headers.get("access-control-allow-origin")
    assert given == (origin if allowed else None)


def test_the_api_has_its_database(stack: Any) -> None:
    response = httpx.get(f"{stack.api_url}/api/ready")

    assert response.status_code == 200, response.text


def test_the_migrations_are_done(stack: Any) -> None:
    head = ScriptDirectory.from_config(Config(ALEMBIC)).get_current_head()
    sessions = create_sessions(create_engine({"DATABASE_URL": stack.database_url}))

    with sessions() as session:
        done = session.scalars(text("SELECT version_num FROM alembic_version")).all()

    assert done == [head]


def test_a_task_of_the_queue_is_done(stack: Any, versions: dict[str, str]) -> None:
    client = create_app({"REDIS_URL": stack.redis_url})

    answer = client.send_task(VERSION).get(timeout=30)

    assert answer == {"name": "vps-run", "version": versions["run"]}


def test_a_summary_is_kept_opened_and_deleted(stack: Any) -> None:
    api = f"{stack.api_url}/api/decalage"
    grid = httpx.get(f"{api}/reference").json()["grid"]
    power = next(one for one in grid["powers"] if one["kva"] == 6)
    month = {
        "month": "2026-01",
        "slots": 1488,
        "estimated": 0,
        "peak": 300_000,
        "off": 100_000,
        "tempo": [200_000, 80_000, 80_000, 15_000, 20_000, 5_000],
    }
    summary = {
        "version": 1,
        "grid": grid["applies_from"],
        "kva": 6,
        "off_peak": {
            "winter": [{"from": 1320, "to": 360}],
            "summer": [{"from": 1320, "to": 360}],
        },
        "prices": {option: power[option] for option in ("base", "dual", "tempo")},
        "edited": False,
        "habits": [],
        "before": [month],
        "after": [month],
    }

    kept = httpx.post(f"{api}/summaries", json=summary)
    assert kept.status_code == 201, kept.text
    key = {"Authorization": f"Bearer {kept.json()['secret']}"}

    assert httpx.get(f"{api}/summary", headers=key).json()["content"] == summary
    assert httpx.delete(f"{api}/summary", headers=key).status_code == 204
    assert httpx.get(f"{api}/summary", headers=key).status_code == 404
