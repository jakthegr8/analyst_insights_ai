"""The NAV of a mine: one metal, year by year. Code calculates it, and no language model does.

Rules: docs/specs/19-notes-and-drafts.md, "The model is one mine, one metal, year by year".

shortcut: capital spending lowers the tax in the year it is spent, with no depreciation, no royalty
and no working capital. Add them when analysts compare the result with their own models.
"""

from collections.abc import Sequence
from typing import get_args

from app.models.notes import InputName, ModelInput, NavModel, NavResult

INPUTS: tuple[InputName, ...] = get_args(InputName)
BY_YEAR = ("output", "price", "unit_cost", "capital_spending")  # one value may stand for each year
PRICE_CHANGES = [-20.0, -10.0, 0.0, 10.0, 20.0]  # percent
RATE_POINTS = [-2.0, -1.0, 0.0, 1.0, 2.0]


def blank_inputs() -> list[ModelInput]:
    return [
        ModelInput(name=name, values=[None], state="blank", source=None, proposals=[])
        for name in INPUTS
    ]


def waiting(model: NavModel) -> list[InputName]:
    """The inputs that are not approved, not typed or not complete."""
    return [
        one.name
        for one in model.inputs
        if one.state not in ("approved", "typed") or None in one.values
    ]


def is_valid(name: InputName, values: Sequence[float | None], years: int) -> bool:
    """Whether these values can stand in the input. A blank is valid, and it waits."""
    if len(values) != 1 and not (name in BY_YEAR and len(values) == years):
        return False
    held = [value for value in values if value is not None]
    if any(abs(value) > 1e12 for value in held):
        return False
    match name:
        case "net_debt":
            return True
        case "shares":
            return all(value > 0 for value in held)
        case "tax_rate":
            return all(0 <= value <= 100 for value in held)
        case "discount_rate":
            return all(0 < value <= 100 for value in held)
        case _:
            return all(value >= 0 for value in held)


def by_year(model: NavModel, name: InputName) -> list[float]:
    values = [value for value in _input(model, name).values if value is not None]
    return values * model.years if len(values) == 1 else values


def single(model: NavModel, name: InputName) -> float:
    [value] = _input(model, name).values
    assert value is not None
    return value


def _input(model: NavModel, name: InputName) -> ModelInput:
    return next(one for one in model.inputs if one.name == name)


def taxes(before_tax: Sequence[float], rate: float) -> list[float]:
    """The tax of each year. A loss lowers the taxable amount of the next years until it is used."""
    loss, found = 0.0, []
    for amount in before_tax:
        taxable = amount - loss
        loss = max(0.0, -taxable)
        found.append(max(0.0, taxable) * rate)
    return found


def discounted(cash_flow: Sequence[float], rate: float) -> float:
    """Each cash flow comes at the end of its year: the first one is discounted by one year."""
    return sum(amount / (1 + rate) ** year for year, amount in enumerate(cash_flow, start=1))


def result(model: NavModel) -> NavResult | None:
    """The result, or None while an input waits."""
    if waiting(model):
        return None
    output, price = by_year(model, "output"), by_year(model, "price")
    cost, capital = by_year(model, "unit_cost"), by_year(model, "capital_spending")
    tax_rate = single(model, "tax_rate") / 100
    rate = single(model, "discount_rate")
    net_debt, shares = single(model, "net_debt"), single(model, "shares")

    operating = [o * c for o, c in zip(output, cost, strict=True)]

    def flows(price_change: float) -> tuple[list[float], list[float], list[float], list[float]]:
        revenue = [
            o * p * (1 + price_change / 100) for o, p in zip(output, price, strict=True)
        ]
        before = [r - o - c for r, o, c in zip(revenue, operating, capital, strict=True)]
        tax = taxes(before, tax_rate)
        return revenue, before, tax, [b - t for b, t in zip(before, tax, strict=True)]

    revenue, before_tax, tax, cash_flow = flows(0)
    nav_mine = discounted(cash_flow, rate / 100)
    rates = [rate + points for points in RATE_POINTS]
    by_price = [flows(change)[3] for change in PRICE_CHANGES]
    return NavResult(
        revenue=revenue,
        operating_cost=operating,
        capital_spending=capital,
        before_tax=before_tax,
        tax=tax,
        cash_flow=cash_flow,
        nav_mine=nav_mine,
        net_debt=net_debt,
        nav_company=nav_mine - net_debt,
        shares=shares,
        nav_per_share=(nav_mine - net_debt) / shares,
        price_changes=PRICE_CHANGES,
        rates=rates,
        sensitivity=[
            [
                (discounted(flow, one / 100) - net_debt) / shares if one > 0 else None
                for flow in by_price
            ]
            for one in rates
        ],
    )
