"""Agent tests run offline: a scripted fake LLM, a fake document search and
a fake web search. No backend, model provider or network needed."""

import os

os.environ.setdefault("SECRET_KEY", "test-secret-key-for-the-agent-service-tests")
os.environ.setdefault("GROQ_API_KEY", "test-key")

import time  # noqa: E402

import jwt  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402

from app import llm, tools  # noqa: E402
from app.config import settings  # noqa: E402

DOCS = [
    {
        "filename": "leave_policy.txt",
        "document_id": "d1",
        "chunk_id": "c1",
        "score": 0.8,
        "content": "Employees get 25 days of annual leave. Up to 5 unused days carry over.",
    },
    {
        "filename": "remote_work_policy.txt",
        "document_id": "d2",
        "chunk_id": "c2",
        "score": 0.6,
        "content": "Remote staff can claim a 500 EUR home office allowance once.",
    },
]


class ScriptedLLM(BaseChatModel):
    """Answers by looking at the system prompt. ``script`` maps a phrase in
    the system prompt to a reply; ``calls`` records (system, user)."""

    script: dict
    calls: list

    @property
    def _llm_type(self):
        return "scripted"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        system, user = messages[0].content, messages[-1].content
        self.calls.append((system, user))
        reply = next((r(user) if callable(r) else r for k, r in self.script.items() if k in system), "OK")
        msg = AIMessage(reply, usage_metadata={"input_tokens": 50, "output_tokens": 5, "total_tokens": 55})
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture
def fake_llm(monkeypatch):
    model = ScriptedLLM(script={}, calls=[])
    monkeypatch.setattr(llm, "get_llm", lambda provider=None, model_id=None, **_: model)
    return model


@pytest.fixture
def searches(monkeypatch):
    """Fake backend search: returns DOCS whose text shares a word with the
    query. Records (token, query)."""

    class Seen(list):
        pass

    seen = Seen()

    def search(token, query, top_k=None):
        seen.append((token, query))
        words = {w.lower().strip("?.,") for w in query.split() if len(w) > 3}
        return [d for d in DOCS if words & set(d["content"].lower().replace(".", "").split())]

    monkeypatch.setattr(tools, "search_documents", search)
    seen.recorded = []  # runs reported to the backend's usage ledger
    monkeypatch.setattr(tools, "record_usage", lambda token, agent, usage: seen.recorded.append((agent, usage)))
    monkeypatch.setattr(
        tools,
        "search_web",
        lambda q, limit=None: [
            {
                "title": "Annual leave",
                "url": "https://en.wikipedia.org/wiki/Annual_leave",
                "content": "Annual leave is paid time off work granted by employers.",
            }
        ],
    )
    return seen


def make_token(sub="user-1", role="EMPLOYEE", secret=None, exp_in=600):
    return jwt.encode(
        {"sub": sub, "role": role, "exp": int(time.time()) + exp_in},
        secret or settings.SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )


@pytest.fixture
def auth():
    return {"Authorization": f"Bearer {make_token()}"}


@pytest.fixture
def client():
    from app.main import app

    return TestClient(app)
