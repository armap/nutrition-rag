"""FastAPI dependencies for Bearer authentication and workspace authorization."""

from datetime import datetime, timezone

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.auth.store import (
    get_membership,
    get_session_by_token_hash,
    get_user_by_id,
    get_workspace_by_id,
    is_future,
    list_memberships,
)
from app.auth.tokens import hash_token, verify_token
from app.core.config import get_settings
from app.db.models import Membership, User
from app.db.session import get_optional_db

ADMIN_ROLES = frozenset({"owner", "admin"})
_ROLE_ORDER = {"owner": 0, "admin": 1, "member": 2}


def get_bearer_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization[len("Bearer ") :].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required")
    return token


def get_current_user(
    token: str = Depends(get_bearer_token),
    db: Session | None = Depends(get_optional_db),
) -> User:
    settings = get_settings()
    user_id = verify_token(token, secret=settings.auth_secret)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured")

    session = get_session_by_token_hash(db, hash_token(token))
    if session is None or session.revoked_at is not None or not is_future(session.expires_at):
        raise HTTPException(status_code=401, detail="Invalid or expired session")

    user = get_user_by_id(db, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid or inactive user")
    return user


def primary_membership_for_user(db: Session, user_id: str) -> Membership:
    """Derive the caller's default workspace from their memberships (never client input)."""
    memberships = list_memberships(db, user_id)
    if not memberships:
        raise HTTPException(status_code=403, detail="User does not belong to any workspace")
    epoch = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(
        memberships,
        key=lambda m: (
            _ROLE_ORDER.get(m.role, 99),
            m.created_at if m.created_at is not None else epoch,
            m.id,
        ),
    )[0]


def get_primary_membership(
    user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> Membership:
    assert db is not None
    return primary_membership_for_user(db, user.id)


def get_workspace_member(
    workspace_id: str,
    user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> Membership:
    assert db is not None
    workspace = get_workspace_by_id(db, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    membership = get_membership(db, user.id, workspace_id)
    if membership is None:
        raise HTTPException(status_code=403, detail="Not a member of this workspace")
    return membership


def get_workspace_admin(
    membership: Membership = Depends(get_workspace_member),
) -> Membership:
    if membership.role not in ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Workspace admin or owner role required")
    return membership
