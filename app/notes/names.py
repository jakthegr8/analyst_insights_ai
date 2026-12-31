"""How an input and its values are written for a reader."""

from collections.abc import Sequence

from app.models.notes import InputName, NavModel

SYMBOL = {"USD": "US$", "CAD": "C$", "AUD": "A$", "GBP": "£", "EUR": "€"}
LABELS: dict[InputName, str] = {
    "output": "Payable output",
    "price": "Metal price",
    "unit_cost": "Operating cost",
    "capital_spending": "Capital spending",
    "tax_rate": "Tax rate",
    "discount_rate": "Discount rate",
    "net_debt": "Net debt",
    "shares": "Diluted shares",
}


def unit(model: NavModel, name: InputName) -> str:
    """The unit of the values of an input, as `US$ million`."""
    money = SYMBOL[model.currency]
    match name:
        case "output":
            return f"million {model.unit}"
        case "price" | "unit_cost":
            return f"{money} per {model.unit}"
        case "tax_rate" | "discount_rate":
            return "%"
        case "shares":
            return "million"
        case _:
            return f"{money} million"


def number(value: float, places: int = 2) -> str:
    """`1,157.02`. A whole number has no places."""
    text = f"{value:,.{places}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def values(model: NavModel, held: Sequence[float | None]) -> str:
    """`4.5`, or `2027: 420; 2028: 180; 2029-2036: 45`."""
    if len(held) == 1:
        return "blank" if held[0] is None else number(held[0], 4)
    parts, start = [], 0
    for place in range(1, len(held) + 1):
        if place == len(held) or held[place] != held[start]:
            first, last = model.first_year + start, model.first_year + place - 1
            years = f"{first}" if first == last else f"{first}-{last}"
            value = held[start]
            parts.append(f"{years}: {'blank' if value is None else number(value, 4)}")
            start = place
    return "; ".join(parts)
