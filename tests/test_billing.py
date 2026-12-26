"""Atomic quota accounting tests."""

import pytest
from fastapi.testclient import TestClient

from app.billing import plans
from app.db.models import Workspace, WorkspaceUsage
from app.db.session import get_optional_db
from app.main import app
from test_helpers import FakeDB, auth_headers, register_user

client = TestClient(app)


@pytest.fixture
def db():
    database = FakeDB()
    app.dependency_overrides[get_optional_db] = lambda: database
    try:
        yield database
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def workspace(db):
    auth = register_user(client)
    return db.get(Workspace, auth["workspace"]["id"])


def test_consume_query_uses_conditional_update_and_respects_limit(db, workspace):
    workspace.monthly_query_limit = 2
    period = plans.current_period()

    # First query creates the usage row with count=1 (no lost update).
    assert plans.consume_query(db, workspace) is True
    row = plans.get_usage_row(db, workspace.id, period)
    assert row.query_count == 1

    # Second query uses UPDATE ... WHERE query_count < 2.
    assert plans.consume_query(db, workspace) is True
    assert plans.get_usage_row(db, workspace.id, period).query_count == 2

    # At the limit, the conditional predicate no longer matches.
    assert plans.consume_query(db, workspace) is False
    assert plans.get_usage_row(db, workspace.id, period).query_count == 2
    assert len([o for o in db.objects.values() if isinstance(o, WorkspaceUsage)]) == 1


def test_atomic_predicate_prevents_concurrent_lost_update(db, workspace):
    workspace.monthly_query_limit = 2
    period = plans.current_period()
    db.add(WorkspaceUsage(workspace_id=workspace.id, period=period, query_count=1))
    db.commit()

    # Two concurrent sessions observe query_count=1; both issue the same
    # bounded conditional UPDATE against shared state. Only one may succeed.
    s1, s2 = FakeDB(), FakeDB()
    s1.objects = db.objects
    s2.objects = db.objects
    assert plans.consume_query(s1, workspace) is True
    assert plans.get_usage_row(s2, workspace.id, period).query_count == 2
    assert plans.consume_query(s2, workspace) is False
    assert plans.get_usage_row(s1, workspace.id, period).query_count == 2


def test_insert_conflict_retries_bounded_update(monkeypatch, db, workspace):
    workspace.monthly_query_limit = 2
    period = plans.current_period()
    # Another transaction already created this period's row.
    db.add(WorkspaceUsage(workspace_id=workspace.id, period=period, query_count=1))
    db.commit()

    original_increment = plans._increment_if_under_limit
    original_get_usage_row = plans.get_usage_row
    update_calls = []
    read_calls = []

    def miss_first_update(session, workspace_id, period_value, limit):
        update_calls.append(1)
        if len(update_calls) == 1:
            return False  # stale snapshot: UPDATE matches no rows
        return original_increment(session, workspace_id, period_value, limit)

    def stale_first_read(session, workspace_id, period_value):
        read_calls.append(1)
        if len(read_calls) == 1:
            return None  # transaction snapshot did not see the concurrent insert
        return original_get_usage_row(session, workspace_id, period_value)

    monkeypatch.setattr(plans, "_increment_if_under_limit", miss_first_update)
    monkeypatch.setattr(plans, "get_usage_row", stale_first_read)

    assert plans.consume_query(db, workspace) is True
    assert len(update_calls) == 2
    assert plans.get_usage_row(db, workspace.id, period).query_count == 2
    assert plans.consume_query(db, workspace) is False
    assert plans.get_usage_row(db, workspace.id, period).query_count == 2
