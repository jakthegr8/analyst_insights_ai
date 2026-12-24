"""What a report is made of, its checks before the parse, and its box.

docs/specs/01-input.md, docs/specs/04-loading.md and docs/specs/14-economics-and-ficc.md.
"""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from app.loading.box import HEADING, html_tables, pdf_tables, read_box
from app.models.input import Rating
from app.settings import settings
from tests.contract.schemas import check
from tests.loading.conftest import World, document, element


def rating(fixtures_dir: Path, order: int) -> dict[str, Any]:
    path = fixtures_dir / "store" / "facts" / "ref" / "rating_scale.json"
    found: dict[str, Any] = next(r for r in json.loads(path.read_text()) if r["order"] == order)
    return found


async def test_a_report_with_all_three_inputs(world: World) -> None:
    await world.run()
    (row,) = await world.catalogue("RPT000123")
    check("loading", "catalog_document", row)
    assert row["published_at"] == "2025-09-25T11:30:00Z" and row["report_date"] == "2025-09-25"
    assert (row["doc_kind"], row["research_area"]) == ("Company report", "equity")
    assert (row["sector"], row["region"]) == ("Transportation", "Region A")
    assert (row["tickers"], row["company_keys"]) == (["zzrl"], ["ZZRL:XZZA"])
    assert row["author_ids"] == ["an_01"] and row["has_html"]
    (box,) = await world.boxes("RPT000123")
    assert box["pdf_reading"] == box["html_reading"] == box["box"]


async def test_a_reason_and_an_industry_in_the_publishing_record(world: World) -> None:
    await world.run()
    (row,) = await world.catalogue("RPT000501")
    check("loading", "catalog_document", row)
    assert (row["report_reason"], row["industry"]) == ("Industry update", "Freight")
    # The record of this report states a reason and no industry.
    (row,) = await world.catalogue("RPT000123")
    assert (row["report_reason"], row["industry"]) == ("Earnings update", None)
    # No publishing record: neither is read from the PDF.
    (row,) = await world.catalogue("RPT000401")
    assert (row["report_reason"], row["industry"]) == (None, None)
    # Neither reaches a passage: the index is the same as before.
    passages = await world.passages("RPT000501")
    assert passages and not any({"report_reason", "industry"} & set(p) for p in passages)


async def test_a_report_with_a_pdf_only(world: World) -> None:
    outcome = (await world.run())["RPT000401"]
    assert outcome.outcome == "loaded"
    (row,) = await world.catalogue("RPT000401")
    assert row["published_at"] == "2025-09-12T00:00:00Z"
    assert (row["doc_kind"], row["sector"]) == ("Company report", "Materials")
    assert (row["tickers"], row["company_keys"]) == (["zz"], ["ZZ:XZZA"])
    assert row["author_ids"] == ["an_02"] and not row["has_html"]
    assert row["title"] == "ZZ: A first look at the new mine"


async def test_a_web_page_saved_as_one_archive_file(world: World) -> None:
    await world.run()
    (box,) = await world.boxes("RPT000201")
    assert box["html_reading"] == box["pdf_reading"] and box["html_reading"]["price"] == 47.2
    content = await world.files.get("raw", "reports/RPT000201.mhtml")
    assert len(html_tables("x.mhtml", content)) == 1


async def test_a_file_name_that_is_not_a_valid_identifier(world: World) -> None:
    await world.files.put("raw", "reports/two words.pdf", await world.pdf("RPT000123"))
    outcome = (await world.run())["two words"]
    assert (outcome.outcome, outcome.error) == ("failed", "invalid_name")


async def test_a_rating_word_in_a_report(world: World, fixtures_dir: Path) -> None:
    await world.run()
    for document_id, order in (("RPT000123", 1), ("RPT000301", 3), ("RPT000401", 4)):
        (box,) = await world.boxes(document_id)
        assert box["box"]["rating_code"] == rating(fixtures_dir, order)["code"]


def test_an_alias_of_a_rating_is_read(fixtures_dir: Path) -> None:
    scale = [Rating(**{**rating(fixtures_dir, 1), "aliases": ["Sample word"]})]
    reading, unread = read_box([[["Rating", "SAMPLE WORD"], ["Price", "US$1,234.50"]]], scale)
    assert reading.rating_code == scale[0].code and reading.price == 1234.5 and not unread


def test_the_rating_is_the_heading_of_the_box(fixtures_dir: Path) -> None:
    """A second layout: a label carries the date of the price or the horizon of the target."""
    scale = [Rating(**rating(fixtures_dir, 1))]
    parsed = document(
        [
            element("heading", "A view on carloads"),
            element("paragraph", "Carloads rose."),
            element("heading", scale[0].name.upper()),
            element(
                "table",
                rows=(
                    ("ZZRL-XZZA, Sector: Rail and Freight", ""),
                    ("Current Price (1/23/26):", "C$36.50"),
                    ("Price Target 12-18 mos.", "C$41.00"),
                ),
            ),
        ]
    )
    reading, unread = read_box(pdf_tables(parsed), scale)
    assert not unread
    assert reading.model_dump() == {
        "rating_code": scale[0].code,
        "price_target": 41.0,
        "currency": "CAD",
        "horizon": "12-18 months",
        "price": 36.5,
        "price_date": "2026-01-23",
        "ticker": "ZZRL",
        "exchange": "XZZA",
        "sector": "Rail and Freight",
    }


def test_a_heading_that_names_no_rating_is_no_field(fixtures_dir: Path) -> None:
    scale = [Rating(**rating(fixtures_dir, 1))]
    rows = [[HEADING, "Key data"], ["Price", "$36.00"], ["Ticker", "ZZRL"]]
    reading, unread = read_box([rows], scale)
    assert (reading.rating_code, reading.price, reading.currency, unread) == (None, 36.0, None, [])


def test_a_company_line_alone_is_no_box(fixtures_dir: Path) -> None:
    scale = [Rating(**rating(fixtures_dir, 1))]
    rows = [[HEADING, scale[0].name], ["ZZRL-XZZA", ""], ["Analyst", "Associate"]]
    reading, unread = read_box([rows], scale)
    assert not any(reading.model_dump().values()) and not unread


def with_box(rows: dict[str, str | None]) -> Any:
    """A change of the box: another value for a label, or no row for None."""

    def change(parsed: Any) -> Any:
        elements = []
        for e in parsed.elements:
            if e.page == 1 and e.rows and not e.header_rows:
                stated = {**dict(e.rows), **rows}
                kept = tuple((label, text) for label, text in stated.items() if text)
                e = dataclasses.replace(e, rows=kept)
            elements.append(e)
        return document(elements, parsed.page_count)

    return change


async def test_an_unknown_rating_word(world: World) -> None:
    await world.only("RPT000401")
    await world.edit("RPT000401", with_box({"Rating": "Sample word"}))
    assert (await world.run())["RPT000401"].outcome == "loaded"
    (box,) = await world.boxes("RPT000401")
    assert box["box"]["rating_code"] is None
    (item,) = await world.reviews()
    assert item["detail"] == {"reason": "not_read", "fields": ["rating_code"]}


async def test_a_report_on_a_company_that_the_list_does_not_have(world: World) -> None:
    await world.only("RPT000401")
    await world.edit("RPT000401", with_box({"Ticker": "ZZQQ"}))
    assert (await world.run())["RPT000401"].outcome == "loaded"
    (row,) = await world.catalogue("RPT000401")
    assert row["company_keys"] == [] and row["tickers"] == ["zzqq"]
    (item,) = await world.reviews()
    assert item["kind"] == "company_not_found" and item["detail"]["ticker"] == "ZZQQ"


async def test_both_readings_agree(world: World) -> None:
    await world.run()
    (box,) = await world.boxes("RPT000123")
    check("loading", "report_box", box)
    assert box["differences"] == [] and box["company_key"] == "ZZRL:XZZA"
    assert box["box"] == {
        **box["box"],
        "price_target": 36.0,
        "currency": "USD",
        "horizon": "12 months",
        "price": 30.0,
        "price_date": "2025-09-24",
        "ticker": "ZZRL",
        "exchange": "XZZA",
        "sector": "Transportation",
    }


async def test_the_readings_differ(world: World) -> None:
    outcome = (await world.run())["RPT000124"]
    assert outcome.outcome == "loaded"
    (box,) = await world.boxes("RPT000124")
    assert box["differences"] == ["price_target"]
    assert box["box"]["price_target"] == 38.0 and box["html_reading"]["price_target"] == 37.0
    (item,) = await world.reviews("box_difference")
    assert item["document_id"] == "RPT000124"
    assert item["detail"] == {"reason": "readings_differ", "fields": ["price_target"]}


async def test_a_field_is_missing(world: World) -> None:
    await world.run()
    (box,) = await world.boxes("RPT000401")
    assert box["box"]["horizon"] is None and box["box"]["price_target"] is None
    assert not [i for i in await world.reviews() if i["document_id"] == "RPT000401"]


async def test_an_encrypted_pdf(world: World, fixtures_dir: Path) -> None:
    await world.only()
    await world.put_pdf("RPT000997", (fixtures_dir / "bad" / "encrypted.pdf").read_bytes())
    outcome = (await world.run())["RPT000997"]
    assert (outcome.outcome, outcome.error) == ("failed", "encrypted")
    assert world.no_calls()


async def test_a_text_file_with_the_ending_of_a_pdf(world: World, fixtures_dir: Path) -> None:
    await world.only("RPT000123")
    await world.put_pdf("RPT000998", (fixtures_dir / "bad" / "not_a_pdf.pdf").read_bytes())
    await world.put_pdf("RPT000100", b"")
    outcomes = await world.run()
    for document_id in ("RPT000998", "RPT000100"):
        assert (outcomes[document_id].outcome, outcomes[document_id].error) == (
            "failed",
            "not_a_pdf",
        )
    assert outcomes["RPT000123"].outcome == "loaded" and len(world.parser.calls) == 1


@pytest.mark.parametrize(
    ("setting", "value", "error"),
    [("upload_max_bytes", 1000, "too_large"), ("upload_max_pages", 4, "too_many_pages")],
)
async def test_a_file_over_a_limit(
    world: World, monkeypatch: pytest.MonkeyPatch, setting: str, value: int, error: str
) -> None:
    await world.only("RPT000123")
    monkeypatch.setattr(settings, setting, value)
    assert (await world.run())["RPT000123"].error == error
    assert world.no_calls()


async def test_a_scanned_report(world: World) -> None:
    await world.only("RPT000123")
    await world.run()
    held = world.indexed()
    words = [element("paragraph", "x" * 24, page) for page in range(1, 13)]
    await world.edit("RPT000123", lambda _: document(words, 12))
    outcome = (await world.run())["RPT000123"]
    assert (outcome.outcome, outcome.error) == ("failed", "no_text")
    assert len(await world.reviews("no_text")) == 1
    assert world.indexed() == held  # the live version stays
    assert [row["status"] for row in await world.catalogue("RPT000123")] == ["live"]


async def test_a_report_with_chart_pages(world: World) -> None:
    await world.only("RPT000123")
    text = " ".join(["carloads"] * 222)
    words = [element("paragraph", text, page) for page in range(1, 7)]
    await world.edit("RPT000123", lambda _: document(words, 10))
    assert (await world.run())["RPT000123"].outcome == "loaded"


# --- the research area (specification 14) ---------------------------------------------


async def test_a_report_with_a_publishing_record(world: World) -> None:
    await world.run()
    (row,) = await world.catalogue("RPT000602")
    assert row["research_area"] == "ficc"
    assert {p["research_area"] for p in await world.passages("RPT000602")} == {"ficc"}


async def test_a_pdf_only_with_a_ticker(world: World) -> None:
    await world.run()
    (row,) = await world.catalogue("RPT000401")
    assert row["research_area"] == "equity"
    assert {p["research_area"] for p in await world.passages("RPT000401")} == {"equity"}


async def without_record(world: World, document_id: str) -> bytes:
    rows = await world.rows("raw", "metadata/publishing.jsonl")
    old: bytes = await world.files.get("raw", "metadata/publishing.jsonl")
    kept = "\n".join(json.dumps(row) for row in rows if row["document_id"] != document_id)
    await world.files.put("raw", "metadata/publishing.jsonl", kept.encode(), overwrite=True)
    return old


async def test_a_pdf_only_with_no_ticker(world: World) -> None:
    """That no user can read a report with no area is a rule of `may_read`, session S4."""
    await world.only("RPT000601")
    await without_record(world, "RPT000601")
    assert (await world.run())["RPT000601"].outcome == "loaded"
    (row,) = await world.catalogue("RPT000601")
    assert row["research_area"] is None
    assert {p["research_area"] for p in await world.passages("RPT000601")} == {None}
    (item,) = await world.reviews()
    assert item["kind"] == "research_area_missing"


async def test_the_missing_area_is_added(world: World) -> None:
    await world.only("RPT000601")
    records = await without_record(world, "RPT000601")
    await world.run()
    await world.files.put("raw", "metadata/publishing.jsonl", records, overwrite=True)
    assert (await world.run())["RPT000601"].outcome == "new_version"
    assert {p["research_area"] for p in await world.passages("RPT000601", 2)} == {"economics"}


async def test_an_economics_report(world: World) -> None:
    await world.only("RPT000601")
    assert (await world.run())["RPT000601"].outcome == "loaded"
    (row,) = await world.catalogue("RPT000601")
    assert row["company_keys"] == [] and row["sector"] is None
    assert not await world.boxes("RPT000601") and not await world.reviews()


async def test_a_ficc_passage_that_names_a_company_holds_its_key(world: World) -> None:
    """The loader's part of the scenario on a FICC report and a restricted company."""
    await world.run()
    (row,) = await world.catalogue("RPT000602")
    assert row["company_keys"] == [] and row["named_company_keys"] == ["ZZRL:XZZA", "ZZRH:XZZA"]
    named = [p for p in await world.passages("RPT000602") if "Sample Rail Co." in p["answer_text"]]
    assert named and all("ZZRL:XZZA" in p["company_keys"] for p in named)
