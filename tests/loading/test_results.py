"""The results of a quarter: what code keeps of what a model says, and the run that reads them."""

import json
from typing import Any

import pytest

from app.loading.lists import CannotLoad
from app.loading.results import Page, _names_quarter, checked
from app.models.loading import CatalogDocument, ReportResults, StatedResults
from contracts.ports import Unavailable
from tests.contract.schemas import check
from tests.facts.catalogue import document
from tests.loading.conftest import World

PAGES = {
    1: "ZZRL reports Q2/25. EPS of $0.64 beat our $0.60 and consensus of $0.61.\n"
    "EPS rose 16% on the year. Grain traffic lifted revenue to $912 million.",
    2: "| Q2/24A | Q3/24A | Q4/24A | Q1/25A | Q2/25A\nEPS | 0.55 | 0.57 | (0.59) | 0.53 | 0.64\n"
    "Bulk freight | 348 | | | | 392\nIntermodal | 272 | | | | 268",
    3: "The company now guides to volume growth of 5%, from 3% to 4%. We expect 5.2%.\n"
    "We raise our 2026 EBITDA estimate to 1,240 from 1,210. Wage talks start in early 2026.",
}
ROW = CatalogDocument.model_validate(document("RPT000123"))
EPS = {
    "name": "EPS",
    "kind": "eps",
    "unit": "per_share",
    "page": 1,
    "actual": 0.64,
    "estimate": 0.60,
    "consensus": 0.61,
    "year_ago": 0.55,
    "stated_growth": 16,
    "earlier": [
        {"quarter": 3, "fiscal_year": 2024, "value": 0.57},
        {"quarter": 4, "fiscal_year": 2024, "value": -0.59},
    ],
    "earlier_page": 2,
}
PAST = [(2, 2024, 0.55), (3, 2024, 0.57), (4, 2024, -0.59), (1, 2025, 0.53)]
REASON = {
    "text": "Grain traffic lifted revenue.",
    "driver": "demand",
    "effect": "helped",
    "view": "firm",
    "page": 1,
    "quote": "Grain traffic lifted revenue to $912 million",
}
GUIDE = {
    "name": "Volume growth",
    "period": "2025",
    "unit": "percent",
    "page": 3,
    "low": 5,
    "high": 5,
    "previous_low": 3,
    "previous_high": 4,
    "change": "raised",
    "our_estimate": 5.2,
    "estimate_page": 3,
}
SAID: dict[str, Any] = {"quarter": 2, "fiscal_year": 2025, "currency": "USD", "measures": [EPS]}


@pytest.fixture(autouse=True)
def _fakes(world: World) -> None:
    """The support check of a sentence is a call of the model port."""


async def kept(**values: Any) -> ReportResults:
    return await checked(StatedResults.model_validate(SAID | values), ROW, PAGES)


async def test_a_figure_that_its_page_prints() -> None:
    row = await kept(reasons=[REASON], guidance=[GUIDE])
    assert [one.as_json() for one in row.measures] == [
        {
            **EPS,
            "unit_label": None,
            "lower_is_better": False,
            "earlier": [
                {"quarter": quarter, "fiscal_year": year, "value": value}
                for quarter, year, value in PAST
            ],
        }
    ]
    assert row.reasons[0].text == REASON["text"]
    assert row.guidance[0].as_json() == {**GUIDE, "unit_label": None}
    check("loading", "report_results", row.as_json())


async def test_a_figure_that_its_page_does_not_print() -> None:
    wrong = {"estimate": 0.62, "year_ago": 0.56, "stated_growth": 18, "earlier_page": None}
    one = (await kept(measures=[{**EPS, **wrong}])).measures[0]
    assert (one.actual, one.estimate, one.consensus) == (0.64, None, 0.61)
    assert (one.year_ago, one.stated_growth) == (None, None)
    # Without its actual figure a measure says nothing, and without a measure a report has none.
    row = await kept(measures=[{**EPS, "actual": 0.65}], reasons=[REASON])
    assert (row.quarter, row.measures, row.reasons) == (None, [], [])


async def test_a_quarter_that_the_report_does_not_name() -> None:
    assert (await kept(quarter=3)).measures == []
    assert (await kept(quarter=None)).measures == []


async def test_a_later_quarter_is_no_earlier_figure() -> None:
    past = [{"quarter": 3, "fiscal_year": 2025, "value": 0.60}]
    one = {**EPS, "earlier": past, "earlier_page": 1}
    assert (await kept(measures=[one])).measures[0].earlier == []


async def test_a_value_from_the_wrong_column_or_row() -> None:
    """Code reads the columns: the model was one quarter off, and took the row before."""
    head = "| Q2 Jun-24 | FY 2024 | Q1 Mar-25 | Q2 Jun-25 | Q2 E Jun-26\n"
    rows = (
        "Diluted EPS | 0.31 | 0.99 | 0.33 | 0.38 | 0.40\n"
        "EPS - adjusted | 0.41 | 1.99 | 0.43 | 0.64 | 1.00"
    )
    said = StatedResults.model_validate(
        SAID | {"measures": [EPS | {"name": "Adjusted EPS", "year_ago": 0.33}]}
    )
    one = (await checked(said, ROW, {**PAGES, 2: head + rows})).measures[0]
    assert one.year_ago == 0.41
    assert [(past.quarter, past.value) for past in one.earlier] == [(2, 0.41), (1, 0.43)]
    # With no table of quarters, a value counts only beside the actual figure.
    pages = {**PAGES, 2: "Diluted EPS | 0.55 | 0.38\nAdjusted EPS | 0.41 | 0.64"}
    assert (await checked(said, ROW, pages)).measures[0].year_ago is None


async def test_a_charge_of_the_next_quarter_is_not_of_this_one() -> None:
    quote = "A licence deal takes a charge in Q3/25"
    pages = {**PAGES, 1: f"{PAGES[1]} {quote}."}
    item = REASON | {"text": f"{quote}.", "quote": quote}
    one_off = {key: item[key] for key in ("text", "quote", "page")}
    said = StatedResults.model_validate(SAID | {"reasons": [REASON, item], "one_offs": [one_off]})
    row = await checked(said, ROW, pages)
    assert ([one.text for one in row.reasons], row.one_offs) == ([REASON["text"]], [])


async def test_a_row_for_one_quarter_of_several_years() -> None:
    pages = {**PAGES, 2: "FYE | 2024 | 2025\n1Q - March | 0.53 | 0.64\n2Q - June | 0.55 | 0.64"}
    said = StatedResults.model_validate(SAID | {"measures": [EPS]})
    one = (await checked(said, ROW, pages)).measures[0]
    assert (one.year_ago, one.earlier) == (None, [])


async def test_net_income_is_no_eps() -> None:
    income = EPS | {"name": "Net income", "unit": "amount"}
    row = await kept(measures=[income, EPS])
    assert [one.kind for one in row.measures] == ["other", "eps"]


@pytest.mark.parametrize(
    ("name", "kind", "lower"),
    [
        ("Cash cost", "other", True),
        ("Net income", "other", False),
        ("EPS", "eps", False),
    ],
)
async def test_what_is_better_when_lower(name: str, kind: str, lower: bool) -> None:
    one = EPS | {"name": name, "kind": kind, "lower_is_better": True}
    assert (await kept(measures=[one])).measures[0].lower_is_better is lower


YEARS = "Year | 2023 | 2024 | 2025\nRevenue | 800 | 850 | 900\nEPS | 0.4 | 0.5 | 0.64"


@pytest.mark.parametrize(
    ("text", "name", "actual", "quarterly"),
    [
        (YEARS, "Revenue", 900, False),
        ("FY | 800 850 900", "Revenue", 900, False),
        (
            "FYE Aug 31 | FY25A | FY26E\nMargin | 4 | 16\nNet income | 55.5 | 60",
            "Net income",
            55.5,
            False,
        ),
        (f"Revenue was 900 in the quarter.\n{YEARS}", "Revenue", 900, True),
        (f"The yield, 0.64%, keeps its place in all steps.\n{YEARS}", "EPS", 0.64, False),
        (f"For the year, we now expect EPS of $0.64.\n{YEARS}", "EPS", 0.64, False),
        ("We saw $0.64 a share.\nEPS | 2024 | 2025\nDPS | 0.5 | 0.64", "EPS", 0.64, True),
        ("| Q2 2024 | Q2 2025\nRevenue | 850 | 900", "Revenue", 900, True),
    ],
)
def test_a_figure_of_a_full_year(text: str, name: str, actual: float, quarterly: bool) -> None:
    assert Page(text.split("\n")).of_quarter(name, actual) is quarterly


async def test_a_loss_per_share_with_no_sign() -> None:
    said = StatedResults.model_validate(
        SAID
        | {
            "measures": [
                EPS
                | {"name": "Loss per share", "actual": 0.40, "year_ago": 0.70, "earlier": []}
                | {"estimate": None, "consensus": None, "earlier_page": None}
            ]
        }
    )
    text = "In Q2/25 the loss per share of $0.40 compares with a loss of $0.70 a year ago."
    [one] = (await checked(said, ROW, {1: text})).measures
    assert (one.actual, one.year_ago) == (-0.40, -0.70)


@pytest.mark.parametrize(
    "text",
    [
        "Volume growth | 3% | 4% | 5% | 5.2%",
        "Guidance was held.\nVolume growth | 3% | 4% | 5% | 5.2%",
        "In line with guidance. We are expecting growth of 5%, from 3% to 4%. It is 5.2% now.",
    ],
)
async def test_the_forecast_of_the_authors_is_no_guidance(text: str) -> None:
    pages = {**PAGES, 3: text}
    said = StatedResults.model_validate(SAID | {"guidance": [GUIDE]})
    assert (await checked(said, ROW, pages)).guidance == []


@pytest.mark.parametrize(("published", "read"), [("2025-08-07", 1), ("2025-12-07", 0)])
async def test_a_table_that_names_the_quarter_without_its_year(published: str, read: int) -> None:
    row = ROW.model_copy(update={"published_at": f"{published}T00:00:00Z"})
    pages = {1: "EPS of $0.64 in 2025", 2: "| 1QA | 2QA | 3Q\nEPS | 0.53 | 0.64 | 0.70"}
    said = StatedResults.model_validate(SAID | {"measures": [EPS]})
    assert len((await checked(said, row, pages)).measures) == read


@pytest.mark.parametrize(
    "wrong",
    [
        {"quote": "Oil traffic lifted revenue"},  # not on the page
        {"quote": "..."},
        {"text": "Grain traffic lifted revenue by 7%."},  # a number that no page prints
        {"text": "Lower wages lifted the dividend."},  # the quote does not support it
        {"page": 2},
        {"page": 9},
    ],
)
async def test_a_sentence_with_no_passage_behind_it(wrong: dict[str, Any]) -> None:
    assert (await kept(reasons=[REASON | wrong])).reasons == []


async def test_the_figure_of_last_year_is_no_earlier_range() -> None:
    text = "Guidance is for growth of 5% to 7% (vs. 6% in 2024)."
    said = GUIDE | {"high": 7, "previous_low": 6, "previous_high": 6, "change": "lowered"}
    row = await checked(
        StatedResults.model_validate(SAID | {"guidance": [said]}), ROW, {**PAGES, 3: text}
    )
    [one] = row.guidance
    assert (one.low, one.high, one.previous_low, one.change) == (5, 7, None, None)


async def test_guidance_and_estimates_are_checked() -> None:
    row = await kept(
        guidance=[GUIDE | {"previous_low": 2, "our_estimate": 5.3}, GUIDE | {"high": 6}],
        estimate_changes=[
            {"name": "EBITDA", "period": "2026", "unit": "amount", "page": 3} | values
            for values in (
                {"before": 1210, "now": 1240},
                {"before": 1210, "now": 1250},
                {"before": 1240, "now": 1240},
            )
        ],
    )
    assert len(row.guidance) == 1
    assert (row.guidance[0].previous_low, row.guidance[0].our_estimate) == (None, None)
    assert [one.now for one in row.estimate_changes] == [1240]


async def test_the_parts_of_the_company_are_checked() -> None:
    parts = {"title": "Business segments", "measure": "Revenue", "unit": "amount", "page": 2}
    good = [
        {"name": "Bulk freight", "actual": 392, "year_ago": 348},
        {"name": "Intermodal", "actual": 268, "year_ago": 270},
    ]
    row = await kept(segments={**parts, "rows": [*good, {"name": "Coal", "actual": 392}]})
    assert row.segments is not None
    assert [(one.name, one.year_ago) for one in row.segments.rows] == [
        ("Bulk freight", 348),
        ("Intermodal", None),
    ]
    assert (await kept(segments={**parts, "rows": good[:1]})).segments is None


@pytest.mark.parametrize(
    ("text", "value", "printed"),
    [
        ("a value of (0.07)", -0.07, True),
        ("a value of (0.07)", 0.07, False),
        ("($0.07)", -0.07, True),
        ("from -0.07 to", -0.07, True),
        ("a loss of $0.07", -0.07, True),
        ("a gain of $0.07", -0.07, False),
        ("a range of 5-7%", 7, True),
        ("1,240.50", 1240.5, True),
        ("EPS of $.64", 0.64, True),
        ("12.64", 0.64, False),
        ("beat with USD0.64", 0.64, True),
        ("(USD0.64)", -0.64, True),
        ("in 10.5", 10, False),
    ],
)
def test_a_number_and_its_sign(text: str, value: float, printed: bool) -> None:
    assert Page([text]).prints(value) is printed


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("3Q25 results", True),
        ("Q3/25", True),
        ("Q3 2025", True),
        ("Q3'25", True),
        ("FY3Q25", True),
        ("Q3 FY2025", True),
        ("Q3/25A", True),
        ("the third quarter of 2025", True),
        ("the third quarter ended on 30 September 2025", True),
        ("Q3/24 and Q2/25", False),
        ("13Q255", False),
    ],
)
def test_the_ways_to_name_a_quarter(text: str, named: bool) -> None:
    assert _names_quarter(text, 3, 2025) is named


async def test_a_run_reads_the_quarterly_reports_once(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.only("RPT000123", "RPT000124", "RPT000202")
    await world.files.put("facts", "results.jsonl", b"", overwrite=True)
    await world.run()
    asked: list[str] = []
    down: set[str] = set()
    plain = world.models.structured

    async def structured(role: str, system: str, user: str, *rest: Any, **more: Any) -> Any:
        data = json.loads(user)
        if "pages" in data:
            asked.append(data["report"][:4])
            assert role == "summariser" and data["pages"][0]["page"] == 1
            if down:
                raise Unavailable("switched off")
        return await plain(role, system, user, *rest, **more)

    monkeypatch.setattr(world.models, "structured", structured)
    await world.run(read_results=[])
    # Only RPT000123 is on the results of a quarter: the record names the reason of each.
    assert (asked, world.job.counts["no_results"]) == (["ZZRL"], 1)
    rows = await world.rows("facts", "results.jsonl")
    assert [(row["document_id"], row["measures"]) for row in rows] == [("RPT000123", [])]
    await world.run(read_results=[])
    assert len(asked) == 1  # a report that gave nothing is not asked again
    await world.run(read_results=["RPT000202"])
    assert asked == ["ZZRL", "ZZPL"]
    assert len(await world.rows("facts", "results.jsonl")) == 2
    down.add("models")
    await world.run(read_results=["RPT000123"])
    assert world.job.counts["failed"] == 1
    assert len(await world.rows("facts", "results.jsonl")) == 2  # the stored row stays
    with pytest.raises(CannotLoad):
        await world.run(read_results=["RPT999999"])
