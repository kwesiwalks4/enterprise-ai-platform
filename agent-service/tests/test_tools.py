import httpx
import pytest

from app import llm, tools
from app.config import settings


def _mock(monkeypatch, handler, name="_client", **client_kwargs):
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(tools, name, lambda: httpx.Client(transport=transport, **client_kwargs))


def test_search_documents_forwards_token_and_drops_empty_hits(monkeypatch):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["url"] = str(request.url)
        return httpx.Response(
            200,
            json={"results": [{"content": "text", "filename": "a.txt", "score": 0.5}, {"content": None, "score": 0.1}]},
        )

    _mock(monkeypatch, handler, base_url="http://backend:8000")
    hits = tools.search_documents("tok", "leave")
    assert seen["auth"] == "Bearer tok" and seen["url"].endswith("/api/v1/embeddings/search")
    assert len(hits) == 1


def test_search_documents_error(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(401, json={"detail": "Invalid token"}), base_url="http://b")
    with pytest.raises(tools.BackendError) as err:
        tools.search_documents("tok", "q")
    assert err.value.status_code == 401


def test_wikipedia_search(monkeypatch):
    def handler(request):
        assert request.url.host == "en.wikipedia.org"
        return httpx.Response(
            200,
            json={
                "query": {
                    "pages": [
                        {"index": 2, "title": "B", "fullurl": "https://en.wikipedia.org/wiki/B", "extract": "bee"},
                        {"index": 1, "title": "A", "fullurl": "https://en.wikipedia.org/wiki/A", "extract": "ay"},
                        {"index": 3, "title": "Empty", "fullurl": "x"},
                    ]
                }
            },
        )

    _mock(monkeypatch, handler, name="_web_client")
    assert [p["title"] for p in tools.search_web("q")] == ["A", "B"]


def test_web_search_failure_or_off_returns_nothing(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(503), name="_web_client")
    assert tools.search_web("q") == []
    monkeypatch.setattr(settings, "WEB_SEARCH", "none")
    assert tools.search_web("q") == []


def test_tavily(monkeypatch):
    monkeypatch.setattr(settings, "WEB_SEARCH", "tavily")
    monkeypatch.setattr(settings, "TAVILY_API_KEY", "tvly-test")

    def handler(request):
        assert request.headers["authorization"] == "Bearer tvly-test"
        return httpx.Response(200, json={"results": [{"title": "T", "url": "https://t", "content": "c"}]})

    _mock(monkeypatch, handler, name="_web_client")
    assert tools.search_web("q") == [{"title": "T", "url": "https://t", "content": "c"}]


def test_llm_resolve(monkeypatch):
    assert llm.resolve(None, None) == ("groq", "openai/gpt-oss-20b")
    assert llm.resolve("ollama", None) == ("ollama", settings.OLLAMA_MODEL)
    with pytest.raises(llm.LLMConfigError, match="OPENROUTER_API_KEY"):
        llm.resolve("openrouter", None)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "k")
    with pytest.raises(llm.LLMConfigError, match="needs a model"):
        llm.resolve("openai", None)
    built = llm.get_llm("ollama", "qwen3:8b")
    assert built.model_name == "qwen3:8b" and "/v1" in str(built.openai_api_base)


def test_record_usage_posts_to_backend_and_never_raises(monkeypatch):
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["body"] = request.content
        return httpx.Response(201, json={})

    _mock(monkeypatch, handler, base_url="http://backend:8000")
    usage = {
        "provider": "groq",
        "model": "m",
        "llm_calls": 2,
        "prompt_tokens": 10,
        "completion_tokens": 3,
        "latency_ms": 5,
    }
    tools.record_usage("tok", "report", usage)
    assert seen["path"] == "/api/v1/usage" and b'"source":"agent:report"' in seen["body"]

    def boom(request):
        raise httpx.ConnectError("down")

    _mock(monkeypatch, boom, base_url="http://backend:8000")
    tools.record_usage("tok", "report", usage)  # no exception
