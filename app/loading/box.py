"""The first-page box, read by code into typed fields, from the PDF and from the web page.

Rules: docs/specs/04-loading.md, "The first-page box is read by code into typed fields".
"""

import email
import email.policy
import re
from collections.abc import Iterable, Sequence
from datetime import date
from html.parser import HTMLParser

from app.models.input import Rating
from app.models.loading import BoxReading
from contracts.ports import ParsedDocument

Rows = Sequence[Sequence[str]]

# The label that the box prints, in lower case, and its field.
_FIELDS = {
    "rating": "rating_code",
    "price target": "price_target",
    "currency": "currency",
    "horizon": "horizon",
    "price": "price",
    "price date": "price_date",
    "ticker": "ticker",
    "exchange": "exchange",
    "sector": "sector",
}
# "$36.00", "US$1,234.50", "36 USD"
_AMOUNT = re.compile(r"[A-Z]{0,3}\s?[$€£]?\s?(\d[\d,]*(?:\.\d+)?)(?:\s[A-Z]{3})?")
# A label that carries a detail after its words: "Current Price 1/23/26", "Price Target 12 mos."
_WITH_DETAIL = re.compile(r"(?:current\s+)?(price target|price)\s+(\S.*)", re.I)
_DETAIL = {"price": "price_date", "price target": "horizon"}
# The company line of a box, with no value beside it: "ZZRL-XZZA", or "ZZRL-XZZA, Sector: Rail".
_COMPANY = re.compile(r"([A-Z][A-Z0-9.]{0,9})-([A-Z]{2,6})(?:,?\s+(?i:sector):?\s+(\S.*))?")
# The currency that a sign before an amount names. A bare "$" names none.
_SIGNS = {"C$": "CAD", "US$": "USD"}
_DAY = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})")
_MONTHS = re.compile(r"\bmo(s?)\.?(?!\w)", re.I)  # "12 mos." is "12 months"
# The label of the heading that stands directly before a table of the PDF: see `pdf_tables`.
HEADING = "(heading)"


def _value(field: str, text: str, ratings: Iterable[Rating]) -> str | float | None:
    """The typed value, or None when the text is not a value of the field."""
    if field == "rating_code":
        word = text.casefold()
        return next(
            (r.code for r in ratings if word in (name.casefold() for name in (r.name, *r.aliases))),
            None,
        )
    if field in ("price", "price_target"):
        amount = _AMOUNT.fullmatch(text)
        return float(amount[1].replace(",", "")) if amount else None
    if field == "currency":
        return text if re.fullmatch(r"[A-Z]{3}", text) else None
    if field == "price_date":
        if day := _DAY.fullmatch(text):
            # shortcut: the month stands first, as reports of North America write a date. A
            # report that writes the day first reads wrong; take the order from the reference
            # data when such a report is loaded.
            year = int(day[3]) + (2000 if len(day[3]) == 2 else 0)
            text = f"{year:04d}-{int(day[1]):02d}-{int(day[2]):02d}"
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return None
    if field == "horizon":
        return _MONTHS.sub(lambda short: f"month{short[1].lower()}", text)
    return text


def _stated(label: str, text: str) -> dict[str, str]:
    """The fields that one row of a box states, each with its text."""
    label = label.rstrip(":").strip()
    if label.lower() in _FIELDS:
        return {_FIELDS[label.lower()]: text} if text else {}
    if (detail := _WITH_DETAIL.fullmatch(label)) and text:
        word = detail[1].lower()
        return {_FIELDS[word]: text, _DETAIL[word]: detail[2].strip(" ():")}
    if (company := _COMPANY.fullmatch(label)) and not text:
        return {
            field: value
            for field, value in zip(("ticker", "exchange", "sector"), company.groups(), strict=True)
            if value
        }
    return {}


def read_box(tables: Iterable[Rows], ratings: Iterable[Rating]) -> tuple[BoxReading, list[str]]:
    """The reading, and the fields that the box states and that could not be read.

    The box is the first table of two columns with at least two rows that state a field: a table
    with one of them can be the distribution of ratings. A label can carry the date of the price
    or the horizon of the target, one row can be the company line, and the heading before the
    table is the rating when the box states none and the heading is the name of one. With no
    box every field is None.
    """
    values: dict[str, str | float | None] = dict.fromkeys(_FIELDS.values())
    unread = []
    ratings = tuple(ratings)
    for rows in tables:
        if not all(len(row) == 2 for row in rows):
            continue
        stated: dict[str, str] = {}
        heading, stating = "", 0
        for label, text in rows:
            if label == HEADING:
                heading = text.strip()
                continue
            found = _stated(label.strip(), text.strip())
            stating += bool(found)
            stated.update(found)
        if stating >= 2:
            if "rating_code" not in stated and _value("rating_code", heading, ratings):
                stated["rating_code"] = heading
            for field, text in stated.items():
                values[field] = _value(field, text, ratings)
                if values[field] is None:
                    unread.append(field)
            signs = {
                code
                for field in ("price", "price_target")
                for sign, code in _SIGNS.items()
                if stated.get(field, "").startswith(sign)
            }
            if values["currency"] is None and len(signs) == 1:
                values["currency"] = signs.pop()
            break
    return BoxReading.model_validate(values), unread


def pdf_tables(parsed: ParsedDocument) -> list[Rows]:
    """The tables of the first page. A heading directly before a table of two columns is its
    first row, under the label `HEADING`: a box can print its rating as its heading."""
    tables: list[Rows] = []
    before = None
    for element in parsed.elements:
        if element.page == 1 and element.rows:
            rows: Rows = element.rows
            if before and before.kind == "heading" and all(len(row) == 2 for row in rows):
                rows = ((HEADING, before.text), *rows)
            tables.append(rows)
        before = element
    return tables


class _Tables(HTMLParser):
    """The cells of every table of a page."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: list[list[list[str]]] = []
        self._in_cell = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "table":
            self.tables.append([])
        elif tag == "tr" and self.tables:
            self.tables[-1].append([])
        elif tag in ("td", "th") and self.tables and self.tables[-1]:
            self.tables[-1][-1].append("")
            self._in_cell = True

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th", "tr", "table"):
            self._in_cell = False

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self.tables[-1][-1][-1] += data


def html_tables(path: str, content: bytes) -> list[Rows]:
    """The tables of a saved web page. Of an archive only its HTML part is read."""
    if path.endswith(".mhtml"):
        archive = email.message_from_bytes(content, policy=email.policy.default)
        part = next((p for p in archive.walk() if p.get_content_type() == "text/html"), None)
        text = part.get_content() if part else ""
    else:
        text = content.decode("utf-8", "replace")
    reader = _Tables()
    reader.feed(text)
    reader.close()
    return list(reader.tables)


def differences(pdf: BoxReading, html: BoxReading | None) -> list[str]:
    """The fields that the web page states with another value than the PDF."""
    if html is None:
        return []
    return [
        field
        for field, value in html.model_dump().items()
        if value is not None and value != getattr(pdf, field)
    ]
