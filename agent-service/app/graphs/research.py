"""Research agent (step 20): RAG + external search -> research summary.

    START -> search_documents --\\
          \\-> search_web -------> synthesize -> END

The two searches run in parallel (a LangGraph fan-out). The summary keeps
internal and public sources apart: [D1] is a document, [W1] a web page.
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from app import tools
from app.graphs.common import RunContext, as_source, format_passages

SYNTH_SYSTEM = (
    "You write a short research summary (2 to 4 paragraphs, then 2 to 4 bullet points of "
    "key takeaways). Use ONLY the passages given. Passages [D…] are the company's internal "
    "documents and passages [W…] are public web pages. Cite every fact, like [D1] or [W2]. "
    "Say where internal documents and public sources agree or differ. If neither covers "
    "the question, say so plainly."
)


class ResearchState(TypedDict, total=False):
    question: str
    doc_hits: list[dict]
    web_hits: list[dict]
    summary: str
    steps: Annotated[list[str], operator.add]


def build(ctx: RunContext, use_web: bool = True):
    def search_documents(state: ResearchState) -> dict:
        hits = tools.search_documents(ctx.caller.token, state["question"])
        return {"doc_hits": hits, "steps": [f"documents: {len(hits)} passages"]}

    def search_web(state: ResearchState) -> dict:
        hits = tools.search_web(state["question"]) if use_web else []
        return {"web_hits": hits, "steps": [f"web: {len(hits)} pages" if use_web else "web: off"]}

    def synthesize(state: ResearchState) -> dict:
        docs, web = state.get("doc_hits", []), state.get("web_hits", [])
        if not docs and not web:
            return {
                "summary": "Neither your documents nor the web search found anything on this.",
                "steps": ["synthesize: nothing found (no LLM call)"],
            }
        context = "\n\n".join(part for part in (format_passages(docs, "D"), format_passages(web, "W")) if part)
        summary = ctx.ask(SYNTH_SYSTEM, f"Passages:\n{context}\n\nResearch question: {state['question']}")
        return {"summary": summary, "steps": ["synthesize: done"]}

    g = StateGraph(ResearchState)
    g.add_node("search_documents", search_documents)
    g.add_node("search_web", search_web)
    g.add_node("synthesize", synthesize)
    g.add_edge(START, "search_documents")
    g.add_edge(START, "search_web")
    g.add_edge(["search_documents", "search_web"], "synthesize")
    g.add_edge("synthesize", END)
    return g.compile()


def run(ctx: RunContext, question: str, use_web: bool = True) -> dict:
    state = build(ctx, use_web).invoke({"question": question, "steps": []})
    sources = [as_source(i, h, "D") for i, h in enumerate(state.get("doc_hits", []), start=1)]
    sources += [
        {"ref": f"W{i}", "title": w["title"], "url": w["url"], "preview": w["content"][:300]}
        for i, w in enumerate(state.get("web_hits", []), start=1)
    ]
    return {"summary": state["summary"], "sources": sources, "steps": state["steps"]}
