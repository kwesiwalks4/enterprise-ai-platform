# API reference

Three services, each with interactive OpenAPI docs:

| Service | Local URL | Docs |
|---|---|---|
| backend (FastAPI) | http://localhost:8000 | http://localhost:8000/docs |
| agent-service (LangGraph) | http://localhost:8001 | http://localhost:8001/docs |
| rag-service (LlamaIndex, optional) | http://localhost:8002 | http://localhost:8002/docs |

Through the web app (http://localhost:3000, and the load balancer on AWS), nginx sends `/api/v1/agents/*` to the agent service and every other `/api/*` path to the backend. `/metrics` is not exposed through nginx.

## Conventions

- **Auth:** `Authorization: Bearer <JWT>` from `POST /api/v1/auth/login`. The token carries `sub` (user id) and `role`, and expires after 30 minutes. All three services check the same token with the shared `SECRET_KEY`.
- **Roles:** `EMPLOYEE` (default for sign-ups), `MANAGER`, `ADMIN`. The first admin comes from `python -m app.scripts.create_admin <email>`.
- **Ownership:** documents, chunks, vectors and chats belong to one user. Searches, RAG answers and agents only ever see the caller's own documents (a Qdrant `owner_id` filter). Admins can open other users' documents by id, but not their chats.
- **Errors:** `{"detail": "..."}`. 400 bad input or config, 401 missing or invalid token, 403 wrong role, 404 not found (also for other users' chats), 413 file too large, 422 validation, 502 the LLM provider failed.

## Backend

| Area | Method | Path | Who | What it does |
|---|---|---|---|---|
| Root | `GET` | `/health` | anyone | Liveness check (used by Docker and ECS). |
| Root | `GET` | `/metrics` | internal | Prometheus metrics. |
| Auth | `POST` | `/api/v1/auth/register` | anyone | Create an `EMPLOYEE` account. |
| Auth | `POST` | `/api/v1/auth/login` | anyone | Returns `access_token`. Old bcrypt hashes are upgraded to Argon2 on login. |
| Users | `GET` | `/api/v1/users/me` | signed in | Your profile. |
| Users | `PATCH` | `/api/v1/users/{user_id}/role` | ADMIN | Change a role (audited; admins cannot demote themselves). |
| Documents | `POST` | `/api/v1/documents/upload` | signed in | Upload PDF, DOCX, TXT or HTML (≤50 MB). Extracts, chunks (1,000 tokens, 200 overlap), embeds and indexes it; copies the original to S3 when `S3_BUCKET` is set. |
| Documents | `GET` | `/api/v1/documents/` | signed in | Your documents, paginated. |
| Documents | `GET` | `/api/v1/documents/{doc_id}` | owner or ADMIN | Details. |
| Documents | `GET` | `/api/v1/documents/{doc_id}/status` | owner or ADMIN | Processing status. |
| Documents | `GET` | `/api/v1/documents/{doc_id}/chunks` | owner or ADMIN | The chunks. |
| Documents | `DELETE` | `/api/v1/documents/{doc_id}` | owner or ADMIN | Soft delete; it stops appearing in answers. |
| Embeddings | `POST` | `/api/v1/embeddings/{doc_id}/generate` | owner or ADMIN | Re-embed with another model (`minilm`, `bge`, `openai`). |
| Embeddings | `GET` | `/api/v1/embeddings/{doc_id}/status` | owner or ADMIN | Embedded vs total chunks. |
| Embeddings | `POST` | `/api/v1/embeddings/search` | signed in | Semantic search over your chunks (no LLM). The agents use this. |
| Chat | `POST` | `/api/v1/chat/sessions` | signed in | New chat. |
| Chat | `GET` | `/api/v1/chat/sessions` | signed in | Your chats. |
| Chat | `GET` / `PATCH` / `DELETE` | `/api/v1/chat/sessions/{session_id}` | chat owner | Read with messages, rename, delete. |
| Chat | `GET` | `/api/v1/chat/sessions/{session_id}/messages` | chat owner | Messages. |
| Chat | `POST` | `/api/v1/chat/sessions/{session_id}/messages` | chat owner | Ask a question; returns the stored question and the cited answer with sources, provider, model, tokens, cost and latency. |
| Chat | `POST` | `/api/v1/chat/sessions/{session_id}/messages/stream` | chat owner | Same, as server-sent events: `sources`, then `token`…, then `done` (or `error`). |
| Chat | `GET` | `/api/v1/chat/providers` | signed in | Which LLM providers are configured, their default models and whether they are free. |
| Admin | `GET` | `/api/v1/admin/usage?days=30` | ADMIN, MANAGER | Answers, agent runs, LLM calls, tokens and estimated cost by source, provider and model. Aggregates only. |
| Admin | `GET` | `/api/v1/admin/audit-logs?action=&user_id=&page=` | ADMIN | Who did what, newest first. |
| Admin | `GET` | `/api/v1/admin/users` | ADMIN | All users. |
| Usage | `POST` | `/api/v1/usage` | signed in | Used by the agent service to add an agent run to the caller's usage. `source` must be `agent:<name>`. |

Ask a question:

```bash
TOKEN=$(curl -s localhost:8000/api/v1/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"..."}' | jq -r .access_token)
SID=$(curl -s -X POST localhost:8000/api/v1/chat/sessions -H "Authorization: Bearer $TOKEN" | jq -r .id)
curl -s localhost:8000/api/v1/chat/sessions/$SID/messages -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"content":"How many days of annual leave do I get?"}' | jq .answer
```

Optional body fields: `provider`, `model` (pick another LLM for this answer), `top_k`, `document_ids` (only search these documents).

## Agent service

| Method | Path | What it does | LLM calls |
|---|---|---|---|
| `GET` | `/api/v1/agents` | The agents and the default provider. | 0 |
| `POST` | `/api/v1/agents/knowledge` | `{question, top_k?}`. Search → grade whether the passages answer it → rewrite the query and search again if not (once by default) → cited answer. | 1 to 4 |
| `POST` | `/api/v1/agents/report` | `{topic, max_sections?}`. Plan up to 4 questions → search for each → write one cited section each → executive summary → Markdown with a numbered source list. | about 6 |
| `POST` | `/api/v1/agents/report/pdf` | `{markdown, title}`. Renders a report as PDF. | 0 |
| `POST` | `/api/v1/agents/research` | `{question, use_web?}`. Searches your documents and the web in parallel, then writes a summary citing `[D1]` (documents) and `[W1]` (web). | 1 |
| `GET` | `/health`, `/metrics` | Health and Prometheus metrics. | 0 |

All run endpoints accept optional `provider` and `model`, and return `steps` (what the graph did), `sources` and `usage` (provider, model, LLM calls, tokens, latency). Each run is also added to the backend's usage ledger.

## rag-service (LlamaIndex)

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/v1/llamaindex/ingest` | Upload TXT, MD or PDF into the LlamaIndex pipeline. Re-uploading a file name replaces it. |
| `POST` | `/api/v1/llamaindex/query` | `{question, top_k?}`. Answer with sources. |
| `POST` | `/api/v1/llamaindex/retrieve` | Retrieval only, no LLM (used by `evaluation/compare_frameworks.py`). |
| `GET` | `/health`, `/metrics` | Health and Prometheus metrics. |
