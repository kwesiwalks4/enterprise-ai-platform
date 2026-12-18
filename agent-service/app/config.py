from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Must match the backend: the agent service checks the same JWTs.
    SECRET_KEY: str
    ALGORITHM: str = "HS256"
    # The backend does retrieval (and enforces who can see which document).
    BACKEND_URL: str = "http://backend:8000"

    # LLM: same providers and defaults as the backend's factory.
    LLM_PROVIDER: str = "groq"
    LLM_MODEL: str | None = None
    LLM_TEMPERATURE: float = 0.1
    LLM_MAX_TOKENS: int = 900
    LLM_TIMEOUT_SECONDS: int = 60
    GROQ_API_KEY: str | None = None
    OPENROUTER_API_KEY: str | None = None
    OPENAI_API_KEY: str | None = None
    OLLAMA_BASE_URL: str = "http://ollama:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"

    AGENT_TOP_K: int = 4
    # Knowledge agent: how many times it may rewrite a query that found nothing useful.
    AGENT_MAX_REWRITES: int = 1
    # Report agent: at most this many sections (one LLM call each).
    REPORT_MAX_SECTIONS: int = 4

    # Research agent web search: "wikipedia" (free, no key) or "tavily"
    # (free plan, 1,000 credits a month, needs TAVILY_API_KEY). "none" turns it off.
    WEB_SEARCH: str = "wikipedia"
    TAVILY_API_KEY: str | None = None
    WEB_RESULTS: int = 3

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
