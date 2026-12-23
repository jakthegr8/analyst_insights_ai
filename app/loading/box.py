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
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return None
    return text


def read_box(tables: Iterable[Rows], ratings: Iterable[Rating]) -> tuple[BoxReading, list[str]]:
    """The reading, and the fields that the box states and that could not be read.

    The box is the first table of two columns with at least two of the labels: a table with one
    of them can be the distribution of ratings. With no box every field is None.
    """
    values: dict[str, str | float | None] = dict.fromkeys(_FIELDS.values())
    unread = []
    for rows in tables:
        if not all(len(row) == 2 for row in rows):
            continue
        stated = {
            _FIELDS[label.strip().lower()]: text.strip()
            for label, text in rows
            if label.strip().lower() in _FIELDS and text.strip()
        }
        if len(stated) >= 2:
            for field, text in stated.items():
                values[field] = _value(field, text, ratings)
                if values[field] is None:
                    unread.append(field)
            break
    return BoxReading.model_validate(values), unread


def pdf_tables(parsed: ParsedDocument) -> list[Rows]:
    """The tables of the first page."""
    return [element.rows for element in parsed.elements if element.page == 1 and element.rows]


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
