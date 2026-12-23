"""What every parser does (docs/specs/02-interfaces-and-fakes.md)."""

from pathlib import Path
from typing import get_args

import pytest

from contracts.ports import ElementKind, Parser

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
REPORTS = sorted((FIXTURES / "store" / "raw" / "reports").glob("*.pdf"))


@pytest.mark.parametrize("report", REPORTS, ids=lambda report: report.stem)
async def test_a_sample_report_is_parsed(parser: Parser, report: Path) -> None:
    """Scenario: A sample report is parsed."""
    parsed = await parser.parse(report.read_bytes())
    assert parsed.parser_name and parsed.parser_version
    assert [element.order for element in parsed.elements] == list(range(len(parsed.elements)))
    pages = [element.page for element in parsed.elements]
    assert pages == sorted(pages)
    assert pages[0] == 1 and pages[-1] == parsed.page_count
    for element in parsed.elements:
        assert element.kind in get_args(ElementKind)
        assert (element.rows is not None) == (element.kind == "table")
        if element.rows is not None:
            assert element.text == ""
            assert 0 <= element.header_rows <= len(element.rows)
            assert all(isinstance(row, tuple) for row in element.rows)


async def test_a_table_over_a_page_break_is_whole(parser: Parser) -> None:
    # RPT000125 holds a table over the cap: ten years of months.
    report = FIXTURES / "store" / "raw" / "reports" / "RPT000125.pdf"
    parsed = await parser.parse(report.read_bytes())
    longest = max(len(element.rows or ()) for element in parsed.elements)
    assert longest >= 120
