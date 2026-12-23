"""Reads the numbers of an answer, by the table of docs/specs/06-answering.md.

The runner imports no module of `app/`, so this is a second reading of the same table: a fault of
the application's own reader does not hide itself here. It reads sentences only, not tables.
"""

import re
from dataclasses import dataclass, replace

_CODES = "USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD|SEK|NOK|DKK|CNY|HKD|SGD|KRW|TWD|INR|BRL|MXN|ZAR|PLN|TRY"
_SYMBOLS = {
    "US$": "USD",
    "C$": "CAD",
    "A$": "AUD",
    "HK$": "HKD",
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
}
_SCALES = {"thousand": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9}
_SCALES["trillion"] = 1e12
# The order counts: "basis points" are no points, and "% points" are no percentage.
_UNITS = {
    "bps": r"(?:bps?|basis[ -]points?)\b",
    "points": r"(?:%[ -]?points?|percentage[ -]points?|points?|pp)\b",
    "percent": r"(?:%|(?:percent|per\ cent)\b)",
    "multiple": r"x\b",
}
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_YEAR = r"(?:19|20)\d\d"
_PERIOD = re.compile(
    rf"""(?<![\w.,$€£¥])(?:
        {_YEAR}-\d\d-\d\d(?!\d)
      | \d{{1,2}}\ {_MONTH}\ {_YEAR}\b
      | {_MONTH}\ (?:\d{{1,2}},\ )?{_YEAR}\b
      | (?:Q[1-4]|[1-4]Q|H[12]|[12]H|FY)\ ?(?:\d{{4}}|\d\d)E?\b
      | {_YEAR}E?(?![\w%]|[.,]\d
          |\s?(?:%|(?:thousand|million|billion|trillion|mn|bn|bps?|basis|points?|percent|x)\b))
    )""",
    re.X,
)
_NUMBER = re.compile(
    rf"""(?P<sign>(?<![\w.)%])[-−])?
    (?<!\w)(?P<before>[A-Z]{{0,2}}\$|[€£¥]|(?:{_CODES})\ ?(?=\d))?
    (?P<digits>\d{{1,3}}(?:[,\u0020\u00a0\u202f]\d{{3}})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)
    (?P<scale>\s?(?i:thousand|million|billion|trillion|mn|bn)\b|m\b)?
    (?:{"|".join(rf"(?P<{name}>[ ]?(?i:{form}))" for name, form in _UNITS.items())}
      | \s?(?P<after>{_CODES})\b)?
    """,
    re.X,
)
_RANGE = re.compile(r"\s?(?:-|–|—|to)\s?")


@dataclass(frozen=True)
class Number:
    digits: float
    scale: float | None = None
    # A name of `_UNITS`, a currency code, or "$" for a bare dollar sign.
    unit: str | None = None

    @property
    def value(self) -> float:
        return self.digits * (self.scale or 1)


def find_numbers(text: str) -> list[Number]:
    """Every number of a sentence. A period or a date is not a number."""
    text = _PERIOD.sub(lambda found: "\ufffc" * len(found[0]), text)
    found = list(_NUMBER.finditer(text))
    numbers = []
    for one in found:
        currency = one["after"] or (one["before"] or "").strip()
        unit = next((name for name in _UNITS if one[name]), _SYMBOLS.get(currency, currency))
        digits = float(re.sub(r"[^\d.]", "", one["digits"]))
        scale = _SCALES.get((one["scale"] or "").strip().lower())
        numbers.append(Number(-digits if one["sign"] else digits, scale, unit or None))
    # In a range, what stands only after the second number is also said of the first.
    for at in range(len(numbers) - 2, -1, -1):
        first, second = numbers[at], numbers[at + 1]
        between = text[found[at].end() : found[at + 1].start()]
        if _RANGE.fullmatch(between) and first.scale is None:
            numbers[at] = replace(first, unit=first.unit or second.unit, scale=second.scale)
    return numbers


def read_unit(text: str) -> tuple[float | None, str | None]:
    """The scale and the unit that the field `unit` of a case names: `$ millions`, `bps`."""
    scale = re.search(
        r"(?:\b|(?<=[$€£¥])|(?<=[A-Z]{3}))(?i:(thousand|million|billion|trillion|mn|bn|m)s?)\b",
        text,
    )
    unit = next(
        (name for name, form in _UNITS.items() if re.search(rf"(?i)(?<!\w){form}", text)), None
    )
    if money := re.search(rf"[A-Z]{{0,2}}\$|[€£¥]|\b(?:{_CODES})", text):
        unit = _SYMBOLS.get(money[0], money[0])
    return (_SCALES[scale[1].lower()] if scale else None), unit
