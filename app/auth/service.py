"""Shared auth/workspace serialization and session issuance helpers."""

import re
import unicodedata
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session

from app.api.schemas import UserOut, WorkspaceOut, WorkspaceWithRoleOut
from app.auth.guest import is_guest_email
from app.auth.store import get_workspace_by_slug, list_memberships
from app.auth.tokens import create_token, hash_token
from app.db.models import Session as UserSession, User, Workspace


def issue_session_token(
    db: Session, user: User, *, secret: str, ttl_seconds: int
) -> str:
    """Create a signed token and persist its SHA-256 hash in ``sessions``."""
    token, expires_at = create_token(user.id, secret=secret, ttl_seconds=ttl_seconds)
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=datetime.fromtimestamp(expires_at, tz=timezone.utc),
        )
    )
    return token


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_guest=is_guest_email(user.email),
    )


def workspace_out(workspace: Workspace) -> WorkspaceOut:
    return WorkspaceOut(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        plan=workspace.plan,
        monthly_query_limit=workspace.monthly_query_limit,
    )


def workspace_with_role_out(workspace: Workspace, role: str) -> WorkspaceWithRoleOut:
    return WorkspaceWithRoleOut(**workspace_out(workspace).model_dump(), role=role)


def list_user_workspaces(db: Session, user_id: str) -> list[WorkspaceWithRoleOut]:
    result: list[WorkspaceWithRoleOut] = []
    for membership in list_memberships(db, user_id):
        workspace = db.get(Workspace, membership.workspace_id)
        if workspace is not None:
            result.append(workspace_with_role_out(workspace, membership.role))
    return result


def slugify(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:60]
    return slug or f"workspace-{uuid4().hex[:8]}"


def unique_workspace_slug(db: Session, name: str) -> str:
    base = slugify(name)
    candidate = base
    counter = 1
    while get_workspace_by_slug(db, candidate) is not None:
        suffix = f"-{counter}"
        candidate = f"{base[: 60 - len(suffix)]}{suffix}"
        counter += 1
    return candidate
