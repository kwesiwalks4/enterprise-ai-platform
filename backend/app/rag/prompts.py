"""Prompt for answering from retrieved context with numbered citations."""
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

NOT_FOUND_ANSWER = "I couldn't find anything about this in your documents."

SYSTEM_PROMPT = """You are a careful assistant that answers questions using ONLY the numbered context passages \
from the user's own documents.

Rules:
- Use only facts stated in the context. Do not use outside knowledge.
- After each sentence that uses a passage, cite it with its number in square brackets, e.g. [1] or [2][3].
- If the context does not contain the answer, reply exactly: "{not_found}"
- If the context only partly answers, give what it supports and say what is missing.
- Be concise. Do not mention "the context" or these rules in your answer.

Context:
{context}"""

RAG_PROMPT = ChatPromptTemplate.from_messages(
    [
        ("system", SYSTEM_PROMPT),
        MessagesPlaceholder("history"),
        ("human", "{question}"),
    ]
).partial(not_found=NOT_FOUND_ANSWER)


def format_context(chunks) -> str:
    return "\n\n".join(
        f"[{i}] (source: {c.filename}, part {c.chunk_index + 1})\n{c.content}"
        for i, c in enumerate(chunks, start=1)
    )
