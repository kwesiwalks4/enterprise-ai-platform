"""Test setup.

Tests run against a real PostgreSQL database (schema built by Alembic, so the
migrations are tested too). Everything external is replaced with an
in-process fake: Qdrant runs in memory, embeddings come from a tiny keyword
model, and the LLM is a scripted fake. No network or GPU is needed.

Set TEST_DATABASE_URL to point at your test database. The default matches
the CI service and `docker compose`-style local Postgres:
    postgresql://postgres:postgres@localhost:5432/enterprise_ai_test
"""
import os
import sys
import tempfile
import types
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/enterprise_ai_test"
)
os.environ.update(
    SECRET_KEY="test-secret-key-that-is-long-enough-for-hs256",
    UPLOAD_DIR=tempfile.mkdtemp(prefix="eai-uploads-"),
    LLM_PROVIDER="groq",
    GROQ_API_KEY="gsk_test",
    ANTHROPIC_API_KEY="sk-ant-test",
    OPENAI_API_KEY="",
    OPENROUTER_API_KEY="",
)

# tiktoken downloads its encoding on first use. Offline (some sandboxes),
# fall back to counting words so chunking still runs.
try:
    import tiktoken

    tiktoken.get_encoding("cl100k_base")
except Exception:  # noqa: BLE001
    fake = types.ModuleType("tiktoken")

    class _WordEncoding:
        def encode(self, text, allowed_special=None, disallowed_special=None):
            return text.split()

    fake.get_encoding = lambda name: _WordEncoding()
    sys.modules["tiktoken"] = fake

from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage, AIMessageChunk  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult  # noqa: E402
from qdrant_client import QdrantClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.llm import factory  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.services import embedding_service, vector_service  # noqa: E402

PASSWORD = "pw-123456"


# --- database ---------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def database():
    """Fresh schema for the run, built by `alembic upgrade head`."""
    from alembic import command
    from alembic.config import Config

    engine = create_engine(os.environ["DATABASE_URL"])
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    except Exception as exc:  # noqa: BLE001
        pytest.exit(f"Cannot reach the test database ({os.environ['DATABASE_URL']}): {exc}", returncode=2)
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables(database):
    yield
    with database.begin() as conn:
        tables = conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname='public' AND tablename <> 'alembic_version'")
        ).scalars()
        conn.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db():
    session = SessionLocal()
    yield session
    session.close()


# --- fakes for external services ----------------------------------------------

VOCAB = ["leave", "remote", "expense", "security", "salary"]


class KeywordEmbedder(embedding_service.EmbeddingProvider):
    """Counts a few keywords: texts sharing a keyword are 'similar'."""

    model_name = "keyword-test"
    dimension = len(VOCAB)

    def embed(self, texts):
        vectors = []
        for t in texts:
            v = [float(t.lower().count(w)) for w in VOCAB]
            vectors.append(v if any(v) else [0.0] * (len(VOCAB) - 1) + [1e-4])
        return vectors


@pytest.fixture(autouse=True)
def fake_vector_store(monkeypatch):
    client = QdrantClient(":memory:")

    def init(self, url=None):
        self.url = "memory"
        self.client = client

    monkeypatch.setattr(vector_service.QdrantService, "__init__", init)
    monkeypatch.setitem(embedding_service.EmbeddingFactory._cache, "minilm", KeywordEmbedder())
    return client


class FakeLLM(BaseChatModel):
    """Scripted chat model that records the prompts it receives."""

    reply: str = "Employees get 25 days of annual leave [1]."
    fail: bool = False
    calls: list = []

    @property
    def _llm_type(self):
        return "fake"

    _USAGE = {"input_tokens": 100, "output_tokens": 10, "total_tokens": 110}

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("429 rate limit reached")
        message = AIMessage(content=self.reply, usage_metadata=self._USAGE)
        return ChatResult(generations=[ChatGeneration(message=message)])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls.append(messages)
        if self.fail:
            raise RuntimeError("429 rate limit reached")
        for word in self.reply.split(" "):
            yield ChatGenerationChunk(message=AIMessageChunk(content=word + " "))
        yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=self._USAGE))


@pytest.fixture(autouse=True)
def fake_llm(monkeypatch):
    llm = FakeLLM(calls=[])
    monkeypatch.setattr(factory, "_build", lambda provider, model: llm)
    return llm


# --- API helpers -------------------------------------------------------------

@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


def _login(client, email, password=PASSWORD):
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def make_user(client):
    def make(email):
        r = client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
        assert r.status_code == 201, r.text
        return _login(client, email)

    return make


@pytest.fixture
def alice(make_user):
    return make_user("alice@example.com")


@pytest.fixture
def bob(make_user):
    return make_user("bob@example.com")


@pytest.fixture
def admin(client, db):
    db.add(User(email="admin@example.com", password_hash=hash_password(PASSWORD), role=UserRole.ADMIN))
    db.commit()
    return _login(client, "admin@example.com")


@pytest.fixture
def upload(client):
    def do(headers, name, content):
        data = content.encode() if isinstance(content, str) else content
        r = client.post("/api/v1/documents/upload", files={"file": (name, data)}, headers=headers)
        assert r.status_code == 201, r.text
        return r.json()

    return do


@pytest.fixture
def login(client):
    return lambda email, password=PASSWORD: _login(client, email, password)
