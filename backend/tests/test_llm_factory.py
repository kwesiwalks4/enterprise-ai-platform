"""The factory builds real client objects (no network calls are made)."""
from decimal import Decimal

import pytest

from app.llm import factory, pricing

# Captured at import, before conftest swaps in the fake LLM.
REAL_BUILD = factory._build


@pytest.fixture(autouse=True)
def real_build(monkeypatch):
    REAL_BUILD.cache_clear()
    monkeypatch.setattr(factory, "_build", REAL_BUILD)


def test_default_is_groq_gpt_oss():
    llm = factory.get_llm()
    assert type(llm).__name__ == "ChatOpenAI"
    assert "api.groq.com/openai/v1" in str(llm.openai_api_base) and llm.model_name == "openai/gpt-oss-20b"


def test_ollama_and_anthropic():
    ollama = factory.get_llm("ollama")
    assert "ollama:11434/v1" in str(ollama.openai_api_base) and ollama.model_name == "llama3.2:3b"
    assert type(factory.get_llm("anthropic")).__name__ == "ChatAnthropic"


@pytest.mark.parametrize(
    "provider,message",
    [("nope", "Unknown"), ("openrouter", "OPENROUTER_API_KEY"), ("openai", "OPENAI_API_KEY")],
)
def test_config_errors(provider, message):
    with pytest.raises(factory.LLMConfigError, match=message):
        factory.resolve(provider)


def test_explicit_model_wins():
    assert factory.resolve("groq", "qwen/qwen3.8-27b") == ("groq", "qwen/qwen3.8-27b")


def test_pricing():
    assert pricing.estimate_cost("ollama", "x", None, None) == Decimal("0")
    assert pricing.estimate_cost("openrouter", "a/b:free", 10, 10) == Decimal("0")
    assert pricing.estimate_cost("openai", "unknown", 10, 10) is None
    pricing.PRICES_PER_MILLION[("openai", "test")] = (Decimal("1"), Decimal("2"))
    assert pricing.estimate_cost("openai", "test", 1_000_000, 500_000) == Decimal("2.000000")
