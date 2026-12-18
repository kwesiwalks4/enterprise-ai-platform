"""LangChain-style pipeline (backend) vs LlamaIndex (rag-service): retrieval only.

Uploads the Kestrel corpus to both services as the same user, then asks
every answerable golden question and compares where the right document
lands: hit rate@k, MRR and latency. No LLM calls, so it is free and
deterministic. Both use all-MiniLM-L6-v2 embeddings; what differs is the
chunking (backend: token-based recursive splitter; LlamaIndex: sentence
splitter) and each framework's retrieval code.

    python compare_frameworks.py --label minilm-default
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import date
from pathlib import Path

import httpx

from run_eval import HERE, Api


def rank_metrics(retrieved: list[str], expected: set[str]) -> tuple[bool, float]:
    ranks = [i for i, name in enumerate(retrieved, start=1) if name in expected]
    return bool(ranks), (1 / ranks[0] if ranks else 0.0)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--rag-service", default="http://localhost:8002")
    ap.add_argument("--email", default="eval-bot@example.com")
    ap.add_argument("--password", default="eval-bot-password")
    ap.add_argument(
        "--dataset", type=Path, default=HERE / "datasets/kestrel_golden.jsonl"
    )
    ap.add_argument("--corpus", type=Path, default=HERE / "datasets/kestrel_corpus")
    ap.add_argument("--top-k", type=int, default=4)
    ap.add_argument("--label", default="compare")
    ap.add_argument("--out", type=Path, default=HERE / "reports")
    args = ap.parse_args()

    api = Api(args.api, args.email, args.password)
    api.ensure_corpus(args.corpus)
    li = httpx.Client(
        base_url=args.rag_service.rstrip("/") + "/api/v1/llamaindex",
        timeout=120,
        headers={"Authorization": api.http.headers["Authorization"]},
    )
    for path in sorted(args.corpus.iterdir()):
        li.post(
            "/ingest", files={"file": (path.name, path.read_bytes())}
        ).raise_for_status()

    rows = [json.loads(x) for x in args.dataset.read_text().splitlines() if x.strip()]
    rows = [r for r in rows if r["type"] != "unanswerable"]
    results = {"langchain (backend)": [], "llamaindex (rag-service)": []}
    for row in rows:
        expected = set(row["reference_sources"])

        t = time.perf_counter()
        r = api.http.post(
            "/embeddings/search", json={"query": row["question"], "top_k": args.top_k}
        )
        r.raise_for_status()
        names = [h["filename"] for h in r.json()["results"]]
        results["langchain (backend)"].append(
            (*rank_metrics(names, expected), time.perf_counter() - t)
        )

        t = time.perf_counter()
        r = li.post(
            "/retrieve", json={"question": row["question"], "top_k": args.top_k}
        )
        r.raise_for_status()
        names = [s["filename"] for s in r.json()["sources"]]
        results["llamaindex (rag-service)"].append(
            (*rank_metrics(names, expected), time.perf_counter() - t)
        )

    lines = [
        f"# Retrieval comparison: {args.label}",
        "",
        f"{len(rows)} answerable questions, top_k={args.top_k}, run {date.today().isoformat()}.",
        "",
        "| Pipeline | Hit rate@k | MRR | p50 latency (ms) |",
        "|---|---|---|---|",
    ]
    summary = {}
    for name, res in results.items():
        hit = round(statistics.mean(float(h) for h, _, _ in res), 3)
        mrr = round(statistics.mean(rr for _, rr, _ in res), 3)
        p50 = int(statistics.median(s for _, _, s in res) * 1000)
        summary[name] = {"hit_rate": hit, "mrr": mrr, "latency_p50_ms": p50}
        lines.append(f"| {name} | {hit} | {mrr} | {p50} |")
    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.out / f"{date.today().isoformat()}-{args.label}"
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n")
    stem.with_suffix(".json").write_text(json.dumps(summary, indent=2))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
