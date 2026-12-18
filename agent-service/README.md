# agent-service

LangGraph agents over the caller's documents. FastAPI on port 8001; API reference in [docs/api.md](../docs/api.md#agent-service).

| Agent | Graph | File |
|---|---|---|
| Knowledge | `retrieve → grade → (rewrite → retrieve)* → answer` | `app/graphs/knowledge.py` |
| Report | `plan → gather → analyze → summarize → compose`, PDF via `app/pdf.py` | `app/graphs/report.py` |
| Research | `search_documents ∥ search_web → synthesize` | `app/graphs/research.py` |

How it fits in:

- It checks the backend's JWT (same `SECRET_KEY`) and calls `POST /api/v1/embeddings/search` with the caller's token, so it can only see that user's documents. It has no database or Qdrant access of its own.
- After a run that used the LLM it posts the token counts to `POST /api/v1/usage`, so agent runs appear in Admin → Usage and cost.
- LLMs: same providers as the backend (Groq default, Ollama, OpenRouter, OpenAI), any of them per request via `provider` and `model`.
- Web search: `WEB_SEARCH=wikipedia` (default, free, no key), `tavily` (needs `TAVILY_API_KEY`) or `none`. If the search fails the research agent continues with documents only.
- Metrics at `/metrics`: `agent_runs_total`, `agent_run_duration_seconds`, `agent_llm_calls_total`, `agent_llm_tokens_total`.
- LangSmith: `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY` traces every node and LLM call.

Run locally without Docker:

```bash
pip install -r requirements-dev.txt
SECRET_KEY=<same as backend> BACKEND_URL=http://localhost:8000 GROQ_API_KEY=... uvicorn app.main:app --port 8001 --reload
pytest   # offline: scripted LLM, fake search
```
