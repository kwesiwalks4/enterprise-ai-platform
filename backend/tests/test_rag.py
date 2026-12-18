import json
import uuid

import pytest

from app.models.audit_log import AuditLog
from app.models.chat import ChatMessage

S = "/api/v1/chat/sessions"


@pytest.fixture
def docs(alice, bob, upload):
    return {
        "leave": upload(
            alice, "leave.txt", "Leave policy. Employees get 25 days of annual leave. Unused leave carries over."
        )["id"],
        "remote": upload(
            alice, "remote.txt", "Remote work expense policy. Remote staff may claim 500 euros expense."
        )["id"],
        "bob": upload(bob, "b-secret.txt", "CONFIDENTIAL B: leave leave leave. Executives get 60 days leave.")["id"],
    }


@pytest.fixture
def session(client, alice):
    return f"{S}/{client.post(S, headers=alice).json()['id']}/messages"


def test_answer_with_citations_and_metrics(client, alice, docs, session, fake_llm):
    r = client.post(session, json={"content": "How many days of annual leave do I get?"}, headers=alice)
    assert r.status_code == 201, r.text
    ans = r.json()["answer"]
    assert "[1]" in ans["content"] and ans["sources"][0]["filename"] == "leave.txt"
    assert ans["provider"] == "groq" and ans["model"] == "openai/gpt-oss-20b"
    assert ans["prompt_tokens"] == 100 and ans["completion_tokens"] == 10 and float(ans["cost_usd"]) == 0
    system = fake_llm.calls[-1][0].content
    assert "[1] (source: leave.txt" in system and "25 days" in system


def test_other_users_documents_never_reach_the_prompt(client, alice, docs, session, fake_llm):
    ans = client.post(session, json={"content": "leave"}, headers=alice).json()["answer"]
    assert "CONFIDENTIAL B" not in fake_llm.calls[-1][0].content
    assert all(s["filename"] != "b-secret.txt" for s in ans["sources"])


def test_no_match_skips_llm(client, alice, docs, session, fake_llm):
    ans = client.post(session, json={"content": "What is the weather on Mars?"}, headers=alice).json()["answer"]
    assert ans["content"].startswith("I couldn't find") and ans["sources"] == [] and fake_llm.calls == []


def test_no_documents_at_all(client, alice, session, fake_llm):
    ans = client.post(session, json={"content": "leave?"}, headers=alice).json()["answer"]
    assert ans["content"].startswith("I couldn't find") and fake_llm.calls == []


def test_document_filter_and_history(client, alice, docs, session, fake_llm):
    client.post(session, json={"content": "How many days of annual leave do I get?"}, headers=alice)
    ans = client.post(
        session, json={"content": "leave and remote expense?", "document_ids": [docs["remote"]]}, headers=alice
    ).json()["answer"]
    assert {s["filename"] for s in ans["sources"]} == {"remote.txt"}
    history = fake_llm.calls[-1][1:-1]
    assert any("annual leave do I get" in m.content for m in history)


def test_provider_validation_stores_nothing(client, db, alice, session):
    assert client.post(session, json={"content": "leave", "provider": "nope"}, headers=alice).status_code == 400
    assert client.post(session, json={"content": "leave", "provider": "openrouter"}, headers=alice).status_code == 400
    assert db.query(ChatMessage).count() == 0


def test_llm_failure_keeps_question(client, db, alice, docs, session, fake_llm):
    fake_llm.fail = True
    r = client.post(session, json={"content": "leave?"}, headers=alice)
    assert r.status_code == 502 and "rate limit" in r.json()["detail"]
    assert db.query(ChatMessage).count() == 1


def _events(body):
    out = []
    for block in body.strip().split("\n\n"):
        event, data = block.split("\n")
        out.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def test_streaming(client, db, alice, docs, session, fake_llm):
    body = {"content": "How much leave carries over?"}
    with client.stream("POST", session + "/stream", json=body, headers=alice) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        events = _events("".join(r.iter_text()))
    names = [e for e, _ in events]
    assert names[0] == "sources" and names[-1] == "done" and names.count("token") >= 3
    assert events[0][1]["sources"][0]["filename"] == "leave.txt"
    stored = db.get(ChatMessage, uuid.UUID(events[-1][1]["message_id"]))
    assert stored.content == fake_llm.reply and stored.prompt_tokens == 100


def test_streaming_error_event(client, alice, docs, session, fake_llm):
    fake_llm.fail = True
    with client.stream("POST", session + "/stream", json={"content": "leave?"}, headers=alice) as r:
        body = "".join(r.iter_text())
    assert "event: error" in body and "rate limit" in body


def test_rag_queries_audited(client, db, alice, docs, session):
    client.post(session, json={"content": "leave?"}, headers=alice)
    actions = [a.action for a in db.query(AuditLog) if a.action.startswith("RAG_QUERY")]
    assert len(actions) == 1 and docs["leave"] in actions[0]


def test_providers_endpoint(client, alice):
    providers = {p["name"]: p for p in client.get("/api/v1/chat/providers", headers=alice).json()}
    assert providers["groq"]["is_default"] and providers["groq"]["configured"] and providers["groq"]["free"]
    assert providers["ollama"]["configured"] and not providers["openrouter"]["configured"]
