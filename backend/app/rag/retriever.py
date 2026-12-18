"""Retrieve the most relevant chunks of the user's own documents."""
from __future__ import annotations

import logging
import uuid
from dataclasses import asdict, dataclass

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.services.embedding_service import EmbeddingFactory
from app.services.vector_service import QdrantService

logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    filename: str
    chunk_index: int
    score: float
    content: str
    token_count: int

    def as_source(self, number: int) -> dict:
        """What gets stored on the assistant message (no full text)."""
        data = asdict(self)
        data.pop("content")
        data.pop("token_count")
        data["number"] = number
        data["score"] = round(self.score, 4)
        data["preview"] = self.content[:300]
        return data


def retrieve(
    db: Session,
    query: str,
    user: dict,
    top_k: int | None = None,
    document_ids: list[str] | None = None,
) -> list[RetrievedChunk]:
    """Embed ``query`` and return up to ``top_k`` chunks owned by ``user``.

    Chat answers always come from the caller's own documents (admins too),
    so one user's answers never quote another user's files. Results below
    ``RAG_MIN_SCORE`` are dropped, and the list is trimmed so the context
    stays within ``RAG_MAX_CONTEXT_TOKENS``.
    """
    top_k = top_k or settings.RAG_TOP_K
    provider = EmbeddingFactory.get_provider(settings.DEFAULT_EMBEDDING_MODEL)
    vector = provider.embed([query])[0]

    filters: dict = {"owner_id": str(user["id"])}
    if document_ids:
        filters["document_id"] = [str(d) for d in document_ids]

    hits = QdrantService().similarity_search(
        settings.QDRANT_COLLECTION, vector, top_k=top_k, filter_payload=filters
    )
    hits = [h for h in hits if h["score"] >= settings.RAG_MIN_SCORE]
    if not hits:
        return []

    chunk_ids = [uuid.UUID(h["payload"]["chunk_id"]) for h in hits if h["payload"].get("chunk_id")]
    rows = (
        db.query(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .filter(
            DocumentChunk.id.in_(chunk_ids),
            Document.is_deleted.is_(False),
            Document.owner_id == uuid.UUID(str(user["id"])),  # belt and braces
        )
        .all()
    )
    by_id = {str(chunk.id): (chunk, doc) for chunk, doc in rows}

    results: list[RetrievedChunk] = []
    budget = settings.RAG_MAX_CONTEXT_TOKENS
    for hit in hits:  # already sorted by score
        found = by_id.get(hit["payload"].get("chunk_id"))
        if found is None:
            continue
        chunk, doc = found
        if results and chunk.token_count > budget:
            break  # always keep the best chunk, then stay within budget
        budget -= chunk.token_count
        results.append(
            RetrievedChunk(
                chunk_id=str(chunk.id),
                document_id=str(doc.id),
                filename=doc.original_filename,
                chunk_index=chunk.chunk_index,
                score=float(hit["score"]),
                content=chunk.content,
                token_count=chunk.token_count,
            )
        )
    logger.info("Retrieved %d chunks for user %s", len(results), user["id"])
    return results
