# Import every model here so they register on Base.metadata. Alembic's
# env.py and the app import this module for that side effect, which is why
# these imports look unused (F401 is disabled for this file in pyproject.toml).
from app.db.session import Base
from app.models.audit_log import AuditLog
from app.models.chat import ChatMessage, ChatSession
from app.models.document import Document
from app.models.document_chunk import DocumentChunk
from app.models.embedding_metadata import EmbeddingMetadata
from app.models.llm_usage import LLMUsage
from app.models.user import User

__all__ = [
    "Base",
    "AuditLog",
    "ChatMessage",
    "ChatSession",
    "Document",
    "DocumentChunk",
    "EmbeddingMetadata",
    "LLMUsage",
    "User",
]
