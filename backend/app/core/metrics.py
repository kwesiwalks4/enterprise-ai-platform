"""Prometheus metrics (Phase 12, step 24).

``/metrics`` exposes HTTP traffic (requests, latency, errors), LLM usage
(calls, tokens, cost, latency by provider and model) and the default process
metrics from prometheus_client (CPU seconds, resident memory, open files).

Counters live in the process, so the container runs one uvicorn worker and
scales by adding containers (compose replicas, ECS tasks), each scraped on
its own. Several workers in one container would each answer /metrics with
their own partial counts.
"""
from __future__ import annotations

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Histogram,
    generate_latest,
)

HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests", ["method", "route", "status"]
)
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
LLM_CALLS = Counter("llm_calls_total", "LLM calls", ["provider", "model", "outcome"])
LLM_TOKENS = Counter("llm_tokens_total", "LLM tokens", ["provider", "model", "kind"])
LLM_COST = Counter("llm_cost_usd_total", "Estimated LLM cost in USD", ["provider", "model"])
LLM_LATENCY = Histogram(
    "llm_answer_duration_seconds",
    "Time to a complete RAG answer",
    ["provider", "model"],
    buckets=(0.25, 0.5, 1, 2, 4, 8, 15, 30, 60),
)
RAG_CHUNKS = Histogram(
    "rag_retrieved_chunks", "Chunks retrieved per question", buckets=(0, 1, 2, 3, 4, 6, 8, 12)
)


def record_llm(provider: str, model: str, outcome: str, prompt_tokens=None,
               completion_tokens=None, cost=None, seconds=None) -> None:
    LLM_CALLS.labels(provider, model, outcome).inc()
    if prompt_tokens:
        LLM_TOKENS.labels(provider, model, "prompt").inc(prompt_tokens)
    if completion_tokens:
        LLM_TOKENS.labels(provider, model, "completion").inc(completion_tokens)
    if cost:
        LLM_COST.labels(provider, model).inc(float(cost))
    if seconds is not None:
        LLM_LATENCY.labels(provider, model).observe(seconds)


def _route(request: Request) -> str:
    """The route template (/api/v1/documents/{doc_id}), never the raw path,
    so ids don't explode the number of time series. Unmatched paths (404s,
    scanners) share one label."""
    if request.scope.get("route") is None:
        return "unmatched"
    params = {str(v): k for k, v in request.path_params.items()}
    return "/".join(
        f"{{{params[seg]}}}" if seg in params else seg for seg in request.url.path.split("/")
    )


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def _measure(request: Request, call_next):
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = _route(request)
            if route != "/metrics":
                HTTP_REQUESTS.labels(request.method, route, str(status)).inc()
                HTTP_LATENCY.labels(request.method, route).observe(time.perf_counter() - started)

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
