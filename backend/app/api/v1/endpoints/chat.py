"""Chat sessions and message history.

Endpoints (mounted at ``/api/v1/chat``):
    POST   /sessions                    start a session (title optional)
    GET    /sessions                    list your sessions, most recent first
    GET    /sessions/{id}               one session with all its messages
    PATCH  /sessions/{id}               rename a session
    DELETE /sessions/{id}               delete a session and its messages
    GET    /sessions/{id}/messages      messages, oldest first (paginated)
    POST   /sessions/{id}/messages      ask a question; returns the cited answer
    POST   /sessions/{id}/messages/stream   same, streamed as server-sent events
    GET    /providers                   LLM providers this deployment can use
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.session import SessionLocal, get_db
from app.llm import factory
from app.models.chat import ChatMessage, ChatSession, MessageRole
from app.rag import chain
from app.schemas.chat import (
    ChatMessageCreate,
    ChatMessageOut,
    ChatSessionCreate,
    ChatSessionDetail,
    ChatSessionList,
    ChatSessionOut,
    ChatSessionUpdate,
    ChatTurnOut,
    LLMProviderOut,
)
from app.services import chat_service

router = APIRouter()


@router.post("/sessions", response_model=ChatSessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    body: ChatSessionCreate | None = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return chat_service.create_session(db, user, body.title if body else None)


@router.get("/sessions", response_model=ChatSessionList)
def list_sessions(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    base = db.query(ChatSession).filter(ChatSession.user_id == uuid.UUID(str(user["id"])))
    total = base.count()
    items = (
        base.order_by(ChatSession.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return ChatSessionList(total=total, page=page, page_size=page_size, items=items)


@router.get("/sessions/{session_id}", response_model=ChatSessionDetail)
def get_session(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    return chat_service.get_owned_session(db, session_id, user)


@router.patch("/sessions/{session_id}", response_model=ChatSessionOut)
def rename_session(
    session_id: uuid.UUID,
    body: ChatSessionUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    chat = chat_service.get_owned_session(db, session_id, user)
    chat.title = body.title.strip()
    db.commit()
    db.refresh(chat)
    return chat


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(
    session_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    chat = chat_service.get_owned_session(db, session_id, user)
    chat_service.delete_session(db, chat, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions/{session_id}/messages", response_model=list[ChatMessageOut])
def list_messages(
    session_id: uuid.UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    chat = chat_service.get_owned_session(db, session_id, user)
    return (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == chat.id)
        .order_by(ChatMessage.created_at.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/providers", response_model=list[LLMProviderOut])
def list_providers(user: dict = Depends(get_current_user)):
    return factory.list_providers()


def _start_turn(db: Session, session_id: uuid.UUID, body: ChatMessageCreate, user: dict):
    """Validate the request and store the question. Returns (chat, question)."""
    chat = chat_service.get_owned_session(db, session_id, user)
    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Message must not be blank")
    try:
        factory.resolve(body.provider, body.model)
    except factory.LLMConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    question = chat_service.add_message(db, chat, MessageRole.USER, content)
    return chat, question


def _ids(body: ChatMessageCreate):
    return [str(d) for d in body.document_ids] if body.document_ids else None


@router.post(
    "/sessions/{session_id}/messages",
    response_model=ChatTurnOut,
    status_code=status.HTTP_201_CREATED,
)
def ask(
    session_id: uuid.UUID,
    body: ChatMessageCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Store the question, answer it from the user's documents, store the
    answer with its sources, and return both. If the LLM fails the question
    stays stored and the call returns 502, so the client can retry."""
    chat, question = _start_turn(db, session_id, body, user)
    try:
        answer = chain.answer_question(
            db, chat, question, user, body.provider, body.model, body.top_k, _ids(body)
        )
    except chain.LLMCallError as exc:
        raise HTTPException(status_code=502, detail=f"The language model failed: {exc}") from exc
    return ChatTurnOut(question=question, answer=answer)


@router.post("/sessions/{session_id}/messages/stream")
def ask_stream(
    session_id: uuid.UUID,
    body: ChatMessageCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Like POST /messages, but streams ``text/event-stream`` events:
    ``sources`` (once), ``token`` (many), then ``done`` or ``error``."""
    chat, question = _start_turn(db, session_id, body, user)
    turn = chain.prepare(db, chat, question, user, body.provider, body.model, body.top_k, _ids(body))
    chat_id, question_id = chat.id, question.id

    def events():
        # The request's DB session may close before streaming ends, so the
        # stream uses its own.
        stream_db = SessionLocal()
        try:
            yield from chain.stream_answer(
                stream_db,
                stream_db.get(ChatSession, chat_id),
                stream_db.get(ChatMessage, question_id),
                user,
                turn,
            )
        finally:
            stream_db.close()

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
