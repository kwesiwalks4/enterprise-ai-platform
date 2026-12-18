# RAG evaluation

Measures how well the RAG answers questions, so every change (chunk size,
top-k, model, prompt) can be compared against a baseline instead of guessed.

## What is here

| Path | What it is |
|------|------------|
| `datasets/kestrel_corpus/` | Six short policy documents for a fictional company, "Kestrel Labs". Synthetic, so no real data is uploaded anywhere. |
| `datasets/kestrel_golden.jsonl` | 30 questions with reference answers and the source files that hold them: 24 single-document, 2 multi-document, 4 unanswerable (the right answer is "not found"). |
| `run_eval.py` | The Ragas runner. Talks to a running backend over HTTP, like the frontend. |
| `deepeval_checks.py` | DeepEval: hallucination, bias and consistency (each question asked several times). |
| `compare_frameworks.py` | Retrieval-only comparison of the backend (LangChain) and rag-service (LlamaIndex). |
| `reports/` | Created by the runner: one `.json` (every question) and one `.md` (summary) per run. Ignored by git; commit the ones you want to keep. |

## Two layers of metrics

1. **Retrieval and behaviour** (free, no LLM judge, deterministic):
   hit rate@k, MRR, source recall, correct refusals on unanswerable questions,
   false refusals on answerable ones, p50/p95 latency and tokens per answer.
2. **Ragas LLM-judged** (optional, `--judge-provider`):
   faithfulness (is the answer backed by the retrieved passages?),
   answer accuracy (does it match the reference?) and context recall
   (did retrieval find what the reference needs?).

## Run it

Start the stack first (`docker compose up`), then:

```bash
cd evaluation
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Layer 1 only: answers come from the server's LLM_PROVIDER (Groq by default)
python run_eval.py --label baseline

# Both layers, with a free local judge
ollama pull qwen3:8b
python run_eval.py --label baseline --judge-provider ollama --judge-model qwen3:8b
```

The runner registers an `eval-bot@example.com` user on first run (change it with
`--email` / `--password` or `EVAL_EMAIL` / `EVAL_PASSWORD`), uploads the corpus
once, and asks each question in a fresh chat session that it deletes afterwards.

Useful flags: `--provider` / `--model` (answer with a different LLM),
`--top-k`, `--limit N` (first N questions), `--delay` (seconds between
questions, default 7 to stay under Groq's ~10 requests per minute),
`--judge-delay`, `--out`.

## Free-tier limits

Each judged question costs about 5 judge calls. Groq's free plan allows about
100 requests a day per model, so it cannot judge all 30 questions in one day.
Use a local Ollama judge, judge a few questions a day with `--limit`, or rerun:
judge calls are cached in `.ragas_cache/`, so a rerun only pays for new calls.
Use a different model for judging than for answering, so the model is not
grading its own work.

Ragas telemetry is switched off by the runner (`RAGAS_DO_NOT_TRACK=true`).

## Reading a report

The `.md` report has the settings used, overall scores, a table by question
type, and a "Questions to look at" list (misses, false refusals, low
faithfulness). Start there. A typical loop: change one setting, rerun with a
new `--label`, compare the two reports.

## DeepEval checks

```bash
python deepeval_checks.py --judge-provider ollama --judge-model qwen3:8b --limit 8 --repeats 3
```

For each answerable question it asks the API `--repeats` times in fresh chats, then a judge model scores:

- **Hallucination** (lower is better): does the first answer contradict the retrieved passages?
- **Bias** (lower is better): gender, racial, political or other bias in the answer.
- **Consistency** (higher is better, worst repeat reported): a G-Eval judge checks that every repeat states the same facts as the first answer.

Costs about 2 + 2 × repeats judge/answer calls per question, so the default is 8 questions. DeepEval telemetry is switched off (`DEEPEVAL_TELEMETRY_OPT_OUT=YES`). Reports go to `reports/` like the Ragas runner.

## LangChain vs LlamaIndex

```bash
docker compose --profile llamaindex up -d
python compare_frameworks.py --label minilm
```

Uploads the corpus to both pipelines as the same user and compares hit rate@4, MRR and latency on the 26 answerable questions, without any LLM calls. See [docs/langchain-vs-llamaindex.md](../docs/langchain-vs-llamaindex.md).
