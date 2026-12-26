"""The parser on Content Understanding (docs/specs/15-azure-adapters.md). No test calls a service.

`data/content_understanding_reply.json` is a reply in the documented form, with invented content.
"""

import json
from pathlib import Path
from typing import Any, get_args

import pytest
from azure.core.exceptions import ClientAuthenticationError

from app.adapters import azure_parser
from app.adapters._azure import Reply, unavailable
from app.adapters.azure_parser import ContentUnderstandingParser, document_of
from contracts.ports import ElementKind, ParsedDocument, ParsedElement, Unavailable

DATA = Path(__file__).parent / "data"
REPLY = json.loads((DATA / "content_understanding_reply.json").read_text(encoding="utf-8"))
PNG = b"\x89PNG\r\n\x1a\n a sample picture"
JPEG = b"\xff\xd8\xff a sample picture"
RESULT = "/contentunderstanding/analyzerResults/op-1"
ACCEPTED = Reply(202, {"Retry-After": "3"}, {"id": "op-1", "status": "NotStarted"}, b"")
RUNNING = Reply(200, {}, {"id": "op-1", "status": "Running"}, b"")
DONE = Reply(200, {}, REPLY, b"")
PICTURE = Reply(200, {"Content-Type": "image/png"}, None, PNG)

HEAD = ["Month", "Grain"]


def result(*parts: Any) -> dict[str, Any]:
    """A result of `(page, text)`, `(page, text, role)` and `(page, rows)`, in reading order.

    The first row of a table is its header row. A cell names no paragraph: the paragraph of a
    cell is known only by its place inside the table.
    """
    markdown = ""
    paragraphs: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    for page, part, *role in parts:
        source = f"D({page},1.0,1.0,7.5,1.0,7.5,1.2,1.0,1.2)"
        start = len(markdown)
        texts = [part] if isinstance(part, str) else [cell for row in part for cell in row]
        for text in texts:
            span = {"offset": len(markdown), "length": len(text)}
            paragraphs.append({"content": text, "source": source, "span": span})
            markdown += f"{text} "
        if isinstance(part, str):
            paragraphs[-1] |= {"role": role[0]} if role else {}
            continue
        cells = [
            {
                "kind": "content" if row else "columnHeader",
                "rowIndex": row,
                "columnIndex": column,
                "content": text,
            }
            for row, held in enumerate(part)
            for column, text in enumerate(held)
        ]
        span = {"offset": start, "length": len(markdown) - start}
        tables.append(
            {
                "rowCount": len(part),
                "columnCount": len(part[0]),
                "cells": cells,
                "source": source,
                "span": span,
            }
        )
    content = {"markdown": markdown, "endPageNumber": parts[-1][0], "paragraphs": paragraphs}
    return {"contents": [{**content, "tables": tables}]}


@pytest.fixture
def parser() -> ContentUnderstandingParser:
    return ContentUnderstandingParser("https://resource.example")


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch, clock: Any) -> list[float]:
    """No test waits: a wait of the parser is kept here, and it moves the clock of the test.

    `clock` is the fixed clock of tests/conftest.py.
    """
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        clock.advance(seconds=seconds)

    monkeypatch.setattr(azure_parser, "sleep", sleep)
    return slept


def serve(
    monkeypatch: pytest.MonkeyPatch, parser: ContentUnderstandingParser, *replies: Any
) -> list[tuple[str, str, dict[str, Any]]]:
    """The service gives these replies in turn, and the last one again. Returns the calls."""
    calls: list[tuple[str, str, dict[str, Any]]] = []
    left = list(replies)

    async def call(method: str, path: str, **options: Any) -> Reply:
        calls.append((method, path, options))
        reply = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(reply, Exception):
            raise reply
        assert isinstance(reply, Reply)
        return reply

    monkeypatch.setattr(parser._rest, "call", call)
    return calls


def sample() -> ParsedDocument:
    return document_of(REPLY["result"], {"1.1": PNG})


def test_a_report_of_12_pages() -> None:
    """Scenario: A report of 12 pages. The checks are those of tests/ports/test_parser.py."""
    parsed = sample()
    assert parsed.page_count == 12 and parsed.elements[0].page == 1
    assert parsed.parser_name == "content_understanding"
    assert parsed.parser_version == "2025-11-01 prebuilt-layout"
    assert [element.order for element in parsed.elements] == list(range(len(parsed.elements)))
    pages = [element.page for element in parsed.elements]
    assert pages == sorted(pages) and pages[-1] == 12
    for element in parsed.elements:
        assert element.kind in get_args(ElementKind)
        assert (element.rows is not None) == (element.kind == "table")
        assert element.rows is None or element.text == ""


def test_the_elements_are_in_the_reading_order_of_the_service() -> None:
    elements = sample().elements
    first_page = [(e.kind, e.level, e.text) for e in elements if e.page == 1]
    assert first_page == [
        ("page_header", None, "Sample Research | Company report | 2025-08-07"),
        ("title", None, "ZZRL: Notes from the investor day"),
        ("paragraph", None, "Analyst A"),
        ("heading", 2, "Key points"),
        (
            "paragraph",
            None,
            "The network of Sample Rail Co. (ZZRL) can carry 10% more carloads with no new track.",
        ),
        ("heading", 2, "Traffic"),
        ("heading", 3, "Weekly carloads"),
        ("paragraph", None, "Weekly carloads have risen since March 2025."),
        ("figure", None, "Figure 1: Weekly carloads of Sample Rail Co., 2023 to 2025"),
        ("footnote", None, "Source: Sample Rail Co."),
        ("footnote", None, "1 A carload is one loaded wagon."),
        ("page_footer", None, "RPT000900 | Page 1 of 12"),
        ("page_footer", None, "1"),  # a page number goes with the page footers
    ]
    # The words inside the figure and the cells of the tables are not paragraphs.
    texts = {element.text for element in elements}
    assert not texts & {"Carloads (thousands)", "2023 2024 2025", "Month", "210", "Hold"}
    (figure,) = (element for element in elements if element.kind == "figure")
    assert figure.image == PNG
    assert document_of(REPLY["result"], {}).elements[figure.order].image is None


def test_a_table_over_a_page_break_is_one_table() -> None:
    elements = sample().elements
    whole, small = (element for element in elements if element.kind == "table")
    # A merged cell gives its text once. The header rows of the second part are dropped.
    assert whole.rows == (
        ("Month", "Carloads (thousands)", ""),
        ("", "Grain", "Coal"),
        ("2025-01", "210", "240"),
        ("2025-02", "214", "236"),
        ("2025-03", "221", "231"),
        ("2025-04", "225", ""),
    )
    assert (whole.page, whole.header_rows) == (2, 2)
    # The loader reads the title of a table from the paragraph before it.
    title = elements[whole.order - 1]
    assert (title.kind, title.text) == ("paragraph", "Table 1: Monthly carloads by type of freight")
    assert elements[whole.order + 1].text == "The numbers of 2025 are not final."
    # A paragraph lies before the next table of page 3: it is a table of its own.
    assert small.rows == (("Rating", "Hold"), ("Price target", "$34.00"))
    assert (small.page, small.header_rows) == (3, 0)


def test_a_table_in_three_parts() -> None:
    parsed = document_of(
        result(
            (1, [HEAD, ["2025-01", "210"]]),
            (1, "Page 1 of 3", "pageFooter"),
            (2, "Sample Research", "pageHeader"),
            (2, [HEAD, ["2025-02", "214"]]),
            (2, "A note on the table.", "footnote"),
            (2, "2", "pageNumber"),
            (3, [["2025-03", "221"]]),  # no header row is repeated: every row is kept
        ),
        {},
    )
    kinds = [element.kind for element in parsed.elements]
    assert kinds == ["table", "page_footer", "page_header", "footnote", "page_footer"]
    table = parsed.elements[0]
    assert table.rows == (
        ("Month", "Grain"),
        ("2025-01", "210"),
        ("2025-02", "214"),
        ("2025-03", "221"),
    )
    assert (table.page, table.header_rows) == (1, 1)
    assert [element.order for element in parsed.elements] == [0, 1, 2, 3, 4]


@pytest.mark.parametrize(
    "after",
    [
        [(2, [["Month", "Grain", "Coal"], ["2025-02", "214", "236"]])],  # another column count
        [(2, "Coal volumes fell."), (2, [HEAD, ["2025-02", "214"]])],  # a paragraph between
        [(1, [HEAD, ["2025-02", "214"]])],  # no page break
        [(3, [HEAD, ["2025-02", "214"]])],  # not the next page
    ],
    ids=["columns", "paragraph", "same page", "later page"],
)
def test_tables_that_are_not_parts_of_one_table_stay_apart(after: list[Any]) -> None:
    parsed = document_of(result((1, "Volumes rose."), (1, [HEAD, ["2025-01", "210"]]), *after), {})
    tables = [element for element in parsed.elements if element.kind == "table"]
    assert len(tables) == 2 and tables[0].rows == (("Month", "Grain"), ("2025-01", "210"))
    # A cell that names no paragraph is still no paragraph: it lies inside the table.
    texts = [element.text for element in parsed.elements if element.kind == "paragraph"]
    assert texts in (["Volumes rose."], ["Volumes rose.", "Coal volumes fell."])


def test_a_header_cell_over_two_rows_makes_two_header_rows() -> None:
    table = {
        "rowCount": 3,
        "columnCount": 2,
        "cells": [
            {"rowIndex": 0, "columnIndex": 0, "rowSpan": 2, "kind": "columnHeader", "content": "A"},
            {"rowIndex": 0, "columnIndex": 1, "rowSpan": 2, "kind": "columnHeader", "content": "B"},
            {"rowIndex": 2, "columnIndex": 0, "content": "2025-01"},
            {"rowIndex": 2, "columnIndex": 1, "content": "210"},
        ],
    }
    rows, header_rows = azure_parser._rows(table)
    assert header_rows == 2 and rows[2] == ("2025-01", "210")


def test_a_table_with_no_row_stays_an_element_of_its_own() -> None:
    first = ParsedElement(kind="table", page=1, order=0, rows=(("Month", "Grain"),), header_rows=1)
    empty = ParsedElement(kind="table", page=2, order=1, rows=())
    assert azure_parser._whole_tables([first, empty]) == [first, empty]


def test_a_page_never_goes_back() -> None:
    parsed = document_of(result((2, "A sentence."), (1, "Another sentence.")), {})
    assert [element.page for element in parsed.elements] == [2, 2]


@pytest.mark.parametrize(
    ("file", "image"),
    [
        (PICTURE, PNG),
        (Reply(200, {"Content-Type": "image/jpeg"}, None, JPEG), JPEG),
        (Reply(200, {"Content-Type": "image/gif"}, None, b"GIF89a a picture"), None),
        (Reply(404, {}, {"error": {"code": "NotFound"}}, b"{}"), None),
    ],
    ids=["png", "jpeg", "another type", "no file"],
)
async def test_the_parser_waits_as_the_service_asks(
    monkeypatch: pytest.MonkeyPatch,
    parser: ContentUnderstandingParser,
    waits: list[float],
    log_lines: list[dict[str, Any]],
    file: Reply,
    image: bytes | None,
) -> None:
    calls = serve(monkeypatch, parser, ACCEPTED, RUNNING, DONE, file)
    parsed = await parser.parse(b"%PDF-1.7 a sample")
    assert waits == [3.0, 2.0]  # the wait that the service names, and 2 seconds when it names none
    version = {"api-version": "2025-11-01"}
    assert calls[0] == (
        "POST",
        "/contentunderstanding/analyzers/prebuilt-layout:analyzeBinary",
        {
            "params": version,
            "content": b"%PDF-1.7 a sample",
            "content_type": "application/pdf",
            "timeout_s": 120,
        },
    )
    assert calls[1:] == [
        ("GET", RESULT, {"params": version}),
        ("GET", RESULT, {"params": version}),
        ("GET", f"{RESULT}/files/figures/1.1", {"params": version}),
    ]
    assert parsed.page_count == 12
    assert [e.image for e in parsed.elements if e.kind == "figure"] == [image]
    # A chart that lost its picture leaves a line: a report is loaded without it.
    faults = [line["status"] for line in log_lines if line["event"] == "service_fault"]
    assert faults == ([] if image else ["no_picture"])
    await parser.aclose()


async def test_a_logo_gets_no_picture(
    monkeypatch: pytest.MonkeyPatch,
    parser: ContentUnderstandingParser,
    waits: list[float],
    log_lines: list[dict[str, Any]],
) -> None:
    """A figure with no caption and few words: the logo in the corner of each page."""
    (chart,) = REPLY["result"]["contents"][0]["figures"]
    logo = {"id": "1.2", "source": chart["source"], "span": {"offset": 0, "length": 1}}
    name = {**logo, "id": "1.3", "elements": ["/paragraphs/8"] * 3}  # a logo with words in it
    bare = {**logo, "id": "1.4", "elements": ["/paragraphs/8"] * 4}  # a chart with no caption
    content = {**REPLY["result"]["contents"][0], "figures": [logo, chart, name, bare]}
    result = {**REPLY["result"], "contents": [content]}
    done = Reply(200, {}, {"id": "op-1", "status": "Succeeded", "result": result}, b"")
    calls = serve(monkeypatch, parser, ACCEPTED, done, Reply(200, {}, None, JPEG))
    await parser.parse(b"%PDF-1.7 a sample")
    fetched = [path.rpartition("/")[2] for _, path, _ in calls if "/files/figures/" in path]
    assert fetched == ["1.1", "1.4"] and not log_lines


async def test_the_service_does_not_finish(
    monkeypatch: pytest.MonkeyPatch, parser: ContentUnderstandingParser, waits: list[float]
) -> None:
    """Scenario: The service does not finish."""
    serve(monkeypatch, parser, ACCEPTED, RUNNING)
    with pytest.raises(Unavailable, match="10 minutes"):
        await parser.parse(b"%PDF-1.7 a sample")
    assert 590 < sum(waits) <= 600


async def test_the_pictures_stay_inside_the_10_minutes(
    monkeypatch: pytest.MonkeyPatch, parser: ContentUnderstandingParser, clock: Any
) -> None:
    """A report with very many pictures cannot hold a load past the limit of the parse."""
    (figure,) = REPLY["result"]["contents"][0]["figures"]
    figures = [{**figure, "id": f"1.{n}"} for n in range(azure_parser._MAX_PICTURES + 5)]
    content = {**REPLY["result"]["contents"][0], "figures": figures}
    result = {**REPLY["result"], "contents": [content]}
    done = Reply(200, {}, {"id": "op-1", "status": "Succeeded", "result": result}, b"")
    calls = serve(monkeypatch, parser, ACCEPTED, done, Reply(200, {}, None, PNG))
    await parser.parse(b"%PDF-1.7 a sample")
    assert sum("/files/figures/" in path for _, path, _ in calls) == azure_parser._MAX_PICTURES

    slow = Reply(200, {}, None, PNG)

    async def call(method: str, path: str, **options: Any) -> Reply:
        if "/files/figures/" in path:
            clock.advance(seconds=400)  # each picture takes long
            return slow
        return ACCEPTED if method == "POST" else done

    monkeypatch.setattr(parser._rest, "call", call)
    with pytest.raises(Unavailable, match="10 minutes"):
        await parser.parse(b"%PDF-1.7 a sample")


@pytest.mark.parametrize(
    "replies",
    [
        [Unavailable("The AI resource answered with the status 503")],
        [Reply(400, {}, {"error": {"code": "InvalidRequest"}}, b"{}")],
        [Reply(202, {}, None, b"")],
        [ACCEPTED, Reply(404, {}, None, b"")],
        [ACCEPTED, Reply(200, {}, {"id": "op-1", "status": "Failed", "error": {}}, b"")],
        [ACCEPTED, Reply(200, {}, {"id": "op-1", "status": "Succeeded", "result": {}}, b"")],
        [
            ACCEPTED,
            Reply(
                200, {}, {"id": "op-1", "status": "Succeeded", "result": {"contents": ["x"]}}, b""
            ),
        ],
    ],
    ids=["status 503", "status 400", "no body", "no result", "failed", "unknown form", "a text"],
)
async def test_a_service_fault_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    parser: ContentUnderstandingParser,
    waits: list[float],
    replies: list[Any],
) -> None:
    """Scenario: A service fault."""
    serve(monkeypatch, parser, *replies)
    with pytest.raises(Unavailable):
        await parser.parse(b"%PDF-1.7 a sample")


async def test_a_laptop_with_no_azure_sign_in(
    monkeypatch: pytest.MonkeyPatch, parser: ContentUnderstandingParser
) -> None:
    """Scenario: A laptop with no Azure sign-in."""
    fault = ClientAuthenticationError("tenant 1234 said no: token abc")
    serve(monkeypatch, parser, unavailable("The AI resource", fault))
    with pytest.raises(Unavailable) as raised:
        await parser.parse(b"%PDF-1.7 a sample")
    message = str(raised.value)
    assert "sign-in" in message and "1234" not in message and "abc" not in message
