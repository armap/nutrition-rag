"""Deterministic end-to-end smoke flow against a running API + Postgres.

Exercises: health, public chat, register/login, authenticated chat with
framework evidence, and workspace usage. Uses only local DB state; no external
Google/Gemini/PubMed services.
"""

from __future__ import annotations

import json
import os
import sys
import time
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from sqlalchemy import create_engine, text

BASE_URL = os.environ.get("E2E_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
DATABASE_URL = os.environ["DATABASE_URL"]


def request(method: str, path: str, *, token: str | None = None, payload: dict | None = None) -> tuple[int, dict]:
    body = None if payload is None else json.dumps(payload).encode()
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(BASE_URL + path, data=body, headers=headers, method=method)
    try:
        with urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return resp.status, json.loads(raw) if raw else {}
    except HTTPError as exc:
        raw = exc.read().decode()
        return exc.code, json.loads(raw) if raw else {"detail": raw}


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"E2E FAILED: {message}")


def wait_for_health() -> None:
    for _ in range(60):
        try:
            status, data = request("GET", "/health")
            if status == 200 and data.get("status") == "ok":
                return
        except Exception:
            pass
        time.sleep(1)
    raise SystemExit("E2E FAILED: API /health did not become ready")


def seed_framework_chunk() -> str:
    chunk_id = str(uuid.uuid4())
    source_id = "e2e-source"
    document_id = "e2e-document"
    now = time.strftime("%Y-%m-%d %H:%M:%S+00:00", time.gmtime())
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO sources (id, kind, title, url, external_id, metadata_json, created_at)
                VALUES (:id, 'framework', 'E2E Framework', NULL, :id, '{}'::jsonb, :now)
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": source_id, "now": now},
        )
        conn.execute(
            text(
                """
                INSERT INTO documents (id, source_id, title, content_hash, revision, status, fetched_at, metadata_json)
                VALUES (:id, :source_id, 'E2E Framework Doc', 'e2e-hash', '1', 'active', :now, '{}'::jsonb)
                ON CONFLICT (id) DO NOTHING
                """
            ),
            {"id": document_id, "source_id": source_id, "now": now},
        )
        conn.execute(
            text(
                """
                INSERT INTO chunks (id, document_id, source_id, chunk_index, text, metadata_json, created_at)
                VALUES (:id, :document_id, :source_id, 0, :text, CAST(:meta AS jsonb), :now)
                """
            ),
            {
                "id": chunk_id,
                "document_id": document_id,
                "source_id": source_id,
                "text": "For healthy weight loss, eat more vegetables, legumes, whole grains, and protein-rich foods while limiting ultra-processed foods and sugary drinks.",
                "meta": json.dumps({"title": "E2E Framework", "kind": "framework", "reference": "e2e#chunk-0"}),
                "now": now,
            },
        )
    engine.dispose()
    return chunk_id


def cleanup(chunk_id: str) -> None:
    engine = create_engine(DATABASE_URL)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM chunks WHERE id = :id"), {"id": chunk_id})
        # keep shared source/document rows harmlessly; they do not affect isolated CI
    engine.dispose()


def main() -> None:
    wait_for_health()
    chunk_id = seed_framework_chunk()
    try:
        # Public chat flow (unauthenticated, plain text).
        status, data = request(
            "POST",
            "/api/public/chat",
            payload={"question": "What is the best diet to lose weight?", "language": "en"},
        )
        assert_true(status == 200, f"public chat status {status}: {data}")
        assert_true(set(data.keys()) == {"answer", "conversation_id"}, f"public chat shape {data.keys()}")
        answer = str(data.get("answer", ""))
        assert_true(answer.strip(), "public chat answer empty")
        assert_true("http" not in answer.lower(), "public chat answer contains link")
        assert_true("**" not in answer, "public chat answer contains markdown")

        # Authenticated flow.
        email = f"e2e-{uuid.uuid4().hex}@example.com"
        status, reg = request(
            "POST",
            "/api/auth/register",
            payload={
                "email": email,
                "password": "e2e-pass-123",
                "display_name": "E2E User",
                "workspace_name": "E2E Workspace",
            },
        )
        assert_true(status == 201, f"register status {status}: {reg}")
        token = reg["token"]
        workspace_id = reg["workspace"]["id"]

        status, me = request("GET", "/api/auth/me", token=token)
        assert_true(status == 200 and me["user"]["email"] == email, f"me failed: {status} {me}")

        status, chat = request(
            "POST",
            "/api/chat",
            token=token,
            payload={"question": "What is the best diet to lose weight?", "workspace_id": workspace_id},
        )
        assert_true(status == 200, f"chat status {status}: {chat}")
        chat_answer = str(chat.get("answer", ""))
        assert_true(chat_answer.strip(), "chat answer empty")
        assert_true(chat.get("conversation_id"), "chat missing conversation_id")
        citations = chat.get("citations") or []
        assert_true(isinstance(citations, list) and len(citations) > 0, "chat missing citations")
        kinds = chat.get("evidence_kinds") or []
        assert_true("framework" in kinds, f"chat missing framework evidence kind: {kinds}")

        status, usage = request("GET", f"/api/workspaces/{workspace_id}/usage", token=token)
        assert_true(status == 200, f"usage status {status}: {usage}")
        assert_true(int(usage.get("query_count", 0)) >= 1, f"usage not incremented: {usage}")
        assert_true(int(usage.get("remaining", -1)) >= 0, f"usage remaining invalid: {usage}")

        print("E2E smoke passed")
    finally:
        cleanup(chunk_id)


if __name__ == "__main__":
    main()
