"""POST /api/v1/usage: other services (the agent service) report the LLM
usage of a run made for the signed-in user, so one ledger covers chat and
agents. The cost is worked out here from the shared price table."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import get_db
from app.llm.pricing import estimate_cost
from app.models.llm_usage import LLMUsage

router = APIRouter()


class UsageIn(BaseModel):
    source: str = Field(pattern=r"^agent:[a-z_]{1,40}$")
    provider: str = Field(max_length=50)
    model: str = Field(max_length=100)
    llm_calls: int = Field(ge=0, le=1000)
    prompt_tokens: int = Field(ge=0, le=10_000_000)
    completion_tokens: int = Field(ge=0, le=10_000_000)
    latency_ms: int = Field(ge=0, le=86_400_000)


@router.post("", status_code=201)
def record_usage(body: UsageIn, db: Session = Depends(get_db), user=Depends(get_current_user)):
    row = LLMUsage(
        user_id=uuid.UUID(str(user["id"])),
        cost_usd=estimate_cost(body.provider, body.model, body.prompt_tokens, body.completion_tokens),
        **body.model_dump(),
    )
    db.add(row)
    db.commit()
    return {"id": str(row.id), "cost_usd": row.cost_usd}
