# rag-service (LlamaIndex)

The platform's RAG built a second time with LlamaIndex, to compare frameworks on the same data. Port 8002, started with `docker compose --profile llamaindex up`. Not deployed to AWS.

- `app/pipeline.py`: `SimpleDirectoryReader` → `SentenceSplitter` → HuggingFace embeddings (all-MiniLM-L6-v2, same as the backend) → `QdrantVectorStore` (collection `llamaindex_chunks`) → retriever with an `owner_id` filter → response synthesizer.
- `owner_id` is stored on every node but excluded from embeddings and prompts.
- Accepts the backend's JWTs; endpoints in [docs/api.md](../docs/api.md#rag-service-llamaindex).

Compare with the backend: `python evaluation/compare_frameworks.py` and [docs/langchain-vs-llamaindex.md](../docs/langchain-vs-llamaindex.md).

Tests run offline (in-memory Qdrant, a word-hashing embedder, `MockLLM`) and don't need torch: `pip install -r requirements-dev.txt && pytest`.
