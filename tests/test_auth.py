import hashlib
import time

import pytest
from fastapi.testclient import TestClient

from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import create_token, hash_token, verify_token
from app.core.config import DEV_AUTH_SECRET, get_settings
from app.db.models import Membership, Session as UserSession, User, Workspace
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


def test_scrypt_password_hash_format_and_verification():
    hashed = hash_password("correct horse battery staple")
    scheme, salt_hex, hash_hex = hashed.split("$")
    assert scheme == "scrypt"
    assert len(bytes.fromhex(salt_hex)) == 16
    assert len(bytes.fromhex(hash_hex)) == 64
    assert verify_password("correct horse battery staple", hashed) is True
    assert verify_password("wrong password", hashed) is False
    assert verify_password("anything", "not-a-valid-hash") is False


def test_token_roundtrip_tamper_and_expiry():
    token, exp = create_token("user-123", secret="test-secret", ttl_seconds=60, now=1000)
    assert exp == 1060
    assert verify_token(token, secret="test-secret", now=1001) == "user-123"
    assert verify_token(token, secret="test-secret", now=1060) is None
    assert verify_token(token, secret="other-secret", now=1001) is None
    assert verify_token(token + "x", secret="test-secret", now=1001) is None
    assert verify_token("malformed", secret="test-secret", now=1001) is None
    assert hash_token(token) == hashlib.sha256(token.encode()).hexdigest()


def test_register_creates_user_workspace_owner_membership_and_session(db):
    data = register_user(
        client,
        email="Alice@Example.COM",
        display_name="Alice",
        workspace_name="Nutrició Lab",
    )

    assert set(data) == {"token", "user", "workspace"}
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["display_name"] == "Alice"
    assert data["workspace"]["name"] == "Nutrició Lab"
    assert data["workspace"]["slug"].startswith("nutricio-lab")
    assert data["workspace"]["plan"] == "free"
    assert data["workspace"]["monthly_query_limit"] == 50
    assert "." in data["token"]

    users = [o for o in db.objects.values() if isinstance(o, User)]
    assert len(users) == 1
    assert users[0].password_hash.startswith("scrypt$")
    assert users[0].password_hash != "strong-password"
    sessions = [o for o in db.objects.values() if isinstance(o, UserSession)]
    assert len(sessions) == 1
    assert sessions[0].token_hash == hash_token(data["token"])
    assert sessions[0].revoked_at is None
    memberships = [o for o in db.objects.values() if isinstance(o, Membership)]
    assert len(memberships) == 1
    assert memberships[0].role == "owner"
    assert memberships[0].user_id == data["user"]["id"]
    assert memberships[0].workspace_id == data["workspace"]["id"]


def test_register_rejects_duplicate_email_and_short_password(db):
    register_user(client, email="alice@example.com")

    duplicate = client.post(
        "/api/auth/register",
        json={
            "email": "ALICE@example.com",
            "password": "strong-password",
            "display_name": "Alice 2",
            "workspace_name": "Other",
        },
    )
    assert duplicate.status_code == 409

    short = client.post(
        "/api/auth/register",
        json={
            "email": "bob@example.com",
            "password": "short",
            "display_name": "Bob",
            "workspace_name": "Bob WS",
        },
    )
    assert short.status_code == 422


def test_login_returns_token_and_workspaces(db):
    registered = register_user(client, email="alice@example.com", password="secret-password")
    client.post("/api/auth/logout", headers=auth_headers(registered["token"]))

    response = client.post(
        "/api/auth/login",
        json={"email": "ALICE@example.com", "password": "secret-password"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["token"] != registered["token"]
    assert data["user"] == registered["user"]
    assert len(data["workspaces"]) == 1
    ws = data["workspaces"][0]
    assert ws["id"] == registered["workspace"]["id"]
    assert ws["role"] == "owner"
    assert ws["plan"] == "free"
    assert ws["monthly_query_limit"] == 50
    assert client.get("/api/auth/me", headers=auth_headers(data["token"])).status_code == 200


def test_login_rejects_wrong_password_and_unknown_email(db):
    register_user(client, email="alice@example.com", password="secret-password")

    for email, password in [
        ("alice@example.com", "wrong-password"),
        ("nobody@example.com", "secret-password"),
    ]:
        response = client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 401


def test_me_requires_bearer_auth():
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_logout_revokes_session(db):
    auth = register_user(client)
    assert client.get("/api/auth/me", headers=auth_headers(auth["token"])).status_code == 200

    logout = client.post("/api/auth/logout", headers=auth_headers(auth["token"]))
    assert logout.status_code == 200
    assert logout.json() == {"ok": True}

    sessions = [o for o in db.objects.values() if isinstance(o, UserSession)]
    assert sessions[0].revoked_at is not None
    assert client.get("/api/auth/me", headers=auth_headers(auth["token"])).status_code == 401
    assert client.post("/api/chat", json={"question": "Hi"}, headers=auth_headers(auth["token"])).status_code == 401


def test_auth_rejects_invalid_signature_and_expired_token(db):
    auth = register_user(client)
    payload, _ = auth["token"].split(".")
    bad_token = f"{payload}.invalid-signature"
    assert client.get("/api/auth/me", headers=auth_headers(bad_token)).status_code == 401

    expired_token, _ = create_token(
        auth["user"]["id"], secret=DEV_AUTH_SECRET, ttl_seconds=10, now=int(time.time()) - 100
    )
    assert client.get("/api/auth/me", headers=auth_headers(expired_token)).status_code == 401


def test_password_length_capped_before_hashing(db):
    long_password = "a" * 129
    register = client.post(
        "/api/auth/register",
        json={
            "email": "alice@example.com",
            "password": long_password,
            "display_name": "Alice",
            "workspace_name": "Alice Lab",
        },
    )
    assert register.status_code == 422
    assert not [o for o in db.objects.values() if isinstance(o, User)]

    login = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": long_password},
    )
    assert login.status_code == 422

    max_allowed = "a" * 128
    registered = register_user(client, password=max_allowed)
    assert registered["token"]
    assert client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": max_allowed},
    ).status_code == 200


def test_login_performs_dummy_scrypt_work_for_unknown_and_inactive_users(monkeypatch, db):
    import app.api.auth as auth_module

    verified_hashes = []

    def tracking_verify(password, stored_hash):
        verified_hashes.append(stored_hash)
        return False

    monkeypatch.setattr(auth_module, "verify_password", tracking_verify)
    registered = register_user(client)
    inactive = db.get(User, registered["user"]["id"])
    inactive.is_active = False
    db.commit()

    for email in ["unknown@example.com", registered["user"]["email"]]:
        response = client.post(
            "/api/auth/login", json={"email": email, "password": "secret-password"}
        )
        assert response.status_code == 401

    assert len(verified_hashes) == 2
    assert all(h == auth_module._DUMMY_PASSWORD_HASH for h in verified_hashes)
    assert verified_hashes[0].startswith("scrypt$")


def test_dev_auth_secret_fallback_warns(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.warns(RuntimeWarning, match="AUTH_SECRET"):
            settings = get_settings()
        assert settings.auth_secret == DEV_AUTH_SECRET
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("AUTH_SECRET", "configured-secret")
    import warnings

    get_settings.cache_clear()
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            assert get_settings().auth_secret == "configured-secret"
        assert not [w for w in caught if "AUTH_SECRET" in str(w.message)]
    finally:
        get_settings.cache_clear()


def test_production_requires_auth_secret(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="AUTH_SECRET"):
            get_settings()
    finally:
        get_settings.cache_clear()

    monkeypatch.setenv("AUTH_SECRET", "production-signing-key")
    get_settings.cache_clear()
    try:
        assert get_settings().auth_secret == "production-signing-key"
    finally:
        get_settings.cache_clear()
