"""Numbers, periods and dates of a text, and the number check.

The table "A number is compared by value and unit" of docs/specs/06-answering.md. A sentence and
a passage are read by the same code, so that what the table does not have is unequal, not ignored.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from app.models.answer import Fact

SLOT = re.compile(r"\[\[fact:(f[0-9]{1,3})\]\]")
_BLANK = "\ufffc"  # stands where a slot, a period or a date was

_CODE_LIST = (
    "USD EUR GBP JPY CHF CAD AUD NZD SEK NOK DKK CNY HKD SGD KRW TWD INR BRL MXN ZAR PLN TRY"
).split()
_CODES = "|".join(_CODE_LIST)
_SYMBOLS = {
    "US$": "USD",
    "C$": "CAD",
    "A$": "AUD",
    "HK$": "HKD",
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
}
_SCALES = {
    "thousand": Decimal(10**3),
    "k": Decimal(10**3),
    "million": Decimal(10**6),
    "mn": Decimal(10**6),
    "mm": Decimal(10**6),
    "m": Decimal(10**6),
    "billion": Decimal(10**9),
    "bn": Decimal(10**9),
    "b": Decimal(10**9),
    "trillion": Decimal(10**12),
}
_WORD_UNITS = (
    r"percentage\ points?|percent|per\ cent|basis[\ -]points?|points?|pp|bps?|x"
    r"|thousand|million|billion|trillion|mn|bn"
)

_NUMBER = re.compile(
    rf"""
    (?P<sign>(?<![\w.)%])[-−](?=[\d.$€£¥]))?
    (?<!\w)(?P<currency>[A-Z]{{0,2}}\$|[€£¥]|(?:{_CODES})\ ?(?=\d))?
    (?P<digits>(?:\d{{1,3}}(?:[,\u0020\u00a0\u202f]\d{{3}})+(?!\d)|\d+)(?:\.\d+)?|\.\d+)
    (?P<scale>(?:MM|[mMkKB])(?!\w)|\s?(?i:thousand|million|billion|trillion|mn|bn)(?!\w))?
    (?:
        (?P<points>\s?(?:%[\ -]?points?|(?i:percentage\ points?|points?|pp))(?!\w))
      | (?P<percent>\s?(?:%|(?i:percent|per\ cent)(?!\w)))
      | (?P<bps>\s?(?i:bps?|basis[\ -]points?)(?!\w))
      | (?P<multiple>\s?x(?!\w))
      | \s?(?P<code>{_CODES})(?!\w)
      | (?P<suffix>(?<=\d)[A-Za-z]+)
    )?
    """,
    re.X,
)

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MONTH_NAMES = (
    "January|Jan",
    "February|Feb",
    "March|Mar",
    "April|Apr",
    "May",
    "June|Jun",
    "July|Jul",
    "August|Aug",
    "September|Sept|Sep",
    "October|Oct",
    "November|Nov",
    "December|Dec",
)
_MONTH = rf"(?:{'|'.join(_MONTHS)})[a-z]*\.?"
_YEAR = r"(?:19|20)\d\d"
_PERIOD = re.compile(
    rf"""(?<![\w.,$€£¥])(?:
        (?P<iso>{_YEAR}-\d\d-\d\d)(?!\d)
      | (?P<day>\d{{1,2}})\ (?P<day_month>{_MONTH})\ (?P<day_year>\d{{4}})(?!\d)
      | (?P<us_month>{_MONTH})\ (?P<us_day>\d{{1,2}}),\ (?P<us_year>\d{{4}})(?!\d)
      | (?P<month>{_MONTH}),?\ (?P<month_year>{_YEAR})(?!\d)
      | (?P<part>Q[1-4]|[1-4]Q|H[12]|[12]H|FY)\ ?(?:FY)?(?P<part_year>\d{{4}}|\d{{2}})E?(?!\w)
      | (?P<span>{_YEAR}[-–/]\d\d)(?![\w%]|\.\d)
      | (?P<year>{_YEAR})E?(?![\w%]|[.,]\d|\s?(?:%|(?i:{_WORD_UNITS})(?!\w)))
    )""",
    re.X,
)
_RANGE = re.compile(r"\s?(?:-|–|—|to)\s?")
_WORD_AFTER = re.compile(r"[ \u00a0]([A-Za-z]+)(?!\w)")

Period = tuple[str | int, ...]


@dataclass(frozen=True)
class Number:
    text: str
    digits: Decimal
    scale: Decimal | None = None
    # percent, points, bps, multiple, a currency code, "$" for a bare dollar sign, or the letters
    # that stand on the number when the table does not have them ("265MW").
    unit: str | None = None
    start: int = 0
    end: int = 0
    unit_after: bool = False
    # The word after a number with no unit, one space on: `265 MW` is the `265MW` of a passage.
    word_after: str | None = None

    @property
    def value(self) -> Decimal:
        return self.digits * (self.scale or 1)

    def equals(self, other: "Number", report_currency: str | None) -> bool:
        def unit(number: Number) -> str | None:
            return report_currency or "$" if number.unit == "$" else number.unit

        if self.value != other.value:
            return False
        spaced = (self.unit is None and self.word_after == other.unit) or (
            other.unit is None and other.word_after == self.unit
        )
        return unit(self) == unit(other) or (spaced and (self.unit or other.unit) is not None)


# --- Periods and dates ------------------------------------------------------------


def _month(name: str) -> int:
    return _MONTHS.index(name[:3]) + 1


def _period(found: re.Match[str]) -> Period:
    if text := found["iso"]:
        year, month, day = text.split("-")
        return ("date", int(year), int(month), int(day))
    if found["day"]:
        return ("date", int(found["day_year"]), _month(found["day_month"]), int(found["day"]))
    if found["us_day"]:
        return ("date", int(found["us_year"]), _month(found["us_month"]), int(found["us_day"]))
    if found["month"]:
        return ("month", int(found["month_year"]), _month(found["month"]))
    if part := found["part"]:
        year = found["part_year"]
        name = part if part == "FY" else "".join(sorted(part, reverse=True))  # 3Q25 is Q3 2025
        return (name, int(year) if len(year) == 4 else 2000 + int(year))
    if text := found["span"]:
        return ("span", re.sub(r"[–/]", "-", text))
    return ("year", int(found["year"]))


def periods(text: str) -> list[Period]:
    return [_period(found) for found in _PERIOD.finditer(text)]


def _with_wider(period: Period) -> set[Period]:
    """The period, and the month and the year that it names."""
    match period:
        case ("date", year, month, _):
            return {period, ("month", year, month), ("year", year)}
        case ("span", str(text)):
            year = int(text[:4])
            return {period, ("month", year, int(text[5:])), ("year", year)}
        case ("FY", _):
            return {period}
        case (_, year, *_):
            return {period, ("year", year)}
    return {period}


# --- Numbers ------------------------------------------------------------------------


def find_numbers(text: str, *, with_periods: bool = True) -> list[Number]:
    """Every number of a line of text. A period or a date is not a number."""
    if with_periods:
        text = _PERIOD.sub(lambda found: _BLANK * len(found[0]), text)
    numbers: list[Number] = []
    for found in _NUMBER.finditer(text):
        unit = found["suffix"]
        for name in ("points", "percent", "bps", "multiple"):
            if found[name]:
                unit = name
        unit_after = unit is not None or found["code"] is not None
        if unit is None:
            currency = found["code"] or (found["currency"] or "").strip()
            unit = _SYMBOLS.get(currency, currency) or None
        digits = Decimal(re.sub(r"[^\d.]", "", found["digits"]))
        word = None if unit or found["scale"] else _WORD_AFTER.match(text, found.end())
        numbers.append(
            Number(
                text=found[0].strip(),
                digits=-digits if found["sign"] else digits,
                scale=_SCALES.get((found["scale"] or "").strip().lower()),
                unit=unit,
                start=found.start(),
                end=found.end(),
                unit_after=unit_after,
                word_after=word[1] if word else None,
            )
        )
    # In a range, what stands only after the second number is also said of the first.
    for at in range(len(numbers) - 2, -1, -1):
        first, second = numbers[at], numbers[at + 1]
        if first.unit_after or first.scale or not _RANGE.fullmatch(text[first.end : second.start]):
            continue
        unit = first.unit or (second.unit if second.unit_after else None)
        numbers[at] = replace(first, unit=unit, scale=second.scale)
    return numbers


_AFTER_CODE = "|".join(f"(?<={code})" for code in _CODE_LIST)
_LABEL_UNIT = re.compile(
    rf"""
    (?P<points>(?i:percentage\ points|\bpp\b))
  | (?P<percent>(?<!\d)(?<!\d\ )%|(?i:(?<!\d\ )\bper\ ?cent\b))
  | (?P<bps>(?i:\bbps?\b|\bbasis\ points\b))
  | (?P<multiple>\(x\))
  | (?P<money>[A-Z]{{0,2}}\$(?!\s?\d)|[€£¥](?!\s?\d)|\b(?:{_CODES})(?=(?:m|mn|bn)?\b))
    """,
    re.X,
)
_LABEL_SCALE = re.compile(
    rf"""(?i:\b(?P<word>thousand|million|billion|trillion)s?\b)
      | \b(?P<thousands>000s)\b
      | (?:\b|{_AFTER_CODE})(?P<short>mn|bn)\b
      | (?:(?<=[$€£¥(])|(?<=[$€£¥]\ )|{_AFTER_CODE})(?P<m>m)\b
    """,
    re.X,
)


def _label(text: str) -> tuple[str | None, Decimal | None] | None:
    """The unit and the scale that a header, a row label or a title gives, or None."""
    unit = _LABEL_UNIT.search(text)
    scale = _LABEL_SCALE.search(text)
    if not unit and not scale:
        return None
    name = unit.lastgroup if unit else None
    if unit and name == "money":
        name = _SYMBOLS.get(unit[0], unit[0])
    if not scale:
        return name, None
    word = scale["word"] or scale["short"] or scale["m"] or "thousand"
    return name, _SCALES[word.lower()]


def _is_row(line: str) -> bool:
    return " | " in line or line.startswith("| ")


def _is_value(cell: str) -> bool:
    """True for a cell that is a number and has no other word: not `2025E` and not `2-year`."""
    numbers = find_numbers(cell)
    rest = cell
    for number in reversed(numbers):
        rest = rest[: number.start] + rest[number.end :]
    return bool(numbers) and not re.search(r"\w", rest)


def _cell_numbers(cell: str, labels: Iterable[str]) -> list[Number]:
    inside = re.fullmatch(r"\((.*)\)", cell)
    # In a row of values, four digits that look like a year may be a value.
    numbers = find_numbers(
        inside[1] if inside else cell, with_periods=not re.fullmatch(r"\d{4}", cell)
    )
    given = next((label for text in labels if (label := _label(text))), None)
    read = []
    for number in numbers:
        if inside:
            number = replace(number, digits=-number.digits)
        if given and number.unit in (None, given[0]):
            number = replace(number, unit=given[0], scale=number.scale or given[1])
        read.append(number)
    return read


def _table_numbers(title: str, rows: list[list[str]]) -> list[Number]:
    header_rows = 0
    while header_rows < len(rows) and not any(map(_is_value, rows[header_rows][1:])):
        header_rows += 1
    header, values = rows[:header_rows], rows[header_rows:]
    numbers = [number for row in header for cell in row for number in find_numbers(cell)]
    corner = [row[0] for row in header]
    for row in values:
        numbers += find_numbers(row[0])
        for column, cell in enumerate(row[1:], start=1):
            above = [line[column] for line in reversed(header) if column < len(line)]
            numbers += _cell_numbers(cell, [*above, row[0], title, *corner])
    return numbers


def passage_numbers(answer_text: str) -> list[Number]:
    """Every number of a passage. A line with ` | ` is a row of a table (docs/specs/04-loading.md).

    shortcut: the passage does not say how many header rows a table has, so the rows before the
    first row of values are the header. Store the count at load if a report breaks this.
    """
    numbers: list[Number] = []
    title = ""
    rows: list[list[str]] = []
    for line in [*answer_text.split("\n"), ""]:
        if _is_row(line):
            rows.append([cell.strip() for cell in line.split("|")])
            continue
        if rows:
            numbers += _table_numbers(title, rows)
            rows = []
        if line.strip():
            title = line
            numbers += find_numbers(line)
    return numbers


# --- Check 2 --------------------------------------------------------------------------


def _month_of_the_report_year(period: Period, passages: Mapping[str, Mapping[str, Any]]) -> bool:
    """True for a month with the year of a report whose passage names the month alone.

    "The August close" in a report of September 2025 is August 2025, and a writer says so. The
    month must not be after the report date: a later month can be that of another year. Only
    the name of the month counts, with its capital: "Market" is not March and "may" is not May.
    """
    if period[0] != "month":
        return False
    _, year, month = period
    name = re.compile(rf"\b(?:{_MONTH_NAMES[int(month) - 1]})\b")
    return any(
        (year, month) <= tuple(map(int, str(passage["report_date"]).split("-")[:2]))
        and str(passage["report_date"]).startswith(f"{year}-")
        and name.search(passage["answer_text"]) is not None
        for passage in passages.values()
    )


def number_fault(
    text: str,
    passages: Mapping[str, Mapping[str, Any]],
    facts: Sequence[Fact],
) -> str | None:
    """What fails check 2, or None. `text` still has its fact slots; `passages` are the cited.

    The list `numbers` of a claim does not decide the check: a number that the writer did not
    list is as right as one that it listed, when a cited passage states it.
    """
    text = SLOT.sub(_BLANK, text)
    stated = [
        (number, passage["report_currency"])
        for passage in passages.values()
        if passage["number_source"]
        for number in passage_numbers(passage["answer_text"])
    ]
    for number in find_numbers(text):
        if not any(number.equals(other, currency) for other, currency in stated):
            return number.text

    stated_periods: set[Period] = set()
    for source in [
        *(f"{p['answer_text']}\n{p['report_date']}" for p in passages.values()),
        *(f"{fact.as_of} {fact.period or ''}" for fact in facts),
    ]:
        for period in periods(source):
            stated_periods |= _with_wider(period)
    for found in _PERIOD.finditer(text):
        period = _period(found)
        if period not in stated_periods and not _month_of_the_report_year(period, passages):
            return found[0]

    for code in re.findall(rf"\b(?:{_CODES})\b", text):
        if code not in {fact.currency for fact in facts} and not any(
            code == p["report_currency"] or re.search(rf"\b{code}\b", p["answer_text"])
            for p in passages.values()
        ):
            return str(code)
    return None
