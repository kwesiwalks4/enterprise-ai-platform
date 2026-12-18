"""Agent service (Phase 10): LangGraph agents over the caller's documents.

    POST /api/v1/agents/knowledge     answer a question (search, check, retry, answer)
    POST /api/v1/agents/report        write a cited report on a topic (Markdown)
    POST /api/v1/agents/report/pdf    turn a report's Markdown into a PDF
    POST /api/v1/agents/research      documents + web search -> research summary
    GET  /api/v1/agents               the agents and the default model

Runs as its own container. It checks the backend's JWT and calls the
backend's search API with the caller's token, so it can only ever see the
caller's own documents.

LangSmith tracing: set LANGSMITH_TRACING=true and LANGSMITH_API_KEY; every
graph step and LLM call is then traced (LangChain reads these variables).
"""

from __future__ import annotations

import re

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import llm, metrics, tools
from app.auth import Caller, current_caller
from app.config import settings
from app.graphs import knowledge, report, research
from app.graphs.common import AgentLLMError, RunContext
from app.pdf import markdown_to_pdf
from app.tools import BackendError

app = FastAPI(title="Enterprise AI Platform: agents", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
metrics.install(app)


class ModelChoice(BaseModel):
    provider: str | None = Field(None, description="groq, ollama, openrouter or openai")
    model: str | None = None


class KnowledgeIn(ModelChoice):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int | None = Field(None, ge=1, le=20)


class ReportIn(ModelChoice):
    topic: str = Field(min_length=3, max_length=300)
    max_sections: int | None = Field(None, ge=1, le=8)


class ResearchIn(ModelChoice):
    question: str = Field(min_length=1, max_length=2000)
    use_web: bool = True


class PdfIn(BaseModel):
    markdown: str = Field(min_length=1, max_length=200_000)
    title: str = "Report"


def _run(agent: str, caller: Caller, choice: ModelChoice, fn) -> dict:
    try:
        ctx = RunContext.create(agent, caller, choice.provider, choice.model)
    except llm.LLMConfigError as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        with metrics.timed_run(agent):
            result = fn(ctx)
    except AgentLLMError as exc:
        raise HTTPException(502, str(exc)) from exc
    except BackendError as exc:
        raise HTTPException(401 if exc.status_code == 401 else 502, str(exc)) from exc
    for kind, n in (("prompt", ctx.prompt_tokens), ("completion", ctx.completion_tokens)):
        if n:
            metrics.LLM_TOKENS.labels(agent, ctx.provider, ctx.model, kind).inc(n)
    usage = ctx.usage()
    if usage["llm_calls"]:
        tools.record_usage(caller.token, agent, usage)
    return {"agent": agent, **result, "usage": usage}


@app.get("/health", tags=["Root"])
def health():
    return {"status": "healthy"}


@app.get("/api/v1/agents", tags=["Agents"])
def list_agents(_: Caller = Depends(current_caller)):
    return {
        "default_provider": settings.LLM_PROVIDER,
        "web_search": settings.WEB_SEARCH,
        "agents": [
            {
                "name": "knowledge",
                "description": "Answers a question from your documents, retrying the search when the first results don't answer it.",
            },
            {
                "name": "report",
                "description": "Plans sections, gathers passages, writes a cited report you can download as PDF.",
            },
            {"name": "research", "description": "Combines your documents with a web search into a research summary."},
        ],
    }


@app.post("/api/v1/agents/knowledge", tags=["Agents"])
def run_knowledge(body: KnowledgeIn, caller: Caller = Depends(current_caller)):
    return _run("knowledge", caller, body, lambda ctx: knowledge.run(ctx, body.question, body.top_k))


@app.post("/api/v1/agents/report", tags=["Agents"])
def run_report(body: ReportIn, caller: Caller = Depends(current_caller)):
    return _run("report", caller, body, lambda ctx: report.run(ctx, body.topic, body.max_sections))


@app.post("/api/v1/agents/report/pdf", tags=["Agents"], response_class=Response)
def report_pdf(body: PdfIn, _: Caller = Depends(current_caller)):
    filename = re.sub(r"[^A-Za-z0-9]+", "-", body.title).strip("-").lower()[:60] or "report"
    return Response(
        markdown_to_pdf(body.markdown, body.title),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}.pdf"'},
    )


@app.post("/api/v1/agents/research", tags=["Agents"])
def run_research(body: ResearchIn, caller: Caller = Depends(current_caller)):
    return _run("research", caller, body, lambda ctx: research.run(ctx, body.question, body.use_web))
