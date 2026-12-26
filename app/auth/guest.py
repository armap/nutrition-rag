"""Shared, tightly capped guest identity for zero-friction public access."""

import secrets

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.auth.store import get_membership, get_user_by_email, get_workspace_by_slug
from app.core.config import get_settings
from app.db.models import Membership, User, Workspace

GUEST_EMAIL = "guest@public.nutrition-rag.local"
GUEST_WORKSPACE_SLUG = "public-guest"
GUEST_WORKSPACE_NAME = "Public guest"


def is_guest_email(email: str) -> bool:
    return email.strip().lower() == GUEST_EMAIL


def ensure_guest_workspace(db: Session) -> tuple[User, Workspace]:
    """Idempotently return the shared guest user and its capped workspace.

    The guest user has a random, undisclosed scrypt password hash so no one can
    log into it via ``/api/auth/login``; access is only through guest sessions.
    """
    limit = get_settings().guest_query_limit
    for _attempt in range(2):
        guest = get_user_by_email(db, GUEST_EMAIL)
        workspace = get_workspace_by_slug(db, GUEST_WORKSPACE_SLUG)

        if guest is None:
            guest = User(
                email=GUEST_EMAIL,
                password_hash=hash_password(secrets.token_urlsafe(32)),
                display_name="Convidat",
                is_active=True,
            )
            db.add(guest)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                continue

        if workspace is None:
            workspace = Workspace(
                name=GUEST_WORKSPACE_NAME,
                slug=GUEST_WORKSPACE_SLUG,
                plan="free",
                monthly_query_limit=limit,
                owner_id=guest.id,
            )
            db.add(workspace)
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                continue
        elif workspace.monthly_query_limit != limit:
            workspace.monthly_query_limit = limit

        if get_membership(db, guest.id, workspace.id) is None:
            db.add(Membership(user_id=guest.id, workspace_id=workspace.id, role="member"))
            try:
                db.flush()
            except IntegrityError:
                db.rollback()
                continue

        db.commit()
        return guest, workspace

    raise RuntimeError("Could not initialize the public guest workspace; please retry")
