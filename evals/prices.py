"""List prices for the models the benchmark runs, to turn token counts into a cost.

PRICES_PER_MTOK maps a model name, as the provider reports it in the response metadata, to
(input, output) USD per million tokens. Add an entry only from the provider's pricing page, with
the source URL and the date fetched in a comment above it, as in:

    # https://example.com/pricing, fetched 2026-12-07
    "model-name": (0.10, 0.40),

Prices are the paid Standard tier; the benchmark runs on the free tier, so these are list-price equivalents.
"""

PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    # https://ai.google.dev/gemini-api/docs/pricing (Standard tab), fetched 2026-12-08
    "gemini-3.5-flash-lite": (0.30, 2.50),
    # https://console.groq.com/docs/model/qwen/qwen3.8-27b, fetched 2026-12-08
    "qwen/qwen3.8-27b": (0.80, 4.00),
}

TOKENS_PER_MTOK = 1_000_000


def cost_usd_equiv(usage: dict[str, int], model: str) -> float:
    """List-price cost of `usage` ({"input_tokens", "output_tokens"}) on `model`.

    Raises KeyError for a model without a price, so a benchmark never reports a fake $0.
    """
    if model not in PRICES_PER_MTOK:
        raise KeyError(f"no list price for model {model!r}: add it to evals/prices.py (with its source)")
    price_in, price_out = PRICES_PER_MTOK[model]
    return (usage.get("input_tokens", 0) * price_in + usage.get("output_tokens", 0) * price_out) / TOKENS_PER_MTOK
