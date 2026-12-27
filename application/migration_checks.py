# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What each migration changes, on a real PostgreSQL, for the tests of a service.

The checks look at the catalog of the database before and after, not at the source of the
migration: they see what any SQL did. A migration names what they find in variables of its own:

breaks        what the previous release of the services, which still runs, may not live with, and
              why it is safe: {"remove column link.title": "the api stopped reading it in 0.4.0"}.
loses         what its downgrade removes with its data: ["column link.note"]. Nothing is asked of
              the first migration, whose downgrade leaves no table.
irreversible  why it has no downgrade. Its downgrade() then raises.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from alembic.script import Script, ScriptDirectory
from sqlalchemy import Connection, text

from vps_bdd.engine import create_engine

# Runs Alembic on the database of this URL: whether it succeeded, and its output.
Run = Callable[..., tuple[bool, str]]
# Copies the database of this URL, that nothing uses, and gives the URL of the copy.
Copy = Callable[[str], str]

# One line for each thing that the services may rely on: its name, the table that it belongs to,
# whether adding it to a table that is already used goes unnoticed, and what describes it.
CATALOG = """
WITH relation AS (
  SELECT c.*, c.oid::regclass::text AS name FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
    AND c.relname <> 'alembic_version'
), described AS (
  SELECT * FROM relation WHERE relkind IN ('r', 'p', 'f')
)
SELECT 'table ' || name, '', false,
  concat_ws(' ', relkind, relpersistence, relrowsecurity, relacl) FROM described
UNION ALL
SELECT 'view ' || name, '', false, concat_ws(' ', relkind, relacl, pg_get_viewdef(oid))
  FROM relation WHERE relkind IN ('v', 'm')
UNION ALL
SELECT 'sequence ' || name, '', false, format_type(s.seqtypid, NULL)
  FROM relation JOIN pg_sequence s ON s.seqrelid = oid
  WHERE NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass
    AND d.objid = oid AND d.deptype IN ('a', 'i'))
UNION ALL
SELECT 'column ' || name || '.' || quote_ident(a.attname), 'table ' || name,
  NOT a.attnotnull OR a.atthasdef OR a.attidentity <> '',
  concat_ws('|', format_type(a.atttypid, a.atttypmod), nullif(a.attcollation, 0)::regcollation,
    CASE WHEN a.attnotnull THEN 'not null' END, a.attidentity, a.attgenerated,
    pg_get_expr(d.adbin, d.adrelid))
  FROM described r JOIN pg_attribute a ON a.attrelid = r.oid AND a.attnum > 0 AND NOT a.attisdropped
  LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
UNION ALL
SELECT 'constraint ' || name || '.' || quote_ident(k.conname), 'table ' || name, false,
  pg_get_constraintdef(k.oid)
  FROM described r JOIN pg_constraint k ON k.conrelid = r.oid AND k.contype <> 'n'
UNION ALL
SELECT 'index ' || name || '.' || quote_ident(x.relname), 'table ' || name, false,
  pg_get_indexdef(i.indexrelid) || i.indisvalid
  FROM described r JOIN pg_index i ON i.indrelid = r.oid JOIN pg_class x ON x.oid = i.indexrelid
  WHERE NOT EXISTS (SELECT FROM pg_constraint k WHERE k.conindid = i.indexrelid
    AND k.contype IN ('p', 'u', 'x'))
UNION ALL
SELECT 'trigger ' || name || '.' || quote_ident(t.tgname), 'table ' || name, false,
  t.tgenabled::text || pg_get_triggerdef(t.oid)
  FROM described r JOIN pg_trigger t ON t.tgrelid = r.oid AND NOT t.tgisinternal
UNION ALL
SELECT 'type ' || t.oid::regtype, '', false, concat_ws(' ', nullif(t.typbasetype, 0)::regtype,
  (SELECT string_agg(e.enumlabel, ', ' ORDER BY e.enumsortorder) FROM pg_enum e WHERE e.enumtypid = t.oid))
  FROM pg_type t JOIN pg_namespace n ON n.oid = t.typnamespace
  WHERE t.typtype IN ('e', 'd') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
UNION ALL
SELECT 'function ' || p.oid::regprocedure, '', false, pg_get_functiondef(p.oid)
  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
  WHERE p.prokind IN ('f', 'p') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
    AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass
      AND d.objid = p.oid AND d.deptype = 'e')
"""


@dataclass(frozen=True)
class Thing:
    """Something in the catalog. Its description says all that must stay the same."""

    owner: str
    unnoticed: bool
    description: str


Schema = dict[str, Thing]


@dataclass(frozen=True)
class State:
    """A database: its catalog, the rows of its tables, and where they are written."""

    schema: Schema
    rows: dict[str, list[dict[str, Any]]]
    places: dict[str, str]


def look(url: str) -> State:
    engine = create_engine({"DATABASE_URL": url})
    try:
        with engine.connect() as connection:
            schema = {
                name: Thing(owner, unnoticed, description)
                for name, owner, unnoticed, description in connection.execute(
                    text(CATALOG)
                )
            }
            tables = [name for name in schema if name.startswith("table ")]
            return State(
                schema,
                {table: read_rows(connection, table) for table in tables},
                {table: read_places(connection, table) for table in tables},
            )
    finally:
        # A database that something uses cannot be copied.
        engine.dispose()


def read_rows(connection: Connection, table: str) -> list[dict[str, Any]]:
    # The name comes from PostgreSQL, with its quotes.
    query = f"SELECT to_jsonb(t) FROM {table.removeprefix('table ')} t"  # noqa: S608
    return sorted(connection.scalars(text(query)), key=json.dumps)


def read_places(connection: Connection, table: str) -> str:
    """Changes when a row is written again, or the whole table."""
    name = table.removeprefix("table ")
    query = f"""SELECT pg_relation_filenode('{name}') || ' ' || coalesce(
      string_agg(ctid::text || xmin, ' ' ORDER BY ctid), '') FROM {name}"""  # noqa: S608
    return str(connection.scalar(text(query)))


def changes(before: State, after: State) -> set[str]:
    """What the services that knew the first state may not live with.

    A new table, or a new column that may stay empty or has a default, goes unnoticed. The rest is
    found: what the services may use is gone or is not the same, a constraint may refuse what they
    write, and an index, or rows that are written again, may make them wait.
    """
    found = set()
    for name, thing in before.schema.items():
        # Only the table, not each of its columns.
        if thing.owner and thing.owner not in after.schema:
            continue
        if name not in after.schema:
            found.add(f"remove {name}")
        elif after.schema[name].description != thing.description:
            found.add(f"change {name}")
    for name, thing in after.schema.items():
        used = thing.owner in before.schema
        if name not in before.schema and used and not thing.unnoticed:
            found.add(f"add {name}")
    for table, places in before.places.items():
        if after.places.get(table, places) != places:
            found.add(f"write the rows of {table}")
    return found


def lost(before: State, after: State) -> set[str]:
    """The tables and the columns whose data a downgrade removes, or gives another type."""
    found = set()
    for name, thing in before.schema.items():
        if not name.startswith(("table ", "column ")):
            continue
        if thing.owner and thing.owner not in after.schema:
            continue
        kept = after.schema.get(name)
        if kept is None or (
            thing.owner
            and kept.description.split("|")[0] != thing.description.split("|")[0]
        ):
            found.add(name)
    return found


def kept_rows(state: State, but: set[str]) -> dict[str, list[dict[str, Any]]]:
    """The rows, without the tables and the columns whose data is said to be lost."""
    return {
        table: [
            {
                column: value
                for column, value in row.items()
                if f"column {table.removeprefix('table ')}.{column}" not in but
            }
            for row in rows
        ]
        for table, rows in state.rows.items()
        if table not in but
    }


def difference(first: Schema, second: Schema) -> list[str]:
    return sorted(
        f"{name}: {getattr(first.get(name), 'description', None)}"
        f" -> {getattr(second.get(name), 'description', None)}"
        for name in first.keys() | second.keys()
        if first.get(name) != second.get(name)
    )


def fill(url: str, file: Path) -> None:
    if not file.exists():
        return
    engine = create_engine({"DATABASE_URL": url})
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(file.read_text())
    finally:
        engine.dispose()


def check_migrations(
    scripts: ScriptDirectory, url: str, run: Run, copy: Copy, rows: Path
) -> None:
    """Runs each migration of an empty database up, down and up again.

    After each one, the file <revision>.sql of `rows` writes in its tables: none stays empty, so
    that the next migrations meet rows.
    """

    def alembic(database: str, *arguments: str) -> State:
        done, output = run(database, *arguments)
        assert done, output
        return look(database)

    for script in reversed(list(scripts.walk_revisions())):
        check_migration(script, url, alembic, run, copy, rows)


def check_migration(
    script: Script,
    url: str,
    alembic: Callable[..., State],
    run: Run,
    copy: Copy,
    rows: Path,
) -> None:
    name = Path(script.path).name
    breaks: dict[str, str] = getattr(script.module, "breaks", {})
    loses: list[str] = getattr(script.module, "loses", [])
    irreversible: str = getattr(script.module, "irreversible", "")
    before = look(url)
    down = str(script.down_revision or "base")

    tried = copy(url)
    after = alembic(tried, "upgrade", script.revision)
    found = changes(before, after)
    assert found == set(breaks), (
        f"{name}: the previous release may not live with {sorted(found - set(breaks))}. Do it in"
        " two releases, or say in `breaks` why it is safe."
        f" Not found: {sorted(set(breaks) - found)}"
    )
    assert all(reason.strip() for reason in breaks.values()), f"{name}: say why"

    if not irreversible:
        back = alembic(tried, "downgrade", down)
        assert back.schema == before.schema, (
            f"{name}: its downgrade does not bring the tables back:"
            f" {difference(before.schema, back.schema)}"
        )
        # What the migration itself removed does not come back.
        gone = {item.removeprefix("remove ") for item in breaks} | set(loses)
        assert kept_rows(back, gone) == kept_rows(before, gone), (
            f"{name}: its downgrade does not bring the rows back"
        )
        again = alembic(tried, "upgrade", script.revision)
        assert again.schema == after.schema, difference(after.schema, again.schema)

    alembic(url, "upgrade", script.revision)
    fill(url, rows / f"{script.revision}.sql")
    full = look(url)
    empty = sorted(table for table, content in full.rows.items() if not content)
    assert not empty, f"{name}: write rows for {empty} in {script.revision}.sql"

    tried = copy(url)
    if irreversible:
        done, _ = run(tried, "downgrade", down)
        assert not done, f"{name}: it is irreversible, so its downgrade must raise"
        assert not loses, f"{name}: it is irreversible, so its downgrade loses nothing"
        return
    back = alembic(tried, "downgrade", down)
    assert back.schema == before.schema, (
        f"{name}: with rows, its downgrade does not bring the tables back"
    )
    assert not script.down_revision or lost(full, back) == set(loses), (
        f"{name}: its downgrade loses the data of {sorted(lost(full, back))}: say it in `loses`"
    )
