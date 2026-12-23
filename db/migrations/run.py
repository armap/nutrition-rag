"""Apply ordered, additive SQL migrations idempotently.

Usage:
    python -m db.migrations.run
    python db/migrations/run.py

The ``schema_migrations`` ledger records each applied filename so migrations are
only executed once. All migration SQL also uses IF NOT EXISTS guards, so running
the SQL manually cannot corrupt or duplicate schema objects. Nothing is dropped
or rewritten.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

MIGRATIONS_DIR = Path(__file__).resolve().parent
LEDGER_TABLE = "schema_migrations"
# Fixed advisory lock key so concurrent deploy processes serialize migration runs.
ADVISORY_LOCK_KEY = 741920231
MIGRATION_PATTERN = re.compile(r"^\d{3}_.*\.sql$")


def migration_files(migrations_dir: Path | str = MIGRATIONS_DIR) -> list[Path]:
    """Return migration SQL files in numeric prefix order."""
    directory = Path(migrations_dir)
    return sorted(
        (p for p in directory.glob("*.sql") if p.is_file() and MIGRATION_PATTERN.match(p.name)),
        key=lambda p: p.name,
    )


def split_statements(sql: str) -> list[str]:
    """Split SQL on semicolons, respecting single-quoted literals and ``--`` comments."""
    statements: list[str] = []
    buf: list[str] = []
    in_string = False
    i = 0
    while i < len(sql):
        ch = sql[i]
        if in_string:
            buf.append(ch)
            if ch == "'":
                if i + 1 < len(sql) and sql[i + 1] == "'":
                    buf.append(sql[i + 1])
                    i += 2
                    continue
                in_string = False
        elif ch == "'":
            in_string = True
            buf.append(ch)
        elif ch == "-" and i + 1 < len(sql) and sql[i + 1] == "-":
            while i < len(sql) and sql[i] != "\n":
                i += 1
            continue
        elif ch == ";":
            statement = "".join(buf).strip()
            if statement:
                statements.append(statement)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def _engine_from_url(database_url: str | None = None) -> Engine:
    url = database_url or os.getenv("DATABASE_URL")
    if not url:
        from app.core.config import get_settings

        url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    return create_engine(url, pool_pre_ping=True)


def _ensure_ledger(conn: Connection) -> None:
    if conn.dialect.name == "sqlite":
        # SQLite fallback for local tests; production uses TIMESTAMPTZ.
        ddl = (
            f"CREATE TABLE IF NOT EXISTS {LEDGER_TABLE} ("
            "version VARCHAR(255) PRIMARY KEY, "
            "applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
    else:
        ddl = (
            f"CREATE TABLE IF NOT EXISTS {LEDGER_TABLE} ("
            "version VARCHAR(255) PRIMARY KEY, "
            "applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
    conn.execute(text(ddl))


def _applied_versions(conn: Connection) -> set[str]:
    rows = conn.execute(text(f"SELECT version FROM {LEDGER_TABLE}")).fetchall()
    return {row[0] for row in rows}


def run_migrations(
    database_url: str | None = None,
    *,
    engine: Engine | None = None,
    migrations_dir: Path | str | None = None,
) -> list[str]:
    """Apply pending migrations in order and return the versions applied."""
    engine = engine or _engine_from_url(database_url)
    directory = MIGRATIONS_DIR if migrations_dir is None else Path(migrations_dir)
    paths = migration_files(directory)
    applied_versions: list[str] = []

    with engine.begin() as conn:
        _ensure_ledger(conn)
        if conn.dialect.name == "postgresql":
            conn.execute(
                text("SELECT pg_advisory_xact_lock(:lock_key)"),
                {"lock_key": ADVISORY_LOCK_KEY},
            )
        already_applied = _applied_versions(conn)
        for path in paths:
            version = path.name
            if version in already_applied:
                continue
            for statement in split_statements(path.read_text(encoding="utf-8")):
                conn.execute(text(statement))
            conn.execute(
                text(f"INSERT INTO {LEDGER_TABLE} (version) VALUES (:version)"),
                {"version": version},
            )
            applied_versions.append(version)

    return applied_versions


def main() -> None:
    applied = run_migrations()
    if applied:
        print(f"Applied migrations: {', '.join(applied)}")
    else:
        print("No pending migrations.")


if __name__ == "__main__":
    main()
