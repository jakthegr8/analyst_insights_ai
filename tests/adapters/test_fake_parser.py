import pytest

from app.adapters.fake_parser import FakeParser
from app.ports import Ports
from contracts.ports import FileStore, Unavailable


async def test_a_pdf_with_no_stored_elements_is_unavailable(ports: Ports) -> None:
    with pytest.raises(Unavailable):
        await ports.parser.parse(b"%PDF-1.7 not a sample report")


async def test_the_parser_reads_a_report_of_the_fixture_store(
    ports: Ports, fixture_store: FileStore
) -> None:
    assert isinstance(ports.parser, FakeParser)
    reports = [i.path for i in await fixture_store.list("raw", "reports/") if i.path[-4:] == ".pdf"]
    assert len(reports) == 10
    assert await fixture_store.stat("facts", "ref/rating_scale.json")
    parsed = await ports.parser.parse(await fixture_store.get("raw", "reports/RPT000123.pdf"))
    assert parsed.page_count == 5
