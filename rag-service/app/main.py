"""rag-service: the LlamaIndex version of the platform's RAG.

    POST /api/v1/llamaindex/ingest   upload a file (txt, md, pdf) into this pipeline
    POST /api/v1/llamaindex/query    ask a question; answer with sources
    POST /api/v1/llamaindex/retrieve retrieval only (no LLM), for comparisons
    GET  /health, /metrics

It accepts the backend's JWTs and keeps every user's chunks apart with an
owner_id filter. It exists to compare frameworks on the same data, which is
why it has its own Qdrant collection.
"""

from __future__ import annotations

import time
from pathlib import Path

import jwt
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from app import pipeline
from app.config import settings

ALLOWED = {".txt", ".md", ".pdf"}
QUERIES = Counter("llamaindex_queries_total", "Queries", ["outcome"])
QUERY_SECONDS = Histogram("llamaindex_query_duration_seconds", "Query latency")
HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])

app = FastAPI(title="Enterprise AI Platform: LlamaIndex RAG", version="1.0.0")
bearer = HTTPBearer()


def owner(credentials: HTTPAuthorizationCredentials = Depends(bearer)) -> str:
    try:
        return jwt.decode(credentials.credentials, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])["sub"]
    except (jwt.InvalidTokenError, KeyError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from None


@app.middleware("http")
async def _count(request: Request, call_next):
    response = await call_next(request)
    route = getattr(request.scope.get("route"), "path", "unmatched")
    if route != "/metrics":
        HTTP_REQUESTS.labels(request.method, route, str(response.status_code)).inc()
    return response


class QueryIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int | None = Field(None, ge=1, le=20)


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/api/v1/llamaindex/ingest", status_code=201)
async def ingest(file: UploadFile = File(...), owner_id: str = Depends(owner)):
    name = file.filename or ""
    if Path(name).suffix.lower() not in ALLOWED:
        raise HTTPException(400, f"Unsupported file type. Allowed: {', '.join(sorted(ALLOWED))}")
    data = await file.read()
    if not data:
        raise HTTPException(400, "Uploaded file is empty")
    if len(data) > settings.MAX_UPLOAD_SIZE:
        raise HTTPException(413, "File too large")
    return pipeline.ingest(name, data, owner_id)


@app.post("/api/v1/llamaindex/query")
def query(body: QueryIn, owner_id: str = Depends(owner)):
    started = time.perf_counter()
    try:
        result = pipeline.query(body.question, owner_id, body.top_k)
    except Exception as exc:  # noqa: BLE001 — provider errors vary
        QUERIES.labels("error").inc()
        raise HTTPException(502, f"Query failed: {exc}") from exc
    QUERIES.labels("ok").inc()
    seconds = time.perf_counter() - started
    QUERY_SECONDS.observe(seconds)
    return {**result, "framework": "llamaindex", "latency_ms": int(seconds * 1000)}


@app.post("/api/v1/llamaindex/retrieve")
def retrieve(body: QueryIn, owner_id: str = Depends(owner)):
    started = time.perf_counter()
    sources = pipeline.retrieve(body.question, owner_id, body.top_k)
    return {"sources": sources, "latency_ms": int((time.perf_counter() - started) * 1000)}
