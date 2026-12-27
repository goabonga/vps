# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""Integration tests: the api, the page, the web app and the worker, together."""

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


def test_the_page_shows_the_sheet_of_the_api(
    stack: Any, public_path: str, tmp_path: Path
) -> None:
    page = stack.shown(tmp_path, public_path)

    assert "Leek quiche" in page
    assert "cereals containing gluten (wheat), eggs, milk" in page


def test_the_page_sends_to_the_staff_when_the_api_is_away(
    stack: Any, public_path: str, without_api: None, tmp_path: Path
) -> None:
    page = stack.shown(tmp_path, public_path)

    assert "Ask the staff for the printed sheet" in page
    assert "Leek quiche" not in page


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
