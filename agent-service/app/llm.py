"""OpenAI-compatible chat models (Groq, Ollama, OpenRouter, OpenAI).

A slimmer copy of the backend's factory: the agent service is deployed on
its own, so it does not import backend code.
"""

from __future__ import annotations

from functools import lru_cache

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.config import settings

PROVIDERS = {
    # name: (base_url, settings attribute with the key, default model)
    "groq": (lambda: "https://api.groq.com/openai/v1", "GROQ_API_KEY", lambda: "openai/gpt-oss-20b"),
    "ollama": (lambda: settings.OLLAMA_BASE_URL.rstrip("/") + "/v1", None, lambda: settings.OLLAMA_MODEL),
    "openrouter": (lambda: "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", lambda: None),
    "openai": (lambda: None, "OPENAI_API_KEY", lambda: None),
}


class LLMConfigError(ValueError):
    pass


def resolve(provider: str | None, model: str | None) -> tuple[str, str]:
    provider = (provider or settings.LLM_PROVIDER).lower()
    if provider not in PROVIDERS:
        raise LLMConfigError(f"Unknown LLM provider '{provider}'. Choose from: {', '.join(PROVIDERS)}")
    _, key_attr, default_model = PROVIDERS[provider]
    if key_attr and not getattr(settings, key_attr):
        raise LLMConfigError(f"{key_attr} is not set, so provider '{provider}' can't be used")
    model = model or (settings.LLM_MODEL if provider == settings.LLM_PROVIDER else None) or default_model()
    if not model:
        raise LLMConfigError(f"Provider '{provider}' needs a model id (set LLM_MODEL)")
    return provider, model


def get_llm(provider: str | None = None, model: str | None = None) -> BaseChatModel:
    return _build(*resolve(provider, model))


@lru_cache(maxsize=16)
def _build(provider: str, model: str) -> BaseChatModel:
    base_url, key_attr, _ = PROVIDERS[provider]
    return ChatOpenAI(
        model=model,
        base_url=base_url(),
        api_key=(getattr(settings, key_attr) if key_attr else "ollama"),
        temperature=settings.LLM_TEMPERATURE,
        max_tokens=settings.LLM_MAX_TOKENS,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=2,
        stream_usage=True,
    )
