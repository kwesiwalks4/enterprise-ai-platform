"""Token prices for cost tracking, in USD per 1M tokens: (input, output).

Free providers cost 0. Add paid models here from each provider's pricing page,
with the date you checked; an unknown model records no cost (None) rather
than a guessed one.
"""
from decimal import Decimal

FREE_PROVIDERS = {"ollama"}

# Groq's free plan is $0; if you move to its paid Developer plan, put the
# per-token prices from https://groq.com/pricing here.
PRICES_PER_MILLION: dict[tuple[str, str], tuple[Decimal, Decimal]] = {
    ("groq", "openai/gpt-oss-20b"): (Decimal("0"), Decimal("0")),
}


def estimate_cost(
    provider: str, model: str, prompt_tokens: int | None, completion_tokens: int | None
) -> Decimal | None:
    if provider in FREE_PROVIDERS:
        return Decimal("0")
    if model.endswith(":free"):  # OpenRouter free variants
        return Decimal("0")
    price = PRICES_PER_MILLION.get((provider, model))
    if price is None or prompt_tokens is None or completion_tokens is None:
        return None
    cost = (Decimal(prompt_tokens) * price[0] + Decimal(completion_tokens) * price[1]) / Decimal(1_000_000)
    return cost.quantize(Decimal("0.000001"))
