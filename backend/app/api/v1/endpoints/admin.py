"""Governance endpoints (Phase 16): usage and cost tracking, audit log, users.

Mounted at ``/api/v1/admin``. Usage totals are aggregates only (no chat
content), so managers can see them too; the audit log and the user list
are ADMIN only.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.security import require_role
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.llm_usage import LLMUsage
from app.models.user import User, UserRole
from app.schemas.user import UserOut

router = APIRouter()


class UsageRow(BaseModel):
    source: str
    provider: str | None
    model: str | None
    answers: int
    llm_calls: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    avg_latency_ms: float | None


class UsageOut(BaseModel):
    since: datetime
    answers: int
    active_users: int
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float
    by_model: list[UsageRow]


class AuditEntry(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    user_email: str | None
    action: str
    timestamp: datetime


class AuditPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[AuditEntry]


@router.get("/usage", response_model=UsageOut)
def usage(
    days: int = Query(30, ge=1, le=365),
    db: Session = Depends(get_db),
    _=Depends(require_role(UserRole.ADMIN, UserRole.MANAGER)),
):
    """Answers, LLM calls, tokens and estimated cost by source (chat or
    agent), provider and model. Read from the llm_usage ledger, which keeps
    rows when chats are deleted."""
    since = datetime.now(UTC) - timedelta(days=days)
    base = db.query(LLMUsage).filter(LLMUsage.created_at >= since)
    rows = (
        base.with_entities(
            LLMUsage.source,
            LLMUsage.provider,
            LLMUsage.model,
            func.count(LLMUsage.id),
            func.coalesce(func.sum(LLMUsage.llm_calls), 0),
            func.coalesce(func.sum(LLMUsage.prompt_tokens), 0),
            func.coalesce(func.sum(LLMUsage.completion_tokens), 0),
            func.coalesce(func.sum(LLMUsage.cost_usd), 0),
            func.avg(LLMUsage.latency_ms),
        )
        .group_by(LLMUsage.source, LLMUsage.provider, LLMUsage.model)
        .order_by(func.count(LLMUsage.id).desc())
        .all()
    )
    by_model = [
        UsageRow(
            source=src, provider=p, model=m, answers=n, llm_calls=calls, prompt_tokens=pt,
            completion_tokens=ct, cost_usd=float(c),
            avg_latency_ms=round(float(lat), 1) if lat is not None else None,
        )
        for src, p, m, n, calls, pt, ct, c, lat in rows
    ]
    active = base.with_entities(func.count(func.distinct(LLMUsage.user_id))).scalar()
    return UsageOut(
        since=since,
        answers=sum(r.answers for r in by_model),
        active_users=active or 0,
        prompt_tokens=sum(r.prompt_tokens for r in by_model),
        completion_tokens=sum(r.completion_tokens for r in by_model),
        cost_usd=round(sum(r.cost_usd for r in by_model), 6),
        by_model=by_model,
    )


@router.get("/audit-logs", response_model=AuditPage)
def audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    action: str | None = Query(None, description="Only actions starting with this, e.g. RAG_QUERY"),
    user_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
    _=Depends(require_role(UserRole.ADMIN)),
):
    """Who did what, newest first."""
    q = db.query(AuditLog, User.email).outerjoin(User, User.id == AuditLog.user_id)
    if action:
        q = q.filter(AuditLog.action.startswith(action.upper()))
    if user_id:
        q = q.filter(AuditLog.user_id == user_id)
    total = q.count()
    rows = (
        q.order_by(AuditLog.timestamp.desc(), AuditLog.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    items = [
        AuditEntry(id=a.id, user_id=a.user_id, user_email=email, action=a.action, timestamp=a.timestamp)
        for a, email in rows
    ]
    return AuditPage(total=total, page=page, page_size=page_size, items=items)


@router.get("/users", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db), _=Depends(require_role(UserRole.ADMIN))
):
    return db.query(User).order_by(User.created_at).all()
