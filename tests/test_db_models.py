from uuid import UUID

from sqlalchemy import Boolean, DateTime, Integer, String, Text, create_mock_engine
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import configure_mappers

from app.db.models import (
    EMBEDDING_DIM,
    Base,
    Conversation,
    Membership,
    Message,
    RequestTrace,
    Session,
    Subscription,
    User,
    Workspace,
    WorkspaceUsage,
)

SAAS_TABLES = {
    "users",
    "workspaces",
    "memberships",
    "sessions",
    "workspace_usage",
    "subscriptions",
    "request_traces",
}
GLOBAL_TABLES = {"sources", "documents", "chunks", "ingestion_runs", "research_cache"}


def test_db_schema_contains_expected_tables():
    assert {
        "sources",
        "documents",
        "chunks",
        "ingestion_runs",
        "conversations",
        "messages",
    }.issubset(set(Base.metadata.tables.keys()))
    assert SAAS_TABLES.issubset(set(Base.metadata.tables.keys()))


def test_chunk_embedding_uses_pgvector_and_metadata_uses_jsonb():
    chunks = Base.metadata.tables["chunks"]

    assert EMBEDDING_DIM == 1536
    assert chunks.c.embedding.type.__class__.__name__.upper() == "VECTOR"
    assert isinstance(chunks.c.metadata_json.type, postgresql.JSONB)


def test_global_corpus_tables_remain_unscoped():
    for name in GLOBAL_TABLES:
        assert "workspace_id" not in Base.metadata.tables[name].c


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
    for name in SAAS_TABLES:
        assert f"CREATE TABLE {name}" in joined
    assert "TIMESTAMP WITH TIME ZONE" in joined


def test_saas_primary_keys_are_uuid_strings_with_uuid_default():
    for name in SAAS_TABLES | {"conversations"}:
        pk = Base.metadata.tables[name].primary_key
        assert len(pk.columns) == 1
        col = pk.columns[0]
        assert isinstance(col.type, String)
        assert col.type.length == 36
        assert col.default is not None
        assert isinstance(UUID(col.default.arg(None)), UUID)


def test_saas_timestamps_are_timezone_aware():
    for name in SAAS_TABLES:
        columns = Base.metadata.tables[name].c
        for col_name in ("created_at", "updated_at"):
            if name == "request_traces" and col_name == "updated_at":
                continue  # request_traces only has created_at
            assert isinstance(columns[col_name].type, DateTime)
            assert columns[col_name].type.timezone is True
            assert columns[col_name].server_default is not None


def test_user_email_is_unique_indexed_and_normalized_to_lowercase():
    users = Base.metadata.tables["users"]
    assert users.c.email.unique is True
    assert users.c.email.index is True
    assert any(
        idx.unique and [c.name for c in idx.columns] == ["email"] for idx in users.indexes
    )

    user = User(email="  Alice.Example@Gmail.COM ", password_hash="hash", display_name="Alice")
    assert user.email == "alice.example@gmail.com"
    assert users.c.is_active.default.arg is True
    assert users.c.is_platform_admin.default.arg is False


def test_unique_constraints_and_unique_indexes():
    memberships = Base.metadata.tables["memberships"]
    uq_membership = next(
        c for c in memberships.constraints if c.__class__.__name__ == "UniqueConstraint"
    )
    assert set(uq_membership._pending_colargs) == {"user_id", "workspace_id"}

    usage = Base.metadata.tables["workspace_usage"]
    uq_usage = next(
        c for c in usage.constraints if c.__class__.__name__ == "UniqueConstraint"
    )
    assert set(uq_usage._pending_colargs) == {"workspace_id", "period"}

    workspaces = Base.metadata.tables["workspaces"]
    assert any(
        idx.unique and [c.name for c in idx.columns] == ["slug"] for idx in workspaces.indexes
    )

    sessions = Base.metadata.tables["sessions"]
    assert any(
        idx.unique and [c.name for c in idx.columns] == ["token_hash"] for idx in sessions.indexes
    )

    subscriptions = Base.metadata.tables["subscriptions"]
    assert any(
        idx.unique and [c.name for c in idx.columns] == ["workspace_id"]
        for idx in subscriptions.indexes
    )


def test_foreign_keys_and_cascade_rules():
    def fks(table, column):
        return {fk.target_fullname: fk.ondelete for fk in table.c[column].foreign_keys}

    assert fks(Base.metadata.tables["workspaces"], "owner_id") == {"users.id": "RESTRICT"}
    assert fks(Base.metadata.tables["memberships"], "user_id") == {"users.id": "CASCADE"}
    assert fks(Base.metadata.tables["memberships"], "workspace_id") == {
        "workspaces.id": "CASCADE"
    }
    assert fks(Base.metadata.tables["sessions"], "user_id") == {"users.id": "CASCADE"}
    assert fks(Base.metadata.tables["workspace_usage"], "workspace_id") == {
        "workspaces.id": "CASCADE"
    }
    assert fks(Base.metadata.tables["subscriptions"], "workspace_id") == {
        "workspaces.id": "CASCADE"
    }
    assert fks(Base.metadata.tables["messages"], "conversation_id") == {
        "conversations.id": "CASCADE"
    }

    conversations = Base.metadata.tables["conversations"]
    assert fks(conversations, "workspace_id") == {"workspaces.id": "CASCADE"}
    assert fks(conversations, "user_id") == {"users.id": "CASCADE"}
    assert conversations.c.workspace_id.nullable is True
    assert conversations.c.user_id.nullable is True
    assert conversations.c.title.nullable is True
    assert isinstance(conversations.c.title.type, Text)
    assert "created_at" in conversations.c
    assert "metadata_json" in conversations.c


def test_saas_column_types_and_defaults():
    assert isinstance(Base.metadata.tables["users"].c.is_active.type, Boolean)
    assert isinstance(Base.metadata.tables["users"].c.is_platform_admin.type, Boolean)
    assert isinstance(Base.metadata.tables["workspaces"].c.monthly_query_limit.type, Integer)
    assert Base.metadata.tables["workspaces"].c.monthly_query_limit.default.arg == 50
    assert Base.metadata.tables["workspace_usage"].c.query_count.default.arg == 0
    assert Base.metadata.tables["sessions"].c.revoked_at.nullable is True
    assert Base.metadata.tables["subscriptions"].c.provider.nullable is True
    assert Base.metadata.tables["subscriptions"].c.provider_customer_id.nullable is True
    assert Base.metadata.tables["subscriptions"].c.current_period_end.nullable is True


def test_mappers_configure_without_ambiguity():
    configure_mappers()
    assert "messages" in Conversation.__mapper__.relationships
    assert "conversation" in Message.__mapper__.relationships
    assert "owner" in Workspace.__mapper__.relationships


def test_request_trace_model_columns_and_fks():
    rt = Base.metadata.tables["request_traces"]
    assert rt.c.workspace_id.foreign_keys.__iter__().__next__().target_fullname == "workspaces.id"
    assert rt.c.user_id.foreign_keys.__iter__().__next__().target_fullname == "users.id"
    # conversation_id has no FK so traces survive conversation deletion
    assert rt.c.conversation_id.foreign_keys == set()
    assert rt.c.conversation_id.nullable is True

    # Required fields
    assert rt.c.workflow.nullable is False
    assert rt.c.status.nullable is False
    assert rt.c.query_sha256.nullable is False
    assert rt.c.total_latency_ms.nullable is False
    assert rt.c.created_at.nullable is False

    # Nullable fields
    for col in (
        "query",
        "retrieval_duration_ms",
        "documents_retrieved",
        "pubmed_duration_ms",
        "pubmed_articles",
        "generation_model",
        "generation_duration_ms",
        "input_tokens",
        "output_tokens",
        "estimated_cost_usd",
        "error_type",
        "otel_trace_id",
        "otel_span_id",
        "fallback_reason",
        "pubmed_error_type",
    ):
        assert rt.c[col].nullable is True


def test_request_trace_indexes():
    rt = Base.metadata.tables["request_traces"]
    idx_names = {idx.name for idx in rt.indexes}
    assert "ix_request_traces_workspace_created_desc" in idx_names
    assert "ix_request_traces_created_desc" in idx_names
    assert "ix_request_traces_workspace_id" in idx_names
    assert "ix_request_traces_user_id" in idx_names
    assert "ix_request_traces_otel_trace_id" in idx_names
