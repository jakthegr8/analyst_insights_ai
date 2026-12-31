"""The results of a quarter: a model proposes each value, and code keeps it only when the page
that it names prints it.

The check proves that a figure is on its page. It does not prove that the figure is what the
model calls it. Rules: docs/specs/17-results.md.
"""

import asyncio
import json
import re
from collections.abc import Iterable, Iterator, Sequence
from datetime import datetime
from decimal import Decimal

from app import prompts
from app.models.loading import (
    CatalogDocument,
    Filing,
    QuarterValue,
    ReportResults,
    ResultGuidance,
    ResultMeasure,
    ResultOneOff,
    ResultReason,
    ResultSegments,
    ResultWatch,
    StatedResults,
)
from app.ports import ports
from app.settings import settings
from contracts.ports import ParsedDocument

PROMPT = "results"
_REPLY = StatedResults.model_json_schema()
_CODES = "USD", "CAD", "EUR", "GBP", "AUD"  # `USD0.64`, with no space
_GLUED = "|".join(rf"(?<={code})" for code in _CODES)
_NUMBER = re.compile(rf"(?:(?<![\w.])|(?<=[$€£¥])|{_GLUED})(?:\d[\d,]*(?:\.\d+)?|\.\d+)")
_SIGN = rf"(?:[A-Z]{{0,3}}\$|[€£¥]|{'|'.join(_CODES)})?"
_MINUS = re.compile(rf"(?:^|[^\w%)])[-−–]\s?{_SIGN}\s?$")
# `310 - 345` and `$640 million - $680 million`: a range, and no negative number.
_RANGE = re.compile(rf"\d\s?(?:%|[mb]illion|[MB])?\s[-−–]\s{_SIGN}\s?$")
_BRACKET = re.compile(rf"\(\s?{_SIGN}\s?$")
_CLOSED = re.compile(r"\s?[%\w]{0,2}\s?\)")
_FALL = re.compile(r"(?i)\b(?:loss|negative|deficit|outflow|fell|fall|down|declin|decreas|lower)")
_GUIDES = re.compile(r"(?i)\bguid|\boutlook|\btarget|\bexpectations?\b|\breaffirm|\breiterat")
_QUARTER_ROW = re.compile(r"(?i)\s*(?:Q[1-4]|[1-4]Q)\b[^|]*\|")
_COST = re.compile(
    r"(?i)\b(?:costs?|aisc|expenses?|expenditure|capex|loss(?:es)?|charges?|provisions?|debt|leverage|"
    r"churn|(?:efficiency|combined|payout) ratio)\b"
)
# The names of years at the head of a table. A row under them, or `FY | 800 850`, is no quarter.
_YEAR = re.compile(r"(?i)\b(?:FY\s?'?\d\d|(?:FY\s?)?(?:19|20)\d\d)\s?[AEF]?\b")
_PART_OF_YEAR = re.compile(
    r"(?i)\b(?:Q[1-4]|[1-4]Q|[1-4]H|H[1-4]|quarter|months|weeks|"
    r"(?:Mar|March|Jun|June|Sep|Sept|September|Dec|December)\b)"
)
_FULL_YEAR_ROW = re.compile(r"(?i)\s*(?:FY|full year)\s*\|")
# `We now expect EPS of $0.64.`: from there to the end of the sentence.
_FORECAST = re.compile(
    r"(?i)\bwe (?:are )?(?:now )?(?:expect|forecast|estimat|project)(?:e|ing)?\b.*?(?:\.(?=\s)|$)"
)
_LOSS_PER_SHARE = re.compile(r"(?i)(?!.*\b(?:eps|earnings|income|profit)\b).*\bloss\b")
# A release prints `1,204,350` in thousands where its text, and the model, say 1,204.4 million.
_SCALES = (
    (re.compile(r"(?i)\s*(?:m|mm|mn|millions?)$"), " thousands"),
    (re.compile(r"(?i)\s*(?:b|bn|billions?)$"), "M"),
)
_EARNINGS = re.compile(r"(?i)\b(?:eps|earnings|income|loss|profit)\b")
_CALL = re.compile(r"(?i)\b(?:conference call|webcast|earnings call|dial-?in|replay)\b")
_BULLET = re.compile(r"\s*[•■▪●◦\-–—*]")
_FOOTNOTE = re.compile(r"\(\w{1,2}\)")
_UNITS = {"eps": "per_share", "revenue": "amount"}
_DEBT_RATIO = re.compile(r"(?i)\bdebt\b.*\bto\b.*\bebitda")
_PERIOD = re.compile(r"(?i)\b(?:months|weeks|quarter|year)\b")
_LONGER = re.compile(
    r"(?i)\b(?:six|nine|twelve|6|9|12) months|\b(?:26|39|52|53) weeks|\byear[\s-]to[\s-]date|"
    r"\b(?:fiscal )?years? ended"
)
# `$1.73 billion in the first nine months`: the words after a figure, up to the next clause.
_THEN_LONGER = re.compile(
    rf"(?i)(?:(?!\bquarter|\bthree\b|\bbring)[^,;.|\d]){{0,80}}?(?:{_LONGER.pattern.removeprefix('(?i)')})"
)
_REVENUE = re.compile(r"(?i)revenue|sales|turnover")
_PROFIT = re.compile(r"(?i)earnings|income|loss|profit|ebitda")
# What a release must say when it does not print the range before.
_CHANGES = {
    "raised": re.compile(r"(?i)\brais|\bincreas|\bhigher"),
    "lowered": re.compile(r"(?i)\blower|\breduc|\bdecreas|\bcut"),
    "held": re.compile(
        r"(?i)\breaffirm|\breiterat|\bmaintain|\bunchanged|\bon track|\bremains?\b|\bcontinues? to"
    ),
}
_NOT_NEW = re.compile(r"(?i)\bnow expect|\bupdat|\brevis|\bprevious|\brais|\blower")
_BEFORE = re.compile(r"(?i)\bsequential|\b(?:previous|prior|preceding) quarter")
_CHANGE_COLUMN = re.compile(r"(?i)[∆Δ]|\b(?:change|variance)\b")
_COLUMN_OF_GUIDANCE = re.compile(r"(?i)\s*(?:current|new|updated|revised|prior|previous)\s*:?\s*$")
_ORDINALS = ("first", "second", "third", "fourth")


class Page:
    """The text of one page, and the numbers that it prints."""

    def __init__(self, lines: Sequence[str]) -> None:
        self.text = "\n".join(lines)
        self.words = _words(self.text)
        self.falls = bool(_FALL.search(self.text))
        self.signed = set(_values(self.text))
        # A row such as `1Q - March | 0.01` holds one quarter of several years: no measure.
        years = list(_of_years(lines))
        self.years = [line for line, yearly in zip(lines, years, strict=True) if yearly]
        self.others = [line for line, yearly in zip(lines, years, strict=True) if not yearly]
        self.lines = [list(_values(line)) for line in self.others if not _QUARTER_ROW.match(line)]
        self.rows = [line.split("|") for line in lines if "|" in line]

    def prints(self, value: float) -> bool:
        number = Decimal(str(value))
        # "A loss of $0.07" and "fell 5%" print a negative value with no sign.
        return number in self.signed or (number < 0 and self.falls and -number in self.signed)

    def of_quarter(self, name: str, actual: float) -> bool:
        """False when the figure is that of a full year: only a table of years or a forecast
        prints it, or only there it stands with a word of the name."""
        others = [_FORECAST.sub(" ", line) for line in self.others]
        number = abs(Decimal(str(actual)))
        words = {word for word in re.findall(r"[a-z]{3,}", name.casefold()) if word != "per"}

        def named(lines: Sequence[str]) -> bool:
            return any(
                number in map(abs, _values(line))
                and any(re.search(rf"(?i)\b{word}", line) for word in words)
                for line in lines
            )

        printed = any(number in map(abs, _values(line)) for line in others)
        return printed and (named(others) or not named(self.years))

    def only_longer(self, actual: float) -> bool:
        """Whether the page prints the figure only for more than a quarter: in columns such as
        `Nine Months Ended`, or in sentences such as `$1.73 billion in the first nine months`."""
        number, columns, longer = abs(Decimal(str(actual))), list[str](), False
        for line in self.text.split("\n"):
            cells = line.split("|")
            if len(cells) == 1:
                columns = []
                for found in _NUMBER.finditer(line):
                    if Decimal(found[0].replace(",", "")) == number:
                        if not _THEN_LONGER.match(line, found.end()):
                            return False
                        longer = True
                continue
            if any(map(_PERIOD.search, cells[1:])):
                columns = cells
            for at, cell in enumerate(cells):
                if number in map(abs, _values(cell)):
                    if at >= len(columns) or not _LONGER.search(columns[at]):
                        return False
                    longer = True
        return longer

    def names_profit(self, actual: float) -> bool | None:
        """Whether the rows and paragraphs with the figure speak of a profit and never of revenue.
        None when none of them speaks of either."""
        number, profit = abs(Decimal(str(actual))), None
        for line in self.text.split("\n"):
            if number in map(abs, _values(line)):
                label = line.split("|")[0] if "|" in line else line
                if _REVENUE.search(line):
                    return False
                if _PROFIT.search(label):
                    profit = True
        return profit

    def names_row(self, name: str, actual: float) -> bool:
        """Whether the figure is in a row or a paragraph with this name, or in a table
        under a line with it. The names over the columns do not count: a heading over several
        columns can be one off."""
        number, wanted, above = abs(Decimal(str(actual))), _words(name), ""
        for line in self.text.split("\n"):
            label, *cells = line.split("|")
            if not cells and wanted in _words(line) and number in map(abs, _values(line)):
                return True
            if not any(cell.strip() for cell in cells):
                above = label
            elif any(number in map(abs, _values(cell)) for cell in cells) and (
                wanted in _words(label) or wanted in _words(above)
            ):
                return True
        return False

    def guides_to(self, values: Sequence[float]) -> bool:
        """Whether one paragraph prints the values and speaks of guidance. The forecast table of
        the authors, and `we expect`, do not."""
        wanted = {abs(Decimal(str(value))) for value in values}
        texts = (_FORECAST.sub(" ", line) for line in self.text.split("\n"))
        return any(_GUIDES.search(t) and wanted <= set(map(abs, _values(t))) for t in texts)

    def guides_under(self, values: Sequence[float], period: str) -> bool:
        """The same for a release, which puts the word in a heading, `Full-Year 2025 Outlook`, or
        over a column, `2025 Guidance`. A column of another year than `period` does not count."""
        wanted = {abs(Decimal(str(value))) for value in values}
        years = set(re.findall(r"20\d\d", period))
        return any(
            wanted <= set(map(abs, _values(text)))
            and (not years or not (named := set(re.findall(r"20\d\d", head))) or years & named)
            for head, text in _under_guidance(self.text.split("\n"))
        )

    def beside(self, actual: float, value: float) -> bool:
        """Whether one row of a table, or one paragraph, prints both."""
        number = abs(Decimal(str(value)))
        return any(
            number in map(abs, line) and any(_near(one, actual) for one in line)
            for line in self.lines
        )

    def history(
        self, name: str, actual: float, now: tuple[int, int]
    ) -> dict[tuple[int, int], Decimal] | None:
        """The four quarters before `now`, from the columns that name them, of the row that has
        the actual figure at `now`. None when no table here names its quarters. Empty when no row
        fits, or when two rows fit as well and differ."""
        past = [divmod(now[0] * 4 + now[1] - 1 - back, 4) for back in range(1, 5)]
        keys = [now, *((year, quarter + 1) for year, quarter in past)]
        words = {word[:3] for word in re.findall(r"[a-z]{3,}", name.casefold())}
        columns: dict[tuple[int, int], int] = {}
        changes: set[int] = set()
        seen, best, rows = False, 0, list[dict[tuple[int, int], Decimal]]()
        for cells in self.rows:
            named = {
                key: at
                for key in keys
                for at, cell in reversed(list(enumerate(cells)))
                if _names_quarter(cell, key[1], key[0])
            }
            if now in named and len(named) > 1:
                columns, seen = named, True
                changes = {at for at in named.values() if _CHANGE_COLUMN.search(cells[at])}
            if not columns or len(cells) <= max(columns.values()):
                continue
            values = {
                # Under `Third quarter 2025 ∆` a cell holds the figure and then the change.
                key: list(_values(cells[at]))[:1]
                if at in changes
                else list(_values(cells[at]))[-1:]
                for key, at in columns.items()
            }
            if not values[now] or not _near(values[now][0], actual):
                continue
            label = {word[:3] for word in re.findall(r"[a-z]{3,}", cells[0].casefold())}
            fit = len(words & label)
            if fit > best:
                best, rows = fit, []
            if fit == best:
                rows.append({key: v[0] for key, v in values.items() if v and key != now})
        if not seen:
            return None
        return rows[0] if rows and all(row == rows[0] for row in rows) else {}

    def holds_numbers_of(self, text: str) -> bool:
        printed = {abs(number) for number in self.signed}
        return all(Decimal(n[0].replace(",", "")) in printed for n in _NUMBER.finditer(text))


def _of_years(lines: Sequence[str]) -> Iterator[bool]:
    """Whether each line is a row of a table of full years."""
    under = False
    for line in lines:
        if "|" not in line or _PART_OF_YEAR.search(line):
            under = False
        elif len(_YEAR.findall(line)) > 1:
            under = True
        yield under or bool(_FULL_YEAR_ROW.match(line))


def _under_guidance(lines: Sequence[str]) -> Iterator[tuple[str, str]]:
    """Each line or cell of a release that a heading calls guidance, with that heading."""
    heading, columns = "", list[str]()
    for line in lines:
        if "|" in line:
            cells = line.split("|")
            columns = columns or cells
            if _GUIDES.search(columns[0]):  # `2026 Guidance - Summary | Current`
                yield columns[0], line
            elif any(map(_GUIDES.search, columns)):
                pairs = zip(columns, cells, strict=False)
                yield from (pair for pair in pairs if _GUIDES.search(pair[0]))
            elif heading:
                yield heading, line
            continue
        columns = []
        if _COLUMN_OF_GUIDANCE.match(line):
            continue
        plain = _YEAR.sub("", _FOOTNOTE.sub("", line))
        if (
            len(line.split()) <= 12
            and re.search(r"[A-Za-z]{3}", line)
            and not _BULLET.match(line)
            and not line.rstrip().endswith((".", ",", ";"))
            and not re.search(r"\d", plain)
        ):
            heading = line if _GUIDES.search(line) else ""
        elif heading:
            yield heading, line


def _values(text: str) -> Iterator[Decimal]:
    """The numbers of a text, with their signs."""
    for found in _NUMBER.finditer(text):
        value = Decimal(found[0].replace(",", ""))
        before = text[max(0, found.start() - 16) : found.start()]
        bracket = _BRACKET.search(before) and _CLOSED.match(text, found.end())
        minus = _MINUS.search(before) and not _RANGE.search(before)
        yield -value if bracket or minus else value


def _near(one: Decimal, actual: float) -> bool:
    """The same figure. A table can have more places than the text: `4.32` and 4.3."""
    now = Decimal(str(actual))
    places = min(int(now.normalize().as_tuple().exponent), 0)
    return abs(abs(one) - abs(now)) <= Decimal(5).scaleb(places - 1)


def _words(text: str) -> str:
    return f" {' '.join(re.findall(r'\w+', text.casefold()))} "


def page_texts(parsed: ParsedDocument) -> dict[int, str]:
    pages: dict[int, list[str]] = {}
    for element in parsed.elements:
        # The parser breaks a cell into lines, such as `$` and `0.38`: a row stays one line.
        rows = [" | ".join(" ".join((c or "").split()) for c in row) for row in element.rows or ()]
        pages.setdefault(element.page, []).extend(filter(None, (element.text, *rows)))
    return {number: "\n".join(lines) for number, lines in sorted(pages.items())}


async def read_results(row: CatalogDocument | Filing, parsed: ParsedDocument) -> ReportResults:
    """The checked results. `Unavailable` of the model goes to the caller."""
    sent: dict[int, str] = {}
    tokens = 0
    for number, text in page_texts(parsed).items():  # a very long report is read from its start
        tokens += await ports().models.count_tokens(text)
        if sent and tokens > settings.whole_report_max_tokens:
            break
        sent[number] = text
    _, system = prompts.system_prompt(PROMPT)
    if isinstance(row, Filing):
        company: str | None = row.company_name
    else:
        company = row.first_pages.company_name if row.first_pages else None
    data = {
        "report": row.title,
        "company": company,
        "pages": [{"page": number, "text": text} for number, text in sent.items()],
    }
    user = json.dumps(data, ensure_ascii=False)
    reply = await ports().models.structured("summariser", system, user, _REPLY)
    return await checked(StatedResults.model_validate(reply.data), row, sent)


def _names_quarter(text: str, quarter: int, year: int) -> bool:
    y = rf"(?:{year}|{year % 100:02d})"
    q = rf"(?:Q{quarter}|{quarter}Q)"
    gap = r"[\s/:'’\-]{0,2}"
    fy = r"(?:FY|F|fiscal(?: year)?)?"
    ordinal = rf"{_ORDINALS[quarter - 1]}[\s-]quarter(?:\s+of)?(?:\s+(?:fiscal|FY))?(?:\s+year)?"
    forms = rf"{fy}{q}{gap}{fy}{gap}{y}|{y}{q}|{ordinal}\s+(?:{y})|{fy}\s?{y}{gap}{q}"
    if re.search(rf"(?i)(?<!\w)(?:{forms})(?:[AEF]|\([AEF]\))?(?!\w)", text):
        return True
    # A column `Q3 Sep-25` or `Q3 A Sep-25`, or the year in one place and the quarter in another.
    return bool(
        re.search(rf"(?i)(?<!\w){q}\W{{1,3}}(?:[AE]\s)?[A-Z]{{3}}[\s-]{y}(?!\d)", text)
        or (re.search(rf"(?i)\b{ordinal}", text) and str(year) in text)
    )


async def checked(
    said: StatedResults, row: CatalogDocument | Filing, texts: dict[int, str]
) -> ReportResults:
    """What the model said, less every value that its page does not print."""
    read = ReportResults(
        document_id=row.document_id,
        version=row.version,
        prompt_version=prompts.system_prompt(PROMPT)[0],
    )
    quarter, year = said.quarter, said.fiscal_year
    if not quarter or not year:
        return read
    whole = "\n".join(texts.values())
    if not _names_quarter(whole, quarter, year) and not _just_ended(whole, quarter, year, row):
        return read
    pages = {number: Page(text.split("\n")) for number, text in texts.items()}
    released = isinstance(row, Filing)
    if released:
        said = _of_company(said, pages)
    measures = _measures(said.measures, pages, (year, quarter))
    if released:
        measures = _headline_eps([_of_year(one, pages, (year, quarter)) for one in measures])

    later = [divmod(year * 4 + quarter - 1 + ahead, 4) for ahead in (1, 2)]

    def of_now[Said: (ResultReason, ResultOneOff)](sentences: Sequence[Said]) -> list[Said]:
        """Without a cause or an item of the next two quarters: `a charge in 3Q25`."""
        return [
            one
            for one in sentences
            if not any(_names_quarter(f"{one.text} {one.quote}", q + 1, y) for y, q in later)
        ]

    if not measures:
        return read
    currency = (said.currency or "").upper()
    return read.model_copy(
        update={
            "quarter": quarter,
            "fiscal_year": year,
            "currency": currency if re.fullmatch(r"[A-Z]{3}", currency) else None,
            "measures": measures,
            "reasons": (await _supported(of_now(said.reasons), pages))[:3],
            "one_offs": [
                one
                if one.eps_effect and pages[one.page].prints(abs(one.eps_effect))
                else one.model_copy(update={"eps_effect": None})
                for one in (await _supported(of_now(said.one_offs), pages))[:2]
            ],
            "segments": _segments(said.segments, pages, released),
            "guidance": [
                kept for one in said.guidance if (kept := _guidance(one, pages, released))
            ][:4],
            "estimate_changes": [
                one
                for one in said.estimate_changes
                if one.before != one.now and _printed((one.before, one.now), pages.get(one.page))
            ][:4],
            "watch": (await _supported(said.watch, pages))[:3],
            "general_risks": [
                one
                for one in said.general_risks
                if (page := pages.get(one.page)) and _shares_a_word(one.text, page)
            ][:4],
        }
    )


def _of_company(said: StatedResults, pages: dict[int, Page]) -> StatedResults:
    """What a release can say. The company states no estimate of ours and no consensus, and each
    cause is its own view. Earlier quarters come only from columns that code reads: the model took
    the figure of nine months for one of them."""
    none: dict[str, object] = {"estimate": None, "consensus": None, "earlier": []}
    return said.model_copy(
        update={
            "measures": [
                one.model_copy(update=none)
                for one in (_printed_form(each, pages) for each in said.measures)
                if not ((page := pages.get(one.page)) and page.only_longer(one.actual))
                and not (one.kind == "revenue" and _is_profit(one.actual, pages))
            ],
            "reasons": [one.model_copy(update={"view": "management"}) for one in said.reasons],
            "guidance": [_guided_form(one, pages) for one in said.guidance],
            "estimate_changes": [],
            "watch": [one for one in said.watch if not _CALL.search(f"{one.text} {one.quote}")],
        }
    )


def _is_profit(actual: float, pages: dict[int, Page]) -> bool:
    """Whether the release prints the figure as a profit, and nowhere as revenue."""
    said = {page.names_profit(actual) for page in pages.values()}
    return True in said and False not in said


def _of_year(one: ResultMeasure, pages: dict[int, Page], now: tuple[int, int]) -> ResultMeasure:
    """Without a growth that the release states against the quarter before."""
    if one.stated_growth is None or one.year_ago is not None:
        return one
    year, quarter = divmod(now[0] * 4 + now[1] - 2, 4)
    both = {abs(Decimal(str(value))) for value in (one.actual, one.stated_growth)}
    against = any(
        both <= set(map(abs, _values(line)))
        and (_BEFORE.search(line) or _names_quarter(line, quarter + 1, year))
        for page in pages.values()
        for line in page.text.split("\n")
    )
    return one.model_copy(update={"stated_growth": None}) if against else one


def _headline_eps(kept: Sequence[ResultMeasure]) -> list[ResultMeasure]:
    """One earnings per share is the `eps` of the quarter: the adjusted one, as in the reports of
    analysts, unless only another one has a value of the year before."""

    def rank(one: ResultMeasure) -> tuple[bool, bool, bool]:
        adjusted = re.search(r"(?i)\badjusted|\bcore\b|\bnon-?gaap", one.name)
        return one.year_ago is not None, bool(adjusted), one.kind == "eps"

    per_share = [one for one in kept if one.unit == "per_share" and _EARNINGS.search(one.name)]
    best = max(per_share, key=rank, default=None)
    if best is None:
        return list(kept)
    return [
        one.model_copy(update={"kind": "eps" if one is best else "other"})
        if one is best or one.kind == "eps"
        else one
        for one in kept
    ]


def _guided_form(one: ResultGuidance, pages: dict[int, Page]) -> ResultGuidance:
    """The guidance on a page that gives it as guidance: the named one, or else another one."""
    if re.fullmatch(r"(?i)koz|thousands? (?:of )?ounces", one.unit_label or ""):
        # The page prints `210,000 to 225,000 ounces`.
        for number, page in pages.items():
            low, high = (_thousandfold(value, page) for value in (one.low, one.high))
            if low is not None and high is not None and page.guides_to((low, high)):
                before = {"previous_low": None, "previous_high": None}
                scaled = {"low": low, "high": high, "unit_label": "ounces", "page": number}
                one = one.model_copy(update=before | scaled)
                break
    values = one.low, one.high
    at = next(
        (
            number
            for number in sorted(pages, key=lambda number: number != one.page)
            if pages[number].guides_to(values) or pages[number].guides_under(values, one.period)
        ),
        one.page,
    )
    return one.model_copy(update={"page": at, "our_estimate": None, "estimate_page": None})


def _printed_form(one: ResultMeasure, pages: dict[int, Page]) -> ResultMeasure:
    """The measure on a page that prints it: the page that the model names, or else another one,
    or else the same amount in another scale."""
    if one.kind == "eps" and one.unit == "amount" and not one.unit_label:
        # `Net loss was $4.7 million, or $0.04 per share`
        one = one.model_copy(update={"unit": "per_share", "name": f"{one.name} per share"})
    named = pages.get(one.page)
    places = sorted(pages.items(), key=lambda place: place[1] is not named)
    # Another measure can have the same number by chance: cash of `$2.61 billion`, EPS of `$2.61`.
    longer = named is not None and named.only_longer(one.actual)
    for number, page in places:
        if (
            page.prints(one.actual)
            and (not longer or page.names_row(one.name, one.actual))
            and page.of_quarter(one.name, one.actual)
            and not page.only_longer(one.actual)
        ):
            return one.model_copy(update={"page": number})
    smaller = next(
        (
            pattern.sub(label, one.unit_label or "")
            for pattern, label in _SCALES
            if pattern.search(one.unit_label or "")
        ),
        None,
    )
    if one.unit != "amount" or smaller is None:
        return one
    if _SCALES[0][0].search(one.unit_label or ""):
        # The page says `$3.25 billion`, and the model 3,250 million.
        billions = float(Decimal(str(one.actual)) / 1000)
        for number, page in places:
            if (
                re.search(rf"(?<![\d.,]){re.escape(str(billions))}\s?(?:billion|B\b)", page.text)
                and page.of_quarter(one.name, billions)
                and not page.only_longer(billions)
            ):
                label = _SCALES[0][0].sub("B", one.unit_label or "")
                before = None if one.year_ago is None else one.year_ago / 1000
                figures = {"actual": billions, "year_ago": before, "unit_label": label}
                return one.model_copy(update={"page": number} | figures)
    for number, page in places:
        actual = _thousandfold(one.actual, page)
        if (
            actual is not None
            and page.of_quarter(one.name, actual)
            and not page.only_longer(actual)
        ):
            before = None if one.year_ago is None else _thousandfold(one.year_ago, page)
            return one.model_copy(
                update={
                    "page": number,
                    "actual": actual,
                    "year_ago": before,
                    "unit_label": smaller.strip(),
                }
            )
    return one


def _thousandfold(value: float, page: Page) -> float | None:
    """The one number of the page that is 1,000 times the value, to the places of the value."""
    wanted = Decimal(str(value))
    half = Decimal(500).scaleb(min(int(wanted.normalize().as_tuple().exponent), 0))
    found = {
        number
        for number in page.signed
        if abs(number) >= 1000 and abs(abs(number) - abs(wanted) * 1000) <= half
    }
    if len({abs(number) for number in found}) != 1:
        return None
    printed = float(abs(found.pop())) * (-1 if wanted < 0 else 1)
    return printed if page.prints(printed) else None


def _just_ended(text: str, quarter: int, year: int, row: CatalogDocument | Filing) -> bool:
    """A table that names its columns only `2QA`: enough for the calendar quarter that ended in
    the four months before the report."""
    out = datetime.fromisoformat(row.published_at)
    months = (out.year - year) * 12 + out.month - quarter * 3
    named = re.search(rf"(?i)(?<!\w)(?:Q{quarter}|{quarter}Q)A?(?!\w)", text)
    return 0 < months <= 4 and bool(named) and str(year) in text


def _printed(values: Iterable[float], page: Page | None) -> bool:
    return page is not None and all(page.prints(value) for value in values)


def _shares_a_word(text: str, page: Page) -> bool:
    """A risk of a few words is in other words than the page: one long word of it is there."""
    return any(f" {word}" in page.words for word in re.findall(r"\w{5,}", text.casefold()))


def _signed(one: ResultMeasure) -> ResultMeasure:
    """A `Loss per share` of 0.40 is an EPS of -0.40."""
    if one.unit != "per_share" or one.actual <= 0 or not _LOSS_PER_SHARE.match(one.name):
        return one
    loss = {
        key: -value
        for key in ("actual", "estimate", "consensus", "year_ago")
        if (value := getattr(one, key)) is not None
    }
    past = [was.model_copy(update={"value": -was.value}) for was in one.earlier]
    return one.model_copy(update={**loss, "earlier": past})


def _in_times(one: ResultMeasure, pages: dict[int, Page]) -> ResultMeasure:
    """A ratio of `4.3 times` or `4.3x` that the model gives as 4.3%. A table can print the bare
    number: debt to EBITDA is in times there too, unless the text prints it with a percent sign."""
    if one.unit != "percent":
        return one
    names = re.findall(r"[a-z]{3,}", one.name.casefold())
    named = "\n".join(
        line
        for page in pages.values()
        for line in page.text.split("\n")
        if all(re.search(rf"(?i)\b{word}", line) for word in names)
    )
    figure = rf"(?i)(?<![\d.,]){re.escape(f'{abs(one.actual):g}')}(?:\.0+|0*)\s?"
    if re.search(rf"{figure}(?:%|per\s?cent)", named) or not (
        _DEBT_RATIO.search(one.name) or re.search(rf"{figure}(?:times|x)\b", named)
    ):
        return one
    return one.model_copy(update={"unit": "number", "unit_label": "times"})


def _measures(
    said: Sequence[ResultMeasure], pages: dict[int, Page], now: tuple[int, int]
) -> list[ResultMeasure]:
    kept: list[ResultMeasure] = []
    taken: set[str] = set()
    for one in (_in_times(_signed(each), pages) for each in said):
        page = pages.get(one.page)
        if page is None or not page.prints(one.actual) or not page.of_quarter(one.name, one.actual):
            continue
        if one.name in {k.name for k in kept}:
            continue
        table = pages.get(one.earlier_page or 0)
        places = [place for place in (page, table) if place]

        # Of a table that names its quarters, code reads the columns: the model can be one off.
        # Of another text, a value counts in one row or paragraph with the actual figure, so that
        # no GAAP value stands beside an adjusted one.
        read = [place.history(one.name, one.actual, now) for place in places]
        free = [place for place, past in zip(places, read, strict=True) if past is None]

        def found(
            value: float | None, places: Sequence[Page] = places, actual: float = one.actual
        ) -> float | None:
            known = value is not None and any(
                place.prints(value) and place.beside(actual, value) for place in places
            )
            return value if known else None

        columns = next((past for past in read if past), None)
        source = one.page if columns and read[0] == columns else one.earlier_page
        if columns:
            earlier = {
                key: QuarterValue(fiscal_year=key[0], quarter=key[1], value=float(value))
                for key, value in columns.items()
            }
        else:
            earlier = {
                (past.fiscal_year, past.quarter): past
                for past in one.earlier
                if (past.fiscal_year, past.quarter) < now
                and table in free
                and found(past.value, free) is not None
            }
        last_year = earlier.get((now[0] - 1, now[1]))
        year_ago = last_year.value if last_year else found(one.year_ago, free)
        # The model can give net income as `eps`: then the season screen would show it as EPS.
        kind = one.kind if one.unit == _UNITS.get(one.kind, one.unit) else "other"
        kept.append(
            one.model_copy(
                update={
                    "kind": "other" if kind in taken else kind,
                    # The model says it of income too. A negative net loss is better when higher.
                    "lower_is_better": one.lower_is_better
                    and kind == "other"
                    and one.actual > 0
                    and bool(_COST.search(one.name)),
                    "estimate": found(one.estimate),
                    "consensus": found(one.consensus),
                    "year_ago": year_ago,
                    "stated_growth": one.stated_growth
                    if one.stated_growth is not None
                    and any(place.prints(one.stated_growth) for place in pages.values())
                    else None,
                    "earlier": [earlier[key] for key in sorted(earlier)][-4:],
                    "earlier_page": source if earlier else None,
                }
            )
        )
        if kind != "other":
            taken.add(kind)
    return kept[:6]


def _segments(
    said: ResultSegments | None, pages: dict[int, Page], released: bool = False
) -> ResultSegments | None:
    page = pages.get(said.page) if said else None
    if said is None or page is None:
        return None
    rows = [
        one
        if one.year_ago is None or page.prints(one.year_ago)
        else one.model_copy(update={"year_ago": None})
        for one in said.rows
        if page.prints(one.actual)
        and _words(one.name) in page.words
        and (not released or page.names_row(one.name, one.actual))
    ]
    return said.model_copy(update={"rows": rows[:8]}) if len(rows) > 1 else None


def _guidance(
    said: ResultGuidance, pages: dict[int, Page], released: bool = False
) -> ResultGuidance | None:
    page = pages.get(said.page)
    if page is None or said.low > said.high or not _printed((said.low, said.high), page):
        return None
    values = said.low, said.high
    if not page.guides_to(values) and not (released and page.guides_under(values, said.period)):
        return None
    update: dict[str, object] = {}
    before = (said.previous_low, said.previous_high)
    if None in before or not any(
        _printed([one for one in before if one is not None], place) for place in pages.values()
    ):
        update |= {"previous_low": None, "previous_high": None}
    elif said.previous_low == said.previous_high and said.low < said.high:
        # `5% to 7% (vs. 6% in 2024)`: the actual figure of last year, no range.
        update |= {"previous_low": None, "previous_high": None, "change": None}
    words = _CHANGES.get(said.change or "") if released and None in before else None
    if words and not any(
        _GUIDES.search(line) and words.search(line) for line in page.text.split("\n")
    ):
        update |= {"change": None}
    wanted = {abs(Decimal(str(value))) for value in values}
    if (
        released
        and said.change == "new"
        and any(
            _NOT_NEW.search(line) and wanted <= set(map(abs, _values(line)))
            for line in page.text.split("\n")
        )
    ):
        update |= {"change": None}
    estimate = said.our_estimate
    if estimate is None or not _printed([estimate], pages.get(said.estimate_page or 0)):
        update |= {"our_estimate": None, "estimate_page": None}
    return said.model_copy(update=update)


async def _supported[Said: (ResultReason, ResultOneOff, ResultWatch)](
    said: Sequence[Said], pages: dict[int, Page]
) -> list[Said]:
    """The sentences whose quote is on the page, whose numbers the page prints, and that the
    quote supports, by the check that a summary passes too."""
    quoted = [
        one
        for one in said
        if (page := pages.get(one.page))
        and _words(one.quote).strip()
        and _words(one.quote) in page.words
        and page.holds_numbers_of(one.text)
    ]
    support = ports().models.support
    scores = await asyncio.gather(*(support(one.text, [one.quote]) for one in quoted))
    return [
        one for one, score in zip(quoted, scores, strict=True) if score >= settings.support_pass
    ]
