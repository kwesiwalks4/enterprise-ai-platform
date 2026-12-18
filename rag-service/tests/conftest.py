"""Offline: in-memory Qdrant, a word-hashing embedder and LlamaIndex's MockLLM."""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-the-rag-service-tests")

import hashlib  # noqa: E402
import time  # noqa: E402

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from llama_index.core.embeddings import BaseEmbedding  # noqa: E402
from llama_index.core.llms import MockLLM  # noqa: E402
from qdrant_client import QdrantClient  # noqa: E402

from app import pipeline  # noqa: E402
from app.config import settings  # noqa: E402

DIM = 64


class WordHashEmbedding(BaseEmbedding):
    """Bag of words hashed into 64 buckets: texts sharing words are close."""

    def _vec(self, text):
        v = [0.0] * DIM
        for w in text.lower().split():
            w = w.strip(".,?!:;()\"'")
            if len(w) > 3:
                v[int(hashlib.md5(w.encode(), usedforsecurity=False).hexdigest(), 16) % DIM] += 1.0
        return v if any(v) else [1e-6] * DIM

    def _get_query_embedding(self, query):
        return self._vec(query)

    def _get_text_embedding(self, text):
        return self._vec(text)

    async def _aget_query_embedding(self, query):
        return self._vec(query)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    client = QdrantClient(":memory:")
    monkeypatch.setattr(pipeline, "qdrant", lambda: client)
    monkeypatch.setattr(pipeline, "embed_model", lambda: WordHashEmbedding())
    llm = MockLLM()
    monkeypatch.setattr(pipeline, "llm", lambda: llm)
    return client


def token(sub):
    return {
        "Authorization": "Bearer "
        + jwt.encode(
            {"sub": sub, "role": "EMPLOYEE", "exp": int(time.time()) + 600}, settings.SECRET_KEY, algorithm="HS256"
        )
    }


@pytest.fixture
def client():
    from app.main import app

    return TestClient(app)
