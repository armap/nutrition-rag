"""Tests for the shared, capped public guest mode."""

import pytest
from fastapi.testclient import TestClient

from app.auth.guest import GUEST_EMAIL
from app.db.models import Membership, User, Workspace
from app.db.session import get_optional_db
from app.main import app
from test_helpers import FakeDB, auth_headers

client = TestClient(app)


@pytest.fixture
def db():
    database = FakeDB()
    app.dependency_overrides[get_optional_db] = lambda: database
    try:
        yield database
    finally:
        app.dependency_overrides.clear()


def _guest_session() -> dict:
    response = client.post("/api/auth/guest")
    assert response.status_code == 200
    return response.json()


def test_guest_session_creates_capped_workspace_and_disables_password_login(db):
    session = _guest_session()
    assert session["user"]["email"] == GUEST_EMAIL
    assert session["user"]["is_guest"] is True
    assert len(session["workspaces"]) == 1
    workspace = session["workspaces"][0]
    assert workspace["slug"] == "public-guest"
    assert workspace["monthly_query_limit"] == 10
    assert workspace["role"] == "member"

    memberships = [o for o in db.objects.values() if isinstance(o, Membership)]
    users = [o for o in db.objects.values() if isinstance(o, User)]
    workspaces = [o for o in db.objects.values() if isinstance(o, Workspace)]
    assert len(memberships) == 1 and memberships[0].role == "member"
    assert len(users) == 1 and len(workspaces) == 1

    # Guest identity cannot authenticate with a guessed password.
    assert client.post(
        "/api/auth/login",
        json={"email": GUEST_EMAIL, "password": "anything-at-all"},
    ).status_code == 401


def test_guest_sessions_are_idempotent_and_share_one_quota(db):
    first = _guest_session()
    second = _guest_session()
    assert first["user"]["id"] == second["user"]["id"]
    assert first["workspaces"][0]["id"] == second["workspaces"][0]["id"]
    assert first["token"] != second["token"]

    workspace = db.get(Workspace, first["workspaces"][0]["id"])
    workspace.monthly_query_limit = 2

    headers_first = auth_headers(first["token"])
    headers_second = auth_headers(second["token"])
    assert client.post("/api/chat", json={"question": "Protein?"}, headers=headers_first).status_code == 200
    assert client.post("/api/chat", json={"question": "Fats?"}, headers=headers_second).status_code == 200
    blocked = client.post("/api/chat", json={"question": "Carbs?"}, headers=headers_second)
    assert blocked.status_code == 429
    assert "Monthly query limit of 2" in blocked.json()["detail"]

    usage = client.get(
        f"/api/workspaces/{workspace.id}/usage", headers=headers_first
    ).json()
    assert usage["query_count"] == 2
    assert usage["remaining"] == 0


def test_guest_cannot_use_admin_endpoints_and_chat_still_requires_auth(db):
    session = _guest_session()
    headers = auth_headers(session["token"])
    workspace_id = session["workspaces"][0]["id"]

    assert client.get(f"/api/workspaces/{workspace_id}/billing", headers=headers).status_code == 403
    assert client.post("/api/chat", json={"question": "Protein?"}).status_code == 401
