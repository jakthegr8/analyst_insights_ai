"""The page of a results release as the elements that the parser gives for a PDF.

A release is HTML that a publishing tool wrote: a table spreads one figure over the cells `$`,
`1,204` and `)`, and names its columns in several rows. This module joins both, so the checks of
`app/loading/results.py` read a release as they read a report. Rules: docs/specs/18-releases.md.
"""

import re
from html.parser import HTMLParser

from contracts.ports import ParsedDocument, ParsedElement

_BLOCKS = frozenset("p div h1 h2 h3 h4 h5 h6 li br tr table hr title description text".split())
_HIDDEN = frozenset(("style", "script", "title"))
_BREAK = re.compile(r"(?i)(?:page-)?break-(?:before|after)\s*:\s*(?:always|page)")
_MAX_SPAN = 100
_OPENS = re.compile(r"(?:[A-Z]{0,2}\$|€|\(|\$\s?\()")  # a cell that the next one completes
_CLOSES = re.compile(r"[)%]+(?:\s*%)?|\)\s*%|pts?|bps")  # one that completes the cell before
_SPACED = re.compile(r"[$(\s]*\d{1,3}(?: \d{3})+(?:\.\d+)?\)?")  # `1 476`
_FIGURE = re.compile(
    r"[\s$€£C(\-–—]*[\d.,]*\d[\d.,]*\s*[)%xX]*\s*(?:%|pts?|bps|\)|\([0-9a-z]\))*"
    r"|[$\s]*[—–-]+\s*%?|nm|n/m|N/A|\*"
)
_YEAR = re.compile(r"(?:19|20)\d\d(?:\s*\(\w\))?")

_Cell = tuple[int, int, str]  # its first column, the column after its last one, its text


def _clean(text: str) -> str:
    return " ".join(re.sub("[\u200b-\u200d]", "", text).split())


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.page = 1
        self.elements: list[ParsedElement] = []
        self._text: list[str] = []
        self._rows: list[list[tuple[int, list[str]]]] = []  # the width and the text of a cell
        self._depth = 0  # of tables: a table inside a cell is text of the cell
        self._hidden = 0

    def _add(self, text: str = "", rows: tuple[tuple[str, ...], ...] | None = None) -> None:
        self.elements.append(
            ParsedElement(
                kind="paragraph" if rows is None else "table",
                page=self.page,
                order=len(self.elements),
                text=text,
                rows=rows,
            )
        )

    def flush(self) -> None:
        text = _clean("".join(self._text))
        self._text.clear()
        if text:
            self._add(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag in _HIDDEN:
            self._hidden += 1
        if tag == "table":
            self._depth += 1
            if self._depth == 1:
                self.flush()
                self._rows = []
        elif self._depth == 1 and tag == "tr":
            self._rows.append([])
        elif self._depth == 1 and tag in ("td", "th") and self._rows:
            span = values.get("colspan") or ""
            width = int(span) if re.fullmatch(r"[0-9]{1,4}", span) else 1
            self._rows[-1].append((min(max(width, 1), _MAX_SPAN), []))
        elif tag in _BLOCKS:
            if not self._depth:
                self.flush()
            elif self._rows and self._rows[-1]:
                self._rows[-1][-1][1].append(" ")
        if not self._depth and _BREAK.search(values.get("style") or ""):
            self.flush()
            self.page += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in _HIDDEN:
            self._hidden = max(0, self._hidden - 1)
        if tag == "table" and self._depth:
            self._depth -= 1
            if not self._depth and (rows := _table(self._rows)):
                self._add(rows=rows)
        elif not self._depth and tag in _BLOCKS:
            self.flush()

    def handle_data(self, data: str) -> None:
        if self._hidden:
            return
        if not self._depth:
            self._text.append(data)
        elif self._rows and self._rows[-1]:
            self._rows[-1][-1][1].append(data)


def _cells(row: list[tuple[int, list[str]]]) -> list[_Cell]:
    """The cells that hold a text. `$`, `1,204` and `)` become one cell."""
    cells: list[_Cell] = []
    at = 0
    for width, parts in row:
        start, at = at, at + width
        text = _clean("".join(parts))
        if not text:
            continue
        if _SPACED.fullmatch(text):
            text = re.sub(r"(?<=\d) (?=\d{3})", ",", text)
        if cells and (_CLOSES.fullmatch(text) or _OPENS.fullmatch(cells[-1][2])):
            cells[-1] = (cells[-1][0], at, cells[-1][2] + text)
        else:
            cells.append((start, at, text))
    return cells


def _is_figure(cell: _Cell) -> bool:
    return bool(_FIGURE.fullmatch(cell[2])) and not _YEAR.fullmatch(cell[2])


def _table(source: list[list[tuple[int, list[str]]]]) -> tuple[tuple[str, ...], ...]:
    """The rows on one grid: the label, then one cell for each column of figures."""
    rows = [cells for row in source if (cells := _cells(row))]
    figures = sorted((a, b) for row in rows for a, b, text in row[1:] if _is_figure((a, b, text)))
    if not figures:
        return tuple(tuple(text for _, _, text in row) for row in rows)
    columns: list[tuple[int, int]] = []
    for a, b in figures:
        if columns and a < columns[-1][1]:
            columns[-1] = (columns[-1][0], max(b, columns[-1][1]))
        else:
            columns.append((a, b))

    def laid_out(row: list[_Cell], *, heading: bool) -> list[str]:
        cells = [""] * (len(columns) + 1)
        for a, b, text in row:
            over = [no for no, (start, end) in enumerate(columns, 1) if a < end and b > start]
            if heading and a == 0 and b >= columns[-1][1]:
                over = [0]  # the title of the table
            elif a < columns[0][0] and not (heading and over):
                over = [0]
            elif not over:
                over = [min(range(1, len(cells)), key=lambda no: abs(columns[no - 1][0] - a))]
            # `Three months ended June 30` stands over two years: each column gets it.
            for no in over if heading else over[:1]:
                cells[no] = _clean(f"{cells[no]} {text}")
        return cells

    done: list[tuple[str, ...]] = []
    heading: list[str] | None = None
    for row in rows:
        # A lone text at the left is the label of the rows under it, such as `Current assets:`.
        names = len(row) > 1 or row[0][0] >= columns[0][0]
        if names and not any(map(_is_figure, row[1:])):
            line = laid_out(row, heading=True)
            if heading:
                line = [_clean(f"{a} {b}") for a, b in zip(heading, line, strict=True)]
            heading = line
            continue
        if heading:
            done.append(tuple(heading))
            heading = None
        done.append(tuple(laid_out(row, heading=False)))
    if heading:
        done.append(tuple(heading))
    return tuple(done)


def read_page(html: str) -> ParsedDocument:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    reader.flush()
    return ParsedDocument(
        page_count=reader.page,
        elements=tuple(reader.elements),
        parser_name="release",
        parser_version="1",
    )
