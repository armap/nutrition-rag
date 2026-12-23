"""Cost estimation utilities for observability."""

from decimal import Decimal, ROUND_HALF_UP


def estimate_cost_usd(
    input_tokens: int,
    output_tokens: int,
    price_input_per_1m: float,
    price_output_per_1m: float,
) -> float:
    """
    Estimate cost in USD from token counts and per-million prices.

    Args:
        input_tokens: Number of input tokens
        output_tokens: Number of output tokens
        price_input_per_1m: Price per 1M input tokens in USD
        price_output_per_1m: Price per 1M output tokens in USD

    Returns:
        Estimated cost in USD (rounded to 6 decimal places)
    """
    if input_tokens <= 0 or output_tokens <= 0:
        return 0.0

    input_cost = (input_tokens / 1_000_000) * price_input_per_1m
    output_cost = (output_tokens / 1_000_000) * price_output_per_1m
    total = input_cost + output_cost

    # Round to 6 decimal places (micro-dollar precision)
    return float(Decimal(str(total)).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))