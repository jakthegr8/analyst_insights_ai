"""The parser on Azure AI Content Understanding, a service of the Foundry resource.

It sends the PDF to the layout analyser, waits for the result and returns its elements in the
reading order of the service. Rules: docs/specs/15-azure-adapters.md.
"""

from asyncio import sleep
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import replace
from datetime import timedelta
from typing import Any

from app import clock
from app.adapters._azure import AiRest, fault
from contracts.ports import ElementKind, ParsedDocument, ParsedElement, Unavailable

API_VERSION = "2025-11-01"
ANALYSER = "prebuilt-layout"  # layout with no model deployment: no token is billed
WAIT = timedelta(minutes=10)  # the longest wait for one result
POLL_S = 2.0  # the wait between two looks, when the service names none

_SERVICE = "Content Understanding"
_LATE = "Content Understanding gave no result in 10 minutes"
_MAX_PICTURES = 100  # the pictures that one report can give: each is a call, and a paid description
# A figure with no caption and this many paragraphs in it, or fewer, is a logo or a photo. On 16
# real pages (2026-12-26) the logos held 0 to 2 paragraphs, and the charts with no caption 16 or
# more.
_LOGO_PARAGRAPHS = 3
_ROUTE = "/contentunderstanding"
_VERSION = {"api-version": API_VERSION}
_PICTURES = (
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
)  # PNG and JPEG. The service gives JPEG (2026-12-26)

# The role of a paragraph to the kind of its element. A paragraph with no role, or with another
# role, is a paragraph. A page number goes with the page footers: the loader removes both.
_KINDS: dict[str, ElementKind] = {
    "title": "title",
    "sectionHeading": "heading",
    "footnote": "footnote",
    "pageHeader": "page_header",
    "pageFooter": "page_footer",
    "pageNumber": "page_footer",
}
_HEADER_CELLS = ("columnHeader", "stubHead", "description")
_BETWEEN_PARTS = ("page_header", "page_footer", "footnote")


def _refused(status: int) -> Unavailable:
    message = f"Content Understanding answered with the status {status}"
    return fault(_SERVICE, message, status=status)


class ContentUnderstandingParser:
    def __init__(self, ai_url: str) -> None:
        self._rest = AiRest(ai_url)

    async def parse(self, pdf: bytes) -> ParsedDocument:
        stop = clock.now() + WAIT
        try:
            reply = await self._rest.call(
                "POST",
                f"{_ROUTE}/analyzers/{ANALYSER}:analyzeBinary",
                params=_VERSION,
                content=pdf,
                content_type="application/pdf",
                timeout_s=120,
            )
            if reply.status != 202:
                raise _refused(reply.status)
            # The result is read by its identifier, not by the address that the reply names: the
            # token goes to the address of the settings only.
            result = f"{_ROUTE}/analyzerResults/{reply.body['id']}"
            while reply.body["status"] in ("NotStarted", "Running"):
                asked = {name.lower(): value for name, value in reply.headers.items()}
                wait = float(asked.get("retry-after", POLL_S))
                if clock.now() + timedelta(seconds=wait) > stop:
                    raise fault(_SERVICE, _LATE, status="no_result")
                await sleep(wait)
                reply = await self._rest.call("GET", result, params=_VERSION)
                if reply.status != 200:
                    raise _refused(reply.status)
            if (state := reply.body["status"]) != "Succeeded":
                raise fault(_SERVICE, f"Content Understanding ended with {state}", status=state)
            found = reply.body["result"]
            pictures: dict[str, bytes] = {}
            # The picture of a logo would make a passage, with a paid description, on every page.
            # shortcut: a figure after the first `_MAX_PICTURES` has no picture, so no model
            # describes it. Raise the count when a report with more charts is loaded.
            figures = found["contents"][0].get("figures", [])
            charts = [
                figure
                for figure in figures
                if figure.get("caption") or len(figure.get("elements", ())) > _LOGO_PARAGRAPHS
            ][:_MAX_PICTURES]
            for figure in charts:
                if clock.now() > stop:
                    raise fault(_SERVICE, _LATE, status="no_result")
                file = await self._rest.call(
                    "GET", f"{result}/files/figures/{figure['id']}", params=_VERSION
                )
                if file.status == 200 and file.content.startswith(_PICTURES):
                    pictures[figure["id"]] = file.content
            if len(pictures) < len(charts):
                # The report is loaded all the same, so the log is the one place that says it.
                fault(_SERVICE, "A chart has no picture", status="no_picture")
            return document_of(found, pictures)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
            message = "Content Understanding gave a reply of an unknown form"
            raise fault(_SERVICE, message, error=error) from None

    async def aclose(self) -> None:
        await self._rest.aclose()


def document_of(result: Mapping[str, Any], pictures: Mapping[str, bytes]) -> ParsedDocument:
    """The elements of one result of the service. It makes no call.

    `pictures` holds the picture of a figure under the identifier of the figure.
    """
    content = result["contents"][0]  # one PDF and no segmentation: one content
    markdown: str = content.get("markdown", "")
    tables, figures = content.get("tables", []), content.get("figures", [])
    owners = (*tables, *figures)
    named = {name for owner in owners for name in _named(owner)}
    spans = [(_offset(owner), _offset(owner) + owner["span"]["length"]) for owner in owners]

    # The reading order of the service is the order of its Markdown text.
    parts: list[tuple[int, str, Mapping[str, Any]]] = []
    for number, paragraph in enumerate(content.get("paragraphs", [])):
        offset = _offset(paragraph)
        # Text that a table or a figure holds is not a paragraph of its own.
        if f"/paragraphs/{number}" in named or any(start <= offset < end for start, end in spans):
            continue
        parts.append((offset, "paragraph", paragraph))
    parts += [(_offset(table), "table", table) for table in tables]
    parts += [(_offset(figure), "figure", figure) for figure in figures]

    elements: list[ParsedElement] = []

    def add(kind: ElementKind, part: Mapping[str, Any], **fields: Any) -> None:
        # The contract wants pages that never go back.
        page = max(_page(part), elements[-1].page if elements else 1)
        elements.append(ParsedElement(kind, page, 0, **fields))

    for _, what, part in sorted(parts, key=lambda part: part[0]):
        if what == "paragraph":
            kind = _KINDS.get(part.get("role", ""), "paragraph")
            level = _level(markdown, part) if kind == "heading" else None
            add(kind, part, text=part["content"], level=level)
            continue
        caption = (part.get("caption") or {}).get("content", "")
        if what == "figure":
            add("figure", part, text=caption, image=pictures.get(part["id"]))
        else:
            if caption:
                # The loader reads the title of a table from the paragraph before it.
                add("paragraph", part, text=caption)
            rows, header_rows = _rows(part)
            add("table", part, rows=rows, header_rows=header_rows)
        for note in part.get("footnotes", []):
            add("footnote", part, text=note["content"])

    return ParsedDocument(
        page_count=content["endPageNumber"],
        elements=tuple(
            replace(element, order=order) for order, element in enumerate(_whole_tables(elements))
        ),
        parser_name="content_understanding",
        parser_version=f"{API_VERSION} {ANALYSER}",
    )


def _offset(part: Mapping[str, Any]) -> int:
    """Where the element starts in the Markdown text of the result."""
    offset: int = part["span"]["offset"]
    return offset


def _page(part: Mapping[str, Any]) -> int:
    """The page of an element, from its place: `D(page,x1,y1,...)`."""
    source: str = part["source"]
    return int(source[2:].split(",", 1)[0])


def _named(owner: Mapping[str, Any]) -> Iterator[str]:
    """The elements that a table or a figure names: its own and those of its parts."""
    parts = (owner, *owner.get("cells", []), owner.get("caption") or {})
    for part in (*parts, *owner.get("footnotes", [])):
        yield from part.get("elements", [])


def _level(markdown: str, heading: Mapping[str, Any]) -> int | None:
    """The level of a heading. The result gives it only as the `#` signs of its Markdown line."""
    start = markdown.rfind("\n", 0, _offset(heading)) + 1
    signs = markdown[start : start + 7]
    return min(6, len(signs) - len(signs.lstrip("#"))) or None


def _rows(table: Mapping[str, Any]) -> tuple[tuple[tuple[str, ...], ...], int]:
    """The cells as a full grid, and the number of leading header rows.

    A merged cell gives its text once, at its first row and column.
    """
    grid = [[""] * table["columnCount"] for _ in range(table["rowCount"])]
    header: dict[int, bool] = {}
    for cell in table["cells"]:
        row = cell["rowIndex"]
        grid[row][cell["columnIndex"]] = cell.get("content", "")
        for spanned in range(row, row + cell.get("rowSpan", 1)):  # a cell over two rows is in both
            header[spanned] = header.get(spanned, True) and cell.get("kind") in _HEADER_CELLS
    header_rows = next((row for row in range(len(grid)) if not header.get(row)), len(grid))
    return tuple(tuple(row) for row in grid), header_rows


def _whole_tables(elements: Iterable[ParsedElement]) -> list[ParsedElement]:
    """A table that the service gives in parts over page breaks, as one table.

    A part goes on the table before it when it starts on the next page, has as many columns, and
    only page headers, page footers and footnotes lie between the two. The table stays at the
    place of its first part. Header rows that a part repeats are dropped.
    """
    kept: list[ParsedElement] = []
    first = page = -1  # the place of a table that may go on, and the page of its last part
    for element in elements:
        table = kept[first].rows if first >= 0 else None
        if element.rows is None:
            if element.kind not in _BETWEEN_PARTS:
                first = -1
            kept.append(element)
        elif (
            table
            and element.rows
            and element.page == page + 1
            and len(element.rows[0]) == len(table[0])
        ):
            head = table[: kept[first].header_rows]
            more = element.rows[len(head) :] if element.rows[: len(head)] == head else element.rows
            kept[first] = replace(kept[first], rows=table + more)
            page = element.page
        else:
            first, page = len(kept), element.page
            kept.append(element)
    return kept
