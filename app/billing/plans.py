"""Workspace plan quotas and atomic monthly usage tracking (no live payment provider)."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.auth.store import format_timestamp
from app.db.models import Subscription, Workspace, WorkspaceUsage

PLAN_LIMITS = {"free": 50, "pro": 1000}
DEFAULT_PLAN = "free"
DEFAULT_LIMIT = PLAN_LIMITS[DEFAULT_PLAN]
ACTIVE_SUBSCRIPTION_STATUSES = frozenset({"active", "trialing"})
USAGE_UNIQUE_CONSTRAINT = "uq_workspace_usage_workspace_period"


def current_period() -> str:
    """Current UTC billing period as ``YYYY-MM``."""
    return datetime.now(timezone.utc).strftime("%Y-%m")


def get_usage_row(db: Session, workspace_id: str, period: str) -> WorkspaceUsage | None:
    stmt = select(WorkspaceUsage).where(
        WorkspaceUsage.workspace_id == workspace_id,
        WorkspaceUsage.period == period,
    )
    return db.scalar(stmt)


def get_subscription(db: Session, workspace_id: str) -> Subscription | None:
    stmt = select(Subscription).where(Subscription.workspace_id == workspace_id)
    return db.scalar(stmt)


def effective_plan(workspace: Workspace, subscription: Subscription | None) -> str:
    if (
        subscription is not None
        and subscription.status in ACTIVE_SUBSCRIPTION_STATUSES
        and subscription.plan in PLAN_LIMITS
    ):
        return subscription.plan
    return workspace.plan if workspace.plan in PLAN_LIMITS else DEFAULT_PLAN


def monthly_query_limit(workspace: Workspace, subscription: Subscription | None) -> int:
    if workspace.monthly_query_limit is not None:
        return int(workspace.monthly_query_limit)
    return PLAN_LIMITS.get(effective_plan(workspace, subscription), DEFAULT_LIMIT)


def get_usage_summary(db: Session, workspace: Workspace) -> dict:
    period = current_period()
    subscription = get_subscription(db, workspace.id)
    row = get_usage_row(db, workspace.id, period)
    query_count = int(row.query_count) if row is not None else 0
    limit = monthly_query_limit(workspace, subscription)
    return {
        "workspace_id": workspace.id,
        "plan": effective_plan(workspace, subscription),
        "period": period,
        "query_count": query_count,
        "monthly_query_limit": limit,
        "remaining": max(0, limit - query_count),
    }


def get_billing_summary(db: Session, workspace: Workspace) -> dict:
    subscription = get_subscription(db, workspace.id)
    usage = get_usage_summary(db, workspace)
    status = subscription.status if subscription is not None else "active"
    return {
        "plan": usage["plan"],
        "status": status,
        "query_count": usage["query_count"],
        "monthly_query_limit": usage["monthly_query_limit"],
        "current_period_end": (
            format_timestamp(subscription.current_period_end)
            if subscription is not None
            else None
        ),
    }


def _increment_if_under_limit(db: Session, workspace_id: str, period: str, limit: int) -> bool:
    """Atomic conditional UPDATE; never increments past ``limit`` under concurrency."""
    stmt = (
        update(WorkspaceUsage)
        .where(
            WorkspaceUsage.workspace_id == workspace_id,
            WorkspaceUsage.period == period,
            WorkspaceUsage.query_count < limit,
        )
        .values(
            query_count=WorkspaceUsage.query_count + 1,
            updated_at=datetime.now(timezone.utc),
        )
        .execution_options(synchronize_session="fetch")
    )
    result = db.execute(stmt)
    return bool(result.rowcount and result.rowcount > 0)


def _insert_initial_row(db: Session, workspace_id: str, period: str) -> bool:
    """Create the period's first usage row with count=1 only if none exists yet."""
    now = datetime.now(timezone.utc)
    stmt = (
        pg_insert(WorkspaceUsage)
        .values(
            id=str(uuid4()),
            workspace_id=workspace_id,
            period=period,
            query_count=1,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_nothing(constraint=USAGE_UNIQUE_CONSTRAINT)
    )
    result = db.execute(stmt)
    return bool(result.rowcount and result.rowcount > 0)


def consume_query(db: Session, workspace: Workspace) -> bool:
    """Increment the current period's query count if under quota (atomic).

    Returns ``False`` when the quota is exhausted (no increment performed).
    """
    period = current_period()
    subscription = get_subscription(db, workspace.id)
    limit = monthly_query_limit(workspace, subscription)
    if limit <= 0:
        return False

    if _increment_if_under_limit(db, workspace.id, period, limit):
        return True
    # The conditional UPDATE failed either because the row is at its limit
    # or because no row exists for this period yet.
    if get_usage_row(db, workspace.id, period) is not None:
        return False
    if _insert_initial_row(db, workspace.id, period):
        return True
    # A concurrent request created the row first; retry the bounded UPDATE.
    return _increment_if_under_limit(db, workspace.id, period, limit)
