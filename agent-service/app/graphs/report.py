"""Report agent (step 19): gather docs -> analyze -> summarize -> report.

    plan -> gather -> analyze -> summarize -> compose

``plan`` splits the topic into a few questions, ``gather`` searches the
caller's documents for each (no LLM), ``analyze`` writes one cited section
per question, ``summarize`` writes the executive summary and ``compose``
assembles Markdown. app/pdf.py turns that Markdown into a PDF.
"""

from __future__ import annotations

import operator
import re
from datetime import date
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from app import tools
from app.config import settings
from app.graphs.common import RunContext, as_source, dedupe, format_passages

PLAN_SYSTEM = (
    "You plan a short internal report. Split the topic into {n} or fewer distinct questions "
    "that the company's documents could answer. One question per line, no numbering, no other text."
)
SECTION_SYSTEM = (
    "Write one report section of 2 to 5 sentences answering the question using ONLY the "
    "numbered passages. Cite facts with the passage numbers in square brackets, like [3]. "
    "If the passages don't answer it, say the documents don't cover it."
)
SUMMARY_SYSTEM = (
    "Write a 3 to 5 sentence executive summary of these report sections for a busy manager. "
    "Keep the citation numbers. No heading."
)
NO_INFO = "The documents don't cover this."


class Section(TypedDict):
    question: str
    refs: list[int]
    text: str


class ReportState(TypedDict, total=False):
    topic: str
    questions: list[str]
    sources: list[dict]
    hits_by_question: list[list[int]]
    sections: list[Section]
    summary: str
    markdown: str
    steps: Annotated[list[str], operator.add]


def _parse_questions(text: str, limit: int) -> list[str]:
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", ln).strip() for ln in text.splitlines()]
    return [ln for ln in lines if len(ln) > 3][:limit]


def build(ctx: RunContext, max_sections: int | None = None):
    n = max_sections or settings.REPORT_MAX_SECTIONS

    def plan(state: ReportState) -> dict:
        questions = _parse_questions(ctx.ask(PLAN_SYSTEM.format(n=n), f"Topic: {state['topic']}"), n)
        questions = questions or [state["topic"]]
        return {"questions": questions, "steps": [f"plan: {len(questions)} sections"]}

    def gather(state: ReportState) -> dict:
        # One numbered source list for the whole report, so [3] means the same everywhere.
        sources: list[dict] = []
        index: dict[str, int] = {}
        per_question: list[list[int]] = []
        for q in state["questions"]:
            refs = []
            for hit in dedupe(tools.search_documents(ctx.caller.token, q)):
                key = hit.get("chunk_id") or hit["content"]
                if key not in index:
                    sources.append(hit)
                    index[key] = len(sources)
                refs.append(index[key])
            per_question.append(refs)
        return {
            "sources": sources,
            "hits_by_question": per_question,
            "steps": [f"gather: {len(sources)} passages for {len(per_question)} questions"],
        }

    def analyze(state: ReportState) -> dict:
        sections: list[Section] = []
        for q, refs in zip(state["questions"], state["hits_by_question"], strict=True):
            if not refs:
                sections.append({"question": q, "refs": [], "text": NO_INFO})
                continue
            passages = "\n\n".join(format_passages([state["sources"][r - 1]], start=r) for r in refs)
            text = ctx.ask(SECTION_SYSTEM, f"Question: {q}\n\nPassages:\n{passages}")
            sections.append({"question": q, "refs": refs, "text": text or NO_INFO})
        return {"sections": sections, "steps": [f"analyze: {len(sections)} sections written"]}

    def summarize(state: ReportState) -> dict:
        if all(s["text"] == NO_INFO for s in state["sections"]):
            return {
                "summary": "Your documents don't contain information on this topic.",
                "steps": ["summarize: nothing to summarize (no LLM call)"],
            }
        body = "\n\n".join(f"{s['question']}\n{s['text']}" for s in state["sections"])
        return {"summary": ctx.ask(SUMMARY_SYSTEM, body), "steps": ["summarize: done"]}

    def compose(state: ReportState) -> dict:
        lines = [
            f"# {state['topic']}",
            "",
            f"Generated {date.today().isoformat()} by the report agent.",
            "",
            "## Executive summary",
            "",
            state["summary"],
            "",
        ]
        for s in state["sections"]:
            lines += [f"## {s['question']}", "", s["text"], ""]
        if state["sources"]:
            lines += ["## Sources", ""]
            lines += [f"- [{i}] {h.get('filename')}" for i, h in enumerate(state["sources"], start=1)]
        return {"markdown": "\n".join(lines).strip() + "\n", "steps": ["compose: markdown ready"]}

    g = StateGraph(ReportState)
    names = ["plan", "gather", "analyze", "summarize", "compose"]
    for name, fn in zip(names, [plan, gather, analyze, summarize, compose], strict=True):
        g.add_node(name, fn)
    g.add_edge(START, names[0])
    for a, b in zip(names, names[1:], strict=False):
        g.add_edge(a, b)
    g.add_edge(names[-1], END)
    return g.compile()


def run(ctx: RunContext, topic: str, max_sections: int | None = None) -> dict:
    state = build(ctx, max_sections).invoke({"topic": topic, "steps": []})
    return {
        "title": topic,
        "markdown": state["markdown"],
        "sources": [as_source(i, h) for i, h in enumerate(state["sources"], start=1)],
        "steps": state["steps"],
    }
