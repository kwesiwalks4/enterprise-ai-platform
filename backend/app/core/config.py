from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    DATABASE_URL: str
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Directory (relative to the backend working dir, or absolute) where
    # uploaded documents are persisted. Git-ignored at runtime.
    UPLOAD_DIR: str = "uploads"
    # Maximum allowed upload size in bytes (default 50 MB).
    MAX_UPLOAD_SIZE: int = 50 * 1024 * 1024
    # Optional: keep a copy of every original upload in this S3 bucket (AWS).
    S3_BUCKET: str | None = None
    AWS_REGION: str = "us-east-1"

    # Browser origins allowed to call the API directly (comma-separated).
    # Not needed when the frontend proxies /api (Vite dev server, nginx).
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    # --- Phase 5 & 6: Embeddings + Qdrant Vector Database ---
    # Qdrant connection URL (defaults to the docker-compose service).
    QDRANT_URL: str = "http://qdrant:6333"
    # Only for a hosted cluster (e.g. Qdrant Cloud's free tier on AWS).
    QDRANT_API_KEY: str | None = None
    # Default Qdrant collection storing document chunk vectors.
    QDRANT_COLLECTION: str = "documents"
    # Default embedding provider name ("minilm", "bge" or "openai").
    DEFAULT_EMBEDDING_MODEL: str = "minilm"
    # Optional OpenAI API key — enables the OpenAI embedding provider.
    OPENAI_API_KEY: str | None = None

    # --- Phase 7–9: LLMs and RAG ---
    # Default chat provider: "groq" (free tier, open-weight models), "ollama"
    # (local, no key), "openrouter", "openai" or "anthropic".
    LLM_PROVIDER: str = "groq"
    # Model id for LLM_PROVIDER. Empty = that provider's default in app/llm/factory.py.
    LLM_MODEL: str | None = None
    LLM_TEMPERATURE: float = 0.1
    LLM_MAX_TOKENS: int = 800
    LLM_TIMEOUT_SECONDS: int = 60
    GROQ_API_KEY: str | None = None
    OPENROUTER_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    OLLAMA_BASE_URL: str = "http://ollama:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"

    # Retrieval settings. Groq's free tier allows about 8K tokens per minute,
    # so the default context budget is kept small.
    RAG_TOP_K: int = 4
    RAG_MIN_SCORE: float = 0.2
    RAG_MAX_CONTEXT_TOKENS: int = 3000
    RAG_HISTORY_MESSAGES: int = 6

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()