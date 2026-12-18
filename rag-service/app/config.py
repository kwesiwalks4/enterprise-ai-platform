from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    SECRET_KEY: str  # same as the backend: this service accepts its JWTs
    ALGORITHM: str = "HS256"

    QDRANT_URL: str = "http://qdrant:6333"
    QDRANT_API_KEY: str | None = None
    # Its own collection, so the two pipelines never mix vectors.
    QDRANT_COLLECTION: str = "llamaindex_chunks"
    # Same embedding model as the backend's default ("minilm"), so a comparison
    # measures the framework, not the embedding model.
    EMBED_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    CHUNK_SIZE: int = 512
    CHUNK_OVERLAP: int = 64
    TOP_K: int = 4

    LLM_PROVIDER: str = "groq"  # groq or ollama (both OpenAI-compatible)
    LLM_MODEL: str | None = None
    GROQ_API_KEY: str | None = None
    OLLAMA_BASE_URL: str = "http://ollama:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"
    LLM_MAX_TOKENS: int = 800

    MAX_UPLOAD_SIZE: int = 20 * 1024 * 1024

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
