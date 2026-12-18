# LangChain vs LlamaIndex: the same RAG built twice

The backend's RAG is assembled from LangChain pieces (`backend/app/rag/`). `rag-service/` builds the same flow with LlamaIndex. Both use the same embedding model (all-MiniLM-L6-v2), the same Qdrant server (separate collections) and the same LLM providers, so differences come from the frameworks and their defaults.

## How each one is built

| Step | Backend (LangChain pieces) | rag-service (LlamaIndex) |
|---|---|---|
| Read files | Own extractors: pymupdf, python-docx, BeautifulSoup | `SimpleDirectoryReader` |
| Chunk | `RecursiveCharacterTextSplitter`, 1,000 tokens, 200 overlap, counted with tiktoken | `SentenceSplitter`, 512 tokens, 64 overlap |
| Embed and store | Own `EmbeddingFactory` + `QdrantService`; payload holds owner, document and chunk ids | `VectorStoreIndex` + `QdrantVectorStore`; LlamaIndex stores the node JSON in the payload |
| Access control | Qdrant filter on `owner_id`, plus soft-deleted documents removed | `MetadataFilters` on `owner_id` (kept out of the embedding and the prompt) |
| Retrieve | `query_points`, score threshold 0.2, token budget 3,000 | `VectorIndexRetriever`, top k |
| Prompt and answer | `ChatPromptTemplate` with numbered passages, chat history, `[n]` citations, streamed over SSE | `get_response_synthesizer(response_mode="compact")` with a custom QA template |
| Code size | About 320 lines for retriever, prompts and chain (ingestion is separate) | About 150 lines including ingestion |

## What the comparison showed while building

- **LlamaIndex is faster to a working pipeline.** Reading, splitting, indexing and querying are four calls. The backend needed its own extraction, chunk bookkeeping in Postgres and vector payload design.
- **The hand-built chain is easier to control.** Citation numbering that matches the source list, a hard context budget for Groq's 8K tokens-per-minute limit, skipping the LLM when nothing relevant is found, chat history and token-by-token streaming were all straightforward with small LangChain pieces. In LlamaIndex each needs a custom template, callback or synthesizer.
- **Data model.** LlamaIndex owns its payload format (`_node_content`), which makes the vectors harder to share with other code. The backend's payload is a plain set of ids that the API and the agents both use.
- **Multi-tenancy needs care in both.** In LlamaIndex, metadata is embedded and sent to the LLM by default; `owner_id` has to be excluded explicitly (`excluded_embed_metadata_keys`, `excluded_llm_metadata_keys`). A test checks this.

## Measuring it

```bash
docker compose --profile llamaindex up -d
cd evaluation && python compare_frameworks.py --label minilm-defaults
```

The script uploads the Kestrel corpus to both services as the same user and asks the 26 answerable golden questions in retrieval-only mode (no LLM calls), reporting hit rate@4, MRR and latency. Run it on your machine with the real embedding model: the numbers produced while building used stand-in embedders and don't reflect either framework.

Things worth trying next: the same chunk size in both (to separate chunking from framework effects), LlamaIndex's hybrid search, and a re-ranker in each.
