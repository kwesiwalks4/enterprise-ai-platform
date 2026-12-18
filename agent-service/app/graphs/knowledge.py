"""Knowledge agent (step 18): search documents, answer questions.

    retrieve -> grade --enough--> answer
                  \\--not enough--> rewrite -> retrieve   (at most AGENT_MAX_REWRITES times)

Compared with plain RAG it checks whether the passages actually answer the
question and, if not, rewrites the search query and tries again.
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from app import tools
from app.config import settings
from app.graphs.common import NOT_FOUND, RunContext, as_source, dedupe, format_passages

GRADE_SYSTEM = (
    "You check search results. Reply with exactly YES if the passages contain the "
    "information needed to answer the question, otherwise reply with exactly NO."
)
REWRITE_SYSTEM = (
    "Rewrite the question as a short search query for a company document search "
    "engine: keywords and likely synonyms, no explanation. Reply with the query only."
)
ANSWER_SYSTEM = (
    "You answer questions using ONLY the numbered passages from the user's documents. "
    "Cite every fact with its passage number in square brackets, like [1] or [2]. "
    f"If the passages don't contain the answer, reply exactly: {NOT_FOUND}"
)


class KnowledgeState(TypedDict, total=False):
    question: str
    query: str
    hits: list[dict]
    rewrites: int
    enough: bool
    answer: str
    steps: Annotated[list[str], operator.add]


def build(ctx: RunContext, top_k: int | None = None):
    def retrieve(state: KnowledgeState) -> dict:
        query = state.get("query") or state["question"]
        new = tools.search_documents(ctx.caller.token, query, top_k)
        hits = dedupe([*state.get("hits", []), *new])[: (top_k or settings.AGENT_TOP_K) + 2]
        return {"hits": hits, "steps": [f"search: {query!r} -> {len(new)} passages"]}

    def grade(state: KnowledgeState) -> dict:
        if not state["hits"]:
            return {"enough": False, "steps": ["grade: nothing found"]}
        verdict = ctx.ask(
            GRADE_SYSTEM,
            f"Question: {state['question']}\n\nPassages:\n{format_passages(state['hits'])}",
        )
        enough = verdict.strip().upper().startswith("YES")
        return {"enough": enough, "steps": [f"grade: {'enough' if enough else 'not enough'}"]}

    def route(state: KnowledgeState) -> str:
        if state["enough"] or state.get("rewrites", 0) >= settings.AGENT_MAX_REWRITES:
            return "answer"
        return "rewrite"

    def rewrite(state: KnowledgeState) -> dict:
        query = ctx.ask(REWRITE_SYSTEM, state["question"]).splitlines()[0].strip().strip('"')
        return {"query": query, "rewrites": state.get("rewrites", 0) + 1, "steps": [f"rewrite: {query!r}"]}

    def answer(state: KnowledgeState) -> dict:
        if not state["hits"]:
            return {"answer": NOT_FOUND, "steps": ["answer: not found (no LLM call)"]}
        text = ctx.ask(
            ANSWER_SYSTEM,
            f"Passages:\n{format_passages(state['hits'])}\n\nQuestion: {state['question']}",
        )
        return {"answer": text or NOT_FOUND, "steps": ["answer: written"]}

    g = StateGraph(KnowledgeState)
    for name, fn in [("retrieve", retrieve), ("grade", grade), ("rewrite", rewrite), ("answer", answer)]:
        g.add_node(name, fn)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "grade")
    g.add_conditional_edges("grade", route, {"answer": "answer", "rewrite": "rewrite"})
    g.add_edge("rewrite", "retrieve")
    g.add_edge("answer", END)
    return g.compile()


def run(ctx: RunContext, question: str, top_k: int | None = None) -> dict:
    state = build(ctx, top_k).invoke({"question": question, "steps": []})
    return {
        "answer": state["answer"],
        "sources": [as_source(i, h) for i, h in enumerate(state["hits"], start=1)],
        "steps": state["steps"],
    }
