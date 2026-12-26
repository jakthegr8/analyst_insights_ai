"""The audit of the live reports (app/cli/audit.py): each check finds the fault that it is for."""

import asyncio
import dataclasses
import json
from collections import Counter
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfWriter

from app.cli import audit as tool
from app.cli.recall import Stopped
from app.loading.runs import claim_run
from contracts.ports import ParsedDocument
from tests.loading.conftest import World, document, element

REPORT = "RPT000123"


async def checks(sample: int = 0) -> Counter[str]:
    found, _ = await tool.audit(sample)
    return Counter(one["check"] for one in found if one["check"] in tool.CHECKS)


async def change_file(world: World, change: Callable[[dict[str, Any]], None]) -> None:
    file = await world.passage_file(REPORT)
    change(file)
    content = json.dumps(file).encode()
    await world.files.put("passages", f"{REPORT}/v1.json", content, overwrite=True)


@pytest.fixture
async def one(world: World) -> World:
    await world.only(REPORT)
    await world.run()
    return world


async def test_a_good_store_has_no_finding(world: World) -> None:
    await world.run()
    # The fake parser gives no picture for the chart of one sample report.
    assert await checks(sample=500) == {"no_picture": 1}


async def test_the_audit_writes_nothing(one: World) -> None:
    before = dict(one.files._files)
    one.forget_calls()
    await checks(sample=5)
    assert one.files._files == before
    assert {name for name, _ in one.search.calls} == {"count", "query"}
    assert not one.parser.calls


async def test_a_passage_is_missing_in_the_index(one: World) -> None:
    one.search._passages.popitem()
    assert await checks() == {"count": 1}


async def test_a_passage_of_no_live_report(one: World) -> None:
    passage = next(iter(one.search._passages.values()))
    one.search._passages["OLD_v1_0001"] = {**passage, "document_id": "OLD"}
    assert await checks() == {"count": 1}


async def test_a_passage_file_that_is_gone(one: World) -> None:
    del one.files._files["passages", f"{REPORT}/v1.json"]
    assert await checks() == {"count": 1}


@pytest.mark.parametrize("vector", [None, [1.0], [0.0] * 1024, [0.5] * 1024, [float("nan")] * 1024])
async def test_a_vector_that_no_model_gives(one: World, vector: list[float] | None) -> None:
    await change_file(one, lambda f: f["passages"][0]["index_doc"].update(vector=vector))
    assert await checks() == {"vector": 1}


async def test_two_vectors_that_changed_places(one: World) -> None:
    first, second = list(one.search._passages.values())[1:3]
    first["vector"], second["vector"] = second["vector"], first["vector"]
    assert await checks(sample=500) == {"lookup": 2}


async def test_a_passage_that_lost_a_sentence(one: World) -> None:
    def cut(file: dict[str, Any]) -> None:
        passage = next(e["index_doc"] for e in file["passages"] if e["section_path"] == ["Risks"])
        sentence = passage["answer_text"].partition(". ")[0]
        for name in ("text", "answer_text"):
            passage[name] = passage[name].replace(sentence, "")

    await change_file(one, cut)
    assert await checks() == {"lost_text": 1, "old_split": 1}


def entry(text: str, *path: str) -> dict[str, Any]:
    doc = {"passage_id": f"p{len(text)}", "title": "Rails", "text": "", "answer_text": text}
    return {"section_path": list(path), "index_doc": doc}


def lost(parsed: ParsedDocument, *entries: dict[str, Any], stored: str = "") -> list[str]:
    return [one["check"] for one in tool.lost_text(REPORT, parsed, entries, [stored], {"A. Lee"})]


def test_a_heading_is_missing_in_a_passage() -> None:
    parsed = document(
        [
            element("title", "Rails"),
            element("paragraph", "A. Lee"),
            element("heading", "First Rail", level=1),
            element("heading", "Risks", level=2),
            element("paragraph", "Volumes can fall."),
        ]
    )
    assert lost(parsed, entry("Volumes can fall.", "First Rail", "Risks")) == []
    assert lost(parsed, entry("Volumes can fall.", "Risks")) == ["lost_heading"]
    assert lost(parsed, stored="Risks\nVolumes can fall.") == []
    assert lost(parsed) == ["lost_text"]


@pytest.mark.parametrize("marked", [0, 1])
def test_a_later_part_of_a_table_that_lost_its_columns(marked: int) -> None:
    rows = (("USD", "2025", "2026"), ("Revenue", "10.0", "11.5"), ("Costs", "7.5", "8.0"))
    parsed = document([element("table", rows=rows, header_rows=marked)])
    top = "USD | 2025 | 2026"
    first = entry(f"{top}\nRevenue | 10.0 | 11.5")
    assert lost(parsed, first, entry(f"{top}\nCosts | 7.5 | 8.0")) == []
    assert lost(parsed, first, entry("Costs | 7.5 | 8.0")) == ["lost_heading"]


def test_a_page_that_the_parser_did_not_read() -> None:
    words = [f"word{number}" for number in range(30)]
    parsed = document([element("paragraph", " ".join(words[:20]), page=1)], pages=3)

    def found(*pages: list[str] | None) -> list[tuple[str, int]]:
        return [(one["check"], one["page"]) for one in tool.lost_pages(REPORT, parsed, pages)]

    assert found(words) == [("lost_page", 1)]
    assert found(words[:25]) == []  # 80% of the words are there
    assert found(words[:20], words[:20]) == []  # a table over a page break
    assert found(words[:20], [], words[20:25]) == []  # too few words to tell
    assert found(None) == [("unchecked", 1)]


def test_the_words_of_a_pdf(fixtures_dir: Path) -> None:
    pages = tool.pdf_pages((fixtures_dir / f"store/raw/reports/{REPORT}.pdf").read_bytes())
    assert pages and any(pages)
    blank = PdfWriter()
    blank.add_blank_page(100, 100)
    data = BytesIO()
    blank.write(data)
    assert tool.pdf_pages(data.getvalue()) == [[]]


async def test_a_load_is_open(one: World) -> None:
    await claim_run("load")
    with pytest.raises(Stopped):
        await tool.audit(0)


def test_the_tool(
    world: World,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    asyncio.run(world.run())
    adapters = {**world.ports.adapters, "search": "azure"}  # the index is filled already
    monkeypatch.setattr(
        tool, "build_ports", lambda: dataclasses.replace(world.ports, adapters=adapters)
    )
    monkeypatch.setattr(tool, "configure", lambda: None)
    world.search._passages.popitem()
    out = tmp_path / "found.jsonl"
    assert tool.main(["--out", str(out)]) == 1
    shown = capsys.readouterr().out
    assert "count: 1 in 1 reports" in shown and "vector: ok" in shown
    assert "RPT0" not in shown and "Sample" not in shown
    assert "count" in {json.loads(line)["check"] for line in out.read_text().splitlines()}

    assert tool.main(["--out", str(out)]) == 1
    assert "earlier output" in capsys.readouterr().err
    assert tool.main(["--out", "found.jsonl"]) == 1
    assert "outside the repository" in capsys.readouterr().err
