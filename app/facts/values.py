"""How a value is written, and the one calculation of the application."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal


def day(text: str) -> str:
    """`2025-09-25` or a time as `25 Sep 2025`."""
    moment = date.fromisoformat(text[:10])
    return f"{moment.day} {moment:%b} {moment.year}"


def money(value: float, currency: str | None) -> str:
    if currency == "USD":
        return f"${value:,.2f}"
    return f"{currency} {value:,.2f}" if currency else f"{value:,.2f}"


def upside(target: Decimal, price: Decimal) -> Decimal:
    """(target / price - 1) in percent, with one decimal. The price is not 0."""
    return ((target / price - 1) * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
