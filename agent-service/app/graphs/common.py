"""Shared pieces for the agent graphs: the per-run context (who is asking,
which model, token totals) and prompt helpers."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from langchain_core.messages import HumanMessage, SystemMessage

from app import llm as llm_factory
from app import metrics
from app.auth import Caller

NOT_FOUND = "I couldn't find anything about this in your documents."


class AgentLLMError(RuntimeError):
    """The model provider failed (rate limit, timeout, outage)."""


@dataclass
class RunContext:
    agent: str
    caller: Caller
    provider: str
    model: str
    llm_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    started: float = field(default_factory=time.perf_counter)

    @classmethod
    def create(cls, agent: str, caller: Caller, provider: str | None, model: str | None) -> RunContext:
        provider, model = llm_factory.resolve(provider, model)  # fail fast on bad config
        return cls(agent, caller, provider, model)

    def ask(self, system: str, user: str) -> str:
        """One LLM call; tracks tokens for the response and for Prometheus."""
        try:
            result = llm_factory.get_llm(self.provider, self.model).invoke([SystemMessage(system), HumanMessage(user)])
        except Exception as exc:  # noqa: BLE001 — provider SDK errors vary
            metrics.LLM_CALLS.labels(self.agent, self.provider, self.model, "error").inc()
            raise AgentLLMError(f"The {self.provider} model failed: {exc}") from exc
        metrics.LLM_CALLS.labels(self.agent, self.provider, self.model, "ok").inc()
        self.llm_calls += 1
        usage = getattr(result, "usage_metadata", None) or {}
        self.prompt_tokens += usage.get("input_tokens", 0)
        self.completion_tokens += usage.get("output_tokens", 0)
        content = result.content
        return (content if isinstance(content, str) else str(content)).strip()

    def usage(self) -> dict:
        return {
            "provider": self.provider,
            "model": self.model,
            "llm_calls": self.llm_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "latency_ms": int((time.perf_counter() - self.started) * 1000),
        }


def as_source(n: int, hit: dict, prefix: str = "") -> dict:
    return {
        "ref": f"{prefix}{n}",
        "filename": hit.get("filename"),
        "document_id": hit.get("document_id"),
        "chunk_id": hit.get("chunk_id"),
        "score": round(float(hit.get("score", 0)), 4),
        "preview": (hit.get("content") or "")[:300],
    }


def format_passages(hits: list[dict], prefix: str = "", start: int = 1) -> str:
    return "\n\n".join(
        f"[{prefix}{i}] (source: {h.get('filename') or h.get('title')})\n{h.get('content', '').strip()}"
        for i, h in enumerate(hits, start=start)
    )


def dedupe(hits: list[dict]) -> list[dict]:
    seen, out = set(), []
    for h in sorted(hits, key=lambda h: -float(h.get("score", 0))):
        key = h.get("chunk_id") or h.get("content")
        if key not in seen:
            seen.add(key)
            out.append(h)
    return out
