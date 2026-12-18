"""LLM factory: one place that turns a provider name into a chat model.

Groq, OpenRouter, Ollama and OpenAI all speak the OpenAI Chat Completions
API, so they share ``ChatOpenAI`` with a different ``base_url``. Anthropic
uses its own client. Every caller (RAG, agents, evaluation) asks for a model
here, so switching provider is a config change, not a code change.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

from langchain_core.language_models.chat_models import BaseChatModel

from app.core.config import settings


class LLMConfigError(ValueError):
    """Unknown provider, missing API key or missing model id."""


@dataclass(frozen=True)
class ProviderSpec:
    name: str
    description: str
    # Settings attribute holding the API key; None = no key needed (Ollama).
    key_setting: str | None
    default_model: Callable[[], str | None]
    base_url: Callable[[], str | None]
    free: bool = False


PROVIDERS: dict[str, ProviderSpec] = {
    "groq": ProviderSpec(
        name="groq",
        description="Groq cloud, free tier, open-weight models (OpenAI-compatible API)",
        key_setting="GROQ_API_KEY",
        # gpt-oss-20b: OpenAI's open-weight model, Apache 2.0. Listed on Groq's
        # free plan (about 10 requests/min, 100/day, 8K tokens/min, Dec 2026).
        default_model=lambda: "openai/gpt-oss-20b",
        base_url=lambda: "https://api.groq.com/openai/v1",
        free=True,
    ),
    "ollama": ProviderSpec(
        name="ollama",
        description="Local open-source models through Ollama, no API key",
        key_setting=None,
        default_model=lambda: settings.OLLAMA_MODEL,
        base_url=lambda: settings.OLLAMA_BASE_URL.rstrip("/") + "/v1",
        free=True,
    ),
    "openrouter": ProviderSpec(
        name="openrouter",
        description="OpenRouter; free models end in ':free' (set LLM_MODEL)",
        key_setting="OPENROUTER_API_KEY",
        default_model=lambda: None,
        base_url=lambda: "https://openrouter.ai/api/v1",
    ),
    "openai": ProviderSpec(
        name="openai",
        description="OpenAI (paid; set LLM_MODEL)",
        key_setting="OPENAI_API_KEY",
        default_model=lambda: None,
        base_url=lambda: None,
    ),
    "anthropic": ProviderSpec(
        name="anthropic",
        description="Anthropic Claude (paid)",
        key_setting="ANTHROPIC_API_KEY",
        default_model=lambda: "claude-haiku-5-5",
        base_url=lambda: None,
    ),
}


def _api_key(spec: ProviderSpec) -> str | None:
    return getattr(settings, spec.key_setting) if spec.key_setting else None


def is_configured(provider: str) -> bool:
    spec = PROVIDERS.get(provider)
    return spec is not None and (spec.key_setting is None or bool(_api_key(spec)))


def resolve(provider: str | None = None, model: str | None = None) -> tuple[str, str]:
    """Fill in defaults and validate. Returns ``(provider, model)``."""
    provider = (provider or settings.LLM_PROVIDER).lower()
    spec = PROVIDERS.get(provider)
    if spec is None:
        raise LLMConfigError(f"Unknown LLM provider '{provider}'. Choose one of: {', '.join(PROVIDERS)}")
    if not is_configured(provider):
        raise LLMConfigError(f"Provider '{provider}' needs {spec.key_setting} to be set")
    if not model and provider == settings.LLM_PROVIDER.lower():
        model = settings.LLM_MODEL
    model = model or spec.default_model()
    if not model:
        raise LLMConfigError(f"Provider '{provider}' has no default model; set LLM_MODEL or pass a model")
    return provider, model


def get_llm(provider: str | None = None, model: str | None = None) -> BaseChatModel:
    """Return a (cached) chat model for ``provider``/``model``."""
    return _build(*resolve(provider, model))


@lru_cache(maxsize=32)
def _build(provider: str, model: str) -> BaseChatModel:
    spec = PROVIDERS[provider]
    common = dict(
        model=model,
        temperature=settings.LLM_TEMPERATURE,
        max_tokens=settings.LLM_MAX_TOKENS,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=2,
    )
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        return ChatAnthropic(api_key=_api_key(spec), **common)

    from langchain_openai import ChatOpenAI

    return ChatOpenAI(
        api_key=_api_key(spec) or "not-needed",  # Ollama ignores the key
        base_url=spec.base_url(),
        stream_usage=True,  # token counts on streamed answers too
        **common,
    )


def list_providers() -> list[dict]:
    """Providers and whether this deployment can use them (for the UI)."""
    out = []
    for spec in PROVIDERS.values():
        out.append(
            {
                "name": spec.name,
                "description": spec.description,
                "free": spec.free,
                "configured": is_configured(spec.name),
                "default_model": spec.default_model(),
                "is_default": spec.name == settings.LLM_PROVIDER.lower(),
            }
        )
    return out
