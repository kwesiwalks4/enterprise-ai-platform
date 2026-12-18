from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.chat import MessageRole


class ChatSessionCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=200)


class ChatSessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class ChatSessionOut(BaseModel):
    id: UUID
    title: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChatSessionList(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[ChatSessionOut]


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    # Optional overrides; defaults come from LLM_PROVIDER / LLM_MODEL / RAG_TOP_K.
    provider: Optional[str] = None
    model: Optional[str] = Field(default=None, max_length=100)
    top_k: Optional[int] = Field(default=None, ge=1, le=10)
    # Limit the answer to these documents (must be yours).
    document_ids: Optional[List[UUID]] = Field(default=None, max_length=50)


class ChatMessageOut(BaseModel):
    id: UUID
    session_id: UUID
    role: MessageRole
    content: str
    sources: Optional[List[dict[str, Any]]] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    cost_usd: Optional[Decimal] = None
    latency_ms: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatSessionDetail(ChatSessionOut):
    messages: List[ChatMessageOut]


class ChatTurnOut(BaseModel):
    """A question and the assistant's answer to it."""
    question: ChatMessageOut
    answer: ChatMessageOut


class LLMProviderOut(BaseModel):
    name: str
    description: str
    free: bool
    configured: bool
    default_model: Optional[str] = None
    is_default: bool
