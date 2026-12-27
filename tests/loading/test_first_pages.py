"""The first pages: what a model reads there, what code keeps of it, and what follows from it."""

import json
from typing import Any

import pytest

from app.loading.first_pages import checked, first_texts
from app.models.loading import FirstPages, StatedOnFirstPages
from contracts.ports import ParsedElement
from tests.contract.schemas import check
from tests.loading.conftest import World, document, element, reworded

PAGES = [
    "Sample Research | Morning Note\nSample Quarry Inc. (XZZA: ZZQQ)\nA strong quarter,\n"
    "and more to come\nSeptember 24, 2025\nAnalyst C, CFA\nRating: Speculative Buy (was Hold)\n"
    "Target: C$5.50 (from C$4.75)\nPrice: C$3.10. It is a sample.",
    "Page two repeats the target of C$5.50.",
]
SAID: dict[str, Any] = {
    "report_type": "Quarterly Results",
    "headline": "A strong quarter, and more to come",
    "report_date": "2025-09-24",
    "company_name": "Sample Quarry Inc.",
    "ticker": "ZZQQ",
    "sector": "Materials",
    "analysts": ["Analyst C"],
    "rating": "Speculative Buy",
    "previous_rating": "Hold",
    "price_target": 5.5,
    "previous_price_target": 4.75,
    "currency": "CAD",
    "subject": "Company",
    "frequency": None,
    "series": "Morning Note",
}


def kept(**values: Any) -> FirstPages:
    said = StatedOnFirstPages.model_validate(SAID | values)
    return checked(said, PAGES, ["Materials", "Energy"], "7")


def test_what_the_pages_print_is_kept(clock: Any) -> None:
    """Scenario: Every value is printed."""
    row = kept().as_json()
    assert row == {**SAID, "prompt_version": "7", "facts_page": 1}
    check("loading", "first_pages", row)


@pytest.mark.parametrize(
    ("field", "value", "left"),
    [
        ("headline", "A weak quarter", None),
        ("headline", "strong quart", None),  # a part of a word is not the word
        ("headline", "", None),
        ("report_date", "2025-09-25", None),
        ("report_date", "2025-09", None),  # a month alone
        ("company_name", "Sample Rail Co.", None),
        ("ticker", "IT", None),  # the word "It" is no ticker
        ("ticker", "ZZQ", None),
        ("sector", "Rocks", None),
        ("analysts", ["Analyst C", "Analyst D"], ["Analyst C"]),
        ("rating", "Outperform", None),
        ("price_target", 5.0, None),
        ("price_target", -5.5, None),
        ("previous_price_target", 4.8, None),
        ("previous_price_target", 5.5, None),  # the same value is no change
        ("previous_rating", "speculative buy", None),
        ("currency", "USD", None),
        ("currency", "$", None),
        ("series", "Evening Note", None),
    ],
)
def test_what_the_pages_do_not_print_is_dropped(
    clock: Any, field: str, value: Any, left: Any
) -> None:
    """Scenario: A value that the pages do not print."""
    assert getattr(kept(**{field: value}), field) == left


def test_a_word_that_is_no_rating(clock: Any) -> None:
    text = ["Rating Buy Unchanged. OUTLOOK. Sector Perform"]
    said = StatedOnFirstPages(rating="Buy", previous_rating="Unchanged")
    row = checked(said, text, [], "7")
    assert (row.rating, row.previous_rating) == ("Buy", None)
    for word, kept_word in {"OUTLOOK": None, "Sector Perform": "Sector Perform"}.items():
        assert checked(StatedOnFirstPages(rating=word), text, [], "7").rating == kept_word


def test_a_change_needs_its_new_value(clock: Any) -> None:
    row = kept(rating=None, price_target=None)
    assert (row.previous_rating, row.previous_price_target, row.currency) == (None, None, None)
    assert row.facts_page is None


def test_a_date_after_today_is_dropped(clock: Any) -> None:
    said = StatedOnFirstPages(report_date="2099-01-02")
    assert checked(said, ["2 January 2099"], [], "7").report_date is None


@pytest.mark.parametrize("text", ["NOTES | APRIL 22, 2025", "22\nApril 2025", "22 APR 2025"])
def test_a_date_in_capitals_or_over_two_lines(text: str) -> None:
    said = StatedOnFirstPages(report_date="2025-04-22")
    assert str(checked(said, [text], [], "7").report_date) == "2025-04-22"


@pytest.mark.parametrize(
    ("text", "day"),
    [
        ("For the quarter ending June 30, 2025. As at June 30, 2025, the fund held", None),
        ("Priced as of 30 June 2025", None),
        ("Priced as of 2025-06-27. June 30, 2025", "2025-06-30"),
    ],
)
def test_the_end_of_a_period_is_no_report_date(clock: Any, text: str, day: str | None) -> None:
    """Scenario: The end of a period."""
    said = StatedOnFirstPages(report_date="2025-06-30")
    assert checked(said, [text], [], "7").report_date == day


@pytest.mark.parametrize(
    "values",
    [
        {"report_type": "Top Picks"},
        {"subject": "Economy and markets"},
        {"subject": "Fund"},
        {"subject": "Sector"},
    ],
)
def test_a_report_on_no_one_company(clock: Any, values: dict[str, str]) -> None:
    """Scenario: A letter of a fund that tells about one of its holdings."""
    row = kept(**values)
    assert (row.company_name, row.ticker, row.rating, row.price_target) == (None,) * 4
    assert row.headline == SAID["headline"]


@pytest.mark.parametrize(
    ("subject", "said", "stored"),
    [
        ("Company", "Flash Reports", "Flash Reports"),
        ("Company", "Company Profile", None),
        ("Sector", None, "Industry Reports"),
        ("Sector", "Quarterly Results", "Industry Reports"),
        ("Sector", "Top Picks", "Top Picks"),
        ("Fund", "Quarterly Results", None),
        ("Fund", "Top Picks", None),
        ("Economy and markets", "Flash Reports", None),
    ],
)
def test_the_subject_goes_before_the_type(
    clock: Any, subject: str, said: str | None, stored: str | None
) -> None:
    """Scenario: The type does not fit the subject."""
    row = kept(subject=subject, report_type=said)
    assert row.report_type == stored
    check("loading", "first_pages", row.as_json())


def test_the_last_day_of_a_month_in_a_letter_of_a_fund(clock: Any) -> None:
    for subject, day in {"Fund": None, "Company": "2025-06-30"}.items():
        said = StatedOnFirstPages.model_validate({"subject": subject, "report_date": "2025-06-30"})
        assert checked(said, ["Review June 30, 2025"], [], "7").report_date == day


@pytest.mark.parametrize(
    ("text", "target"),
    [
        ("a mid-point of $1.10", None),
        (f"a mid-point of $1.10. {'Another word. ' * 9}No target is set.", None),
        ("5 Year Price Target | $1.10", None),
        ("TP 1.10", 1.1),
        ("Target Price (Rounded) | | $1.10", 1.1),
    ],
)
def test_a_value_that_the_text_calls_no_target(text: str, target: float | None) -> None:
    """Scenario: A fair value."""
    said = StatedOnFirstPages(price_target=1.1)
    assert checked(said, [text], [], "7").price_target == target


def test_the_first_three_pages_are_read() -> None:
    cells = ParsedElement(kind="table", page=2, order=0, rows=(("Target", "C$5"),), header_rows=0)
    pages = [
        element("page_header", "Flash"),
        cells,
        *(element("paragraph", "x", n) for n in (3, 4)),
    ]
    assert first_texts(document(pages, 4)) == ["Flash", "Target | C$5", "x"]


# --- in a load ------------------------------------------------------------------------


def says(world: World, **values: Any) -> None:
    """The model gives this reply for the first pages of every report."""
    world.models.canned["describer"] = [{"match": '"sectors"', "reply": values}]


async def test_the_pages_fill_what_the_record_leaves_open(world: World) -> None:
    await world.only("RPT000601")
    await world.set_record("RPT000601", report_reason=None, sector=None, title=None)
    says(
        world,
        headline="The economy: slower growth and lower rates",
        sector="Transportation",
        analysts=["Analyst A", "Analyst Z"],
        subject="Sector",
    )
    texts = first_texts(await world.parser.parse(await world.pdf("RPT000601")))
    assert (await world.run())["RPT000601"].outcome == "loaded"
    (row,) = await world.catalogue("RPT000601")
    check("loading", "catalog_document", row)
    assert (row["report_reason"], row["sector"]) == ("Industry Reports", "Transportation")
    assert row["first_pages"]["subject"] == "Sector"
    assert set(row["first_pages"]["analysts"]) <= {"Analyst A"} and "Analyst Z" not in str(texts)
    assert {p["sector"] for p in await world.passages("RPT000601")} == {"Transportation"}


async def test_a_later_run_keeps_the_type_of_the_pages(world: World) -> None:
    """Scenario: A load run after the first pages gave the type."""
    await world.only("RPT000601")
    await world.set_record("RPT000601", report_reason=None)
    says(world, subject="Sector")
    await world.run()
    (before,) = await world.catalogue("RPT000601")
    assert before["report_reason"] == "Industry Reports"
    assert (await world.run())["RPT000601"].outcome == "unchanged"
    assert await world.catalogue("RPT000601") == [before]
    # A reason that enters the record later goes before it.
    await world.set_record("RPT000601", report_reason="Sector update")
    assert (await world.run())["RPT000601"].outcome == "unchanged"
    assert (await world.catalogue("RPT000601"))[0]["report_reason"] == "Sector update"


async def test_the_record_goes_before_the_pages(world: World) -> None:
    """Scenario: The publishing record states the value."""
    await world.only("RPT000123")
    says(world, report_type="Flash Reports", headline="Volume recovery", sector="Energy")
    await world.run()
    (row,) = await world.catalogue("RPT000123")
    assert (row["report_reason"], row["sector"]) == ("Earnings update", "Transportation")
    assert row["title"] == "ZZRL: Volume recovery supports a higher multiple"
    assert row["first_pages"]["report_type"] == "Flash Reports"


async def unlisted(world: World, **values: Any) -> dict[str, Any]:
    """The row of a report whose record and box name no company."""
    await world.only("RPT000601")
    await world.edit("RPT000601", reworded(" the ", " the Sample Pipelines Co. (ZZPL, ZZQQ) "))
    says(world, **values)
    await world.run()
    (row,) = await world.catalogue("RPT000601")
    return row


async def test_the_company_of_the_pages(world: World) -> None:
    """Scenario: The company of the first pages is on the company list."""
    row = await unlisted(world, company_name="Sample Pipelines Co.", ticker="ZZPL")
    assert (row["company_keys"], row["tickers"]) == (["ZZPL:XZZA"], ["zzpl"])
    assert row["sector"] == "Energy"  # the record states none: that of the company list
    first = (await world.passages("RPT000601"))[0]
    assert first["company_keys"][0] == "ZZPL:XZZA"
    assert first["text"].startswith("Sample Pipelines Co. (ZZPL) | ")


async def test_a_company_that_the_list_does_not_have(world: World) -> None:
    """Scenario: The company of the first pages is not on the company list."""
    row = await unlisted(world, ticker="ZZQQ")
    assert (row["company_keys"], row["tickers"]) == ([], ["zzqq"])
    assert not await world.reviews("company_not_found")


async def test_a_date_of_the_record_that_the_report_corrects(world: World) -> None:
    """Scenario: The record states another day than the report."""
    await world.only("RPT000123")
    await world.set_record("RPT000123", published_at="2024-09-25T00:00:00Z")
    await world.run()
    (row,) = await world.catalogue("RPT000123")
    assert (row["report_date"], row["published_at"]) == ("2025-09-25", "2025-09-25T00:00:00Z")
    (item,) = await world.reviews("date_difference")
    assert item["detail"] == {"fields": ["published_at"]}


async def test_no_model_for_the_first_pages(world: World) -> None:
    """Scenario: No model can read the first pages."""
    await world.only("RPT000124")
    world.models.unavailable = frozenset({"describer"})
    outcome = (await world.run())["RPT000124"]
    assert outcome.outcome == "loaded" and "first_pages_missing" in (outcome.error or "")
    (row,) = await world.catalogue("RPT000124")
    assert row["first_pages"] is None and row["report_reason"] == "Target change"


# --- the option --read-pages ----------------------------------------------------------


async def test_a_loaded_report_gets_its_fields(world: World) -> None:
    """Scenario: The fields are added after the load."""
    before = await unlisted(world)
    old = await world.passage_file("RPT000601")
    vectors = {e["index_doc"]["passage_id"]: e["index_doc"]["vector"] for e in old["passages"]}
    assert before["first_pages"] is not None and before["company_keys"] == []

    # A new version of the prompt reads each report again. Here the row says that it is old.
    rows = await world.rows("facts", "catalog/documents.jsonl")
    rows[0]["first_pages"]["prompt_version"] = "0"
    await write_rows(world, rows)
    says(world, company_name="Sample Pipelines Co.", ticker="ZZPL", report_type="Flash Reports")
    world.forget_calls()
    await world.run(read_pages=True)

    assert world.job.counts == {"read": 1, "failed": 0}
    assert not world.parser.calls
    assert [role for role, _ in world.models.calls] == ["describer", "embed"]
    (row,) = await world.catalogue("RPT000601")
    check("loading", "catalog_document", row)
    assert (row["company_keys"], row["tickers"]) == (["ZZPL:XZZA"], ["zzpl"])
    assert (row["report_reason"], row["version"]) == ("Flash Reports", 1)
    new = await world.passage_file("RPT000601")
    assert new["load_job_id"] == row["load_job_id"] == world.job.load_job_id
    for entry in new["passages"]:
        passage = entry["index_doc"]
        assert passage["text"].startswith("Sample Pipelines Co. (ZZPL) | ")
        assert passage["vector"] != vectors[passage["passage_id"]]
        assert passage["company_keys"][0] == "ZZPL:XZZA" and "zzpl" in passage["tickers"]
        assert world.search._passages[passage["passage_id"]]["sector"] == row["sector"]

    # It is as a new load writes it, and nothing is left to do.
    await world.run(force=["RPT000601"])
    (loaded,) = [e for e in await world.catalogue("RPT000601") if e["status"] == "live"]
    own = {"version", "load_job_id", "loaded_at", "summary_passage_id"}
    assert {k: v for k, v in loaded.items() if k not in own} == {
        k: v for k, v in row.items() if k not in own
    }
    texts = [p["text"] for p in await world.passages("RPT000601", 2)]
    assert texts == [entry["index_doc"]["text"] for entry in new["passages"]]
    world.forget_calls()
    await world.run(read_pages=True)
    assert set(world.job.counts.values()) == {0} and not world.models.calls


async def write_rows(world: World, rows: list[dict[str, Any]]) -> None:
    content = "".join(f"{json.dumps(row)}\n" for row in rows).encode()
    await world.files.put("facts", "catalog/documents.jsonl", content, overwrite=True)


async def test_a_row_from_before_the_field_is_read(world: World) -> None:
    await world.run()
    rows = await world.rows("facts", "catalog/documents.jsonl")
    for row in rows:
        del row["first_pages"]
    await write_rows(world, rows)
    world.models.unavailable = frozenset({"describer"})
    await world.run(read_pages=True)  # with no model nothing is written, and the next run reads
    assert world.job.counts["read"] == 0 and world.job.counts["failed"]
    assert "first_pages" not in (await world.rows("facts", "catalog/documents.jsonl"))[0]
    world.models.unavailable = frozenset()
    await world.run(read_pages=True)
    assert world.job.counts["read"] and not world.job.counts["failed"]
    after = await world.rows("facts", "catalog/documents.jsonl")
    assert all(row["first_pages"] for row in after if row["status"] == "live")
    skip = ("first_pages", "load_job_id")
    assert [{k: v for k, v in r.items() if k not in skip} for r in after] == [
        {k: v for k, v in r.items() if k not in skip} for r in rows
    ]
