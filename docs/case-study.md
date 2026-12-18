# Case study: an enterprise knowledge assistant on a zero-dollar model budget

*Portfolio write-up. Also works as the draft of a technical blog post.*

## The business problem

Companies keep their answers in documents: leave policies, expense rules, security standards, onboarding guides. Finding one answer means knowing which document holds it, opening it and reading. HR and IT answer the same questions every week.

The goal was a platform where employees upload documents and ask questions in plain language, getting answers that cite the exact passage, while:

- each person only ever sees answers from documents they are allowed to see,
- admins can see who asked what and what it cost,
- answer quality is measured, not assumed,
- the whole thing runs on free model tiers or entirely on local hardware.

## What I built

- **Backend (FastAPI, PostgreSQL, Qdrant):** JWT auth with three roles, document ingestion (PDF, Word, TXT, HTML), token-aware chunking, local embeddings, owner-filtered semantic search, and a RAG chain that streams cited answers.
- **Multi-LLM factory:** Groq's free tier (open-weight gpt-oss-20b) by default, Ollama for fully local runs, OpenRouter, OpenAI and Anthropic by configuration.
- **Agent service (LangGraph):** a knowledge agent that checks its own retrieval and retries with a rewritten query, a report agent that plans, gathers, writes cited sections and exports a PDF, and a research agent that combines internal documents with a web search.
- **LlamaIndex service:** the same RAG built a second way, to compare frameworks on the same data.
- **React frontend:** chat with streaming and clickable citations, documents, agents, and an admin page with usage, cost, users and the audit log.
- **Quality and operations:** a 30-question golden set with Ragas and DeepEval scoring, Prometheus metrics and a Grafana dashboard, optional LangSmith tracing, GitHub Actions CI, and Terraform for AWS (ECS Fargate, RDS, S3, CloudWatch) with an OIDC deploy pipeline.

## Architecture decisions

**1. Access control lives in one place.** Every vector in Qdrant carries `owner_id` and every search filters on it. The agent service does not get its own database or vector access: it calls the backend's search API with the user's own token. A bug in an agent can't leak another user's documents, because the agent never sees them. Tests check this for chat, search, agents and the LlamaIndex service.

**2. A hand-built RAG chain instead of a framework query engine.** I needed citation numbers that match the source list, a hard context budget (Groq's free plan allows about 8,000 tokens a minute), chat history and token streaming. Small LangChain pieces made each of these explicit. Building the same pipeline in LlamaIndex afterwards ([comparison](langchain-vs-llamaindex.md)) confirmed the trade: LlamaIndex reached a working pipeline in about half the code, but every one of those requirements needed customisation.

**3. Don't call the model when there's nothing to say.** If retrieval finds nothing above the score threshold, the system answers "I couldn't find anything about this in your documents" without an LLM call. Refusals become deterministic and the free quota goes further. The evaluation set has four unanswerable questions to keep this honest.

**4. Agents as explicit state machines.** LangGraph graphs with named steps (`retrieve → grade → rewrite → answer`) instead of an open-ended tool-calling loop. Each run returns the steps it took, the number of LLM calls and the tokens used, so behaviour and cost are predictable. The report agent's cost is bounded (plan + one call per section + summary), and sections with no supporting passages are skipped rather than invented.

**5. Cost is a ledger, not a log line.** Token counts and estimated cost are written to an `llm_usage` table for every chat answer and agent run. I first computed usage from chat messages, then found that deleting a chat erased its cost. The ledger fixed that and let agent runs be counted too.

**6. Cloud on a $100 credit.** No NAT gateway (tasks get public IPs, security groups allow only the load balancer in), the smallest Fargate and RDS sizes, Fargate Spot, Qdrant Cloud's free cluster instead of a stateful vector database, secrets in free SSM parameters, and GitHub OIDC instead of long-lived AWS keys. Pricing it out showed the load balancer and public IPv4 addresses cost more than the containers, so the `paused` switch removes the load balancer and stops the database too: about $62 a month always on, about $3 paused. The budget alert counts usage before credits, otherwise it would show $0 while the credit drains.

## Challenges

- **Free-tier limits shape the design.** 100 requests a day on Groq's free plan cannot judge 30 questions with Ragas (about 5 judge calls each). The evaluation runner caches judge calls on disk and supports a local Ollama judge; DeepEval runs default to 8 questions.
- **Library churn.** In one month: SQLAlchemy 2.1 switched the default PostgreSQL driver to psycopg 3, qdrant-client removed `search()` in favour of `query_points()`, python-jose and passlib gave way to PyJWT and pwdlib, and Ragas moved to a new metrics API. Pinning versions and testing the upgrade path (old bcrypt hashes still log in and are rehashed to Argon2) mattered.
- **Tests that don't need the internet.** The backend suite runs against real PostgreSQL with real Alembic migrations, but uses in-memory Qdrant, a keyword embedder and a scripted LLM, so CI needs no API keys. A migration test caught a linter auto-fix that removed model imports Alembic depended on.
- **Metrics labels.** Labelling HTTP metrics with raw paths would create a time series per document id. Labels use the route template (`/api/v1/documents/{doc_id}`).

## Trade-offs I accepted

| Choice | Benefit | Cost |
|---|---|---|
| Synchronous ingestion | Simple; the user sees "Ready" immediately | Large files block a request; a queue is the next step |
| Groq by default | Free, fast, open-weight model | Retrieved passages leave your infrastructure; use Ollama for private data |
| One uvicorn worker per container | Correct Prometheus counters | Scale by containers, not workers |
| Mutable `:latest` image tag plus `:<sha>` | Simple ECS rollout | Less strict than pinning task definitions to a digest |
| JWT in sessionStorage | No cookie/CSRF setup | No refresh tokens; 30-minute sessions |

## Results

- 61 backend tests (92% coverage), 18 agent-service tests, 7 rag-service tests and 8 frontend tests, plus end-to-end browser checks of chat, documents, agents and admin.
- Every Grafana panel's query was run against live metrics from the three services.
- `terraform validate` passes, `terraform test` plans the running, paused and on-demand setups against a mocked AWS provider, and the GitHub workflows pass `actionlint`.
- **Not yet measured:** the real Ragas and DeepEval baseline (it needs the real embedding model and a Groq key or local Ollama, which weren't available where this was built), and a live AWS deployment. Run `evaluation/run_eval.py --label baseline` and add the numbers here.

## Future improvements

1. Background ingestion queue (SQS or Redis) with progress updates.
2. Hybrid search (BM25 + vectors) and a re-ranker; measure with the golden set.
3. Organisation-level tenancy and document sharing between users or teams.
4. Refresh tokens in httpOnly cookies, and SSO (OIDC) for enterprises.
5. Run the evaluation in CI on every change to prompts or retrieval, failing on regressions.
6. Semantic caching of frequent questions to save LLM calls.
7. HTTPS with a domain and ACM certificate; remote Terraform state.
