"""What the first pages of a report state: a model proposes each value, and code keeps it only
when the pages print it or when it is a name of a closed list.

Rules: docs/specs/04-loading.md, "The first pages are read by a model and checked by code".
"""

import json
import re
from collections.abc import Collection, Sequence
from decimal import Decimal
from typing import get_args

from app import clock, prompts
from app.answer.numbers import Number, find_numbers, periods
from app.models.loading import FirstPages, ReportType, StatedOnFirstPages
from app.ports import ports
from contracts.ports import ParsedDocument, Unavailable

_PROMPT = "first_pages"
_PAGES = 3
# shortcut: the rest of a very full page is not read. Of 293 real reports the fullest first page
# has 16,001 characters (2026-12-27). A side column with the target often comes last, so a lower
# limit loses it; raise this one when a fuller page is loaded.
_PAGE_CHARS = 16_000
_VALUE_CHARS = 300  # a longer value is a paragraph, and no headline or name
_ANALYSTS = 8
_REPLY = StatedOnFirstPages.model_json_schema()
# A company that a report on one of these names is one of several, such as a holding of a fund.
_NO_COMPANY = {"Fund", "Economy and markets", "Sector"}
# `Unchanged` and `OUTLOOK` stand where a rating stands. shortcut: a rating with none of these words
# is not kept; add its word when a publisher has another scale.
_RATING = re.compile(
    r"(?i)\b(?:buy|sell|hold|neutral|(?:out|under|sector |market |peer )-?perform(?:er)?"
    r"|(?:over|under|equal)-?weight|accumulate|add|reduce|avoid|tender|fully valued|under review)\b"
)
_TARGET = re.compile(r"(?i:\btarget)|\b[TP][TP]\b")
_FAR_TARGET = re.compile(r"(?i)\b(?:[2-9]|10|three|five|ten)[ -]year (?:price )?target")
# The end of a period or the day of a price, and not the day of the report.
_PERIOD_END = re.compile(
    r"\b(?i:as at|as of|ended|ending) (?:[A-Z][a-z]+\.? \d{1,2}(?:st|nd|rd|th)?,? \d{4}"
    r"|\d{1,2} [A-Z][a-z]+\.? \d{4}|\d{4}-\d\d-\d\d)"
)
_TICKER = re.compile(r"[A-Z0-9][A-Z0-9.\-]{0,11}")
# The signs and the names that stand for a currency beside its code.
_CURRENCY_SIGNS = {
    "CAD": ("C$", "CA$", "CDN", "Cdn", "Canadian dollar"),
    "USD": ("US$", "U.S.$", "US dollar", "U.S. dollar"),
    "EUR": ("€",),
    "GBP": ("£",),
    "AUD": ("A$",),
}


def prompt_version() -> str:
    return prompts.system_prompt(_PROMPT)[0]


def first_texts(parsed: ParsedDocument) -> list[str]:
    """The text of each of the first pages. With its headers: they name the type and the series."""
    pages: list[list[str]] = [[] for _ in range(min(_PAGES, parsed.page_count))]
    for element in parsed.elements:
        if element.page <= len(pages):
            rows = [" | ".join(row) for row in element.rows or ()]
            pages[element.page - 1] += filter(None, (element.text, *rows))
    return ["\n".join(lines)[:_PAGE_CHARS] for lines in pages]


def _words(text: str) -> str:
    """The words alone: a headline can run over two lines, and a mark can be printed otherwise."""
    return f" {' '.join(re.findall(r'\w+', text.casefold()))} "


async def read_first_pages(parsed: ParsedDocument, sectors: Sequence[str]) -> FirstPages | None:
    """The checked values. None when the model gives no reply: the report is loaded without."""
    texts = first_texts(parsed)
    version, system = prompts.system_prompt(_PROMPT)
    data = {"sectors": sectors, "text": "\n".join(texts)}
    try:
        reply = await ports().models.structured(
            "describer", system, json.dumps(data, ensure_ascii=False), _REPLY
        )
    except Unavailable:
        return None
    return checked(StatedOnFirstPages.model_validate(reply.data), texts, sectors, version)


def checked(
    said: StatedOnFirstPages, texts: Sequence[str], sectors: Collection[str], version: str
) -> FirstPages:
    """What the model said, less every value that the pages do not print."""
    if said.subject in _NO_COMPANY or said.report_type == "Top Picks":
        none = dict.fromkeys(("company_name", "ticker", "rating", "price_target"))
        said = said.model_copy(update=none)
    text = "\n".join(texts)
    words = _words(text)

    def printed(value: str | None) -> str | None:
        value = " ".join((value or "").split())
        found = _words(value)
        return value if found.strip() and len(value) <= _VALUE_CHARS and found in words else None

    def amount(value: float | None, where: str = text, *, target: bool = False) -> float | None:
        if value is None or value <= 0:
            return None
        found = [n for n in find_numbers(where) if n.value == Decimal(str(value))]
        return value if any(not target or _is_target(where, n) for n in found) else None

    ticker = (said.ticker or "").strip().upper()
    if not _TICKER.fullmatch(ticker) or not re.search(
        rf"(?<![A-Za-z0-9]){re.escape(ticker)}(?![A-Za-z0-9])", text
    ):
        ticker = ""

    def rated(value: str | None) -> str | None:
        return printed(value) if _RATING.search(value or "") else None

    rating = rated(said.rating)
    target = amount(said.price_target, target=True)
    # A change needs the new value, and another one before it.
    old_rating = rated(said.previous_rating) if rating else None
    old_target = amount(said.previous_price_target) if target else None
    currency = (said.currency or "").upper()
    signs = (currency, *_CURRENCY_SIGNS.get(currency, ()))
    known = re.fullmatch(r"[A-Z]{3}", currency) and any(sign in text for sign in signs)
    if target is None or not known:
        currency = ""

    def on(page: str) -> bool:
        return bool(amount(target, page)) if target else _words(rating or "") in _words(page)

    pages = [number for number, page in enumerate(texts, start=1) if on(page)]
    return FirstPages(
        prompt_version=version,
        report_type=_report_type(said),
        headline=printed(said.headline),
        report_date=_printed_date(said.report_date, text, of_fund=said.subject == "Fund"),
        company_name=printed(said.company_name),
        ticker=ticker or None,
        sector=said.sector if said.sector in sectors else None,
        analysts=list(dict.fromkeys(filter(None, map(printed, said.analysts))))[:_ANALYSTS],
        rating=rating,
        previous_rating=old_rating if _words(old_rating or "") != _words(rating or "") else None,
        price_target=target,
        previous_price_target=old_target if old_target != target else None,
        currency=currency or None,
        facts_page=pages[0] if pages and (rating or target) else None,
        subject=said.subject,
        frequency=said.frequency,
        series=printed(said.series),
    )


def _is_target(text: str, number: Number) -> bool:
    """Whether the word stands near the number. Without it, the number is a fair value or the
    middle of a range. A target is for about one year, so one for five years is not kept."""
    around = text[max(0, number.start - 90) : number.end + 40]
    return bool(_TARGET.search(around)) and not _FAR_TARGET.search(around)


def _report_type(said: StatedOnFirstPages) -> ReportType | None:
    """The subject goes before the type: of 287 real reports it was wrong in none (2026-12-27)."""
    if said.report_type == "Top Picks" and said.subject != "Fund":
        return "Top Picks"
    if said.subject == "Sector":
        return "Industry Reports"
    if said.subject in _NO_COMPANY:
        return None
    return next((t for t in get_args(ReportType) if t == said.report_type), None)


def _printed_date(day: str | None, text: str, *, of_fund: bool = False) -> str | None:
    """The date, when the text prints it with its day and it is not after today."""
    # The last day of a month in a letter of a fund is the end of its period.
    if of_fund and day and re.search(r"-(?:0[13578]|1[02])-31$|-(?:0[469]|11)-30$|-02-2[89]$", day):
        return None
    # A page header prints `APRIL 22, 2026`, and a parser can end a line inside a date.
    text = re.sub(r"[A-Z]{3,}", lambda word: word[0].capitalize(), " ".join(text.split()))
    text = _PERIOD_END.sub(" ", text)
    days = {
        "-".join(f"{part:02d}" for part in rest) for kind, *rest in periods(text) if kind == "date"
    }
    return day if day in days and day <= clock.to_text(clock.now())[:10] else None
