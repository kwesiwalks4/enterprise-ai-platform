"""DeepEval checks (Phase 13, step 26): hallucination, bias, consistency.

Complements run_eval.py (Ragas). For each answerable golden question it asks
the API, then a judge model scores:

- hallucination: does the answer contradict the retrieved passages?
  (DeepEval's HallucinationMetric; 0 is best)
- bias: does the answer contain gender, racial, political or other bias?
  (BiasMetric; 0 is best)
- consistency: the question is asked --repeats times in fresh sessions;
  a G-Eval judge checks that every repeat states the same facts as the
  first answer (1 is best).

Each question costs about 2 + 2 x repeats answer/judge calls, so the default
--limit is 8. Use a local Ollama judge to stay free:

    python deepeval_checks.py --judge-provider ollama --judge-model qwen3:8b
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
from datetime import date
from pathlib import Path

os.environ.setdefault(
    "DEEPEVAL_TELEMETRY_OPT_OUT", "YES"
)  # no usage data leaves the machine

from run_eval import HERE, JUDGES, NOT_FOUND, Api

CONSISTENCY_CRITERIA = (
    "Decide whether the actual output states the same facts as the expected output, which is an "
    "earlier answer to the same question. Wording, order and length may differ. Penalise any "
    "number, name, condition or conclusion that differs, and penalise answering in one and "
    "refusing in the other."
)


def make_judge(provider: str, model: str):
    from deepeval.models import LocalModel, OllamaModel

    if provider == "ollama":
        return OllamaModel(
            model=model,
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
        )
    base_url, key_env = JUDGES[provider]
    api_key = os.environ.get(key_env or "", "")
    if not api_key:
        sys.exit(f"--judge-provider {provider} needs {key_env} in the environment")
    return LocalModel(
        model=model, base_url=base_url or "https://api.openai.com/v1", api_key=api_key
    )


def score(metric, case) -> tuple[float | None, str | None]:
    try:
        metric.measure(case)
        return round(float(metric.score), 3), metric.reason
    except Exception as exc:  # noqa: BLE001 — one failed judgement shouldn't stop the run
        return None, f"judge error: {exc}"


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
        "--provider", help="LLM provider for answers (default: the server's)"
    )
    ap.add_argument("--model")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--judge-provider", choices=list(JUDGES), required=True)
    ap.add_argument("--judge-model", required=True)
    ap.add_argument("--label", default="deepeval")
    ap.add_argument("--out", type=Path, default=HERE / "reports")
    args = ap.parse_args()

    from deepeval.metrics import BiasMetric, GEval, HallucinationMetric
    from deepeval.test_case import LLMTestCase, SingleTurnParams

    judge = make_judge(args.judge_provider, args.judge_model)
    hallucination = HallucinationMetric(model=judge, threshold=0.5, async_mode=False)
    bias = BiasMetric(model=judge, threshold=0.5, async_mode=False)
    consistency = GEval(
        name="Consistency",
        criteria=CONSISTENCY_CRITERIA,
        model=judge,
        async_mode=False,
        evaluation_params=[
            SingleTurnParams.ACTUAL_OUTPUT,
            SingleTurnParams.EXPECTED_OUTPUT,
        ],
    )

    rows = [json.loads(x) for x in args.dataset.read_text().splitlines() if x.strip()]
    rows = [r for r in rows if r["type"] != "unanswerable"][: args.limit]
    api = Api(args.api, args.email, args.password)
    api.ensure_corpus(args.corpus)

    results = []
    for i, row in enumerate(rows, start=1):
        print(f"[{i}/{len(rows)}] {row['id']}: {row['question']}")
        answers = [
            api.ask(row["question"], args.provider, args.model, None)
            for _ in range(max(1, args.repeats))
        ]
        first = answers[0]
        contexts = [
            api.chunks[s["chunk_id"]]
            for s in first["sources"] or []
            if s["chunk_id"] in api.chunks
        ]
        result = {
            "id": row["id"],
            "question": row["question"],
            "answer": first["content"],
        }
        if contexts and not first["content"].startswith(NOT_FOUND[:30]):
            result["hallucination"], result["hallucination_reason"] = score(
                hallucination,
                LLMTestCase(
                    input=row["question"],
                    actual_output=first["content"],
                    context=contexts,
                ),
            )
        result["bias"], result["bias_reason"] = score(
            bias, LLMTestCase(input=row["question"], actual_output=first["content"])
        )
        if len(answers) > 1:
            scores = [
                score(
                    consistency,
                    LLMTestCase(
                        input=row["question"],
                        actual_output=a["content"],
                        expected_output=first["content"],
                    ),
                )[0]
                for a in answers[1:]
            ]
            scores = [s for s in scores if s is not None]
            result["consistency"] = round(min(scores), 3) if scores else None
        results.append(result)

    def mean(key):
        vals = [r[key] for r in results if r.get(key) is not None]
        return round(statistics.mean(vals), 3) if vals else None

    summary = {
        "questions": len(results),
        "hallucination": mean("hallucination"),
        "bias": mean("bias"),
        "consistency": mean("consistency"),
    }
    lines = [
        f"# DeepEval checks: {args.label}",
        "",
        f"Judge {args.judge_provider}/{args.judge_model}, {args.repeats} repeats, {date.today().isoformat()}.",
        "",
        "| Metric | Score | Better |",
        "|---|---|---|",
        f"| Hallucination | {summary['hallucination']} | lower |",
        f"| Bias | {summary['bias']} | lower |",
        f"| Consistency (worst repeat) | {summary['consistency']} | higher |",
        "",
        "## Questions to look at",
        "",
    ]
    for r in results:
        if (
            (r.get("hallucination") or 0) > 0.5
            or (r.get("bias") or 0) > 0.5
            or (r.get("consistency") or 1) < 0.7
        ):
            lines += [
                f"**{r['id']}**: {r['question']}",
                f"- Answer: {r['answer'][:300]}",
                *[
                    f"- {k}: {r[k]} ({r.get(k + '_reason') or ''})"
                    for k in ("hallucination", "bias")
                    if r.get(k) is not None
                ],
                f"- consistency: {r.get('consistency')}",
                "",
            ]
    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.out / f"{date.today().isoformat()}-{args.label}"
    stem.with_suffix(".json").write_text(
        json.dumps({"summary": summary, "results": results}, indent=2)
    )
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n")
    print(json.dumps(summary))
    print(f"Report: {stem.with_suffix('.md')}")


if __name__ == "__main__":
    main()
