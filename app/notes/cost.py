"""The cost of the calls for notes. It counts to the daily cap, and no record holds it.

shortcut: a restart forgets what notes, proposals and drafts spent on the day. Write a record of it
when they are a real part of the daily cost.
"""

from app import clock
from app.settings import settings
from app.turns import limits
from contracts.ports import Usage


def add(usage: Usage | None) -> None:
    if usage is None:
        return
    prices = settings.model_prices_usd_per_token.get(usage.model, {})
    fresh = usage.input_tokens - usage.cached_input_tokens
    full = prices.get("input", 0)
    limits.add_cost(
        clock.now(),
        fresh * full
        + usage.cached_input_tokens * prices.get("cached_input", full)
        + usage.output_tokens * prices.get("output", 0),
    )
