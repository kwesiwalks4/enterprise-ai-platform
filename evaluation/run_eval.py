"""Evaluate the RAG API against a golden question set.

It talks to a running backend over HTTP, exactly like the frontend does:
uploads the corpus (once), asks every question in a fresh chat session, and
scores the answers in two layers.

1. Retrieval and behaviour metrics: no LLM needed, free, deterministic.
   hit rate@k, MRR, source recall, correct "not found" on unanswerable
   questions, false refusals, latency and tokens.
2. Ragas LLM-judged metrics (optional, --judge-provider):
   faithfulness (is the answer supported by the retrieved passages?),
   answer accuracy (does it match the reference answer?) and
   context recall (did retrieval find what the reference needs?).

Each judged question costs about 5 judge calls, so Groq's free tier
(about 100 requests a day per model) cannot judge all 30 questions in one
day. Judge with a local Ollama model, use --limit, or rerun: judge calls are
cached on disk, so a rerun only pays for what is new.

Example:
    python run_eval.py --label baseline \
        --judge-provider ollama --judge-model qwen3:8b
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

os.environ.setdefault("RAGAS_DO_NOT_TRACK", "true")  # no telemetry from evaluation runs

HERE = Path(__file__).resolve().parent
NOT_FOUND = "I couldn't find anything about this in your documents."

JUDGES = {
    # name: (base_url, api-key env var)
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "ollama": (
        os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/") + "/v1",
        None,
    ),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "openai": (None, "OPENAI_API_KEY"),
}


# --- talking to the API ---------------------------------------------------------


class Api:
    def __init__(self, base: str, email: str, password: str):
        self.http = httpx.Client(base_url=base.rstrip("/") + "/api/v1", timeout=180)
        r = self.http.post("/auth/login", json={"email": email, "password": password})
        if r.status_code == 401:  # first run: create the evaluation user
            self.http.post(
                "/auth/register", json={"email": email, "password": password}
            ).raise_for_status()
            r = self.http.post(
                "/auth/login", json={"email": email, "password": password}
            )
        r.raise_for_status()
        self.http.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        self.chunks: dict[str, str] = {}

    def ensure_corpus(self, corpus: Path) -> dict[str, str]:
        """Upload any corpus file this user doesn't have yet. Returns filename -> document id."""
        docs = {
            d["original_filename"]: d
            for d in self.http.get("/documents/?page_size=100").json()["items"]
        }
        for path in sorted(corpus.iterdir()):
            if path.name not in docs:
                print(f"  uploading {path.name}")
                r = self.http.post(
                    "/documents/upload", files={"file": (path.name, path.read_bytes())}
                )
                r.raise_for_status()
                docs[path.name] = r.json()
        for name, doc in docs.items():
            if doc["status"] != "PROCESSED":
                sys.exit(f"{name} is {doc['status']}: {doc.get('error_message')}")
            for c in self.http.get(f"/documents/{doc['id']}/chunks").json()["items"]:
                self.chunks[c["id"]] = c["content"]
        return {name: doc["id"] for name, doc in docs.items()}

    def ask(
        self,
        question: str,
        provider: str | None,
        model: str | None,
        top_k: int | None,
        retries: int = 4,
    ):
        session = self.http.post("/chat/sessions", json={"title": "eval"}).json()["id"]
        body = {
            "content": question,
            "provider": provider,
            "model": model,
            "top_k": top_k,
        }
        try:
            for attempt in range(retries + 1):
                r = self.http.post(
                    f"/chat/sessions/{session}/messages",
                    json={k: v for k, v in body.items() if v},
                )
                if r.status_code != 502 or attempt == retries:
                    r.raise_for_status()
                    return r.json()["answer"]
                wait = 15 * (attempt + 1)  # provider rate limit: back off
                print(f"    LLM error ({r.json()['detail'][:80]}), retrying in {wait}s")
                time.sleep(wait)
        finally:
            self.http.delete(f"/chat/sessions/{session}")


# --- metrics ---------------------------------------------------------------------


def retrieval_metrics(row: dict, answer: dict) -> dict:
    retrieved = [s["filename"] for s in answer["sources"] or []]
    refused = answer["content"].strip().startswith(NOT_FOUND[:30])
    out = {"retrieved_sources": retrieved, "refused": refused}
    if row["type"] == "unanswerable":
        out["correct_refusal"] = refused
        return out
    expected = set(row["reference_sources"])
    ranks = [i for i, name in enumerate(retrieved, start=1) if name in expected]
    out.update(
        hit=bool(ranks),
        reciprocal_rank=1 / ranks[0] if ranks else 0.0,
        source_recall=len(expected & set(retrieved)) / len(expected),
        false_refusal=refused,
    )
    return out


def make_judge(provider: str, model: str):
    from openai import AsyncOpenAI
    from ragas.llms.base import llm_factory

    base_url, key_env = JUDGES[provider]
    api_key = os.environ.get(key_env, "") if key_env else "ollama"
    if key_env and not api_key:
        sys.exit(f"--judge-provider {provider} needs {key_env} in the environment")
    try:
        from ragas.cache import DiskCacheBackend

        cache = DiskCacheBackend(cache_dir=str(HERE / ".ragas_cache"))
    except Exception:  # noqa: BLE001 — diskcache not installed
        cache = None
    return llm_factory(
        model,
        provider="openai",
        client=AsyncOpenAI(base_url=base_url, api_key=api_key),
        cache=cache,
    )


async def judge_metrics(
    judge, row: dict, answer: dict, contexts: list[str], delay: float
) -> dict:
    from ragas.metrics.collections import AnswerAccuracy, ContextRecall, Faithfulness

    scores: dict = {}
    jobs = []
    if contexts and not answer["content"].startswith(NOT_FOUND[:30]):
        jobs.append(
            (
                "faithfulness",
                Faithfulness(llm=judge),
                {
                    "user_input": row["question"],
                    "response": answer["content"],
                    "retrieved_contexts": contexts,
                },
            )
        )
    if row["reference"]:
        jobs.append(
            (
                "answer_accuracy",
                AnswerAccuracy(llm=judge),
                {
                    "user_input": row["question"],
                    "response": answer["content"],
                    "reference": row["reference"],
                },
            )
        )
        if contexts:
            jobs.append(
                (
                    "context_recall",
                    ContextRecall(llm=judge),
                    {
                        "user_input": row["question"],
                        "retrieved_contexts": contexts,
                        "reference": row["reference"],
                    },
                )
            )
    for name, metric, kwargs in jobs:
        try:
            result = await metric.ascore(**kwargs)
            scores[name] = (
                None if result.value is None else round(float(result.value), 4)
            )
        except Exception as exc:  # noqa: BLE001 — one failed judgement shouldn't stop the run
            scores[name] = None
            scores.setdefault("judge_errors", []).append(f"{name}: {str(exc)[:200]}")
        await asyncio.sleep(delay)
    return scores


# --- report ----------------------------------------------------------------------


def mean(values):
    values = [v for v in values if v is not None and not math.isnan(v)]
    return round(statistics.mean(values), 3) if values else None


def summarise(results: list[dict]) -> dict:
    answerable = [r for r in results if r["type"] != "unanswerable"]
    unanswerable = [r for r in results if r["type"] == "unanswerable"]
    latencies = sorted(r["latency_ms"] for r in results if r["latency_ms"] is not None)
    summary = {
        "questions": len(results),
        "hit_rate": mean([float(r["hit"]) for r in answerable]),
        "mrr": mean([r["reciprocal_rank"] for r in answerable]),
        "source_recall": mean([r["source_recall"] for r in answerable]),
        "false_refusal_rate": mean([float(r["false_refusal"]) for r in answerable]),
        "correct_refusal_rate": mean(
            [float(r["correct_refusal"]) for r in unanswerable]
        ),
        "latency_p50_ms": latencies[len(latencies) // 2] if latencies else None,
        "latency_p95_ms": latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))]
        if latencies
        else None,
        "avg_total_tokens": mean(
            [
                (r["prompt_tokens"] or 0) + (r["completion_tokens"] or 0)
                for r in results
                if r["prompt_tokens"] is not None
            ]
        ),
    }
    for metric in ("faithfulness", "answer_accuracy", "context_recall"):
        values = [r.get(metric) for r in results if metric in r]
        if values:
            summary[metric] = mean(values)
    return summary


LABELS = {
    "hit_rate": "Hit rate@k (a correct source retrieved)",
    "mrr": "MRR (rank of the first correct source)",
    "source_recall": "Source recall (share of needed sources retrieved)",
    "false_refusal_rate": "False refusals (said 'not found' but should answer), lower is better",
    "correct_refusal_rate": "Correct 'not found' on unanswerable questions",
    "faithfulness": "Faithfulness (Ragas, judged)",
    "answer_accuracy": "Answer accuracy vs reference (Ragas, judged)",
    "context_recall": "Context recall (Ragas, judged)",
    "latency_p50_ms": "Latency p50 (ms)",
    "latency_p95_ms": "Latency p95 (ms)",
    "avg_total_tokens": "Average tokens per answer",
}


def write_report(
    out_dir: Path, label: str, config: dict, summary: dict, results: list[dict]
) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y-%m-%d")
    base = out_dir / f"{stamp}-{label}"
    payload = {"config": config, "summary": summary, "results": results}
    base.with_suffix(".json").write_text(json.dumps(payload, indent=2))

    lines = [
        f"# RAG evaluation: {label}",
        "",
        f"Run {config['finished_at']} against `{config['api']}`.",
        "",
    ]
    lines += ["| Setting | Value |", "|---|---|"]
    lines += [
        f"| {k} | {v} |" for k, v in config.items() if k not in ("finished_at", "api")
    ]
    lines += ["", "## Scores", "", "| Metric | Score |", "|---|---|"]
    lines += [
        f"| {LABELS[k]} | {v} |"
        for k, v in summary.items()
        if k in LABELS and v is not None
    ]
    by_type: dict[str, list] = {}
    for r in results:
        by_type.setdefault(r["type"], []).append(r)
    lines += [
        "",
        "## By question type",
        "",
        "| Type | Questions | Hit rate | Answer accuracy |",
        "|---|---|---|---|",
    ]
    for t, rows in sorted(by_type.items()):
        hit = mean([float(r["hit"]) for r in rows if "hit" in r])
        acc = mean([r.get("answer_accuracy") for r in rows])
        lines.append(
            f"| {t} | {len(rows)} | {hit if hit is not None else '–'} | {acc if acc is not None else '–'} |"
        )

    problems = [
        r
        for r in results
        if r.get("false_refusal")
        or r.get("hit") is False
        or r.get("correct_refusal") is False
        or (r.get("faithfulness") is not None and r["faithfulness"] < 0.7)
        or (r.get("answer_accuracy") is not None and r["answer_accuracy"] < 0.5)
    ]
    lines += ["", f"## Questions to look at ({len(problems)})", ""]
    for r in problems:
        lines += [
            f"**{r['id']}** ({r['type']}): {r['question']}",
            f"- Answer: {r['answer'][:300]}",
            (
                f"- Expected: {r['reference'] or 'not in the documents'}"
                f" (sources: {', '.join(r['reference_sources']) or 'none'})"
            ),
            f"- Retrieved: {', '.join(r['retrieved_sources']) or 'nothing'}",
            *[
                f"- {k}: {r[k]}"
                for k in ("faithfulness", "answer_accuracy", "context_recall")
                if r.get(k) is not None
            ],
            "",
        ]
    md = base.with_suffix(".md")
    md.write_text("\n".join(lines) + "\n")
    return md


# --- main ------------------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--api", default=os.environ.get("EVAL_API", "http://localhost:8000")
    )
    ap.add_argument(
        "--email", default=os.environ.get("EVAL_EMAIL", "eval-bot@example.com")
    )
    ap.add_argument(
        "--password", default=os.environ.get("EVAL_PASSWORD", "eval-bot-password")
    )
    ap.add_argument(
        "--dataset", type=Path, default=HERE / "datasets/kestrel_golden.jsonl"
    )
    ap.add_argument("--corpus", type=Path, default=HERE / "datasets/kestrel_corpus")
    ap.add_argument(
        "--provider",
        help="LLM provider for answers (default: the server's LLM_PROVIDER)",
    )
    ap.add_argument(
        "--model", help="model for answers (default: the provider's default)"
    )
    ap.add_argument(
        "--top-k", type=int, help="chunks to retrieve (default: the server's RAG_TOP_K)"
    )
    ap.add_argument("--limit", type=int, help="only the first N questions")
    ap.add_argument(
        "--delay",
        type=float,
        default=7.0,
        help="seconds between questions (Groq free: about 10/min)",
    )
    ap.add_argument("--judge-provider", choices=["none", *JUDGES], default="none")
    ap.add_argument("--judge-model", help="judge model id, e.g. qwen3:8b on Ollama")
    ap.add_argument(
        "--judge-delay", type=float, default=0.0, help="seconds between judge calls"
    )
    ap.add_argument("--label", default="run")
    ap.add_argument("--out", type=Path, default=HERE / "reports")
    args = ap.parse_args()
    if args.judge_provider != "none" and not args.judge_model:
        ap.error("--judge-model is required with --judge-provider")

    rows = [
        json.loads(line)
        for line in args.dataset.read_text().splitlines()
        if line.strip()
    ][: args.limit]
    api = Api(args.api, args.email, args.password)
    print(f"Corpus: {args.corpus}")
    api.ensure_corpus(args.corpus)
    judge = (
        make_judge(args.judge_provider, args.judge_model)
        if args.judge_provider != "none"
        else None
    )

    results = []
    for i, row in enumerate(rows, start=1):
        print(f"[{i}/{len(rows)}] {row['question']}")
        answer = api.ask(row["question"], args.provider, args.model, args.top_k)
        contexts = [
            api.chunks[s["chunk_id"]]
            for s in answer["sources"] or []
            if s["chunk_id"] in api.chunks
        ]
        result = {
            **row,
            "answer": answer["content"],
            "provider": answer["provider"],
            "model": answer["model"],
            "latency_ms": answer["latency_ms"],
            "prompt_tokens": answer["prompt_tokens"],
            "completion_tokens": answer["completion_tokens"],
            **retrieval_metrics(row, answer),
        }
        if judge:
            result.update(
                asyncio.run(
                    judge_metrics(judge, row, answer, contexts, args.judge_delay)
                )
            )
        results.append(result)
        if i < len(rows):
            time.sleep(args.delay)

    models = sorted({f"{r['provider']}/{r['model']}" for r in results if r["model"]})
    config = {
        "dataset": args.dataset.name,
        "answer_model": ", ".join(models) or "none called",
        "top_k": args.top_k or "server default",
        "judge": f"{args.judge_provider}/{args.judge_model}"
        if judge
        else "none (retrieval metrics only)",
        "api": args.api,
        "finished_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
    }
    summary = summarise(results)
    report = write_report(args.out, args.label, config, summary, results)
    print(json.dumps(summary, indent=2))
    print(f"Report: {report}")


if __name__ == "__main__":
    main()
