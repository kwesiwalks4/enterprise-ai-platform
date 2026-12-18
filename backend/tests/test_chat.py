import uuid

from app.models.audit_log import AuditLog
from app.models.chat import ChatMessage, ChatSession, MessageRole
from app.services import chat_service

S = "/api/v1/chat/sessions"


def test_session_crud(client, alice):
    s = client.post(S, headers=alice).json()
    assert s["title"] is None
    assert client.post(S, json={"title": "x" * 201}, headers=alice).status_code == 422
    assert client.patch(f"{S}/{s['id']}", json={"title": "Renamed"}, headers=alice).json()["title"] == "Renamed"
    assert client.get(S, headers=alice).json()["total"] == 1
    assert client.delete(f"{S}/{s['id']}", headers=alice).status_code == 204
    assert client.get(S, headers=alice).json()["total"] == 0


def test_sessions_are_private(client, alice, bob, admin):
    s = client.post(S, headers=alice).json()["id"]
    for headers in (bob, admin):
        assert client.get(f"{S}/{s}", headers=headers).status_code == 404
        assert client.post(f"{S}/{s}/messages", json={"content": "hi"}, headers=headers).status_code == 404
        assert client.delete(f"{S}/{s}", headers=headers).status_code == 404
    assert client.get(S, headers=bob).json()["total"] == 0


def test_auto_title_and_blank_message(client, alice):
    s = client.post(S, headers=alice).json()["id"]
    q = "  What is the remote work expense allowance for employees working from home full time?  "
    turn = client.post(f"{S}/{s}/messages", json={"content": q}, headers=alice).json()
    assert turn["question"]["content"] == q.strip()
    title = client.get(f"{S}/{s}", headers=alice).json()["title"]
    assert title.startswith("What is the remote work") and title.endswith("...") and len(title) <= 60
    assert client.post(f"{S}/{s}/messages", json={"content": "   "}, headers=alice).status_code == 422


def test_message_metrics_round_trip_and_history(client, db, alice):
    sid = client.post(S, headers=alice).json()["id"]
    chat = db.get(ChatSession, uuid.UUID(sid))
    chat_service.add_message(db, chat, MessageRole.USER, "q1")
    chat_service.add_message(
        db, chat, MessageRole.ASSISTANT, "a1 [1]",
        sources=[{"filename": "hr.pdf", "number": 1}], provider="groq", model="m",
        prompt_tokens=812, completion_tokens=41, cost_usd=0.003051, latency_ms=1340,
    )
    msgs = client.get(f"{S}/{sid}/messages", headers=alice).json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    assert msgs[1]["sources"][0]["filename"] == "hr.pdf" and float(msgs[1]["cost_usd"]) == 0.003051
    assert [m.content for m in chat_service.recent_messages(db, chat, limit=1)] == ["a1 [1]"]
    assert len(client.get(f"{S}/{sid}/messages?offset=1&limit=1", headers=alice).json()) == 1


def test_delete_cascades_and_is_audited(client, db, alice):
    sid = client.post(S, headers=alice).json()["id"]
    client.post(f"{S}/{sid}/messages", json={"content": "hello"}, headers=alice)
    client.delete(f"{S}/{sid}", headers=alice)
    assert db.query(ChatMessage).filter(ChatMessage.session_id == uuid.UUID(sid)).count() == 0
    actions = [a.action for a in db.query(AuditLog)]
    assert any(a.startswith("CHAT_SESSION_CREATED") for a in actions)
    assert any(a.startswith("CHAT_SESSION_DELETED") for a in actions)
