"""Chat session and message persistence.

The RAG step will call ``add_message`` twice per question: once for the user's
question and once for the assistant's answer with sources, tokens and cost.
"""
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.chat import ChatMessage, ChatSession, MessageRole

_AUTO_TITLE_LENGTH = 60


def get_owned_session(db: Session, session_id: uuid.UUID, user: dict) -> ChatSession:
    """Return the session if it belongs to ``user``.

    Chat history is private: unlike documents, ADMINs cannot read other
    users' conversations. A session that is not yours returns 404, so its
    existence is not revealed.
    """
    chat = (
        db.query(ChatSession)
        .filter(ChatSession.id == session_id, ChatSession.user_id == uuid.UUID(str(user["id"])))
        .first()
    )
    if chat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found")
    return chat


def create_session(db: Session, user: dict, title: Optional[str] = None) -> ChatSession:
    user_id = uuid.UUID(str(user["id"]))
    chat = ChatSession(user_id=user_id, title=(title or "").strip() or None)
    db.add(chat)
    db.flush()
    db.add(AuditLog(user_id=user_id, action=f"CHAT_SESSION_CREATED session={chat.id}"))
    db.commit()
    db.refresh(chat)
    return chat


def add_message(
    db: Session,
    chat: ChatSession,
    role: MessageRole,
    content: str,
    **details,
) -> ChatMessage:
    """Append a message. ``details`` may hold sources, provider, model,
    prompt_tokens, completion_tokens, cost_usd and latency_ms."""
    message = ChatMessage(session_id=chat.id, role=role, content=content, **details)
    db.add(message)
    # Name an untitled session after its first question.
    if chat.title is None and role == MessageRole.USER:
        text = " ".join(content.split())
        chat.title = text if len(text) <= _AUTO_TITLE_LENGTH else text[: _AUTO_TITLE_LENGTH - 3].rstrip() + "..."
    chat.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(message)
    return message


def recent_messages(db: Session, chat: ChatSession, limit: int = 10) -> list[ChatMessage]:
    """The last ``limit`` messages in chronological order (for RAG history)."""
    rows = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == chat.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(rows))


def delete_session(db: Session, chat: ChatSession, user: dict) -> None:
    db.add(AuditLog(user_id=uuid.UUID(str(user["id"])), action=f"CHAT_SESSION_DELETED session={chat.id}"))
    db.delete(chat)
    db.commit()
