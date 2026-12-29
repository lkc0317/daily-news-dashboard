"""Model pricing table (USD per 1M tokens) for cost observability."""

from __future__ import annotations

# Approximate public rates (USD per 1,000,000 tokens). Update as providers adjust pricing.
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "deepseek-chat": (0.27, 1.10),
    "deepseek-flash": (0.14, 0.28),
    "deepseek-reasoner": (0.55, 2.19),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "mock-llm": (0.0, 0.0),
}

DEFAULT_FALLBACK_RATE: tuple[float, float] = (0.30, 1.20)


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Estimate USD cost for a single LLM call."""
    key = model.strip().lower()
    in_rate, out_rate = DEFAULT_FALLBACK_RATE
    for prefix, rates in MODEL_PRICING_PER_1M.items():
        if key == prefix or key.startswith(prefix):
            in_rate, out_rate = rates
            break

    cost = (max(input_tokens, 0) * in_rate + max(output_tokens, 0) * out_rate) / 1_000_000.0
    return round(cost, 8)
