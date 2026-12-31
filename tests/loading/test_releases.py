"""What code keeps of a results release (docs/specs/18-releases.md)."""

from typing import Any

import pytest

from app.loading.release_page import read_page
from app.loading.releases import is_release
from app.loading.results import checked, page_texts
from app.models.loading import Filing, ReportResults, StatedResults
from tests.loading.conftest import World

FILING = Filing(
    document_id="SEC-0000000011-25-000001",
    version=1,
    published_at="2025-07-24T11:00:00Z",
    title="Sample Rail Co.: results release",
    url="https://www.sec.gov/Archives/edgar/data/11/1/release.htm",
    company_key="ZZRL:XZZA",
    company_name="Sample Rail Co.",
    ticker="ZZRL",
)
PAGES = {
    1: "Sample Rail Co. reports second quarter 2025 results\n"
    "Full-Year 2025 Outlook\n•Net sales: $3.60 billion to $3.70 billion\n"
    "Capital allocation\n•The company bought back $10 million to $12 million of its shares\n"
    " | 2024 Guidance | 2025 Guidance\nVolume growth | 1% to 2% | 3% to 5%",
    2: "(in thousands) | Three Months Ended June 30, 2025 | Three Months Ended June 30, 2024\n"
    "Revenue | 912,350 | 851,200\nDiluted EPS | 0.61 | 0.52\nAdjusted EPS | 0.64 | 0.55",
}
REVENUE = {
    "name": "Revenue",
    "kind": "revenue",
    "unit": "amount",
    "unit_label": "$M",
    "page": 1,
    "actual": 912.4,
    "year_ago": 851.2,
}
EPS = {"name": "Diluted EPS", "kind": "eps", "unit": "per_share", "page": 2, "actual": 0.61}
ADJUSTED = {**EPS, "name": "Adjusted EPS", "kind": "other", "actual": 0.64, "year_ago": 0.55}
RANGE = {"name": "Net sales", "period": "2025", "unit": "amount", "unit_label": "$B", "page": 1}


@pytest.fixture(autouse=True)
def _fakes(world: World) -> None:
    """The support check of a sentence is a call of the model port."""


async def kept(*pages: str, **values: Any) -> ReportResults:
    said = {"quarter": 2, "fiscal_year": 2025, "currency": "USD", "measures": [REVENUE]}
    texts = PAGES | dict(enumerate(pages, 3))
    return await checked(StatedResults.model_validate(said | values), FILING, texts)


async def test_a_figure_in_thousands() -> None:
    (one,) = (await kept()).measures
    assert (one.actual, one.year_ago, one.unit_label, one.page) == (
        912350,
        851200,
        "$ thousands",
        2,
    )
    # Another amount, and one that two numbers of the page would fit, is dropped.
    assert (await kept(measures=[{**REVENUE, "actual": 913.4}])).measures == []


async def test_a_figure_in_billions() -> None:
    page = "Revenue of $3.25 billion, up 6.1% year-over-year"
    (one,) = (await kept(page, measures=[{**REVENUE, "actual": 3250, "year_ago": None}])).measures
    assert (one.actual, one.unit_label, one.page) == (3.25, "$B", 3)


@pytest.mark.parametrize(
    ("name", "text", "unit"),
    [
        (
            "Net debt-to-adjusted EBITDA ratio",
            "Net debt-to-adjusted EBITDA ratio1 was 4.3 times",
            "number",
        ),
        ("Net debt-to-adjusted EBITDA", "Net debt-to-adjusted EBITDA | 4.3 | 4.6", "number"),
        ("Net debt to EBITDA", "Net debt to EBITDA | 4.3% | 4.6%", "percent"),
        ("Interest coverage", "Interest coverage | 4.3x | 4.6x", "number"),
        # The number of another measure, and a ratio that is a percentage.
        ("Operating margin", "Operating margin | 4.3% | 4.6%\nInterest coverage | 4.3x", "percent"),
        ("Operating margin", "Operating margin | 4.3 | 4.6\nInterest coverage | 4.3x", "percent"),
        ("Debt to capital ratio", "Debt to capital ratio | 4.3 | 4.6", "percent"),
    ],
)
async def test_a_ratio_in_times(name: str, text: str, unit: str) -> None:
    """Scenario: A ratio in times."""
    said = {"name": name, "kind": "other", "unit": "percent", "page": 3, "actual": 4.3}
    (one,) = (await kept(f"{text}\nRevenue rose 4.3%", measures=[said])).measures
    assert (one.unit, one.unit_label) == (unit, "times" if unit == "number" else None)


async def test_guidance_under_a_heading() -> None:
    row = await kept(
        guidance=[
            {**RANGE, "low": 3.6, "high": 3.7, "our_estimate": 3.6, "estimate_page": 1},
            {**RANGE, "name": "Share buyback", "unit_label": "$M", "low": 10, "high": 12},
        ]
    )
    assert [(one.name, one.our_estimate) for one in row.guidance] == [("Net sales", None)]


async def test_guidance_of_two_years_in_one_table() -> None:
    growth = {**RANGE, "name": "Volume growth", "unit": "percent", "unit_label": None}
    row = await kept(guidance=[{**growth, "low": 3, "high": 5}, {**growth, "low": 1, "high": 2}])
    assert [(one.low, one.high) for one in row.guidance] == [(3, 5)]


async def test_guidance_under_a_table_title_and_a_line_of_one_word() -> None:
    page = (
        "2025 Guidance - Summary | Current\nCopper | 310 - 345\n"
        "2025 Guidance\nCurrent\nRevenue | $640 million - $680 million"
    )
    said = [
        {**RANGE, "page": 3, "low": low, "high": high} for low, high in ((310, 345), (640, 680))
    ]
    assert [one.low for one in (await kept(page, guidance=said)).guidance] == [310, 640]


async def test_a_change_of_guidance_that_the_release_does_not_state() -> None:
    page = "We raise our 2025 guidance.\n2025 Guidance\nRevenue | $640 million - $680 million"
    said = {**RANGE, "page": 3, "low": 640, "high": 680}
    row = await kept(page, guidance=[{**said, "change": "held"}, {**said, "change": "raised"}])
    assert [one.change for one in row.guidance] == [None, "raised"]


async def test_a_column_that_holds_the_change_too() -> None:
    page = (
        "millions | Second quarter 2025 | Second quarter 2024 ∆\nCapital spending | 320 | 245 +75"
    )
    said = {**EPS, "name": "Capital spending", "kind": "other", "unit": "amount", "page": 3}
    (one,) = (await kept(page, measures=[{**said, "actual": 320, "year_ago": 75}])).measures
    assert one.year_ago == 245


async def test_guidance_that_is_updated_is_not_new() -> None:
    page = "2025 Outlook\nThe company now expects revenue of $640 million to $680 million"
    said = {**RANGE, "page": 3, "low": 640, "high": 680, "change": "new"}
    assert [one.change for one in (await kept(page, guidance=[said])).guidance] == [None]


async def test_a_growth_against_the_quarter_before() -> None:
    page = (
        "Gross profit increased 11% to $81 million from $73 million in the first quarter of 2025.\n"
        "Operating income grew 9% to $44 million"
    )
    said = {**EPS, "kind": "other", "unit": "amount", "unit_label": "$M", "page": 3}
    profit = {**said, "name": "Gross profit", "actual": 81, "stated_growth": 11}
    income = {**said, "name": "Operating income", "actual": 44, "stated_growth": 9}
    row = await kept(page, measures=[profit, income])
    assert [one.stated_growth for one in row.measures] == [None, 9]


async def test_guidance_in_thousands_of_ounces() -> None:
    page = "The company keeps its 2025 production guidance of 210,000 to 225,000 ounces of gold."
    said = {**RANGE, "page": 3, "unit": "number", "unit_label": "koz", "low": 210, "high": 225}
    (one,) = (await kept(page, guidance=[said])).guidance
    assert (one.low, one.high, one.unit_label) == (210000, 225000, "ounces")


async def test_a_figure_of_nine_months() -> None:
    page = (
        " | Three Months Ended June 30, 2025 | Nine Months Ended June 30, 2025\n"
        "Operating income | 210 | 640\nThe cash flow follows.\n"
        " | Nine Months Ended June 30, 2025\nFree cash flow | $1,730"
    )
    cash = {**EPS, "kind": "other", "unit": "amount", "unit_label": "$M", "page": 3}
    said = [
        {**cash, "name": "Operating income", "actual": 210},
        {**cash, "name": "Operating income of the period", "actual": 640},
        {**cash, "name": "Free cash flow", "actual": 1730},
    ]
    assert [one.actual for one in (await kept(page, measures=said)).measures] == [210]


async def test_a_sentence_about_nine_months() -> None:
    page = (
        "Free cash flow was $1.73 billion in the first nine months of 2025.\n"
        "Operating income was $210 million bringing the first nine months to $640 million.\n"
        "Net income was $95 million in the quarter and $240 million in the first nine months."
    )
    said = {**EPS, "kind": "other", "unit": "amount", "page": 3}
    measures = [
        {**said, "name": "Free cash flow", "unit_label": "$B", "actual": 1.73},
        {**said, "name": "Operating income", "unit_label": "$M", "actual": 210},
        {**said, "name": "Net income", "unit_label": "$M", "actual": 95},
        {**said, "name": "Net income of the period", "unit_label": "$M", "actual": 240},
    ]
    # Another page has the number too: as another measure, or as the quarter's figure of this one.
    other = " | Q2 2025 | Q2 2024\nAdjusted EPS | 1.90 | 1.73"
    same = " | Q2 2025 | Q2 2024\nNet income of the period | 240 | 230"
    assert [one.actual for one in (await kept(page, other, measures=measures)).measures] == [
        210,
        95,
    ]
    assert [m.actual for m in (await kept(page, same, measures=measures)).measures] == [
        210,
        95,
        240,
    ]


async def test_a_profit_that_the_model_calls_revenue() -> None:
    page = (
        "Millions | Q2 2025 | Q1 2025\nAdjusted Earnings1 | 4,410 | 3,120\n"
        "Highlights\n$7.25 billion, an 11% increase\nIncome from product sales | 8,300 | 8,100"
    )
    said = {**REVENUE, "page": 3, "year_ago": None}
    for actual, stays in ((4410, False), (7250, True), (8300, True)):
        row = await kept(page, measures=[{**said, "actual": actual}, EPS])
        assert [one.kind for one in row.measures] == ["revenue"] * stays + ["eps"], actual


async def test_the_segments_of_a_release() -> None:
    page = (
        "Overview by division\nPipelines | 512 | 498\nFacilities | 275 | 260\n"
        "International\n | Q2 2025 | Q2 2024\nNet revenues | 1,120 | 1,085\n"
        "Results by mine\n | North Mine | South Mine\nRevenues | 64 | 933"
    )
    names = {"Pipelines": 512, "Facilities": 275, "International": 1120, "South Mine": 933}
    rows = [{"name": name, "actual": value} for name, value in names.items()]
    said = {"title": "Divisions", "measure": "Revenue", "unit": "amount", "page": 3, "rows": rows}
    segments = (await kept(page, segments=said)).segments
    # The names over the columns can be one off, so a segment from there is dropped.
    assert segments
    assert [one.name for one in segments.rows] == ["Pipelines", "Facilities", "International"]


async def test_a_release_states_no_estimate_of_ours() -> None:
    past = [{"quarter": 1, "fiscal_year": 2025, "value": 0.61}]
    said = {**EPS, "estimate": 0.52, "consensus": 0.52, "earlier": past, "earlier_page": 2}
    changed = {"name": "EPS", "period": "2025", "unit": "per_share", "page": 2}
    row = await kept(measures=[said], estimate_changes=[{**changed, "before": 0.61, "now": 0.52}])
    (one,) = row.measures
    assert (one.estimate, one.consensus, one.earlier, row.estimate_changes) == (None, None, [], [])


async def test_the_adjusted_eps_is_the_eps_of_the_quarter() -> None:
    row = await kept(measures=[EPS | {"year_ago": 0.52}, ADJUSTED])
    assert {one.name: one.kind for one in row.measures} == {
        "Diluted EPS": "other",
        "Adjusted EPS": "eps",
    }
    row = await kept(measures=[EPS | {"year_ago": 0.52}, ADJUSTED | {"year_ago": None}])
    assert [one.kind for one in row.measures] == ["eps", "other"]


async def test_a_reason_and_a_conference_call() -> None:
    quote = "Sample Rail Co. reports second quarter 2025 results"
    reason = {"text": quote, "driver": "other", "effect": "helped", "view": "firm"}
    call = {"text": "A conference call on the results follows.", "kind": "event"}
    row = await kept(
        reasons=[{**reason, "page": 1, "quote": quote}], watch=[{**call, "page": 1, "quote": quote}]
    )
    assert [one.view for one in row.reasons] == ["management"]
    assert row.watch == []


def test_the_tables_of_a_release() -> None:
    parsed = read_page(
        "<title>x</title><style>p{}</style><p>Results of&nbsp;the quarter</p>"
        '<p style="page-break-after: always"></p>'
        '<table><tr><td></td><td colspan="4">Three Months Ended June 30,</td></tr>'
        '<tr><td></td><td colspan="3">2025</td><td>2024</td></tr>'
        "<tr><td>Current items:</td></tr>"
        "<tr><td>Net loss</td><td>$</td><td>(1 204</td><td>)</td><td>(88)</td></tr></table>"
    )
    assert page_texts(parsed) == {
        1: "Results of the quarter",
        2: " | Three Months Ended June 30, 2025 | Three Months Ended June 30, 2024\n"
        "Current items: |  | \nNet loss | $(1,204) | (88)",
    }


@pytest.mark.parametrize(
    ("start", "found"),
    [
        ("Sample Rail Co. reports second quarter 2025 results", True),
        ("SECOND QUARTER 2025\nNet income of $4 million\nSupplementary information follows", True),
        ("Management's Discussion and Analysis\nSecond quarter 2025 results", False),
        ("Condensed consolidated financial statements\nSecond quarter 2025 net income", False),
        ("Sample Rail Co. names a new chief executive", False),
    ],
)
def test_what_a_release_opens_with(start: str, found: bool) -> None:
    page = "".join(f"<p>{line}</p>" for line in start.split("\n"))
    statements = "<table>" + "<tr><td>Revenue</td><td>912</td></tr>" * 200 + "</table>"
    assert is_release(read_page(page + statements)) is found
    # A notice of the day of the results has no statements.
    assert not is_release(read_page(page))
