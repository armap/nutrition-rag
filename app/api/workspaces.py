"""Workspace listing/creation and per-workspace usage/billing endpoints."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.schemas import (
    BillingResponse,
    CreateWorkspaceRequest,
    CreateWorkspaceResponse,
    UsageResponse,
    WorkspacesResponse,
)
from app.auth.dependencies import get_current_user, get_workspace_admin, get_workspace_member
from app.auth.service import (
    list_user_workspaces,
    unique_workspace_slug,
    workspace_out,
)
from app.auth.store import get_workspace_by_id
from app.billing.plans import PLAN_LIMITS, get_billing_summary, get_usage_summary
from app.db.models import Membership, User, Workspace
from app.db.session import get_optional_db

router = APIRouter()


@router.get("/api/workspaces", response_model=WorkspacesResponse)
def list_workspaces(
    user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> WorkspacesResponse:
    assert db is not None
    return WorkspacesResponse(workspaces=list_user_workspaces(db, user.id))


@router.post("/api/workspaces", response_model=CreateWorkspaceResponse, status_code=201)
def create_workspace(
    payload: CreateWorkspaceRequest,
    user: User = Depends(get_current_user),
    db: Session | None = Depends(get_optional_db),
) -> CreateWorkspaceResponse:
    assert db is not None
    workspace = Workspace(
        name=payload.name,
        slug=unique_workspace_slug(db, payload.name),
        plan="free",
        monthly_query_limit=PLAN_LIMITS["free"],
        owner_id=user.id,
    )
    db.add(workspace)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Workspace could not be created; please retry")

    db.add(Membership(user_id=user.id, workspace_id=workspace.id, role="owner"))
    db.commit()
    return CreateWorkspaceResponse(workspace=workspace_out(workspace), role="owner")


@router.get("/api/workspaces/{workspace_id}/usage", response_model=UsageResponse)
def workspace_usage(
    membership: Membership = Depends(get_workspace_member),
    db: Session | None = Depends(get_optional_db),
) -> UsageResponse:
    assert db is not None
    workspace = get_workspace_by_id(db, membership.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return UsageResponse(**get_usage_summary(db, workspace))


@router.get("/api/workspaces/{workspace_id}/billing", response_model=BillingResponse)
def workspace_billing(
    membership: Membership = Depends(get_workspace_admin),
    db: Session | None = Depends(get_optional_db),
) -> BillingResponse:
    assert db is not None
    workspace = get_workspace_by_id(db, membership.workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return BillingResponse(**get_billing_summary(db, workspace))
