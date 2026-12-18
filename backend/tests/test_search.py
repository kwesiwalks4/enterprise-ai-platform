def _search(client, headers, query="leave"):
    r = client.post("/api/v1/embeddings/search", json={"query": query, "top_k": 10}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["results"]


def test_owner_isolation(client, alice, bob, admin, upload):
    upload(alice, "a.txt", "Leave policy for Alice's team.")
    upload(bob, "b.txt", "Leave policy for Bob's team.")
    assert {r["filename"] for r in _search(client, alice)} == {"a.txt"}
    assert {r["filename"] for r in _search(client, bob)} == {"b.txt"}
    assert {r["filename"] for r in _search(client, admin)} == {"a.txt", "b.txt"}


def test_owner_id_in_every_point(client, alice, upload, fake_vector_store, db):
    from app.models.user import User

    upload(alice, "a.txt", "Leave policy.")
    owner = str(db.query(User).filter_by(email="alice@example.com").one().id)
    points, _ = fake_vector_store.scroll("documents", limit=100)
    assert points and all(p.payload["owner_id"] == owner for p in points)


def test_deleted_documents_not_returned(client, alice, upload):
    doc = upload(alice, "a.txt", "Leave policy.")
    client.delete(f"/api/v1/documents/{doc['id']}", headers=alice)
    assert _search(client, alice) == []


def test_search_before_anything_indexed(client, alice):
    assert _search(client, alice) == []


def test_embedding_status(client, alice, upload):
    doc = upload(alice, "a.txt", "Leave policy.")
    s = client.get(f"/api/v1/embeddings/{doc['id']}/status", headers=alice).json()
    assert s["fully_embedded"] and s["embedded_chunks"] == s["total_chunks"] >= 1
