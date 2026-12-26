"""Numbers, periods and dates of a text, and the number check.

The table "A number is compared by value and unit" of docs/specs/06-answering.md. A sentence and
a passage are read by the same code, so that what the table does not have is unequal, not ignored.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from itertools import groupby, pairwise, zip_longest
from typing import Any

from app.facts.values import upside
from app.models.answer import Fact

SLOT = re.compile(r"\[\[fact:(f[0-9]{1,3})\]\]")
_UPSIDE_SLOT = re.compile(r"\[\[upside:(\d[\d,]*(?:\.\d+)?)/(\d[\d,]*(?:\.\d+)?)\]\]")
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
# The currencies that a report may print as a bare `$`, and their mark on an amount.
_DOLLARS = frozenset(("USD", "CAD", "AUD", "NZD", "HKD", "SGD"))
_DOLLAR_SIGNS = {code: sign for sign, code in _SYMBOLS.items() if code in _DOLLARS}
_DOLLAR_MARK = re.compile(rf"[A-Z]{{1,2}}\$|{'|'.join(sorted(_DOLLARS))}")
# A unit that the writer may give to a number that a table prints bare, and how it is written.
_ADDED_UNITS = frozenset(("percent", "$", *_CODE_LIST))
_UNIT_WORDS = re.compile(rf"[A-Z]{{1,2}}\$|[€£¥$]|\b(?:{_CODES})\b|%|(?i:\bper\ ?cent\b)")
# Words after which a number is a fall: "decreased by 5%" states the cell "-5%".
_FALL = re.compile(
    r"\b(?:decreas\w*|declin\w*|fell|fall\w*|down|drop\w*|reduc\w*|lower\w*)\s+(?:by|of)\s+"
    r"(?:(?:about|approximately|around|nearly)\s+)?$",
    re.IGNORECASE,
)
# Short forms of a currency that stand on the number: `Rmb35`. A bare amount can be the same
# amount, because `Rmb 35` and a table cell are read with no unit.
# shortcut: an amount after other letters is not read, as `Q3` and `B2B` are not. Add the short
# form of a currency here when a report uses one that the table does not have.
_MARKS = {
    "Rmb": "CNY",
    "RMB": "CNY",
    "Rs": "INR",
    "RM": "MYR",
    "Rp": "IDR",
    "TL": "TRY",
    "SFr": "CHF",
    "SKr": "SEK",
    "NKr": "NOK",
    "DKr": "DKK",
    **{code: code for code in "THB MYR IDR VND AED SAR ILS CZK HUF CLP".split()},
}
# One letter is also the start of a name (`R2`, `W2`): it is a currency only before an amount
# with a comma, a decimal point or a scale.
_LETTER_MARKS = {"W": "KRW", "R": "ZAR"}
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
    "tn": Decimal(10**12),
    "trn": Decimal(10**12),
}
# A length, a weight, a term or a grade by each of its names, with what one of it is in metres,
# tonnes, ounces, pounds, years, months or grams per tonne. Code converts none into another.
# shortcut: `MT` and `mt` are not read, they are metric tons in one report and million tonnes in the
# next. Read them by report when the records show correct sentences that this drops.
_MEASURES = {
    **dict.fromkeys(("m", "metre", "metres", "meter", "meters"), ("metre", Decimal(1))),
    **dict.fromkeys(("t", "tonne", "tonnes", "metric ton", "metric tons"), ("tonne", Decimal(1))),
    **dict.fromkeys(("oz", "ounce", "ounces"), ("ounce", Decimal(1))),
    **dict.fromkeys(("lb", "lbs", "pound", "pounds"), ("pound", Decimal(1))),
    **dict.fromkeys(("Y", "yr", "yrs", "year", "years"), ("year", Decimal(1))),
    **dict.fromkeys(("month", "months"), ("month", Decimal(1))),
    **dict.fromkeys(("gpt", "g/t", "grams per tonne"), ("grade", Decimal(1))),
    **{
        letter + name: (kind, Decimal(scale))
        for letter, scale in (("k", 10**3), ("K", 10**3), ("M", 10**6), ("B", 10**9))
        for name, kind in (("t", "tonne"), ("oz", "ounce"), ("lb", "pound"), ("lbs", "pound"))
    },
}
_MEASURE = "|".join(_MEASURES)
# `koz/year` is a weight, and `m/s`, `oz/t` and `m2` are none.
_MEASURE_AFTER = re.compile(rf"[ \u00a0-]?({_MEASURE})(?!\w|/(?!ye?a?r))")
# `Tonnes (Mt)`, `Contained Gold (Koz Au)`, `Ounces Produced (AuEq, Koz)`. Not `AISC (per oz)`.
_MEASURE_LABEL = re.compile(rf"\((?:\w+, )?({_MEASURE})(?: [A-Z]\w*)?\)")
# A term as a table of rates heads a column with it: `3M`, `10Y`.
_TERM = re.compile(r"\d{1,2}[MY]")
_WORD_UNITS = (
    r"percentage\ points?|percent|per\ cent|basis[\ -]points?|points?|pp|bps?|x"
    r"|thousand|million|billion|trillion|mn|bn|tr?n"
)

_ORDINAL = r"(?:st|nd|rd|th)"
_NUMBER = re.compile(
    rf"""
    (?P<sign>(?<![\w.)%])[-−](?=
        [\d.$€£¥]|[A-Z]{{1,2}}\$|(?:{"|".join((*_MARKS, *_LETTER_MARKS))})\d))?
    (?<!\w)(?:
        (?P<currency>[A-Z]{{0,2}}\$\ ?(?=[\d.])|[€£¥]|(?:{_CODES})\ ?(?=\d))
      | (?P<mark>(?:{"|".join(_MARKS)})(?=\d)
          | [{"".join(_LETTER_MARKS)}](?=
                \d{{1,3}}(?:,\d{{3}})+(?!\d)
              | \d+\.\d
              | \d+(?:m|\s?(?:million|billion|trillion|mn|bn|tr?n))(?!\w)
            )
        )
    )?
    (?P<digits>(?:\d{{1,3}}(?:[,\u0020\u00a0\u202f]\d{{3}})+(?!\d)|\d+)(?:\.\d+)?|\.\d+)
    (?P<scale>(?:MM|[mMkKB])(?!\w)|\s?(?i:thousand|million|billion|trillion|mn|bn|tr?n)(?!\w))?
    (?:
        (?P<points>\s?(?:%[\ -]?points?|(?i:percentage\ points?|points?|pp))(?!\w))
      | (?P<percent>\s?(?:%|(?i:percent|per\ cent)(?!\w)))
      | (?P<bps>\s?(?i:bps?|basis[\ -]points?)(?!\w))
      | (?P<multiple>\s?x(?!\w))
      | \s?(?P<code>{_CODES})(?!\w)
      | {_ORDINAL}(?!\w)  # `May 1st` is the `May 1` of a sentence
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
# Actual, estimate or forecast: `FY2026F`, `2025(A)`.
_STATUS = r"(?:[AEF]|\([AEF]\))?"
_PERIOD = re.compile(
    rf"""(?<![\w.,$€£¥])(?:
        (?P<iso>{_YEAR}-\d\d-\d\d)(?!\d)
      | (?P<day>\d{{1,2}}){_ORDINAL}?[\ -](?P<day_month>{_MONTH})  # `03 Jun'25`, `11-May-26`
          (?:[\ -](?P<day_year>\d{{4}})|(?:\ ?['\u2019]|-)(?P<short_year>\d\d))(?!\d)
      | (?P<us_month>{_MONTH})\ (?P<us_day>\d{{1,2}}){_ORDINAL}?,\ (?P<us_year>\d{{4}})(?!\d)
      | (?P<month>{_MONTH}),?\ (?P<month_year>{_YEAR})(?!\d)
      | (?P<part>Q[1-4]|[1-4]Q|H[12]|[12]H|FY|(?i:fiscal(?:\ year)?))
          (?:\ ?['\u2019]|[\ /:-])?(?:FY)?  # `Q1/27`, `Q1'27`, `Q1 '27`, `Q1:2027`, `Q1-27`
          (?P<part_year>\d{{4}}|\d{{2}}){_STATUS}(?!\w)
      | (?P<back_year>(?:20)?\d\d)(?P<back>Q[1-4]){_STATUS}(?!\w)  # `25Q2`, `2025Q2E`
        # `Q2 Jun-24`, `Q4 E Dec-25`. Not `Q1 Jun-24`: that is a quarter of another fiscal year.
      | (?P<quarter>Q1(?=.{{1,3}}Mar)|Q2(?=.{{1,3}}Jun)|Q3(?=.{{1,3}}Sep)|Q4(?=.{{1,3}}Dec))
          (?:\ [AEF])?\ {_MONTH}[\ -](?P<quarter_year>\d{{4}}|\d\d)(?!\d)
      | (?P<span>{_YEAR}[-–/]\d\d)(?![\w%]|\.\d)
      | (?P<year>{_YEAR}){_STATUS}(?![\w%]|[.,]\d|\s?(?:%|(?i:{_WORD_UNITS})(?!\w)))
    )""",
    re.X,
)
# A header cell with no year of its own: `Q4`, `Q4f`, `1H (E)`.
_PART = re.compile(r"(?:Q[1-4]|[1-4]Q|H[12]|[12]H)\ ?(?:[AEFaef]|\([AEF]\))?")
# The column `Q225`: the writer did not read it as the second quarter of 2025.
_JOINED_QUARTER = re.compile(r"\bQ([1-4])([1-3]\d)\b")
# `2QFY25` states the fiscal year 2025 too.
_PART_OF_FY = re.compile(r"\b(?:Q[1-4]|[1-4]Q|H[12]|[12]H)[ '\u2019]?(FY[ '\u2019]?\d+)")
# A day with no year: `May 1st`.
_DAY = re.compile(
    rf"\b({'|'.join(_MONTH_NAMES)})\.? (\d{{1,2}}){_ORDINAL}?(?!\w|[.,]\d|,? \d{{4}}| ?%)"
)
# "Up from 4.8 a year earlier": the sentence gives a value of a period that it does not name.
_OTHER_PERIOD = re.compile(
    r"\b(?:earlier|ago|before|previous\w*|prior|preceding|last|next|following|sequential\w*)\b"
    r"|\b(?:year|quarter|month)[\ -](?:over|on)[\ -]"
    r"|\b(?:first|second|third|fourth)[\ -](?:quarter|half)\b",
    re.IGNORECASE,
)
_RANGE = re.compile(r"\s?(?:-|–|—|to)\s?")
_ARROW = re.compile(r"\s?[↑↓]\s?")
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
    mark: str | None = None  # the currency of a short form on the number, when `unit` is None
    # `metre`, `tonne`, `ounce`, `pound`, `year` or `month`, and what `digits` is multiplied by to
    # give them. The `m` of `40.5m` is a scale and a length, and the `M` of `3M` a scale and a
    # term: the text does not say which, so the number has both.
    measure: tuple[str, Decimal] | None = None
    # Of a table cell: the terms and the periods of its column header and its row label, and those
    # of the whole table.
    place: frozenset[Period] = frozenset()
    table: frozenset[Period] = frozenset()

    @property
    def value(self) -> Decimal:
        return self.digits * (self.scale or 1)

    def equals(self, other: "Number", report_currency: str | None) -> bool:
        def unit(number: Number) -> str | None:
            if report_currency == "CNY" and "¥" in number.text:
                return "CNY"  # the sign of the yen is also that of the yuan
            return report_currency or "$" if number.unit == "$" else number.unit

        if self.measure and other.measure and self.measure[0] == other.measure[0]:
            return self.digits * self.measure[1] == other.digits * other.measure[1]
        if self.value != other.value or (self.mark and other.mark and self.mark != other.mark):
            return False
        if (self.unit is None and self.mark == unit(other)) or (
            other.unit is None and other.mark == unit(self)
        ):
            return True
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
        year = int(found["day_year"] or 2000 + int(found["short_year"]))
        return ("date", year, _month(found["day_month"]), int(found["day"]))
    if found["us_day"]:
        return ("date", int(found["us_year"]), _month(found["us_month"]), int(found["us_day"]))
    if found["month"]:
        return ("month", int(found["month_year"]), _month(found["month"]))
    if part := found["part"]:
        year = found["part_year"]
        if part.lower().startswith("fiscal"):
            part = "FY"
        name = part if part == "FY" else "".join(sorted(part, reverse=True))  # 3Q25 is Q3 2025
        return (name, int(year) if len(year) == 4 else 2000 + int(year))
    if part := found["back"] or found["quarter"]:
        return (part, 2000 + int((found["back_year"] or found["quarter_year"])[-2:]))
    if text := found["span"]:
        return ("span", re.sub(r"[–/]", "-", text))
    return ("year", int(found["year"]))


def periods(text: str) -> list[Period]:
    return [_period(found) for found in _PERIOD.finditer(text)]


def without_periods(text: str) -> str:
    return _PERIOD.sub(" ", text)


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


def _measure(text: str, found: re.Match[str]) -> tuple[str, Decimal] | None:
    """The length, the weight or the term that a number can be. An amount of money is none."""
    if found["currency"] or found["mark"] or found["code"]:
        return None
    scale = (found["scale"] or "").strip()
    if name := _MEASURE_AFTER.match(text, found.end("scale" if scale else "digits")):
        kind, one = _MEASURES[name[1]]
        return kind, one * (_SCALES[scale.lower()] if scale else 1)
    if _TERM.fullmatch(found[0].strip()):  # `3M`: a `Y` is read above
        return "month", Decimal(1)
    speed = text.startswith("/", found.end())  # `40.5m/s`
    return _MEASURES["m"] if scale == "m" and not speed else None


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
                mark=(_MARKS | _LETTER_MARKS).get(found["mark"] or ""),
                measure=_measure(text, found),
            )
        )
    # In a range, what stands only after the second number is also said of the first.
    for at in range(len(numbers) - 2, -1, -1):
        first, second = numbers[at], numbers[at + 1]
        if first.unit_after or first.scale or not _RANGE.fullmatch(text[first.end : second.start]):
            continue
        unit = first.unit or (second.unit if second.unit_after else None)
        measure = None if first.unit or first.mark else second.measure
        numbers[at] = replace(first, unit=unit, scale=second.scale, measure=measure)
    # `CAD 12.00 ↓ 14.00`: the target and the target before it, in one currency.
    for at, (first, second) in enumerate(pairwise(numbers), start=1):
        if first.unit and not first.unit_after and second.unit is None and second.scale is None:
            if _ARROW.fullmatch(text[first.end : second.start]):
                numbers[at] = replace(second, unit=first.unit)
    return numbers


_AFTER_CODE = "|".join(rf"(?<=\b{code})" for code in (*_CODE_LIST, *_MARKS, *_LETTER_MARKS))
_AFTER_CODE_AND_SPACE = _AFTER_CODE.replace(")", r"[\ \u00a0])")
_LABEL_UNIT = re.compile(
    rf"""
    (?P<points>(?i:percentage\ points|\bpp\b))
  | (?P<percent>(?<!\d)(?<!\d\ )%|(?i:(?<!\d\ )\bper\ ?cent\b))
  | (?P<bps>(?i:\bbps?\b|\bbasis\ points\b))
  | (?P<multiple>\(x\))
  | (?P<money>[A-Z]{{0,2}}\$(?!\s?\d|(?:{_CODES})\b)|[€£¥](?!\s?\d)
      |\b(?:{_CODES})(?=(?:m|k|mn|bn|tr?n)?\b))
    """,
    re.X,
)
_LABEL_SCALE = re.compile(
    rf"""(?i:\b(?P<word>thousand|million|billion|trillion)s?\b)
      | \b(?P<thousands>000['\u2019]?s)\b
      | (?:\b|{_AFTER_CODE})(?P<short>mn|bn|tr?n)\b
      | \b(?:{_CODES})\ ?(?P<capitals>MN|BN|MM)\b  # `USD MN`: alone, the letters may be a name
      | (?<=\()(?P<alone>m)\b
        # After a dollar sign: `Revenue ($M)`, `C$MM`, `(in USD$ M, except`, `($CAD M)`, `$MM's`.
      | \$(?:{_CODES})?\ ?(?P<label>MM?|mm|B)(?:['\u2019]s)?(?![\w&/'\u2019-])
      | (?:(?<=[$€£¥])|(?<=[$€£¥]\ )|{_AFTER_CODE}|{_AFTER_CODE_AND_SPACE})
        (?P<letter>[mk])\b(?!/m\b|-o|-\d)  # not `m/m` or `m-o-m`, month on month, and not `W m-1`
    """,
    re.X,
)


# A header cell that is said of the whole table, over whichever column it stands.
_TABLE_UNIT = re.compile(
    rf"\(?(?:[A-Z]{{0,2}}\$|{_CODES}) in (?:thousand|million|billion)s\)?", re.IGNORECASE
)
# Rows of a table that the scale of its title is not about: "USD m" is not said of an EPS.
# shortcut: a closed list of names; add the row of a report whose correct sentences are dropped.
_PER_SHARE = re.compile(
    r"\b(?:EPS|DPS|BVPS|NAVPS|CFPS|(?i:per\ (?:\w+\ )?share|share\ price))\b"
    r"|(?i:/\ ?share\b|^price$)"
)
_NO_MONEY = re.compile(
    r"""\b(?:P/\w+|PER?|PEG|EV/\w+|RO(?:E|A|IC|CE)|(?i:ratio))\b
      | /\ ?(?:EBITDA|EBIT|(?i:equity|sales))\b
      | ^(?i:number\ of|no\.?\ of|(?:average\ )?(?:employees|headcount)\b|shares$)
      | \b(?i:shares\ (?:outstanding|in\ issue)|diluted\ shares|customers|deliveries)\b
      | ^(?:S/O$|(?i:discount\ (?:factor|period)))
      | \bcents\b""",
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
    word = next(
        filter(None, scale.group("word", "short", "capitals", "alone", "label", "letter")),
        "thousand",
    )
    return name, _SCALES[word.lower()]


_MOST_HEADER_ROWS = 5


def _is_row(line: str) -> bool:
    return " | " in line or line.startswith("| ")


def _is_value(cell: str) -> bool:
    """True for a cell that is a number and has no other word: not `2025E` and not `2-year`."""
    numbers = find_numbers(cell)
    rest = cell
    for number in reversed(numbers):
        rest = rest[: number.start] + rest[number.end :]
    return bool(numbers) and not re.search(r"\w", rest)


def _title_label(row: str, titles: Iterable[str]) -> tuple[str | None, Decimal | None] | None:
    """What the title of a table says of the cells of this row, or None."""
    given = next((label for text in titles if (label := _label(text))), None)
    if not given or _NO_MONEY.search(row):
        return None
    return (given[0], None) if _PER_SHARE.search(row) else given


def _cell_numbers(cell: str, labels: Sequence[str], row: str, titles: list[str]) -> list[Number]:
    inside = re.fullmatch(r"([A-Z]{0,2}\$)? ?\((.*)\)", cell)  # a loss: `(12.3)`, `$ (12.3)`
    # In a row of values, four digits that look like a year may be a value.
    numbers = find_numbers(
        f"{inside[1] or ''}{inside[2]}" if inside else cell,
        with_periods=not re.fullmatch(r"\d{4}", cell),
    )
    given = next((label for text in labels if (label := _label(text))), None)
    measure = next((found[1] for text in labels if (found := _MEASURE_LABEL.search(text))), None)
    # What the row prints with no unit may stay so: "a P/E of 17.4" of the row `P/E (x)`.
    bare_too = given is not None and given[0] == "multiple"
    if not given and not measure:  # "USD MN" over the table is not said of a row "Ore (kt)"
        given = _title_label(row, titles)
        # "$MM's unless specified" does not say which rows it is not about.
        bare_too = any("unless" in text for text in titles)
    read = []
    for number in numbers:
        if inside:
            number = replace(number, digits=-number.digits)
        own_scale = number.scale
        if bare_too and number.unit is None and not own_scale:
            read.append(number)
        # The `$6,120` of a row "NPV (US$M)" is an amount in US dollars.
        if given and (
            number.unit in (None, given[0]) or (number.unit == "$" and given[0] in _DOLLARS)
        ):
            number = replace(number, unit=given[0], scale=number.scale or given[1])
        if measure and number.unit is None and not (own_scale or number.measure):
            number = replace(number, measure=_MEASURES[measure])
        read.append(number)
    return read


def _cells_of(row: str) -> list[str]:
    return [cell.strip() for cell in row.split("|")]


def _header(rows: list[list[str]]) -> list[list[str]]:
    """The rows before the first row of values. A term such as `10Y` is no value.

    A year that stands once over its `Q1 | Q2 | Q3 | Q4` is given to each of them.

    shortcut: the passage does not say how many header rows a table has. Store the count at load
    if a report breaks this.
    """
    header: list[list[str]] = []
    for row in rows:
        if any(_is_value(cell) and not _TERM.fullmatch(cell) for cell in row[1:]):
            break
        header.append(list(row))
    for upper, lower in pairwise(header):
        for column in range(2, min(len(upper), len(lower))):
            before = upper[column - 1]
            if not upper[column] and _PART.fullmatch(lower[column]) and _PERIOD.fullmatch(before):
                upper[column] = before
    return header


def rows_over_values(rows: list[list[str]]) -> int:
    """How many rows at the top of a table name its columns, for a table that says nothing of it.

    None when no row of values follows, or when it comes late: the rows before it are then text.
    A last row with a first cell alone, such as "Key drivers", names the rows under it.
    """
    header = _header(rows)
    if len(header) == len(rows):
        return 0
    while header and not any(header[-1][1:]):
        header.pop()
    return len(header) if len(header) <= _MOST_HEADER_ROWS else 0


def _with_names(lines: list[str], report_date: str) -> list[str]:
    """The rows of one table, with the header of its column before each cell of the body."""
    rows = [_cells_of(line) for line in lines]
    header = _header(rows)
    top = len(header)
    body = [cell for row in rows[top:] for cell in row[1:] if cell]
    figures = [cell for cell in body if find_numbers(cell) or not any(map(str.isalpha, cell))]
    # In `Price | 5.40 | Sector | Mining` the first row heads no column.
    if not top or len(rows[0]) < 4 or len(figures) < 0.8 * len(body):
        return lines
    names = [" ".join(filter(None, column)) for column in zip_longest(*header, fillvalue="")]
    # Rows of days alone are a history. With a row for a quarter or a year it is an outlook.
    outlook = any(
        place[0] not in ("term", "date") for row in rows[top:] for place in _places(row[0])
    )
    named = lines[:top]
    for line, row in zip(lines[top:], rows[top:], strict=True):
        cells = [cell for cell in row[1:] if cell]
        if len(cells) > 1 and all(map(_PERIOD.fullmatch, cells)):  # a second header, further down
            names = row
            named.append(line)
            continue
        columns = [_JOINED_QUARTER.sub(r"Q\1/\2", name) for name in names[1:]]
        pairs = zip_longest(columns, row[1:], fillvalue="")
        today = outlook and periods(row[0]) == periods(report_date)
        label = f"{row[0]} (day of the report, no forecast)" if today else row[0]
        named.append(
            " | ".join(
                [label, *(f"{name}: {cell}" if name and cell else cell for name, cell in pairs)]
            )
        )
    return named


def with_column_names(answer_text: str, report_date: str) -> str:
    """A passage as a model reads it: `Q4:2026 | 2Y: 2.05 | 5Y: 2.20 | 10Y: 2.45`.

    From the bare row `Q4:2026 | 2.05 | 2.20 | 2.45` the writer had to count the columns, and it
    gave the value of the next one. An outlook often starts with the level on the day of the
    report, which the writer gave as the first forecast: that row is marked.
    """
    lines: list[str] = []
    for is_table, group in groupby(answer_text.split("\n"), _is_row):
        part = list(group)
        lines += _with_names(part, report_date) if is_table else part
    return "\n".join(lines)


def _places(text: str) -> frozenset[Period]:
    """The terms and the periods of a text: `10-year` and `10Y` are one term, `FY2026` is 2026."""
    terms = {
        ("term", number.measure[0], str(number.digits))
        for number in find_numbers(text)
        if number.measure and number.measure[0] in ("year", "month")
    }
    named = {("year", period[1]) if period[0] == "FY" else period for period in periods(text)}
    return frozenset(terms | named)


def _table_numbers(title: str, rows: list[list[str]]) -> list[Number]:
    header = _header(rows)
    values = rows[len(header) :]
    numbers = [number for row in header for cell in row for number in find_numbers(cell)]
    corner = [row[0] for row in header]
    corner += [cell for row in header for cell in row[1:] if _TABLE_UNIT.fullmatch(cell)]
    # From the last header row up: `Q4` under `2027` is Q4 2027.
    columns = [_places(" ".join(column)) for column in zip_longest(*header[::-1], fillvalue="")]
    table = frozenset[Period]().union(*columns[1:], *(_places(row[0]) for row in values))
    for row in values:
        numbers += find_numbers(row[0])
        of_row = _places(row[0])
        for column, cell in enumerate(row[1:], start=1):
            above = [line[column] for line in reversed(header) if column < len(line)]
            place = of_row.union(*columns[column : column + 1])
            numbers += [
                replace(number, place=place, table=table)
                for number in _cell_numbers(cell, [*above, row[0]], row[0], [title, *corner])
            ]
    return numbers


def _is_of_another_place(cell: Number, named: frozenset[Period]) -> bool:
    """True for a cell of the column `5Y` or of the row `Q1 2027` when the sentence names the
    term `10Y` or the period Q4 2026, and the table has a column or a row for that one."""
    for is_term in (True, False):
        asked = {place for place in named & cell.table if (place[0] == "term") == is_term}
        held = {place for place in cell.place if (place[0] == "term") == is_term}
        if asked and held and not asked & held:
            return True
    return False


def passage_numbers(
    answer_text: str, heading: str = "", *, cells_only: bool = False
) -> list[Number]:
    """Every number of a passage. A line with ` | ` is a row of a table (docs/specs/04-loading.md).
    `heading` stands over the passage: it is the title of a table that has none of its own, such
    as "Financial Summary (USD MN)".
    """
    numbers: list[Number] = []
    title = heading
    rows: list[list[str]] = []
    for line in [*answer_text.split("\n"), ""]:
        if _is_row(line):
            rows.append(_cells_of(line))
            continue
        if rows:
            numbers += _table_numbers(title, rows)
            rows = []
        if line.strip():
            if not cells_only:
                numbers += find_numbers(line)
                # A box with the label over its value: `Market Cap ($M):`, then `$ 410.5`.
                if _is_value(line):
                    numbers += _cell_numbers(line.strip(), [title], title, [])
            title = line
    return numbers


def with_upsides(text: str) -> str:
    """The text with a percentage for each `[[upside:<target>/<price>]]` of the writer.

    A slot with a price of 0 stays, and the output check then drops the sentence.
    """

    def value(slot: re.Match[str]) -> str:
        target, price = (Decimal(amount.replace(",", "")) for amount in slot.groups())
        return f"{upside(target, price)}%" if price else slot[0]

    return _UPSIDE_SLOT.sub(value, text)


def calculated_upsides(text: str) -> list[str]:
    """Each upside of a sentence that is (target / price - 1) of two amounts of that sentence.

    It is the one calculation of the application, done again here. `number_fault` still looks for
    the two amounts in the passages, and the support check reads which one is the target.
    """
    numbers = find_numbers(SLOT.sub(_BLANK, text))
    amounts = [n.value for n in numbers if n.unit not in ("percent", "bps", "points", "multiple")]
    ratios = {upside(target, price) for target in amounts for price in amounts if price}
    word = re.search(r"\b(up|down)side\b", text, re.IGNORECASE)
    if not word:
        return []
    down = word[1].lower() == "down"  # "a downside of 5%" and "of -5%" are the same
    return [
        n.text
        for n in numbers
        if n.unit == "percent" and (-abs(n.value) if down else n.value) in ratios
    ]


def _with_heading(answer_text: str, heading: str) -> list[Number]:
    """The numbers of a passage. The unit of its heading may be left out: the passage does not
    show it, so `2,345` and `2,345 million` are both what a table under "(USD MN)" states."""
    numbers = passage_numbers(answer_text)
    if heading:
        titled = passage_numbers(answer_text, heading)
        numbers += titled + [replace(number, unit=None) for number in titled if number.scale]
    return numbers


# --- Check 2 --------------------------------------------------------------------------


def _is_of_the_report_year(period: Period, passages: Mapping[str, Mapping[str, Any]]) -> bool:
    """True for a day, a month or a quarter with the year of a report whose passage names it with
    no year.

    "The August close" in a report of September 2025 is August 2025, and a writer says so. The
    month or the day must not be after the report date: a later one can be that of another year.
    Only the name of the month counts, with its capital: "Market" is not March and "may" is not
    May. A day that the passage gives another year is not a day with no year.
    """
    kind, year, *rest = period
    day: list[str | int] = []
    if kind in ("month", "date"):
        month, *day = rest
        name = re.compile(
            rf"\b(?:{_MONTH_NAMES[int(month) - 1]})\b"
            + (rf"\.? {day[0]}{_ORDINAL}?(?!\w|[.,]\d|,? \d{{4}})" if day else "")
        )
    elif str(kind)[0] == "Q":  # it counts from its first month: "Q2 to date"
        quarter = int(str(kind)[1])
        month = 3 * quarter - 2
        name = re.compile(rf"\b(?:Q{quarter}|{quarter}Q)\b(?!\ ?['\u2019/:-]?\ ?(?:FY)?\d)")
    else:
        return False
    return any(
        (year, month, *day) <= tuple(map(int, str(passage["report_date"]).split("-")))
        and str(passage["report_date"]).startswith(f"{year}-")
        and name.search(passage["answer_text"]) is not None
        for passage in passages.values()
    )


def _stated_numbers(passages: Mapping[str, Mapping[str, Any]]) -> list[tuple[Number, str | None]]:
    """The numbers of the passages, each with the currency of its report."""
    return [
        (number, passage["report_currency"])
        for passage in passages.values()
        if passage["number_source"]
        for number in _with_heading(passage["answer_text"], passage.get("section", ""))
    ]


def _cells(passages: Mapping[str, Mapping[str, Any]]) -> list[Number]:
    """The numbers in the tables of the passages, with the units that the table gives them."""
    return [
        number
        for passage in passages.values()
        if passage["number_source"]
        for number in passage_numbers(
            passage["answer_text"], passage.get("section", ""), cells_only=True
        )
    ]


def _stated_periods(
    passages: Mapping[str, Mapping[str, Any]],
    facts: Sequence[Fact],
    numbers: Iterable[tuple[Number, str | None]],
) -> set[Period]:
    # The quarters and the halves of table headers: the text has `2027` and `Q4` apart.
    stated = {place for number, _ in numbers for place in number.table if str(place[0])[0] in "QH"}
    for source in [
        *(
            f"{p['answer_text']}\n{p['report_date']}\n{p.get('section', '')}"
            for p in passages.values()
        ),
        *(f"{fact.as_of} {fact.period or ''}" for fact in facts),
    ]:
        for period in periods(source):
            stated |= _with_wider(period)
        stated.update(periods(" ".join(_PART_OF_FY.findall(source))))
    return stated


def as_printed(text: str, passages: Mapping[str, Mapping[str, Any]], facts: Sequence[Fact]) -> str:
    """The sentence with the dollar sign and with a fiscal year as the passages have them, with no
    unit on a number that a cited table prints bare, and with a minus sign on a number that the
    writer copied from a table in its brackets: `(12.3%)` is `-12.3%`.

    The writer guesses which dollar a `$` is, leaves the `C` of a `C$` out, writes `2026` for the
    column `FY2026F`, and adds `%` or a currency to a cell that has none. The amount and the year
    are right, so the sentence takes the form of the passage, and check 2 then reads it. An amount
    or a year that a passage states as written stays. A unit is taken away only from a number with
    a decimal point: a whole number is in too many tables by chance.
    """
    masked = SLOT.sub(lambda slot: _BLANK * len(slot[0]), text)
    changes: list[tuple[int, int, str]] = []
    stated = _stated_numbers(passages)
    for number in find_numbers(masked):
        below_zero = replace(number, digits=-number.digits)
        if (
            masked[: number.start].endswith("(")
            and masked[number.end :].startswith(")")
            and not any(number.equals(other, currency) for other, currency in stated)
            and any(below_zero.equals(other, currency) for other, currency in stated)
        ):
            changes.append((number.start - 1, number.end + 1, f"-{number.text}"))
            continue
        if number.unit not in _ADDED_UNITS or any(
            number.equals(other, currency) for other, currency in stated
        ):
            continue
        # The dollars that the passages state this amount in.
        dollars = {
            other.unit
            for other, _ in stated
            if number.unit in ("$", *_DOLLARS)
            and other.unit in ("$", *_DOLLARS)
            and replace(number, unit=other.unit).equals(other, None)
        }
        if number.unit in _DOLLARS:
            dollars &= {"$"}  # an amount in another dollar is another amount
        if len(dollars) == 1:
            (dollar,) = dollars
            amount = _DOLLAR_MARK.sub("", number.text).strip().lstrip("-−").lstrip("$")
            sign = "-" if number.digits < 0 else ""
            mark = _DOLLAR_SIGNS.get(str(dollar), "$" if dollar == "$" else f"{dollar} ")
            changes.append((number.start, number.end, f"{sign}{mark}{amount}"))
        elif (
            int(number.digits.as_tuple().exponent) < 0
            and number.text not in calculated_upsides(masked)
            and any(cell.unit is None and cell.value == number.value for cell in _cells(passages))
        ):
            bare_text = " ".join(_UNIT_WORDS.sub("", number.text).split())
            changes.append((number.start, number.end, bare_text))
    known = _stated_periods(passages, facts, stated)
    for found in _PERIOD.finditer(masked):
        if found["year"] and _period(found) not in known and ("FY", int(found["year"])) in known:
            changes.append((*found.span(), f"FY{found[0]}"))
    for start, end, new in sorted(changes, reverse=True):
        text = text[:start] + new + text[end:]
    return text


def gives_the_scale(
    text: str,
    cited: Mapping[str, Mapping[str, Any]],
    sent: Mapping[str, Mapping[str, Any]],
) -> list[str]:
    """The passages that a sentence rests on beside the cited ones: each states an amount of the
    sentence with the scale that the cited passage of the same report prints it without.

    One table prints `$1,234` and names no millions, and another table of the report prints that
    amount under `$MM`. The writer reads both and cites the first one only.
    """
    text = SLOT.sub(_BLANK, text)
    named = _places(text)
    stated = _stated_numbers(cited)
    found: list[str] = []
    for number in find_numbers(text):
        if not number.scale or any(number.equals(other, money) for other, money in stated):
            continue
        reports = {
            passage["document_id"]
            for key, passage in cited.items()
            for other, _ in _stated_numbers({key: passage})
            if other.scale is None and other.digits == number.digits
        }
        digits = re.sub(r"[^\d,.]", "", number.text)
        for key, passage in sent.items():
            if key in cited or passage["document_id"] not in reports:
                continue
            if digits in passage["answer_text"] and any(
                number.equals(other, money) and not _is_of_another_place(other, named)
                for other, money in _stated_numbers({key: passage})
            ):
                found.append(key)
                break
    return list(dict.fromkeys(found))


def number_fault(
    text: str,
    passages: Mapping[str, Mapping[str, Any]],
    facts: Sequence[Fact],
) -> str | None:
    """What fails check 2, or None. `text` still has its fact slots; `passages` are the cited.

    A claim lists no numbers: code finds every number of the sentence here, and a number is
    right when a cited passage states it.
    """
    text = SLOT.sub(_BLANK, text)
    stated = _stated_numbers(passages)
    stated_periods = _stated_periods(passages, facts, stated)
    days = {period[2:] for period in stated_periods if period[0] == "date"}
    text = _DAY.sub(
        lambda day: _BLANK if (_month(day[1]), int(day[2])) in days else day[0], text
    )  # the `May 1` of a `May 1, 2026`
    calculated = calculated_upsides(text)
    named = _places(text)
    if _OTHER_PERIOD.search(text):
        named = frozenset(place for place in named if place[0] == "term")
    for number in find_numbers(text):
        same = [number]
        if _FALL.search(text[: number.start]):
            same.append(replace(number, digits=-number.digits))
        if number.text not in calculated and not any(
            one.equals(other, currency) and not _is_of_another_place(other, named)
            for one in same
            for other, currency in stated
        ):
            return number.text

    for found in _PERIOD.finditer(text):
        period = _period(found)
        if period not in stated_periods and not _is_of_the_report_year(period, passages):
            return found[0]

    # `C$18` in a passage states the "CAD" of the sentence.
    currencies = {fact.currency for fact in facts} | {other.unit for other, _ in stated}
    for code in re.findall(rf"\b(?:{_CODES})\b", text):
        if code not in currencies and not any(
            code == p["report_currency"]
            or re.search(rf"\b{code}(?![A-Za-z])", f"{p.get('section', '')}\n{p['answer_text']}")
            for p in passages.values()
        ):
            return str(code)
    return None
