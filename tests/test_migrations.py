import importlib.util
import re
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.dialects import postgresql

from app.db.models import Base

REPO_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = REPO_ROOT / "db" / "migrations"


def _load_runner():
    spec = importlib.util.spec_from_file_location("migration_runner", MIGRATIONS_DIR / "run.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


migration_runner = _load_runner()


def test_migration_files_are_ordered_by_numeric_prefix():
    paths = migration_runner.migration_files()
    assert [p.name for p in paths] == [
        "000_base_schema.sql",
        "001_saas_tables.sql",
        "002_observability.sql",
        "003_observability_enrichment.sql",
    ]


def test_migration_sql_is_additive_and_idempotent():
    all_sql = "\n".join(p.read_text() for p in migration_runner.migration_files())
    statements = migration_runner.split_statements(all_sql)
    assert statements

    for stmt in statements:
        # Strip SQL line comments for structural checks.
        body = "\n".join(line for line in stmt.splitlines() if not line.strip().startswith("--"))
        assert not re.search(r"\b(DROP|TRUNCATE|DELETE FROM|UPDATE)\b", body, re.I)
        if re.match(r"CREATE\s+TABLE\b", body, re.I):
            assert re.search(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\b", body, re.I)
        if re.match(r"CREATE\s+(UNIQUE\s+)?INDEX\b", body, re.I):
            assert re.search(r"CREATE\s+(UNIQUE\s+)?INDEX\s+IF\s+NOT\s+EXISTS\b", body, re.I)
        if re.match(r"ALTER\s+TABLE\b", body, re.I):
            assert re.search(r"ADD\s+COLUMN\s+IF\s+NOT\s+EXISTS\b", body, re.I)


def test_migration_ddl_covers_models_and_pg_specific_types():
    base_sql = (migration_runner.MIGRATIONS_DIR / "000_base_schema.sql").read_text()
    saas_sql = (migration_runner.MIGRATIONS_DIR / "001_saas_tables.sql").read_text()
    obs_sql = (migration_runner.MIGRATIONS_DIR / "002_observability.sql").read_text()

    for table in Base.metadata.tables:
        assert re.search(rf"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+{table}\b", base_sql + saas_sql + obs_sql)

    assert "vector(1536)" in base_sql
    assert "JSONB" in base_sql.upper()
    assert "TIMESTAMPTZ" in base_sql
    assert "TIMESTAMPTZ" in saas_sql
    assert "TIMESTAMPTZ" in obs_sql
    for column in ("workspace_id", "user_id", "title"):
        assert f"ALTER TABLE conversations ADD COLUMN IF NOT EXISTS {column}" in saas_sql
    assert "ON DELETE RESTRICT" in saas_sql
    assert "uq_memberships_user_workspace" in saas_sql
    assert "uq_workspace_usage_workspace_period" in saas_sql
    assert "CREATE UNIQUE INDEX IF NOT EXISTS ix_subscriptions_workspace_id" in saas_sql

    # Observability table checks
    assert "CREATE TABLE IF NOT EXISTS request_traces" in obs_sql
    assert "workspace_id VARCHAR(36) NOT NULL REFERENCES workspaces (id) ON DELETE CASCADE" in obs_sql
    assert "user_id VARCHAR(36) NOT NULL REFERENCES users (id) ON DELETE CASCADE" in obs_sql
    assert "conversation_id VARCHAR(36)" in obs_sql
    # No FK on conversation_id
    assert "CONSTRAINT" not in [line for line in obs_sql.splitlines() if "conversation_id" in line and "REFERENCES" in line]
    assert "ix_request_traces_workspace_created_desc" in obs_sql
    assert "ix_request_traces_created_desc" in obs_sql


def test_postgres_ddl_compiles_from_migration_statements():
    # SQLAlchemy's Postgres dialect parses/compiles the plain SQL text without a live DB.
    statements = migration_runner.split_statements(
        "\n".join(p.read_text() for p in migration_runner.migration_files())
    )
    dialect = postgresql.dialect()
    assert all(str(text(stmt).compile(dialect=dialect)) == stmt for stmt in statements)


def test_split_statements_respects_literals_and_comments():
    sql = """
    -- comment with ; semicolon
    CREATE TABLE t (a TEXT DEFAULT 'x;y', b TEXT DEFAULT 'it''s');
    INSERT INTO t (a) VALUES ('ok');
    """
    assert migration_runner.split_statements(sql) == [
        "CREATE TABLE t (a TEXT DEFAULT 'x;y', b TEXT DEFAULT 'it''s')",
        "INSERT INTO t (a) VALUES ('ok')",
    ]


def test_ledger_schema_is_created_and_migrations_apply_once_on_sqlite(tmp_path: Path):
    migrations_dir = tmp_path / "migrations"
    migrations_dir.mkdir()
    (migrations_dir / "001_first.sql").write_text(
        "CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);\n"
        "CREATE TABLE IF NOT EXISTS extra (id INTEGER PRIMARY KEY);"
    )
    (migrations_dir / "002_second.sql").write_text(
        "ALTER TABLE items ADD COLUMN note TEXT;\n"
        "CREATE INDEX IF NOT EXISTS ix_items_name ON items (name);"
    )

    engine = create_engine("sqlite+pysqlite:///:memory:")
    # Simulate an existing database with legacy rows before migrations run.
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL)"))
        conn.execute(text("INSERT INTO items (id, name) VALUES (1, 'legacy')"))

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(text("SELECT note FROM items"))

    assert migration_runner.run_migrations(engine=engine, migrations_dir=migrations_dir) == [
        "001_first.sql",
        "002_second.sql",
    ]
    assert migration_runner.run_migrations(engine=engine, migrations_dir=migrations_dir) == []

    with engine.connect() as conn:
        rows = conn.execute(text("SELECT version FROM schema_migrations ORDER BY version")).fetchall()
        assert [r[0] for r in rows] == ["001_first.sql", "002_second.sql"]
        item = conn.execute(text("SELECT id, name, note FROM items WHERE id = 1")).fetchone()
        assert item == (1, "legacy", None)
        extra = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'extra'")
        ).fetchone()
        assert extra is not None


def test_runner_skips_ledger_versions_and_locks_on_postgres(monkeypatch):
    executed: list[tuple[str, dict | None]] = []
    state = {"versions": {"000_base_schema.sql", "001_saas_tables.sql"}}

    class FakeResult:
        def __init__(self, rows):
            self._rows = rows

        def fetchall(self):
            return self._rows

    class FakeConn:
        dialect = postgresql.dialect()

        def execute(self, sql, params=None):
            statement = str(sql)
            executed.append((statement, params))
            if statement.startswith("SELECT version FROM schema_migrations"):
                return FakeResult([(v,) for v in state["versions"]])
            if statement.startswith("INSERT INTO schema_migrations"):
                state["versions"].add(params["version"])
            return FakeResult([])

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeEngine:
        def begin(self):
            return FakeConn()

    applied = migration_runner.run_migrations(engine=FakeEngine())  # type: ignore[arg-type]
    assert applied == ["002_observability.sql", "003_observability_enrichment.sql"]
    assert any("pg_advisory_xact_lock" in stmt for stmt, _ in executed)
    assert any("CREATE TABLE IF NOT EXISTS schema_migrations" in stmt for stmt, _ in executed)
    assert any("CREATE TABLE IF NOT EXISTS request_traces" in stmt for stmt, _ in executed)
    assert not any("CREATE TABLE IF NOT EXISTS sources" in stmt for stmt, _ in executed)
    assert any(
        stmt.startswith("INSERT INTO schema_migrations")
        and params == {"version": "002_observability.sql"}
        for stmt, params in executed
    )
    assert any("ALTER TABLE request_traces ADD COLUMN IF NOT EXISTS otel_trace_id" in stmt for stmt, _ in executed)
