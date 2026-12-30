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


async def kept(**values: Any) -> ReportResults:
    said = {"quarter": 2, "fiscal_year": 2025, "currency": "USD", "measures": [REVENUE]}
    return await checked(StatedResults.model_validate(said | values), FILING, PAGES)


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
    assert is_release(read_page(page)) is found
