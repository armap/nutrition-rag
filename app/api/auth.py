"""Authentication endpoints: register, login, logout, and session hydration."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.schemas import (
    AuthSessionResponse,
    LoginRequest,
    LogoutResponse,
    MeResponse,
    RegisterRequest,
    RegisterResponse,
)
from app.auth.dependencies import get_bearer_token, get_current_user
from app.auth.guest import ensure_guest_workspace
from app.auth.passwords import hash_password, verify_password
from app.auth.service import (
    issue_session_token,
    list_user_workspaces,
    unique_workspace_slug,
    user_out,
    workspace_out,
)
from app.auth.store import (
    get_session_by_token_hash,
    get_user_by_email,
)
from app.auth.tokens import hash_token
from app.billing.plans import PLAN_LIMITS
from app.core.config import get_settings
from app.db.models import Membership, User, Workspace
from app.db.session import get_optional_db

router = APIRouter()

# Constant-cost dummy scrypt hash used to equalize login timing for
# unknown or inactive accounts (computed once at import).
_DUMMY_PASSWORD_HASH = hash_password("timing-equalization-placeholder")


@router.post("/api/auth/register", response_model=RegisterResponse, status_code=201)
def register(
    payload: RegisterRequest,
    db: Session | None = Depends(get_optional_db),
) -> RegisterResponse:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    if get_user_by_email(db, payload.email) is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    settings = get_settings()
    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An account with this email already exists")

    workspace = Workspace(
        name=payload.workspace_name,
        slug=unique_workspace_slug(db, payload.workspace_name),
        plan="free",
        monthly_query_limit=PLAN_LIMITS["free"],
        owner_id=user.id,
    )
    db.add(workspace)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Workspace name conflicts; please retry")

    db.add(Membership(user_id=user.id, workspace_id=workspace.id, role="owner"))
    token = issue_session_token(
        db,
        user,
        secret=settings.auth_secret,
        ttl_seconds=settings.auth_token_ttl_seconds,
    )
    db.commit()
    return RegisterResponse(
        token=token,
        user=user_out(user),
        workspace=workspace_out(workspace),
    )


@router.post("/api/auth/login", response_model=AuthSessionResponse)
def login(
    payload: LoginRequest,
    db: Session | None = Depends(get_optional_db),
) -> AuthSessionResponse:
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    user = get_user_by_email(db, payload.email)
    if user is None or not user.is_active:
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    settings = get_settings()
    token = issue_session_token(
        db,
        user,
        secret=settings.auth_secret,
        ttl_seconds=settings.auth_token_ttl_seconds,
    )
    db.commit()
    return AuthSessionResponse(
        token=token,
        user=user_out(user),
        workspaces=list_user_workspaces(db, user.id),
    )


@router.post("/api/auth/logout", response_model=LogoutResponse)
def logout(
    token: str = Depends(get_bearer_token),
    _user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> LogoutResponse:
    assert db is not None
    session = get_session_by_token_hash(db, hash_token(token))
    if session is not None and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return LogoutResponse(ok=True)


@router.post("/api/auth/guest", response_model=AuthSessionResponse)
def guest_session(
    db: Session | None = Depends(get_optional_db),
) -> AuthSessionResponse:
    """Issue a browser session for the shared, tightly capped public workspace."""
    if db is None:
        raise HTTPException(status_code=503, detail="Database is not configured")
    settings = get_settings()
    guest, _workspace = ensure_guest_workspace(db)
    token = issue_session_token(
        db,
        guest,
        secret=settings.auth_secret,
        ttl_seconds=settings.auth_token_ttl_seconds,
    )
    db.commit()
    return AuthSessionResponse(
        token=token,
        user=user_out(guest),
        workspaces=list_user_workspaces(db, guest.id),
    )


@router.get("/api/auth/me", response_model=MeResponse)
def me(
    user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> MeResponse:
    assert db is not None
    return MeResponse(
        user=user_out(user),
        workspaces=list_user_workspaces(db, user.id),
    )
