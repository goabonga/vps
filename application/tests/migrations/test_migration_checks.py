# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Tests of migration_checks.py: migrations that it must refuse, and others that it must accept."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import alembic.command
import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from migration_checks import check_migrations
from sqlalchemy.exc import SQLAlchemyError

START = """
revision = "one"
down_revision = None
from alembic import op

def upgrade():
    op.execute("CREATE TABLE link (id int PRIMARY KEY, title text NOT NULL, size int DEFAULT 0)")
    op.execute("CREATE UNIQUE INDEX ix_link_title ON link (title)")

loses = ["table link"]

def downgrade():
    op.execute("DROP TABLE link")
"""
NEXT = """
revision = "two"
down_revision = "one"
from alembic import op

{said}

def upgrade():
    op.execute({up!r})

def downgrade():
    {down}
"""
Check = Callable[..., None]


@pytest.fixture
def check(postgresql: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Check:
    """Checks a migration that comes after the first one."""

    def run(url: str, command: str, revision: str) -> tuple[bool, str]:
        monkeypatch.setenv("DATABASE_URL", url)
        try:
            getattr(alembic.command, command)(Config(ini), revision)
        except (NotImplementedError, SQLAlchemyError) as error:
            return False, str(error)
        finally:
            # Alembic ends with its process, which closes its connection: this one goes on.
            postgresql.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
                " WHERE usename = 'vps'"
            )
        return True, ""

    ini = tmp_path / "alembic.ini"
    versions = tmp_path / "versions"

    def start(
        up: str, down: str, said: str = "", rows: str = "", raises: bool = False
    ) -> None:
        versions.mkdir()
        ini.write_text(
            "[alembic]\nscript_location = vps_bdd:migrations\n"
            f"path_separator = os\nversion_locations = {versions}\n"
        )
        (versions / "one.py").write_text(START)
        down = "raise NotImplementedError" if raises else f"op.execute({down!r})"
        (versions / "two.py").write_text(NEXT.format(up=up, down=down, said=said))
        (tmp_path / "one.sql").write_text(
            "INSERT INTO link (id, title) VALUES (1, 'a'), (2, 'b')"
        )
        (tmp_path / "two.sql").write_text(rows or "SELECT 1")
        check_migrations(
            ScriptDirectory.from_config(Config(ini)),
            postgresql.create(),
            run,
            lambda url: str(postgresql.create(template=url.rpartition("/")[2])),
            tmp_path,
        )

    return start


@pytest.mark.parametrize(
    ("up", "down", "options"),
    [
        (
            "ALTER TABLE link ADD COLUMN note text",
            "ALTER TABLE link DROP COLUMN note",
            {"said": 'loses = ["column link.note"]'},
        ),
        (
            "ALTER TABLE link ADD COLUMN kind text NOT NULL DEFAULT 'web'",
            "ALTER TABLE link DROP COLUMN kind",
            {"said": 'loses = ["column link.kind"]'},
        ),
        (
            "CREATE TABLE page (id int PRIMARY KEY, link_id int NOT NULL REFERENCES link);"
            " CREATE INDEX ix_page_link_id ON page (link_id)",
            "DROP TABLE page",
            {
                "said": 'loses = ["table page"]',
                "rows": "INSERT INTO page VALUES (1, 1)",
            },
        ),
        (
            "ALTER TABLE link DROP COLUMN size",
            "ALTER TABLE link ADD COLUMN size int DEFAULT 0",
            {"said": 'breaks = {"remove column link.size": "nothing reads it"}'},
        ),
        (
            "DROP TABLE link",
            "",
            {
                "said": 'breaks = {"remove table link": "nothing reads it"}\n'
                'irreversible = "its rows are gone"',
                "raises": True,
            },
        ),
    ],
    ids=["column", "default", "table", "said", "irreversible"],
)
def test_accepts(check: Check, up: str, down: str, options: dict[str, Any]) -> None:
    check(up, down, **options)


@pytest.mark.parametrize(
    ("up", "found"),
    [
        ("ALTER TABLE link DROP COLUMN size", "remove column link.size"),
        (
            "ALTER TABLE link RENAME COLUMN title TO name",
            "remove column link.title",
        ),
        ("ALTER TABLE link RENAME TO links", "remove table link"),
        # Hidden from who only reads the statements.
        (
            "DO $$ BEGIN EXECUTE 'DROP ' || 'TABLE link'; END $$",
            "remove table link",
        ),
        (
            "ALTER TABLE link ALTER COLUMN size TYPE smallint",
            "change column link.size",
        ),
        (
            "ALTER TABLE link ALTER COLUMN size SET NOT NULL",
            "change column link.size",
        ),
        ("ALTER TABLE link ALTER COLUMN size DROP DEFAULT", "change column link.size"),
        (
            "ALTER TABLE link ADD COLUMN at timestamptz DEFAULT clock_timestamp()",
            "write the rows of table link",
        ),
        ("UPDATE link SET size = 1", "write the rows of table link"),
        ("DROP INDEX ix_link_title", "remove index link.ix_link_title"),
        ("CREATE INDEX slow ON link (size)", "add index link.slow"),
        (
            "ALTER TABLE link ADD CONSTRAINT short CHECK (length(title) < 9)",
            "add constraint link.short",
        ),
        ("ALTER TABLE link ENABLE ROW LEVEL SECURITY", "change table link"),
    ],
)
def test_refuses_what_the_previous_release_may_not_live_with(
    check: Check, up: str, found: str
) -> None:
    with pytest.raises(AssertionError, match=found):
        check(up, "SELECT 1")


@pytest.mark.parametrize(
    ("up", "down", "options", "message"),
    [
        (
            "CREATE TABLE page (id int)",
            "SELECT 1",
            {"rows": "INSERT INTO page VALUES (1)"},
            "does not bring the tables back",
        ),
        (
            "CREATE TABLE page (id int)",
            "DROP TABLE page",
            {},
            "write rows for",
        ),
        (
            "CREATE TABLE page (id int)",
            "DROP TABLE page",
            {"rows": "INSERT INTO page VALUES (1)"},
            "say it in `loses`",
        ),
        (
            "ALTER TABLE link ADD COLUMN note text",
            "ALTER TABLE link DROP COLUMN note; DELETE FROM link",
            {"said": 'loses = ["column link.note"]'},
            "does not bring the rows back",
        ),
        (
            "CREATE TABLE page (id int)",
            "DROP TABLE page",
            {
                "said": 'irreversible = "why"',
                "rows": "INSERT INTO page VALUES (1)",
            },
            "must raise",
        ),
        (
            "SELECT 1",
            "SELECT 1",
            {"said": 'breaks = {"remove table link": "an old reason"}'},
            "Not found: .'remove table link'",
        ),
        (
            "DROP INDEX ix_link_title",
            "CREATE UNIQUE INDEX ix_link_title ON link (title)",
            {"said": 'breaks = {"remove index link.ix_link_title": " "}'},
            "say why",
        ),
    ],
    ids=["down", "rows", "loses", "deletes", "irreversible", "unused", "reason"],
)
def test_refuses_a_way_back_that_is_not_one(
    check: Check, up: str, down: str, options: dict[str, Any], message: str
) -> None:
    with pytest.raises(AssertionError, match=message):
        check(up, down, **options)
