"""RAG: retrieve the user's chunks, prompt the LLM, store a cited answer.

``answer_question`` returns the stored assistant message. ``stream_answer``
yields server-sent events (token, then done) and stores the same message at
the end. Both reuse ``prepare`` so the two paths cannot drift apart.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Iterator

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.metrics import RAG_CHUNKS, record_llm
from app.llm import factory
from app.llm.pricing import estimate_cost
from app.models.audit_log import AuditLog
from app.models.chat import ChatMessage, ChatSession, MessageRole
from app.models.llm_usage import LLMUsage
from app.rag.prompts import NOT_FOUND_ANSWER, RAG_PROMPT, format_context
from app.rag.retriever import RetrievedChunk, retrieve
from app.services import chat_service

logger = logging.getLogger(__name__)


class LLMCallError(RuntimeError):
    """The provider failed (rate limit, timeout, outage)."""


@dataclass
class PreparedTurn:
    provider: str
    model: str
    chunks: list[RetrievedChunk]
    prompt_messages: list


def _history(db: Session, chat: ChatSession, exclude_id) -> list:
    msgs = [
        m
        for m in chat_service.recent_messages(db, chat, limit=settings.RAG_HISTORY_MESSAGES + 1)
        if m.id != exclude_id
    ][-settings.RAG_HISTORY_MESSAGES :]
    return [
        HumanMessage(m.content) if m.role == MessageRole.USER else AIMessage(m.content) for m in msgs
    ]


def prepare(
    db: Session,
    chat: ChatSession,
    question_msg: ChatMessage,
    user: dict,
    provider: str | None,
    model: str | None,
    top_k: int | None,
    document_ids: list[str] | None,
) -> PreparedTurn:
    provider, model = factory.resolve(provider, model)  # fail fast on bad config
    chunks = retrieve(db, question_msg.content, user, top_k=top_k, document_ids=document_ids)
    prompt_messages = RAG_PROMPT.format_messages(
        context=format_context(chunks),
        history=_history(db, chat, question_msg.id),
        question=question_msg.content,
    )
    return PreparedTurn(provider, model, chunks, prompt_messages)


def _save_answer(db, chat, user, turn: PreparedTurn, text: str, usage: dict | None, started: float) -> ChatMessage:
    prompt_tokens = (usage or {}).get("input_tokens")
    completion_tokens = (usage or {}).get("output_tokens")
    message = chat_service.add_message(
        db,
        chat,
        MessageRole.ASSISTANT,
        text.strip() or NOT_FOUND_ANSWER,
        sources=[c.as_source(i) for i, c in enumerate(turn.chunks, start=1)],
        provider=turn.provider,
        model=turn.model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        cost_usd=estimate_cost(turn.provider, turn.model, prompt_tokens, completion_tokens),
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    RAG_CHUNKS.observe(len(turn.chunks))
    if turn.chunks:  # an LLM call was made
        record_llm(
            turn.provider, turn.model, "ok", prompt_tokens, completion_tokens,
            message.cost_usd, time.perf_counter() - started,
        )
    db.add(
        LLMUsage(
            user_id=uuid.UUID(str(user["id"])),
            source="chat",
            provider=turn.provider,
            model=turn.model,
            llm_calls=1 if turn.chunks else 0,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cost_usd=message.cost_usd,
            latency_ms=message.latency_ms,
        )
    )
    db.add(
        AuditLog(
            user_id=uuid.UUID(str(user["id"])),
            action=(
                f"RAG_QUERY session={chat.id} provider={turn.provider} model={turn.model} "
                f"documents={','.join(sorted({c.document_id for c in turn.chunks})) or '-'}"
            ),
        )
    )
    db.commit()
    return message


def answer_question(
    db, chat, question_msg, user, provider=None, model=None, top_k=None, document_ids=None
) -> ChatMessage:
    started = time.perf_counter()
    turn = prepare(db, chat, question_msg, user, provider, model, top_k, document_ids)
    if not turn.chunks:
        # Nothing relevant: answer without spending an LLM call (free tiers are small).
        return _save_answer(db, chat, user, turn, NOT_FOUND_ANSWER, None, started)
    try:
        result = factory.get_llm(turn.provider, turn.model).invoke(turn.prompt_messages)
    except Exception as exc:  # noqa: BLE001 — provider errors vary by SDK
        logger.exception("LLM call failed (%s/%s)", turn.provider, turn.model)
        record_llm(turn.provider, turn.model, "error")
        raise LLMCallError(str(exc)) from exc
    text = result.content if isinstance(result.content, str) else str(result.content)
    return _save_answer(db, chat, user, turn, text, getattr(result, "usage_metadata", None), started)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def stream_answer(db, chat, question_msg, user, turn: PreparedTurn) -> Iterator[str]:
    """Yield SSE strings: ``sources`` first, then ``token`` events, then
    ``done`` with the stored message (or ``error``)."""
    started = time.perf_counter()
    yield _sse("sources", {"sources": [c.as_source(i) for i, c in enumerate(turn.chunks, start=1)]})
    if not turn.chunks:
        yield _sse("token", {"text": NOT_FOUND_ANSWER})
        msg = _save_answer(db, chat, user, turn, NOT_FOUND_ANSWER, None, started)
        yield _sse("done", {"message_id": str(msg.id), "latency_ms": msg.latency_ms})
        return

    parts: list[str] = []
    usage = None
    try:
        for chunk in factory.get_llm(turn.provider, turn.model).stream(turn.prompt_messages):
            if isinstance(chunk, AIMessageChunk) and chunk.usage_metadata:
                usage = chunk.usage_metadata
            text = chunk.content if isinstance(chunk.content, str) else ""
            if text:
                parts.append(text)
                yield _sse("token", {"text": text})
    except Exception as exc:  # noqa: BLE001
        logger.exception("LLM stream failed (%s/%s)", turn.provider, turn.model)
        record_llm(turn.provider, turn.model, "error")
        yield _sse("error", {"detail": f"The {turn.provider} model failed: {exc}"})
        return
    msg = _save_answer(db, chat, user, turn, "".join(parts), usage, started)
    yield _sse(
        "done",
        {
            "message_id": str(msg.id),
            "prompt_tokens": msg.prompt_tokens,
            "completion_tokens": msg.completion_tokens,
            "cost_usd": msg.cost_usd,
            "latency_ms": msg.latency_ms,
        },
    )
