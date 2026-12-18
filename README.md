# Enterprise AI Knowledge & Automation Platform

> Query your private documents with AI. Get instant, cited answers from your own knowledge base, run AI agents over it, and measure answer quality, on free open-weight models or fully local ones.

---

## The Problem

Every company and academic institution sits on a mountain of private documents — internal policies, research papers, legal contracts, clinical guidelines, onboarding manuals, lecture notes, project reports. The knowledge is there. Getting to it is the problem.

**For companies:**
- A new employee needs to understand the leave policy. They ask HR. HR finds the document. Twenty minutes gone.
- A manager needs to know what the contract with a vendor says about liability. Legal searches through hundreds of PDFs.
- A support agent needs to answer a customer question. They don't know which internal wiki page has the answer.

**For students and researchers:**
- A student has 40 research papers to review before their thesis. Reading all of them takes weeks.
- A researcher needs to find every paper in their collection that mentions a specific methodology.
- A lecturer wants to quickly check what their course materials say about a topic a student just asked about.

The common thread: **the information already exists, but it is locked inside documents that humans have to manually search through**. This is slow, error-prone, and scales poorly as document collections grow.

Existing solutions fall short in different ways. Public AI tools like ChatGPT cannot access private documents. Enterprise search tools return a list of documents — they don't answer the question. Building a custom solution requires specialist ML engineering that most teams don't have in-house.

---

## The Solution

The Enterprise AI Knowledge & Automation Platform lets organisations upload their private documents and query them in plain language. Instead of searching for a document, you ask a question and get a direct answer — with citations showing exactly which document and section the answer came from.

```
"What is the company's policy on remote work expenses?"
↓
Answer: "Employees may claim up to €500 per year for home office equipment,
subject to manager approval. [Source: HR Policy Manual v3, Section 4.2]"
```

Documents, embeddings and the vector index stay in your own infrastructure. Only the passages needed for an answer are sent to the language model, and with a local model (Ollama) nothing leaves your machines at all.

---

## Who It Is For

| User | Use Case |
|---|---|
| Companies | Query internal policies, contracts, HR documents, technical specs |
| Law firms | Search case law, contracts, and legal briefs instantly |
| Hospitals & clinics | Retrieve clinical guidelines and medical protocols |
| Universities | Let students and researchers query academic paper collections |
| Consulting firms | Search project reports, frameworks, and client deliverables |
| Government agencies | Navigate large regulatory and compliance document libraries |

---

## What it does

- **Ask questions about your documents.** Upload PDF, Word, TXT or HTML; answers stream in with clickable citations to the exact passage. Each answer shows the model, tokens, cost and latency.
- **Run AI agents.** A knowledge agent that checks its own search results and retries, a report agent that writes a cited report and exports a PDF, and a research agent that combines your documents with a web search.
- **Govern it.** Three roles (admin, manager, employee), per-user document isolation, an audit log of every login, upload and question, and usage and cost reports by model and agent.
- **Measure it.** A 30-question golden set scored with Ragas and DeepEval, a LangChain vs LlamaIndex comparison, Prometheus metrics and a Grafana dashboard.
- **Deploy it.** One `docker compose up` locally, or Terraform + GitHub Actions to AWS (ECS Fargate, RDS, S3, CloudWatch).

![Chat with cited answers](docs/images/chat-answer.png)

## Architecture

![Architecture](docs/images/architecture.png)

| Service | Stack | What it does |
|---|---|---|
| [`frontend/`](frontend/) | React 19, TypeScript, Vite, nginx | Chat (streaming, citations), documents, agents, admin. nginx routes `/api` to the services. |
| [`backend/`](backend/) | FastAPI, SQLAlchemy 2.1, Alembic, PostgreSQL 16, Qdrant, sentence-transformers, LangChain | Auth and RBAC, ingestion, embeddings, the RAG chain, chat history, audit log, usage ledger, metrics. |
| [`agent-service/`](agent-service/) | LangGraph, FastAPI | Knowledge, report and research agents. Uses the backend's search API with the caller's token. |
| [`rag-service/`](rag-service/) | LlamaIndex, FastAPI | The same RAG built with LlamaIndex, for comparison. |
| [`evaluation/`](evaluation/) | Ragas, DeepEval | Golden set, scoring scripts, framework comparison. |
| [`infra/`](infra/) | Terraform, Prometheus, Grafana | AWS deployment and the monitoring stack. |

More detail: [architecture](docs/architecture.md) · [API](docs/api.md) · [database](docs/database.md) · [deployment](docs/deployment.md) · [LangChain vs LlamaIndex](docs/langchain-vs-llamaindex.md) · [case study](docs/case-study.md) · [demo script](docs/demo-script.md)

## Technologies

| Area | Used here |
|---|---|
| API and data | FastAPI, Pydantic, PostgreSQL, SQLAlchemy 2.1, Alembic, psycopg 3 |
| Security | JWT (PyJWT), Argon2 password hashing (pwdlib), role-based access, per-owner vector filters, audit log |
| Document processing | pymupdf, python-docx, BeautifulSoup, tiktoken-aware recursive chunking |
| Retrieval | sentence-transformers (all-MiniLM-L6-v2, BGE), Qdrant |
| LLMs | LLM factory over Groq (free, open-weight gpt-oss-20b), Ollama (local), OpenRouter, OpenAI, Anthropic |
| RAG frameworks | LangChain (backend), LlamaIndex (rag-service) |
| Agents | LangGraph state machines, Wikipedia or Tavily web search, PDF reports (fpdf2) |
| Frontend | React 19, TypeScript, Vite, React Router, plain CSS |
| Quality | Ragas (faithfulness, answer accuracy, context recall), DeepEval (hallucination, bias, consistency), retrieval metrics (hit rate, MRR) |
| Observability | Prometheus, Grafana, LangSmith (optional), CloudWatch |
| Delivery | Docker, Docker Compose, GitHub Actions (CI + OIDC deploy), Terraform, AWS ECS Fargate, RDS, S3, ECR, SSM |

## Repository structure

```
enterprise-ai-platform/
├── backend/            FastAPI API: auth, ingestion, RAG, chat, admin, metrics (+ tests)
├── frontend/           React app and nginx config
├── agent-service/      LangGraph agents (+ tests)
├── rag-service/        LlamaIndex RAG for comparison (+ tests)
├── evaluation/         golden set, Ragas runner, DeepEval checks, framework comparison
├── infra/
│   ├── terraform/      AWS: VPC, ECS Fargate, RDS, S3, ECR, CloudWatch, budget, GitHub OIDC
│   └── monitoring/     Prometheus config, Grafana datasource and dashboard
├── docs/               architecture, API, database, deployment, case study, demo script, diagrams
├── .github/workflows/  ci.yml (lint, tests, image builds, Terraform), deploy.yml (AWS)
├── docker-compose.yml  the whole platform; profiles: monitoring, local-llm, llamaindex
└── README.md
```

## Getting started

Needs Docker with Compose, and a free Groq API key from https://console.groq.com/keys (or use Ollama, below).

```bash
git clone https://github.com/<you>/enterprise-ai-platform.git
cd enterprise-ai-platform
cp .env.example .env            # set POSTGRES_PASSWORD, SECRET_KEY, GROQ_API_KEY
docker compose up --build

# first admin (public sign-up always creates employees)
docker compose exec backend python -m app.scripts.create_admin you@example.com
```

| URL | What |
|---|---|
| http://localhost:3000 | The app |
| http://localhost:8000/docs | Backend API docs |
| http://localhost:8001/docs | Agent API docs |
| http://localhost:3001 | Grafana (with `--profile monitoring`) |

Optional profiles: `--profile monitoring` (Prometheus + Grafana), `--profile local-llm` (Ollama), `--profile llamaindex` (rag-service). The first upload downloads the embedding model (about 90 MB).

### Choosing the LLM

| `LLM_PROVIDER` | Cost | Setup |
|---|---|---|
| `groq` (default) | Free tier | `GROQ_API_KEY`. Default model `openai/gpt-oss-20b` (open weights). Free plan is about 10 requests/min and 100/day for this model. |
| `ollama` | Free, local, nothing leaves your machine | `docker compose --profile local-llm up`, then `docker compose exec ollama ollama pull llama3.2:3b` |
| `openrouter` | Free `:free` models or paid | `OPENROUTER_API_KEY`, `LLM_MODEL` |
| `openai`, `anthropic` | Paid | API key, optionally `LLM_MODEL` |

Users can also pick a configured provider per question in the chat. Retrieval defaults (4 chunks, 3,000-token context) fit Groq's 8K tokens-per-minute limit; raise `RAG_TOP_K` and `RAG_MAX_CONTEXT_TOKENS` on a paid or local model.

## Agents

| Agent | How it works | LLM calls |
|---|---|---|
| Knowledge | search → grade the passages → rewrite the query and search again if they don't answer it → cited answer | 1–4 |
| Report | plan sections → gather passages for each → write cited sections → executive summary → Markdown, downloadable as PDF | about 6 |
| Research | search your documents and the web in parallel → summary citing `[D1]` documents and `[W1]` web pages | 1 |

Every run shows the steps it took and its token usage, and is counted in Admin → Usage and cost. Web search uses Wikipedia (free, no key) or Tavily (`WEB_SEARCH=tavily`, `TAVILY_API_KEY`).

![Report agent](docs/images/agents-report.png)

## Monitoring

`docker compose --profile monitoring up` starts Prometheus and Grafana with the **Enterprise AI Platform** dashboard already loaded: request rate, p50/p95 latency, errors, LLM calls, tokens and cost by model, agent runs, RAG answer time, CPU and memory for each service. Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` to trace every chain and agent step in LangSmith.

![Admin: usage, users and audit log](docs/images/admin-page.png)

## Evaluation

```bash
cd evaluation && pip install -r requirements.txt
python run_eval.py --label baseline --judge-provider ollama --judge-model qwen3:8b   # Ragas
python deepeval_checks.py --judge-provider ollama --judge-model qwen3:8b              # DeepEval
python compare_frameworks.py --label minilm                                          # LangChain vs LlamaIndex retrieval
```

See [evaluation/README.md](evaluation/README.md). Use a local judge: one Ragas run judges about 150 calls, more than Groq's free daily quota.

## Running the tests

```bash
# Backend: needs a Postgres test database (wiped on each run)
docker compose exec postgres createdb -U postgres enterprise_ai_test
cd backend
pip install --index-url https://download.pytorch.org/whl/cpu torch && pip install -r requirements-dev.txt
export TEST_DATABASE_URL=postgresql://postgres:$POSTGRES_PASSWORD@localhost:5433/enterprise_ai_test
ruff check . && pytest --cov=app

cd ../agent-service && pip install -r requirements-dev.txt && ruff check . && pytest
cd ../rag-service   && pip install -r requirements-dev.txt && ruff check . && pytest
cd ../frontend      && npm ci && npm run lint && npm test && npm run build
```

No API keys or network needed: Qdrant, embeddings and LLMs are replaced with in-process fakes, while the backend tests use real PostgreSQL and the real migrations. GitHub Actions runs all of this, plus Terraform validation and Docker image builds, on every push.

## Deploying to AWS

`infra/terraform` creates the VPC, ECS Fargate services, RDS PostgreSQL, S3, ECR, CloudWatch alarms, a budget alert and a GitHub OIDC deploy role. After `terraform apply` and one GitHub variable, every green build on `main` deploys automatically. It is sized for a small credit budget: the smallest task and database sizes on Fargate Spot cost about $62 a month always on, and `infra/scripts/pause.sh` drops that to about $3 a month between demos. Steps, costs and limits: [docs/deployment.md](docs/deployment.md).

![AWS deployment](docs/images/aws-deployment.png)

## Security and governance

- Argon2 password hashing; JWTs expire after 30 minutes; sign-up always creates employees; role changes are admin-only and audited.
- Every search is filtered by document owner in Qdrant; chats are private to their owner; agents can only reach documents through the backend with the caller's own token.
- Audit log of registrations, logins, role changes, uploads, deletions and every question (with the documents used).
- Secrets from `.env` locally and SSM Parameter Store on AWS; nothing real in the repository.

## Skills demonstrated

| Domain | Where |
|---|---|
| Software engineering | Three FastAPI services, clean module boundaries, 90+ automated tests |
| Data engineering | Extraction and chunking pipeline, Alembic migrations, usage ledger |
| Generative AI | RAG with citations, prompt design, refusal handling, multi-provider LLM factory |
| AI agents | LangGraph state machines with self-checking retrieval, planning and parallel tool use |
| LLMOps | Ragas and DeepEval evaluation, cost tracking, Prometheus/Grafana, LangSmith |
| Frontend | React + TypeScript with streaming (SSE) and role-aware UI |
| Cloud and DevOps | Docker, Compose, GitHub Actions, Terraform, ECS Fargate, RDS, S3, OIDC |
| Security | JWT, RBAC, per-tenant vector filtering, audit logging |

*The screenshots were captured from a local test run with a stub model in place of the LLM, so model names, token counts and answer wording in them are placeholders.*
