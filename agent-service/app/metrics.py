"""Prometheus metrics for the agent service: HTTP traffic, agent runs and
LLM calls per agent. Process CPU/memory come from prometheus_client."""

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
AGENT_RUNS = Counter("agent_runs_total", "Agent runs", ["agent", "outcome"])
AGENT_DURATION = Histogram(
    "agent_run_duration_seconds",
    "Agent run duration",
    ["agent"],
    buckets=(0.5, 1, 2, 5, 10, 20, 40, 80, 160),
)
LLM_CALLS = Counter("agent_llm_calls_total", "LLM calls made by agents", ["agent", "provider", "model", "outcome"])
LLM_TOKENS = Counter("agent_llm_tokens_total", "LLM tokens used by agents", ["agent", "provider", "model", "kind"])


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def _measure(request: Request, call_next):
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            if route != "/metrics":
                HTTP_REQUESTS.labels(request.method, route, str(status)).inc()

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


class timed_run:  # noqa: N801 — used as a context manager
    def __init__(self, agent: str):
        self.agent = agent

    def __enter__(self):
        self.started = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        AGENT_RUNS.labels(self.agent, "error" if exc_type else "ok").inc()
        AGENT_DURATION.labels(self.agent).observe(time.perf_counter() - self.started)
        return False
