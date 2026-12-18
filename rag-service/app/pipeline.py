"""The same RAG flow as the backend, built with LlamaIndex (Phase 8, step 15).

    ingest: file -> SimpleDirectoryReader -> SentenceSplitter -> embeddings -> Qdrant
    query:  question -> VectorIndexRetriever (owner filter) -> response synthesizer -> answer + sources

The backend does each of these steps by hand with LangChain pieces; here
LlamaIndex's index and query engine do them. docs/langchain-vs-llamaindex.md
compares the two.
"""

from __future__ import annotations

import tempfile
from functools import lru_cache
from pathlib import Path

from llama_index.core import PromptTemplate, SimpleDirectoryReader, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.vector_stores import ExactMatchFilter, MetadataFilters
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import QdrantClient

from app.config import settings

NOT_FOUND = "I couldn't find anything about this in your documents."

QA_PROMPT = PromptTemplate(
    "Answer the question using ONLY the context below, which comes from the user's documents. "
    f"If the context doesn't contain the answer, reply exactly: {NOT_FOUND}\n"
    "---------------------\n{context_str}\n---------------------\n"
    "Question: {query_str}\nAnswer: "
)


@lru_cache
def qdrant() -> QdrantClient:
    return QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY)


@lru_cache
def embed_model():
    from llama_index.embeddings.huggingface import HuggingFaceEmbedding

    return HuggingFaceEmbedding(model_name=settings.EMBED_MODEL)


@lru_cache
def llm():
    from llama_index.llms.openai_like import OpenAILike

    if settings.LLM_PROVIDER == "ollama":
        base, key, model = settings.OLLAMA_BASE_URL.rstrip("/") + "/v1", "ollama", settings.OLLAMA_MODEL
    else:
        base, key = "https://api.groq.com/openai/v1", settings.GROQ_API_KEY
        model = "openai/gpt-oss-20b"
    return OpenAILike(
        model=settings.LLM_MODEL or model,
        api_base=base,
        api_key=key or "missing",
        is_chat_model=True,
        context_window=8192,
        max_tokens=settings.LLM_MAX_TOKENS,
        timeout=60,
    )


def vector_store() -> QdrantVectorStore:
    return QdrantVectorStore(
        collection_name=settings.QDRANT_COLLECTION,
        client=qdrant(),
        payload_indexes=[{"field_name": "owner_id", "field_schema": "keyword"}],
    )


def index() -> VectorStoreIndex:
    return VectorStoreIndex.from_vector_store(vector_store(), embed_model=embed_model())


def _delete_file(owner_id: str, filename: str) -> None:
    from qdrant_client import models

    if not qdrant().collection_exists(settings.QDRANT_COLLECTION):
        return
    qdrant().delete(
        settings.QDRANT_COLLECTION,
        points_selector=models.Filter(
            must=[
                models.FieldCondition(key="owner_id", match=models.MatchValue(value=owner_id)),
                models.FieldCondition(key="filename", match=models.MatchValue(value=filename)),
            ]
        ),
    )


def ingest(filename: str, data: bytes, owner_id: str) -> dict:
    """Read, split, embed and store one file. Every chunk carries owner_id."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / Path(filename).name
        path.write_bytes(data)
        documents = SimpleDirectoryReader(input_files=[str(path)]).load_data()
    for d in documents:
        d.metadata = {
            "owner_id": owner_id,
            "filename": Path(filename).name,
            **({"page": d.metadata["page_label"]} if "page_label" in d.metadata else {}),
        }
        d.excluded_embed_metadata_keys = ["owner_id"]
        d.excluded_llm_metadata_keys = ["owner_id"]
    _delete_file(owner_id, Path(filename).name)  # re-uploading a file replaces it
    splitter = SentenceSplitter(chunk_size=settings.CHUNK_SIZE, chunk_overlap=settings.CHUNK_OVERLAP)
    nodes = splitter.get_nodes_from_documents(documents)
    VectorStoreIndex(
        nodes,
        storage_context=StorageContext.from_defaults(vector_store=vector_store()),
        embed_model=embed_model(),
    )
    return {"filename": Path(filename).name, "pages": len(documents), "chunks": len(nodes)}


def _retrieve(question: str, owner_id: str, top_k: int | None):
    filters = MetadataFilters(filters=[ExactMatchFilter(key="owner_id", value=owner_id)])
    retriever = index().as_retriever(similarity_top_k=top_k or settings.TOP_K, filters=filters)
    nodes = retriever.retrieve(question)
    sources = [
        {
            "ref": str(i),
            "filename": n.node.metadata.get("filename"),
            "score": round(float(n.score or 0), 4),
            "preview": n.node.get_content()[:300],
            "node_id": n.node.node_id,
        }
        for i, n in enumerate(nodes, start=1)
    ]
    return nodes, sources


def retrieve(question: str, owner_id: str, top_k: int | None = None) -> list[dict]:
    """Only the caller's chunks, best first. No LLM call."""
    return _retrieve(question, owner_id, top_k)[1]


def query(question: str, owner_id: str, top_k: int | None = None) -> dict:
    """Retrieve only the caller's chunks and answer from them."""
    nodes, sources = _retrieve(question, owner_id, top_k)
    if not nodes:
        return {"answer": NOT_FOUND, "sources": []}
    from llama_index.core.response_synthesizers import get_response_synthesizer

    synth = get_response_synthesizer(llm=llm(), text_qa_template=QA_PROMPT, response_mode="compact")
    response = synth.synthesize(question, nodes)
    return {"answer": str(response).strip() or NOT_FOUND, "sources": sources}
