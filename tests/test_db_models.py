from sqlalchemy import create_mock_engine
from sqlalchemy.dialects import postgresql

from app.db.models import Base


def test_db_schema_contains_expected_tables():
    assert {
        "sources",
        "documents",
        "chunks",
        "ingestion_runs",
        "conversations",
        "messages",
    }.issubset(set(Base.metadata.tables.keys()))


def test_chunk_embedding_uses_pgvector_and_metadata_uses_jsonb():
    chunks = Base.metadata.tables["chunks"]

    assert chunks.c.embedding.type.__class__.__name__.upper() == "VECTOR"
    assert isinstance(chunks.c.metadata_json.type, postgresql.JSONB)


def test_schema_ddl_compiles_for_postgres():
    ddl: list[str] = []

    def executor(sql, *_args, **_kwargs):
        ddl.append(str(sql.compile(dialect=postgresql.dialect())))

    engine = create_mock_engine("postgresql+psycopg://", executor)
    Base.metadata.create_all(engine, checkfirst=False)

    joined = "\n".join(ddl)
    assert "CREATE TABLE chunks" in joined
    assert "VECTOR(1536)" in joined.upper()
    assert "JSONB" in joined.upper()
