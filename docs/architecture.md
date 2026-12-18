# System architecture

![Architecture](images/architecture.png)

Source: [diagrams/system.mmd](diagrams/system.mmd) (Mermaid). The AWS version is in [deployment.md](deployment.md).

## 1. Services

| Service | Folder | Role | Port |
|---|---|---|---|
| frontend | `frontend/` | React 19 + Vite, served by nginx. nginx also routes `/api/v1/agents` to the agent service and the rest of `/api` to the backend, so the browser sees one origin. | 3000 |
| backend | `backend/` | FastAPI. Auth (JWT, RBAC), document ingestion, embeddings, Qdrant search, the RAG chain, chat history, audit log, usage ledger, Prometheus metrics. | 8000 |
| agent-service | `agent-service/` | LangGraph agents: knowledge, report (PDF), research (documents + web). Stateless; calls the backend's search API with the caller's token. | 8001 |
| rag-service | `rag-service/` | The same RAG built with LlamaIndex, in its own Qdrant collection, for comparison. Optional (`--profile llamaindex`). | 8002 |
| postgres | | Users, documents, chunks, chats, audit log, usage ledger. Schema owned by Alembic. | 5433 |
| qdrant | | Chunk vectors with `owner_id`, `document_id` payload indexes. | 6333 |
| ollama | | Optional local LLM (`--profile local-llm`). | 11434 |
| prometheus, grafana | `infra/monitoring/` | Metrics and a provisioned dashboard (`--profile monitoring`). | 9090, 3001 |

## 2. Flows

### Ingestion (synchronous, inside the upload request)

```
upload → size/type checks → save file (+ S3 copy on AWS) → audit DOCUMENT_UPLOADED
       → extract text (pymupdf, python-docx, BeautifulSoup) → normalise
       → chunk (RecursiveCharacterTextSplitter, 1,000 tokens, 200 overlap, tiktoken)
       → embed (all-MiniLM-L6-v2 by default) → Qdrant upsert with owner_id
       → status PROCESSED
```

### Question answering (RAG chain, LangChain)

```
question → embed → Qdrant search filtered by owner_id (top 4, score ≥ 0.2, ≤ 3,000 tokens)
  ├─ no passages → "I couldn't find anything…" (no LLM call)
  └─ numbered passages + last 6 messages → prompt ("use ONLY the passages, cite [n]")
       → LLM factory (Groq / Ollama / OpenRouter / OpenAI / Anthropic) → streamed tokens (SSE)
       → store answer with sources, tokens, cost, latency → usage ledger → audit RAG_QUERY
       → Prometheus llm_* metrics
```

### Agents (LangGraph state machines)

```
knowledge:  retrieve → grade ─ enough ──────────────→ answer
                          └─ not enough → rewrite → retrieve (once by default)
report:     plan → gather → analyze (one cited section per question) → summarize → compose → (PDF on request)
research:   START ─┬→ search_documents ─┐
                   └→ search_web ───────┴→ synthesize   (runs in parallel; [D1] vs [W1] citations)
```

The agent service never touches the database or Qdrant directly. It forwards the caller's JWT to `POST /api/v1/embeddings/search`, so document access rules live only in the backend. After each run it posts its token counts to `POST /api/v1/usage`.

## 3. Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Agents in a separate service | Different scaling and failure profile (long, multi-call runs); can be deployed and rolled back on its own. | One more container and a network hop per search. |
| Agents call the backend's API instead of Qdrant | One place enforces "users only see their own documents". | Retrieval for agents costs an HTTP call. |
| Hand-built RAG chain with LangChain pieces | Full control of the prompt, citation numbering, context budget and streaming. | More code than a framework query engine; the LlamaIndex service shows the other option. |
| Groq free tier by default, Ollama as fallback | Open-weight models at zero cost; fully local option for private data. | Groq free plan: about 10 requests a minute and 100 a day for gpt-oss-20b, so evaluation needs a local judge. Passages are sent to Groq unless you use Ollama. |
| Skip the LLM when retrieval finds nothing | Saves free-tier quota and makes refusals deterministic. | A question with weak matches gets "not found" rather than a guess, by design. |
| Usage ledger table, separate from messages | Cost reporting must survive chat deletion and include agent runs. | Small duplication of token columns. |
| One uvicorn worker per container | Prometheus counters are per process; scale by adding containers. | Needs more containers for the same throughput as multi-worker. |
| Synchronous ingestion | Simple, and the user sees the result immediately. | Large PDFs block a request; a queue (Celery/RQ or SQS) is the next step at scale. |
| JWT in sessionStorage | Simple, gone when the tab closes. | A production setup would use short-lived tokens with an httpOnly refresh cookie. |

## 4. Security and governance

- Passwords hashed with Argon2 (pwdlib); old bcrypt hashes still verify and are upgraded.
- Public sign-up always creates `EMPLOYEE`; only an admin changes roles, and that is audited.
- Every query is filtered by `owner_id` in Qdrant; soft-deleted documents are excluded.
- Chats are visible only to their owner, admins included (404, not 403, so ids don't leak).
- Audit log: registrations, logins, role changes, uploads, deletions, chat creation and deletion, every RAG query with the documents used.
- Secrets come from `.env` locally and SSM Parameter Store on AWS; `.env.example` files hold placeholders only. Compose refuses to start without `POSTGRES_PASSWORD` and `SECRET_KEY`.
- Containers run as a non-root user.

## 5. Observability

- **Prometheus** scrapes `/metrics` on all three Python services: HTTP requests by route template and status, latency histograms, LLM calls/tokens/cost/latency by provider and model, retrieved chunks per question, agent runs and their duration, process CPU and memory.
- **Grafana** loads `infra/monitoring/grafana/dashboards/platform.json` (18 panels) on start.
- **LangSmith** (optional): set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`; every LangChain/LangGraph step is traced.
- **CloudWatch** on AWS: container logs, 5xx and unhealthy-target alarms, database CPU alarm, monthly budget alert.
- **Quality**: `evaluation/` (Ragas, DeepEval, framework comparison), see [evaluation/README.md](../evaluation/README.md).
