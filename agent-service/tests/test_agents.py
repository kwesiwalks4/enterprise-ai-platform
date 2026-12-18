from io import BytesIO

from pypdf import PdfReader

from app.graphs.common import NOT_FOUND
from tests.conftest import make_token

A = "/api/v1/agents"


def test_requires_a_valid_token(client):
    assert client.post(f"{A}/knowledge", json={"question": "x"}).status_code in (401, 403)
    bad = {"Authorization": f"Bearer {make_token(secret='someone-elses-key')}"}
    assert client.post(f"{A}/knowledge", json={"question": "x"}, headers=bad).status_code == 401
    expired = {"Authorization": f"Bearer {make_token(exp_in=-10)}"}
    assert client.post(f"{A}/knowledge", json={"question": "x"}, headers=expired).status_code == 401


def test_knowledge_answers_with_citations(client, auth, searches, fake_llm):
    fake_llm.script.update({"exactly YES": "YES", "answer questions": "You get 25 days of annual leave [1]."})
    r = client.post(f"{A}/knowledge", json={"question": "How many days of annual leave?"}, headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["answer"].endswith("[1].")
    assert body["sources"][0]["filename"] == "leave_policy.txt" and body["sources"][0]["ref"] == "1"
    assert [s.split(":")[0] for s in body["steps"]] == ["search", "grade", "answer"]
    assert body["usage"]["llm_calls"] == 2 and body["usage"]["prompt_tokens"] == 100
    assert body["usage"]["provider"] == "groq"
    # the caller's own token is what reaches the backend
    assert searches[0][0] == auth["Authorization"].split()[1]
    # and the run is added to the backend's usage ledger
    assert searches.recorded == [("knowledge", body["usage"])]


def test_knowledge_rewrites_the_query_once_when_results_miss(client, auth, searches, fake_llm):
    fake_llm.script.update(
        {
            "exactly YES": lambda user: "YES" if "home office" in user else "NO",
            "search query": "remote home office allowance",
            "answer questions": "500 EUR [1].",
        }
    )
    r = client.post(f"{A}/knowledge", json={"question": "What is the WFH stipend?"}, headers=auth)
    steps = [s.split(":")[0] for s in r.json()["steps"]]
    assert steps == ["search", "grade", "rewrite", "search", "grade", "answer"]
    assert searches[1][1] == "remote home office allowance"


def test_knowledge_not_found_spends_no_answer_call(client, auth, searches, fake_llm):
    fake_llm.script.update({"exactly YES": "NO", "search query": "zebra migration"})
    r = client.post(f"{A}/knowledge", json={"question": "zebra migration patterns"}, headers=auth)
    body = r.json()
    assert body["answer"] == NOT_FOUND and body["sources"] == []
    assert body["usage"]["llm_calls"] == 1  # just the rewrite; grading nothing is free


def test_report_plans_gathers_and_cites(client, auth, searches, fake_llm):
    fake_llm.script.update(
        {
            "plan a short": "1. How much annual leave do employees get?\n2. What remote work allowance exists?\n3. Zebra policy?",
            # checked in order: the summary prompt also mentions "report sections"
            "executive summary": "Leave is 25 days [1] and remote staff get 500 EUR [2].",
            "report section": lambda user: "Covered [" + user.split("\n[")[1].split("]")[0] + "].",
        }
    )
    r = client.post(f"{A}/report", json={"topic": "Employee benefits"}, headers=auth)
    assert r.status_code == 200, r.text
    md = r.json()["markdown"]
    assert md.startswith("# Employee benefits")
    assert "## How much annual leave do employees get?" in md and "Covered [1]." in md
    assert "## Zebra policy?" in md and "The documents don't cover this." in md
    assert "- [1] leave_policy.txt" in md and "- [2] remote_work_policy.txt" in md
    assert r.json()["usage"]["llm_calls"] == 4  # plan + 2 sections + summary (the empty section is free)


def test_report_pdf(client, auth):
    md = "# Benefits – 2026\n\n## Summary\n\nLeave is **25 days** [1] — “generous”.\n\n- [1] leave_policy.txt\n"
    r = client.post(f"{A}/report/pdf", json={"markdown": md, "title": "Benefits 2026"}, headers=auth)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert 'filename="benefits-2026.pdf"' in r.headers["content-disposition"]
    text = PdfReader(BytesIO(r.content)).pages[0].extract_text()
    assert "Benefits - 2026" in text and "25 days" in text


def test_research_combines_documents_and_web(client, auth, searches, fake_llm):
    fake_llm.script.update({"research summary": "Kestrel gives 25 days [D1]; leave is paid time off [W1]."})
    r = client.post(f"{A}/research", json={"question": "annual leave"}, headers=auth)
    body = r.json()
    refs = [s["ref"] for s in body["sources"]]
    assert "D1" in refs and "W1" in refs
    assert body["sources"][-1]["url"].startswith("https://en.wikipedia.org/")
    system, user = fake_llm.calls[-1]
    assert "[D1] (source: leave_policy.txt)" in user and "[W1] (source: Annual leave)" in user


def test_research_without_web(client, auth, searches, fake_llm):
    fake_llm.script.update({"research summary": "From documents only [D1]."})
    body = client.post(f"{A}/research", json={"question": "annual leave", "use_web": False}, headers=auth).json()
    assert all(s["ref"].startswith("D") for s in body["sources"]) and "web: off" in body["steps"]


def test_llm_failure_is_a_502(client, auth, searches, monkeypatch):
    from app import llm

    class Broken:
        def invoke(self, *_):
            raise RuntimeError("rate limited")

    monkeypatch.setattr(llm, "get_llm", lambda *a, **k: Broken())
    r = client.post(f"{A}/knowledge", json={"question": "annual leave days"}, headers=auth)
    assert r.status_code == 502 and "rate limited" in r.json()["detail"]


def test_unknown_provider_is_a_400(client, auth):
    r = client.post(f"{A}/knowledge", json={"question": "x", "provider": "nope"}, headers=auth)
    assert r.status_code == 400 and "Unknown LLM provider" in r.json()["detail"]


def test_metrics(client, auth, searches, fake_llm):
    fake_llm.script.update({"exactly YES": "YES", "answer questions": "25 days [1]."})
    client.post(f"{A}/knowledge", json={"question": "annual leave days"}, headers=auth)
    text = client.get("/metrics").text
    assert 'agent_runs_total{agent="knowledge",outcome="ok"}' in text
    assert "agent_llm_tokens_total" in text and "process_resident_memory_bytes" in text
