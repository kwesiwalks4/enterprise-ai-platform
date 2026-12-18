"""Tools the agents use: search the caller's documents (through the backend)
and search the web (Wikipedia by default, Tavily optionally)."""

from __future__ import annotations

import httpx

from app.config import settings

# Wikimedia asks API clients to identify themselves.
USER_AGENT = "enterprise-ai-platform-agent/1.0 (portfolio project)"


class BackendError(RuntimeError):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code


def _client() -> httpx.Client:
    # A function so tests can swap the transport.
    return httpx.Client(base_url=settings.BACKEND_URL, timeout=30)


def search_documents(token: str, query: str, top_k: int | None = None) -> list[dict]:
    """Semantic search over the caller's own documents. Each hit has
    filename, document_id, chunk_id, score and content."""
    with _client() as http:
        r = http.post(
            "/api/v1/embeddings/search",
            json={"query": query, "top_k": top_k or settings.AGENT_TOP_K},
            headers={"Authorization": f"Bearer {token}"},
        )
    if r.status_code != 200:
        raise BackendError(r.status_code, f"Document search failed ({r.status_code}): {r.text[:200]}")
    return [h for h in r.json()["results"] if h.get("content")]


def record_usage(token: str, agent: str, usage: dict) -> None:
    """Add this run to the backend's usage ledger (Admin > Usage and cost).
    Best effort: a failure here must not fail the user's request."""
    body = {
        "source": f"agent:{agent}",
        **{k: usage[k] for k in ("provider", "model", "llm_calls", "prompt_tokens", "completion_tokens", "latency_ms")},
    }
    try:
        with _client() as http:
            http.post("/api/v1/usage", json=body, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError:
        pass


def _web_client() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT})


def search_web(query: str, limit: int | None = None) -> list[dict]:
    """Returns [{title, url, content}]. Empty when web search is off or fails:
    the research agent still answers from the documents."""
    limit = limit or settings.WEB_RESULTS
    try:
        if settings.WEB_SEARCH == "tavily" and settings.TAVILY_API_KEY:
            return _tavily(query, limit)
        if settings.WEB_SEARCH == "wikipedia":
            return _wikipedia(query, limit)
    except httpx.HTTPError:
        return []
    return []


def _wikipedia(query: str, limit: int) -> list[dict]:
    with _web_client() as http:
        r = http.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "formatversion": 2,
                "generator": "search",
                "gsrsearch": query,
                "gsrlimit": limit,
                "prop": "extracts|info",
                "exintro": 1,
                "explaintext": 1,
                "inprop": "url",
            },
        )
        r.raise_for_status()
    pages = sorted(r.json().get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    return [
        {"title": p["title"], "url": p.get("fullurl", ""), "content": p.get("extract", "")[:1500]}
        for p in pages
        if p.get("extract")
    ]


def _tavily(query: str, limit: int) -> list[dict]:
    with _web_client() as http:
        r = http.post(
            "https://api.tavily.com/search",
            json={"query": query, "max_results": limit},
            headers={"Authorization": f"Bearer {settings.TAVILY_API_KEY}"},
        )
        r.raise_for_status()
    return [
        {"title": x.get("title", ""), "url": x.get("url", ""), "content": x.get("content", "")[:1500]}
        for x in r.json().get("results", [])
    ]
