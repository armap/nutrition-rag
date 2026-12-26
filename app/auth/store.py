"""Small DB helpers for authentication and membership authorization."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Membership, Session as UserSession, User, Workspace


def get_user_by_id(db: Session, user_id: str) -> User | None:
    return db.get(User, user_id)


def get_user_by_email(db: Session, email: str) -> User | None:
    stmt = select(User).where(User.email == email.strip().lower())
    return db.scalar(stmt)


def get_session_by_token_hash(db: Session, token_hash: str) -> UserSession | None:
    stmt = select(UserSession).where(UserSession.token_hash == token_hash)
    return db.scalar(stmt)


def get_workspace_by_id(db: Session, workspace_id: str) -> Workspace | None:
    return db.get(Workspace, workspace_id)


def get_workspace_by_slug(db: Session, slug: str) -> Workspace | None:
    stmt = select(Workspace).where(Workspace.slug == slug)
    return db.scalar(stmt)


def get_membership(db: Session, user_id: str, workspace_id: str) -> Membership | None:
    stmt = select(Membership).where(
        Membership.user_id == user_id,
        Membership.workspace_id == workspace_id,
    )
    return db.scalar(stmt)


def list_memberships(db: Session, user_id: str) -> list[Membership]:
    stmt = select(Membership).where(Membership.user_id == user_id)
    return list(db.scalars(stmt))


def is_future(timestamp: datetime | None) -> bool:
    """Check a UTC timestamp, tolerating naive datetimes stored by older drivers."""
    if timestamp is None:
        return False
    now = datetime.now(timezone.utc)
    value = timestamp if timestamp.tzinfo is not None else timestamp.replace(tzinfo=timezone.utc)
    return value > now


def format_timestamp(timestamp: datetime | None) -> str | None:
    if timestamp is None:
        return None
    return timestamp.isoformat() if timestamp.tzinfo is not None else timestamp.replace(
        tzinfo=timezone.utc
    ).isoformat()
