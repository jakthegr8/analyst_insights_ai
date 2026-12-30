"""The routes of the quarterly results (docs/specs/17-results.md)."""

from typing import Any

import pytest

from app.facts.results import _conflict, _figure, _guidance_of
from app.models.loading import ReportResults, ResultMeasure
from tests.contract.schemas import check_api
from tests.facts.catalogue import (
    BANK,
    HOLDINGS,
    RAIL,
    change,
    put_rows,
    rows_of,
)
from tests.facts.conftest import ANALYST, KEEPER, Site

RESULTS = "results.jsonl"


def season(site: Site, **query: Any) -> dict[str, Any]:
    reply = site.get("/api/results", **query)
    assert reply.status_code == 200
    found: dict[str, Any] = reply.json()
    check_api("ResultsSeason", found)
    return found


def detail(site: Site, document_id: str = "RPT000124") -> dict[str, Any]:
    reply = site.get(f"/api/results/{document_id}")
    assert reply.status_code == 200, reply.text
    check_api("ResultsDetail", reply.json())
    found: dict[str, Any] = reply.json()
    return found


def row_of(site: Site, name: str, **query: Any) -> dict[str, Any]:
    (row,) = (row for row in season(site, **query)["rows"] if row["company_name"] == name)
    found: dict[str, Any] = row
    return found


def edit(site: Site, document_id: str, **values: Any) -> None:
    site.run(change, site.files, RESULTS, document_id, **values)


def test_the_companies_of_a_quarter(site: Site) -> None:
    found = season(site)
    assert found["quarter"] == "2025-Q2"
    assert [one["label"] for one in found["quarters"]] == ["Q2 2025", "Q1 2025"]
    assert [row["ticker"] for row in found["rows"]] == ["ZZPL", "ZZRL", "ZZ"]
    rail = found["rows"][1]
    assert rail["eps"]["estimate"] == {
        "text": "$0.60",
        "difference": "$0.04",
        "direction": "above",
        "good": True,
    }
    assert rail["eps"]["year_ago"]["difference"] == "16.4%"
    assert (rail["eps_gap_percent"], rail["guidance"], rail["disagrees"]) == (6.7, "raised", True)
    assert rail["target_change"] == "raised"


def test_a_company_with_a_loss(site: Site) -> None:
    zinc = row_of(site, "Sample Zinc Co.")
    assert zinc["eps"]["actual"] == "-$0.02"
    # A percentage of a change from a profit to a loss says nothing.
    assert zinc["eps"]["year_ago"]["difference"] == "$0.05"
    assert (zinc["eps_gap_percent"], zinc["guidance"]) == (-300.0, "lowered")
    cost = detail(site, "RPT000401")["figures"][2]
    assert (cost["estimate"]["direction"], cost["estimate"]["good"]) == ("above", False)


def test_a_company_of_my_names_with_no_report(site: Site) -> None:
    site.user = ANALYST
    rows = season(site, mine=True)["rows"]
    assert [(row["ticker"], row["document_id"]) for row in rows] == [
        ("ZZPL", "RPT000202"),
        ("ZZRL", "RPT000124"),
        ("ZZRH", None),
    ]
    site.user = KEEPER
    assert season(site, mine=True)["rows"] == []


def test_results_on_a_restricted_company(site: Site) -> None:
    found = season(site)
    assert BANK not in [row["company_key"] for row in found["rows"]]
    assert "ZZBK" not in str(found)
    reply = site.get("/api/results/RPT000301")
    assert (reply.status_code, reply.json()["error"]["code"]) == (403, "restricted")
    rows = site.run(rows_of, site.files, "restricted.jsonl")
    rail = {**next(row for row in rows if row["company_key"] == BANK), "company_key": RAIL}
    site.run(put_rows, site.files, "restricted.jsonl", [*rows, rail])
    found = season(site, mine=True)
    assert found["restricted"] == ["ZZRL"]
    assert "Sample Rail Co." not in str(found)
    assert site.get("/api/results/RPT000124").status_code == 403


def test_a_role_that_reads_no_equity_research(site: Site) -> None:
    row = {"role": "analyst", "research_areas": ["ficc"], "doc_kinds": None}
    site.run(put_rows, site.files, "entitlements.jsonl", [row])
    assert season(site, mine=True)["rows"] == []
    assert site.get("/api/results/RPT000124").status_code == 404


def test_results_of_a_replaced_version(site: Site) -> None:
    edit(site, "RPT000124", version=2)
    assert "RPT000124" not in str(season(site))
    assert site.get("/api/results/RPT000124").status_code == 404


def test_a_store_with_no_results(site: Site) -> None:
    for path in (RESULTS, "releases.jsonl"):
        site.run(put_rows, site.files, path, [])
    found = season(site)
    assert (found["quarters"], found["quarter"], found["rows"]) == ([], None, [])
    assert site.get("/api/results/RPT000123").status_code == 404
    assert site.get("/api/results", quarter="2025-Q5").status_code == 422


def test_the_results_of_one_report(site: Site) -> None:
    found = detail(site)
    assert found["summary"] == (
        "Against our estimate: Revenue 2.5% above, EPS $0.04 above, Operating margin 1 point above."
    )
    assert [one["label"] for one in found["reports"]] == ["Q2 2025", "Q1 2025"]
    assert found["reasons"][2]["management"] is True
    assert found["one_offs"][0]["without"] == "Without it, EPS was $0.62: $0.02 above our estimate."
    assert [one["position"] for one in found["guidance"]] == [
        "0.2 points above",
        "Within the range",
    ]
    numbers = [one["no"] for one in found["sources"]]
    assert numbers == list(range(1, len(numbers) + 1))
    changes = {one["name"]: one for one in found["changes"]}
    assert changes["Price target"]["before"] == "$36.00"
    assert changes["Guidance: Volume growth, 2025"]["before"] == "3% to 4%"
    assert changes["Guidance: Capital spending, $M, 2025"]["change"] == "held"
    # The target before comes from another report, and its source opens that one.
    places = {found["sources"][no - 1]["document_id"] for no in changes["Price target"]["sources"]}
    assert places == {"RPT000123", "RPT000124"}


def test_the_part_of_the_growth(site: Site) -> None:
    rows = detail(site)["segments"]["rows"]
    assert [row["share"] for row in rows] == ["72%", "-7%", "34%"]
    said = next(
        row for row in site.run(rows_of, site.files, RESULTS) if row["document_id"] == "RPT000124"
    )["segments"]
    # Two of three parts are not the whole company: a part of its growth would be wrong.
    edit(site, "RPT000124", segments={**said, "rows": said["rows"][:2]})
    assert [row["share"] for row in detail(site)["segments"]["rows"]] == [None, None]


def test_the_quarters_of_a_chart(site: Site) -> None:
    history = {one["name"]: one["points"] for one in detail(site)["history"]}
    assert [point["quarter"] for point in history["Revenue, $M"]] == [
        "Q2 2024",
        "Q3 2024",
        "Q4 2024",
        "Q1 2025",
        "Q2 2025",
    ]
    assert "Carloads, thousands" not in history  # two quarters, with a gap between them
    assert detail(site, "RPT000202")["history"] == []


def test_a_report_with_no_estimate(site: Site) -> None:
    found = detail(site, "RPT000202")
    assert found["summary"].startswith("Against last year: Revenue 2.0% above, EPS 4.1% below")
    assert all(one["estimate"] is None for one in found["figures"])


@pytest.mark.parametrize(
    ("actual", "year_ago", "stated", "disagrees"),
    [
        (0.64, 0.55, 21, True),
        (0.64, 0.55, 16, False),
        (0.64, 0.55, 18, False),  # 0.644 against 0.546 is 17.9%
        (912, 851, 7.2, False),
        (912, 851, 9, True),
        (-0.02, 0.03, 18, False),  # no percentage to compare with
        (0.64, None, 18, False),
    ],
)
def test_a_report_that_disagrees_with_itself(
    actual: float, year_ago: float | None, stated: float, disagrees: bool
) -> None:
    one = ResultMeasure(
        name="EPS",
        kind="eps",
        unit="per_share",
        page=1,
        actual=actual,
        year_ago=year_ago,
        stated_growth=stated,
    )
    assert (_conflict(one) is not None) is disagrees


def test_an_amount_that_is_rounded_more_than_that_of_the_year_before() -> None:
    cash = {"name": "Cash flow", "kind": "other", "unit": "amount", "page": 1, "year_ago": 1.24}
    for stated, disagrees in ((-42, False), (-30, True)):
        one = ResultMeasure.model_validate({**cash, "actual": 0.7, "stated_growth": stated})
        assert (_conflict(one) is not None) is disagrees


def test_lower_costs_are_no_cut_of_guidance() -> None:
    guide = {"period": "2025", "unit": "amount", "page": 1, "low": 1, "high": 2}
    cost = {**guide, "name": "Net cash unit costs", "change": "lowered"}
    sales = {**guide, "name": "Net sales", "change": "raised"}
    said = {"document_id": "RPT000001", "version": 1, "prompt_version": "results@1"}
    for guidance, shown in (([cost], "given"), ([cost, sales], "raised")):
        row = ReportResults.model_validate({**said, "guidance": guidance})
        assert _guidance_of(row) == shown


def test_the_values_of_a_row_are_written_alike() -> None:
    one = ResultMeasure(
        name="Revenue",
        kind="revenue",
        unit="amount",
        unit_label="$M",
        page=1,
        actual=1312,
        estimate=1306.5,
    )
    figure = _figure(one, "USD", 1)
    assert (figure.name, figure.actual) == ("Revenue, $M", "1,312.0")
    assert figure.estimate and figure.estimate.text == "1,306.5"


RAIL_RELEASE = "SEC-0000000001-25-000101"
HOLDINGS_RELEASE = "SEC-0000000002-25-000077"


def test_a_company_with_a_release_and_no_report(site: Site) -> None:
    row = row_of(site, "Sample Rail Holdings Co.", quarter="2025-Q1")
    assert (row["release"], row["document_id"], row["price_target"]) == (
        True,
        HOLDINGS_RELEASE,
        None,
    )
    assert (row["eps"]["actual"], row["eps"]["estimate"], row["sector"]) == (
        "$0.21",
        None,
        "Transportation",
    )
    found = detail(site, HOLDINGS_RELEASE)
    assert found["summary"].startswith("Against last year: Revenue")
    assert found["url"] == found["sources"][0]["url"]
    assert [one["name"] for one in found["changes"]] == ["Guidance: Capital spending, $M, 2025"]
    assert found["release_id"] is None


def test_a_company_with_a_release_and_a_report(site: Site) -> None:
    row = row_of(site, "Sample Rail Co.")
    assert (row["release"], row["document_id"]) == (False, "RPT000124")
    found = detail(site)
    assert (found["release_id"], found["url"]) == (RAIL_RELEASE, None)
    shown = detail(site, RAIL_RELEASE)
    # The release stands for its quarter in its own list of quarters, and nowhere else.
    assert [one["document_id"] for one in shown["reports"]] == [RAIL_RELEASE, "RPT000125"]
    assert [one["document_id"] for one in found["reports"]] == ["RPT000124", "RPT000125"]


def test_a_release_of_a_company_that_is_restricted_now(site: Site) -> None:
    rows = site.run(rows_of, site.files, "restricted.jsonl")
    held = {**next(row for row in rows if row["company_key"] == BANK), "company_key": HOLDINGS}
    site.run(put_rows, site.files, "restricted.jsonl", [*rows, held])
    assert HOLDINGS_RELEASE not in str(season(site, quarter="2025-Q1"))
    reply = site.get(f"/api/results/{HOLDINGS_RELEASE}")
    assert (reply.status_code, reply.json()["error"]["code"]) == (403, "restricted")
    # A release that names a restricted company is closed too.
    edited = [
        row | {"named_company_keys": [BANK]}
        for row in site.run(rows_of, site.files, "releases.jsonl")
    ]
    site.run(put_rows, site.files, "releases.jsonl", edited)
    assert site.get(f"/api/results/{RAIL_RELEASE}").status_code == 403


def test_a_release_for_a_role_with_no_equity_research(site: Site) -> None:
    row = {"role": "analyst", "research_areas": ["ficc"], "doc_kinds": None}
    site.run(put_rows, site.files, "entitlements.jsonl", [row])
    assert site.get(f"/api/results/{HOLDINGS_RELEASE}").status_code == 404
