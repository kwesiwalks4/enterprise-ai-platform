"""Governance (usage, audit log, users), Prometheus metrics and the S3 copy."""
import pytest

from app.core.config import settings

S = "/api/v1/chat/sessions"


@pytest.fixture
def answered(client, alice, upload):
    upload(alice, "leave.txt", "Leave policy. Employees get 25 days of annual leave.")
    url = f"{S}/{client.post(S, headers=alice).json()['id']}/messages"
    r = client.post(url, json={"content": "How many days of annual leave?"}, headers=alice)
    assert r.status_code == 201, r.text
    return r.json()


def test_usage_totals_by_model(client, admin, answered):
    r = client.get("/api/v1/admin/usage", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answers"] == 1 and body["active_users"] == 1
    assert body["prompt_tokens"] == 100 and body["completion_tokens"] == 10
    row = body["by_model"][0]
    assert (row["source"], row["provider"], row["model"], row["answers"]) == ("chat", "groq", "openai/gpt-oss-20b", 1)
    assert row["avg_latency_ms"] is not None


def test_usage_survives_chat_deletion(client, admin, alice, answered):
    session = answered["question"]["session_id"]
    assert client.delete(f"{S}/{session}", headers=alice).status_code in (200, 204)
    assert client.get("/api/v1/admin/usage", headers=admin).json()["answers"] == 1


def test_agent_usage_is_recorded(client, admin, alice):
    body = {"source": "agent:report", "provider": "groq", "model": "openai/gpt-oss-20b", "llm_calls": 5,
            "prompt_tokens": 1500, "completion_tokens": 400, "latency_ms": 9000}
    r = client.post("/api/v1/usage", json=body, headers=alice)
    assert r.status_code == 201 and float(r.json()["cost_usd"]) == 0  # Groq free tier
    assert client.post("/api/v1/usage", json={**body, "source": "chat"}, headers=alice).status_code == 422
    assert client.post("/api/v1/usage", json=body).status_code in (401, 403)
    rows = client.get("/api/v1/admin/usage", headers=admin).json()["by_model"]
    assert rows[0]["source"] == "agent:report" and rows[0]["llm_calls"] == 5


def test_usage_open_to_managers_not_employees(client, alice, login, db):
    from app.models.user import User, UserRole

    assert client.get("/api/v1/admin/usage", headers=alice).status_code == 403
    db.query(User).filter(User.email == "alice@example.com").update({"role": UserRole.MANAGER})
    db.commit()
    manager = login("alice@example.com")  # role is read from the new token
    assert client.get("/api/v1/admin/usage", headers=manager).status_code == 200
    assert client.get("/api/v1/admin/audit-logs", headers=manager).status_code == 403


def test_audit_log_records_upload_query_and_delete(client, admin, alice, upload, answered):
    doc = upload(alice, "other.txt", "Something else entirely.")
    assert client.delete(f"/api/v1/documents/{doc['id']}", headers=alice).status_code == 200
    r = client.get("/api/v1/admin/audit-logs", headers=admin)
    assert r.status_code == 200
    actions = [e["action"].split()[0] for e in r.json()["items"]]
    for expected in ("DOCUMENT_UPLOADED", "RAG_QUERY", "DOCUMENT_DELETED"):
        assert expected in actions
    filtered = client.get("/api/v1/admin/audit-logs?action=rag_query", headers=admin).json()
    assert filtered["total"] == 1
    assert filtered["items"][0]["user_email"] == "alice@example.com"


def test_admin_user_list(client, admin, alice):
    r = client.get("/api/v1/admin/users", headers=admin)
    assert {u["email"] for u in r.json()} == {"admin@example.com", "alice@example.com"}
    assert client.get("/api/v1/admin/users", headers=alice).status_code == 403


def test_metrics_endpoint(client, answered):
    text = client.get("/metrics").text
    assert 'http_requests_total{method="POST",route="/api/v1/chat/sessions/{session_id}/messages",status="201"}' in text
    assert 'llm_calls_total{model="openai/gpt-oss-20b",outcome="ok",provider="groq"}' in text
    assert "llm_tokens_total" in text and "process_resident_memory_bytes" in text


def test_s3_copy_only_when_configured(client, alice, upload, monkeypatch):
    calls = []

    class FakeS3:
        def upload_file(self, path, bucket, key, ExtraArgs=None):  # noqa: N803 — boto's name
            calls.append((bucket, key))

    import boto3

    monkeypatch.setattr(boto3, "client", lambda *a, **k: FakeS3())
    upload(alice, "a.txt", "no bucket configured")
    assert calls == []
    monkeypatch.setattr(settings, "S3_BUCKET", "kb-uploads")
    upload(alice, "b.txt", "bucket configured")
    assert len(calls) == 1 and calls[0][0] == "kb-uploads" and calls[0][1].startswith("uploads/")
