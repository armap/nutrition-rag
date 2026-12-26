from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.billing.plans import current_period
from app.db.models import Conversation, Membership, Workspace, WorkspaceUsage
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
def alice(db):
    return register_user(client, email="alice@example.com", workspace_name="Alice Lab")


def _register_second_user(client: TestClient, email: str, workspace_name: str) -> dict:
    return register_user(client, email=email, password="strong-password", workspace_name=workspace_name)


def test_chat_requires_authentication():
    assert client.post("/api/chat", json={"question": "Protein?"}).status_code == 401
    assert client.get("/api/conversations/any-id").status_code == 401


def test_chat_validates_supplied_workspace_id_against_memberships(db, alice):
    headers = auth_headers(alice["token"])

    missing = client.post(
        "/api/chat",
        json={"question": "Protein?", "workspace_id": "missing-workspace"},
        headers=headers,
    )
    assert missing.status_code == 404

    bob = _register_second_user(client, "bob@example.com", "Bob Lab")
    forbidden = client.post(
        "/api/chat",
        json={"question": "Protein?", "workspace_id": bob["workspace"]["id"]},
        headers=headers,
    )
    assert forbidden.status_code == 403

    # Neither rejected request consumes quota or creates conversations.
    usage = client.get(
        f"/api/workspaces/{alice['workspace']['id']}/usage", headers=headers
    ).json()
    assert usage["query_count"] == 0
    assert not [o for o in db.objects.values() if isinstance(o, Conversation)]


def test_chat_explicit_workspace_selects_context_and_charges_selected_quota(db, alice):
    headers = auth_headers(alice["token"])
    second = client.post(
        "/api/workspaces", json={"name": "Second Lab"}, headers=headers
    ).json()["workspace"]

    chat = client.post(
        "/api/chat",
        json={"question": "Protein?", "workspace_id": second["id"]},
        headers=headers,
    )
    assert chat.status_code == 200
    conversation_id = chat.json()["conversation_id"]

    conversations = [o for o in db.objects.values() if isinstance(o, Conversation)]
    assert len(conversations) == 1
    assert conversations[0].workspace_id == second["id"]
    assert conversations[0].user_id == alice["user"]["id"]

    selected_usage = client.get(
        f"/api/workspaces/{second['id']}/usage", headers=headers
    ).json()
    primary_usage = client.get(
        f"/api/workspaces/{alice['workspace']['id']}/usage", headers=headers
    ).json()
    assert selected_usage["query_count"] == 1
    assert primary_usage["query_count"] == 0

    # Personal conversation is readable by its creator even in a secondary workspace.
    history = client.get(f"/api/conversations/{conversation_id}", headers=headers)
    assert history.status_code == 200
    assert [m["role"] for m in history.json()["messages"]] == ["user", "assistant"]

    # Quota is enforced for the selected workspace, not the primary one.
    db.get(Workspace, second["id"]).monthly_query_limit = 1
    blocked = client.post(
        "/api/chat",
        json={"question": "More protein?", "workspace_id": second["id"]},
        headers=headers,
    )
    assert blocked.status_code == 429
    assert client.post(
        "/api/chat", json={"question": "Primary question"}, headers=headers
    ).status_code == 200


def test_conversation_validation_precedes_quota_consumption(db, alice):
    headers = auth_headers(alice["token"])
    workspace = db.get(Workspace, alice["workspace"]["id"])
    workspace.monthly_query_limit = 1
    assert client.post(
        "/api/chat", json={"question": "First"}, headers=headers
    ).status_code == 200
    own_conversation_id = client.post(
        "/api/chat", json={"question": "Second"}, headers=headers
    )
    assert own_conversation_id.status_code == 429
    assert own_conversation_id.json()["detail"].startswith("Monthly query limit of 1")

    bob = _register_second_user(client, "bob@example.com", "Bob Lab")
    bob_headers = auth_headers(bob["token"])
    alice_conversation = [
        o for o in db.objects.values() if isinstance(o, Conversation)
    ][0].id

    # 403/404 take precedence over 429 and never consume quota.
    assert client.get(
        f"/api/conversations/{alice_conversation}", headers=bob_headers
    ).status_code == 403
    assert client.post(
        "/api/chat",
        json={"question": "Follow-up", "conversation_id": alice_conversation},
        headers=bob_headers,
    ).status_code == 403
    missing = client.post(
        "/api/chat",
        json={"question": "Follow-up", "conversation_id": "missing-conversation"},
        headers=bob_headers,
    )
    assert missing.status_code == 404

    bob_usage = client.get(
        f"/api/workspaces/{bob['workspace']['id']}/usage", headers=bob_headers
    ).json()
    assert bob_usage["query_count"] == 0


def test_cross_workspace_conversation_access_returns_403(db, alice):
    chat = client.post(
        "/api/chat",
        json={"question": "First question"},
        headers=auth_headers(alice["token"]),
    )
    assert chat.status_code == 200
    conversation_id = chat.json()["conversation_id"]

    bob = _register_second_user(client, "bob@example.com", "Bob Lab")
    bob_headers = auth_headers(bob["token"])

    assert client.get(
        f"/api/conversations/{conversation_id}", headers=bob_headers
    ).status_code == 403
    assert client.post(
        "/api/chat",
        json={"question": "Follow-up", "conversation_id": conversation_id},
        headers=bob_headers,
    ).status_code == 403
    assert client.get(
        "/api/conversations/does-not-exist", headers=bob_headers
    ).status_code == 404

    bob_usage = client.get(
        f"/api/workspaces/{bob['workspace']['id']}/usage", headers=bob_headers
    ).json()
    assert bob_usage["query_count"] == 0


def test_same_workspace_other_user_cannot_read_conversation(db, alice):
    chat = client.post(
        "/api/chat",
        json={"question": "First question"},
        headers=auth_headers(alice["token"]),
    )
    conversation_id = chat.json()["conversation_id"]
    bob = _register_second_user(client, "bob@example.com", "Bob Lab")
    db.add(
        Membership(
            user_id=bob["user"]["id"],
            workspace_id=alice["workspace"]["id"],
            role="member",
        )
    )
    db.commit()

    assert client.get(
        f"/api/conversations/{conversation_id}", headers=auth_headers(bob["token"])
    ).status_code == 403


def test_chat_quota_exceeded_returns_429(db, alice):
    workspace = db.get(Workspace, alice["workspace"]["id"])
    workspace.monthly_query_limit = 2

    for _ in range(2):
        response = client.post(
            "/api/chat",
            json={"question": "Protein?"},
            headers=auth_headers(alice["token"]),
        )
        assert response.status_code == 200

    blocked = client.post(
        "/api/chat",
        json={"question": "Protein again?"},
        headers=auth_headers(alice["token"]),
    )
    assert blocked.status_code == 429
    assert "2" in blocked.json()["detail"]
    assert "limit" in blocked.json()["detail"].lower()

    usage = client.get(
        f"/api/workspaces/{alice['workspace']['id']}/usage",
        headers=auth_headers(alice["token"]),
    )
    assert usage.status_code == 200
    assert usage.json() == {
        "workspace_id": alice["workspace"]["id"],
        "plan": "free",
        "period": current_period(),
        "query_count": 2,
        "monthly_query_limit": 2,
        "remaining": 0,
    }


def test_usage_period_resets_and_prior_month_does_not_block(db, alice):
    previous = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m")
    db.add(
        WorkspaceUsage(
            workspace_id=alice["workspace"]["id"], period=previous, query_count=999
        )
    )
    db.commit()

    response = client.post(
        "/api/chat",
        json={"question": "Fiber?"},
        headers=auth_headers(alice["token"]),
    )
    assert response.status_code == 200
    usage = client.get(
        f"/api/workspaces/{alice['workspace']['id']}/usage",
        headers=auth_headers(alice["token"]),
    ).json()
    assert usage["period"] == current_period()
    assert usage["query_count"] == 1
    assert usage["remaining"] == 49


def test_workspaces_list_and_create(db, alice):
    headers = auth_headers(alice["token"])

    listed = client.get("/api/workspaces", headers=headers)
    assert listed.status_code == 200
    assert [w["id"] for w in listed.json()["workspaces"]] == [alice["workspace"]["id"]]

    created = client.post("/api/workspaces", json={"name": "Second Lab"}, headers=headers)
    assert created.status_code == 201
    data = created.json()
    assert data["role"] == "owner"
    assert data["workspace"]["name"] == "Second Lab"
    assert data["workspace"]["slug"] == "second-lab"
    assert data["workspace"]["plan"] == "free"
    assert data["workspace"]["monthly_query_limit"] == 50

    memberships = [
        o for o in db.objects.values()
        if isinstance(o, Membership) and o.workspace_id == data["workspace"]["id"]
    ]
    assert len(memberships) == 1
    assert memberships[0].user_id == alice["user"]["id"]
    assert memberships[0].role == "owner"

    listed = client.get("/api/workspaces", headers=headers).json()["workspaces"]
    assert {w["id"] for w in listed} == {alice["workspace"]["id"], data["workspace"]["id"]}


def test_usage_and_billing_require_membership_and_admin_role(db, alice):
    bob = _register_second_user(client, "bob@example.com", "Bob Lab")
    bob_headers = auth_headers(bob["token"])
    alice_headers = auth_headers(alice["token"])
    ws_id = alice["workspace"]["id"]

    assert client.get(f"/api/workspaces/{ws_id}/usage", headers=bob_headers).status_code == 403
    assert client.get(f"/api/workspaces/{ws_id}/billing", headers=bob_headers).status_code == 403
    assert client.get("/api/workspaces/missing/usage", headers=bob_headers).status_code == 404
    assert client.get("/api/workspaces/missing/billing", headers=bob_headers).status_code == 404
    assert client.get("/api/workspaces", headers=bob_headers).status_code == 200

    usage = client.get(f"/api/workspaces/{ws_id}/usage", headers=alice_headers)
    assert usage.status_code == 200
    assert usage.json()["query_count"] == 0
    assert usage.json()["remaining"] == 50

    billing = client.get(f"/api/workspaces/{ws_id}/billing", headers=alice_headers)
    assert billing.status_code == 200
    assert billing.json() == {
        "plan": "free",
        "status": "active",
        "query_count": 0,
        "monthly_query_limit": 50,
        "current_period_end": None,
    }

    # Member role can read usage but not billing.
    db.add(Membership(user_id=bob["user"]["id"], workspace_id=ws_id, role="member"))
    db.commit()
    assert client.get(f"/api/workspaces/{ws_id}/usage", headers=bob_headers).status_code == 200
    assert client.get(f"/api/workspaces/{ws_id}/billing", headers=bob_headers).status_code == 403
