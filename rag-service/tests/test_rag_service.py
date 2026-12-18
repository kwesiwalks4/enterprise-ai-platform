from tests.conftest import token

INGEST, Q = "/api/v1/llamaindex/ingest", "/api/v1/llamaindex/query"
ALICE, BOB = token("alice"), token("bob")


def ingest(client, headers, name, text):
    r = client.post(INGEST, files={"file": (name, text.encode())}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_ingest_and_query_with_sources(client):
    out = ingest(client, ALICE, "leave.txt", "Annual leave policy. Employees receive 25 days of annual leave.")
    assert out == {"filename": "leave.txt", "pages": 1, "chunks": 1}
    ingest(client, ALICE, "travel.md", "# Travel\nEconomy class flights only for trips under six hours.")
    r = client.post(Q, json={"question": "How many days of annual leave?", "top_k": 1}, headers=ALICE)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["framework"] == "llamaindex" and body["answer"]
    assert [s["filename"] for s in body["sources"]] == ["leave.txt"]
    assert "25 days" in body["sources"][0]["preview"]


def test_users_only_see_their_own_chunks(client):
    ingest(client, BOB, "secret.txt", "Executive bonus pool is confidential: annual leave sixty days.")
    r = client.post(Q, json={"question": "annual leave days"}, headers=ALICE)
    assert r.json()["sources"] == []
    assert r.json()["answer"].startswith("I couldn't find")
    assert client.post(Q, json={"question": "annual leave days"}, headers=BOB).json()["sources"]


def test_owner_id_is_not_sent_to_the_llm_or_embedded(client, offline):
    ingest(client, ALICE, "a.txt", "Remote staff get a 500 EUR allowance.")
    point = offline.scroll("llamaindex_chunks", limit=1)[0][0]
    assert point.payload["owner_id"] == "alice"
    import json

    node = json.loads(point.payload["_node_content"])
    assert "owner_id" in node["excluded_llm_metadata_keys"]


def test_rejects_bad_input(client):
    assert client.post(INGEST, files={"file": ("x.exe", b"MZ")}, headers=ALICE).status_code == 400
    assert client.post(INGEST, files={"file": ("x.txt", b"")}, headers=ALICE).status_code == 400
    assert client.post(Q, json={"question": "x"}).status_code in (401, 403)
    bad = {"Authorization": "Bearer not-a-jwt"}
    assert client.post(Q, json={"question": "x"}, headers=bad).status_code == 401


def test_metrics(client):
    ingest(client, ALICE, "leave.txt", "Annual leave is 25 days.")
    client.post(Q, json={"question": "annual leave"}, headers=ALICE)
    assert 'llamaindex_queries_total{outcome="ok"}' in client.get("/metrics").text


def test_retrieve_only(client):
    ingest(client, ALICE, "leave.txt", "Annual leave policy. Employees receive 25 days of annual leave.")
    r = client.post("/api/v1/llamaindex/retrieve", json={"question": "annual leave"}, headers=ALICE)
    assert r.status_code == 200 and r.json()["sources"][0]["filename"] == "leave.txt"


def test_reupload_replaces(client, offline):
    ingest(client, ALICE, "leave.txt", "Annual leave is 20 days.")
    ingest(client, ALICE, "leave.txt", "Annual leave is 25 days.")
    ingest(client, BOB, "leave.txt", "Bob's copy.")
    assert offline.count("llamaindex_chunks").count == 2
