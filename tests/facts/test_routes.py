"""The lookup routes (docs/specs/11-lookups.md, 13 and 14)."""

import gzip
import hashlib
import json
from dataclasses import replace
from typing import Any

import pytest

from app.adapters.fake_files import MemoryFileStore
from app.facts import lookups
from app.models.base import Role
from app.models.loading import CatalogDocument
from app.policy.snapshot import current_snapshot
from app.ports import Ports, ports, set_ports
from contracts.ports import Unavailable
from tests.conftest import TestClock
from tests.contract.schemas import check_api
from tests.facts.catalogue import (
    BANK,
    BOXES,
    CATALOGUE,
    HOLDINGS,
    PIPELINES,
    RAIL,
    box,
    change,
    code,
    document,
    name,
    put_rows,
    put_summary,
    rows_of,
)
from tests.facts.conftest import ANALYST, KEEPER, Site

RESTRICTED, ENTITLEMENTS = "restricted.jsonl", "entitlements.jsonl"
COMPANIES = "companies.jsonl"


def ids(site: Site, **query: Any) -> list[str]:
    reply = site.get("/api/reports", **query)
    assert reply.status_code == 200
    check_api("ReportList", reply.json())
    found = [item["document_id"] for item in reply.json()["items"]]
    assert reply.json()["total"] == len(found) or "page_size" in query or "page" in query
    return found


def failed(reply: Any, status: int, error: str) -> None:
    check_api("Error", reply.json())
    assert (reply.status_code, reply.json()["error"]["code"]) == (status, error)
    assert set(reply.json()) == {"error"}


def grant(site: Site, role: Role, areas: list[str], doc_kinds: list[str] | None = None) -> None:
    row = {"role": role, "research_areas": areas, "doc_kinds": doc_kinds}
    site.run(put_rows, site.files, ENTITLEMENTS, [row])
    site.user = ANALYST.model_copy(update={"role": role})


# --- Reports -------------------------------------------------------------------

LISTED = [  # newest first; RPT000301 and RPT000501 name a restricted company
    "RPT000602",
    "RPT000124",
    "RPT000123",
    "RPT000601",
    "RPT000401",
    "RPT000202",
    "RPT000125",
    "RPT000201",
]


def test_the_list_and_its_order(site: Site) -> None:
    assert ids(site) == LISTED
    item = site.get("/api/reports").json()["items"][1]
    assert (item["company_names"], item["tickers"]) == (["Sample Rail Co."], ["ZZRL"])
    assert item["has_summary"]
    same_time = [document("B", company_keys=[]), document("A", company_keys=[])]
    site.run(put_rows, site.files, CATALOGUE, same_time)
    assert ids(site) == ["A", "B"]


def test_a_sector_note_that_names_a_restricted_company(site: Site) -> None:
    assert "RPT000501" not in ids(site)
    for path in ("/api/reports/RPT000501", "/api/reports/RPT000501/file"):
        reply = site.get(path)
        failed(reply, 403, "restricted")
        assert "Region" not in reply.text and "%PDF" not in reply.text


def test_a_title_with_a_name_that_entered_the_list_after_the_load(site: Site) -> None:
    """The catalogue row has no key of the company: the title closes the report."""
    title = site.get("/api/reports/RPT000602").json()["title"]
    rows = [json.loads(line) for line in site.run(site.files.get, "facts", COMPANIES).splitlines()]
    row = {"company_key": PIPELINES, "effective_from": "2025-01-01T00:00:00Z", "effective_to": None}
    site.run(put_rows, site.files, RESTRICTED, [row])
    assert "RPT000602" in ids(site)
    named = [r | {"aliases": [title]} if r["company_key"] == PIPELINES else r for r in rows]
    site.run(put_rows, site.files, COMPANIES, named)
    assert "RPT000602" not in ids(site)
    failed(site.get("/api/reports/RPT000602"), 403, "restricted")


def test_a_ficc_report_that_names_a_restricted_company(site: Site) -> None:
    """Scenario: A FICC report that names a restricted company."""
    row = {"company_key": RAIL, "effective_from": "2025-01-01T00:00:00Z", "effective_to": None}
    site.run(put_rows, site.files, RESTRICTED, [row])
    assert "RPT000602" not in ids(site)
    failed(site.get("/api/reports/RPT000602"), 403, "restricted")


def test_a_company_that_enters_the_lists_after_its_report_was_loaded(site: Site) -> None:
    async def load() -> None:
        # What the loader leaves for a ticker that the company list does not have.
        late = document("RPT000701", company_keys=[], tickers=["zznw"])
        content = b"%PDF late"
        late["file_hash"] = hashlib.sha256(content).hexdigest()
        stated = box(late | {"company_keys": [None]}, 1, 12.0, ticker="ZZNW", exchange="XZZA")
        await put_rows(site.files, CATALOGUE, [*await rows_of(site.files, CATALOGUE), late])
        await put_rows(site.files, BOXES, [*await rows_of(site.files, BOXES), stated])
        await site.files.put("raw", "reports/RPT000701.pdf", content)

    async def restrict() -> None:
        companies = await rows_of(site.files, "companies.jsonl")
        new = {"company_key": "ZZNW:XZZA", "ticker": "ZZNW", "name": "Sample New Co."}
        companies.append(companies[0] | new | {"aliases": []})
        await put_rows(site.files, "companies.jsonl", companies)
        row = {"company_key": "ZZNW:XZZA", "effective_from": "2025-01-01T00:00:00Z"}
        await put_rows(site.files, RESTRICTED, [row | {"effective_to": None}])

    site.run(load)
    assert "RPT000701" in ids(site)
    # A box with no company key is not shown, also while nothing is restricted.
    assert site.get("/api/reports/RPT000701").json()["key_facts"] == []
    site.run(change, site.files, CATALOGUE, "RPT000701", first_pages=PAGES)
    assert site.get("/api/reports/RPT000701").json()["key_facts"] == []
    assert site.get("/api/reports/RPT000701/file").status_code == 200

    site.run(restrict)
    assert "RPT000701" not in ids(site)
    failed(site.get("/api/reports/RPT000701"), 403, "restricted")
    failed(site.get("/api/reports/RPT000701/file"), 403, "restricted")


def test_a_restriction_ends(site: Site, clock: TestClock) -> None:
    row = {"company_key": BANK, "effective_from": "2025-08-01T00:00:00Z"}
    site.run(put_rows, site.files, RESTRICTED, [row | {"effective_to": "2025-09-26T09:00:30Z"}])
    assert "RPT000301" not in ids(site)
    clock.advance(seconds=30)
    assert {"RPT000301", "RPT000501"} < set(ids(site))


@pytest.mark.parametrize(
    "path",
    [
        "/api/reports",
        "/api/reports/facets",
        "/api/reports/RPT000123",
        "/api/reports/RPT000123/file",
        "/api/coverage",
        "/api/companies?q=zz",
        "/api/my-list",
    ],
)
def test_the_snapshot_is_stale(site: Site, clock: TestClock, path: str) -> None:
    assert site.client.get(path).status_code == 200
    clock.advance(seconds=61)
    failed(site.client.get(path), 500, "service_problem")


def test_two_filters(site: Site) -> None:
    site.run(change, site.files, CATALOGUE, "RPT000125", doc_kind="Event note")
    assert ids(site, company=RAIL, doc_kind="COMPANY report") == ["RPT000124", "RPT000123"]


def test_each_filter(site: Site) -> None:
    assert ids(site, sector="energy") == ["RPT000202", "RPT000201"]
    assert ids(site, region="region b") == []
    assert ids(site, analyst="an_02") == ["RPT000602", "RPT000601", "RPT000401"]
    assert ids(site, research_area="economics") == ["RPT000601"]
    # A day is a whole UTC day at both ends.
    assert ids(site, published_from="2025-09-12", published_to="2025-09-18") == [
        "RPT000601",
        "RPT000401",
    ]


def test_only_ficc_reports(site: Site) -> None:
    (item,) = site.get("/api/reports", research_area="ficc").json()["items"]
    assert (item["document_id"], item["company_names"]) == ("RPT000602", [])


def test_a_value_that_no_report_has(site: Site) -> None:
    reply = site.get("/api/reports", sector="No such sector")
    assert (reply.status_code, reply.json()["total"], reply.json()["items"]) == (200, 0, [])


def test_a_page_after_the_last(site: Site) -> None:
    assert ids(site, page_size=3, page=3) == LISTED[6:]
    reply = site.get("/api/reports", page_size=3, page=4).json()
    assert (reply["total"], reply["items"]) == (8, [])


def test_an_invalid_request(site: Site) -> None:
    for query in ({"page_size": 101}, {"published_from": "yesterday"}, {"page": 0}):
        failed(site.get("/api/reports", **query), 422, "invalid_request")


def test_a_reason_and_an_industry(site: Site) -> None:
    site.run(change, site.files, CATALOGUE, "RPT000125", report_reason="Rating change")
    assert ids(site, report_reason="rating CHANGE") == ["RPT000125"]
    assert ids(site, industry="pipelines") == ["RPT000202", "RPT000201"]
    assert ids(site, report_reason="Rating change", industry="Pipelines") == []
    (item,) = site.get("/api/reports", report_reason="Rating change").json()["items"]
    assert (item["report_reason"], item["industry"]) == ("Rating change", "Railways")
    facets = site.get("/api/reports/facets").json()
    assert facets["report_reasons"] == ["Rating change"]


def test_an_industry_from_the_coverage_list(site: Site) -> None:
    assert site.get("/api/reports/RPT000123").json()["industry"] == "Railways"
    # No company, so no row of the coverage list: only the report itself can state one.
    assert site.get("/api/reports/RPT000601").json()["industry"] is None
    site.run(change, site.files, CATALOGUE, "RPT000123", industry="Freight")
    assert site.get("/api/reports/RPT000123").json()["industry"] == "Freight"
    assert ids(site, industry="railways") == ["RPT000124", "RPT000125"]
    assert "Freight" in site.get("/api/reports/facets").json()["industries"]


def test_a_row_that_was_written_before_the_two_fields_existed(site: Site) -> None:
    # `document` of tests/facts/catalogue.py writes rows with neither field.
    (row,) = [
        row for row in site.run(rows_of, site.files, CATALOGUE) if row["document_id"] == "RPT000124"
    ]
    assert "report_reason" not in row and "industry" not in row
    reply = site.get("/api/reports/RPT000124").json()
    check_api("ReportDetail", reply)
    assert reply["report_reason"] is None


PAGES: dict[str, Any] = {
    "prompt_version": "1",
    "headline": "A strong quarter",
    "company_name": "Sample Quarry Inc.",
    "ticker": "ZZQQ",
    "analysts": ["Analyst A", "Analyst Z"],
    "rating": "Speculative Buy",
    "previous_rating": "Hold",
    "price_target": 5.5,
    "previous_price_target": 4.75,
    "currency": "CAD",
    "facts_page": 2,
    "subject": "Fund",
    "frequency": "Monthly",
    "series": "Morning Note",
}


def test_what_the_first_pages_state(site: Site) -> None:
    site.run(change, site.files, CATALOGUE, "RPT000601", first_pages=PAGES)
    reply = site.get("/api/reports/RPT000601").json()
    check_api("ReportDetail", reply)
    assert (reply["headline"], reply["company"]) == ("A strong quarter", None)
    assert reply["stated_company"] == "Sample Quarry Inc. (ZZQQ)"
    assert (reply["subject"], reply["frequency"], reply["series"]) == (
        "Fund",
        "Monthly",
        "Morning Note",
    )
    names = [analyst["name"] for analyst in reply["analysts"]]
    assert names.count("Analyst A") == 1 and names[-1] == "Analyst Z"
    assert [(fact["name"], fact["value"], fact["page"]) for fact in reply["key_facts"]] == [
        ("rating", "Speculative Buy", 2),
        ("previous_rating", "Hold", 2),
        ("price_target", "CAD 5.50", 2),
        ("previous_price_target", "CAD 4.75", 2),
    ]
    for query in (
        {"subject": "fund"},
        {"frequency": "monthly"},
        {"series": "morning note"},
        {"analyst": "Analyst Z"},
        {"name": "strong quarter"},
    ):
        assert ids(site, **query) == ["RPT000601"], query
    (item,) = site.get("/api/reports", series="Morning Note").json()["items"]
    assert (item["company_names"], item["tickers"]) == (["Sample Quarry Inc."], ["ZZQQ"])
    facets = site.get("/api/reports/facets").json()
    check_api("ReportFacets", facets)
    assert (facets["subjects"], facets["frequencies"]) == (["Fund"], ["Monthly"])
    assert facets["series"] == ["Morning Note"]
    assert {"analyst_key": "Analyst Z", "name": "Analyst Z"} in facets["analysts"]


def test_the_box_goes_before_the_first_pages(site: Site) -> None:
    before = site.get("/api/reports/RPT000123").json()
    pages = PAGES | {"headline": before["title"].upper()}
    site.run(change, site.files, CATALOGUE, "RPT000123", first_pages=pages)
    reply = site.get("/api/reports/RPT000123").json()
    assert (reply["headline"], reply["stated_company"]) == (None, None)
    added = [fact for fact in reply["key_facts"] if fact not in before["key_facts"]]
    assert [fact["name"] for fact in added] == ["previous_rating"]
    assert len(reply["key_facts"]) == len(before["key_facts"]) + 1


def test_a_part_of_the_title_or_of_the_file_name(site: Site) -> None:
    site.run(change, site.files, CATALOGUE, "RPT000125", title="Notes from the Investor Day")
    assert ids(site, name="investor_day") == ["RPT000125"]
    assert ids(site, name="  Investor   DAY ") == ["RPT000125"]
    assert ids(site, name="rpt000125.PDF") == ["RPT000125"]
    assert ids(site, name="rpt00012", company=RAIL) == ["RPT000124", "RPT000123", "RPT000125"]
    assert ids(site, name="no such words") == []
    # Only signs that the filter drops: no filter is left.
    assert ids(site, name=" _-") == LISTED
    failed(site.get("/api/reports", name="x" * 101), 422, "invalid_request")


def test_a_report_that_names_other_companies(site: Site) -> None:
    site.run(change, site.files, CATALOGUE, "RPT000123", named_company_keys=[RAIL, PIPELINES])
    reply = site.get("/api/reports/RPT000123").json()
    check_api("ReportDetail", reply)
    assert [company["ticker"] for company in reply["mentioned_companies"]] == ["ZZPL"]
    assert site.get("/api/reports/RPT000124").json()["mentioned_companies"] == []


def test_a_sector_with_restricted_reports_only(site: Site) -> None:
    reply = site.get("/api/reports/facets").json()
    check_api("ReportFacets", reply)
    assert reply == {
        "research_areas": ["economics", "equity", "ficc"],
        "doc_kinds": ["Company report", "Economics note", "Rates note"],
        "report_reasons": [],
        # No industry of the bank: its only report is restricted.
        "industries": ["Metals and mining", "Pipelines", "Railways"],
        "sectors": ["Energy", "Materials", "Transportation"],
        "subjects": [],
        "frequencies": [],
        "series": [],
        "regions": ["Region A"],
        "analysts": [
            {"analyst_key": "an_01", "name": "Analyst A"},
            {"analyst_key": "an_02", "name": "Analyst B"},
        ],
    }


def test_the_parts_of_a_report(site: Site) -> None:
    reply = site.get("/api/reports/RPT000123").json()
    check_api("ReportDetail", reply)
    assert reply["company"]["ticker"] == "ZZRL"
    assert reply["analysts"] == [{"analyst_key": "an_01", "name": "Analyst A"}]
    assert reply["summary"] == {
        "source": "analyst",
        "text": "Text 2 of RPT000123.",
        "page_from": 2,
        "page_to": 3,
    }
    assert [(fact["name"], fact["value"], fact["page"]) for fact in reply["key_facts"]] == [
        ("rating", name(1), 1),
        ("price_target", "$36.00", 1),
        ("previous_price_target", "$34.00", 1),
        ("price", "$30.00", 1),
        ("horizon", "12 months", 1),
    ]
    assert reply["newer_report"]["document_id"] == "RPT000124"
    assert site.get("/api/reports/RPT000124").json()["newer_report"] is None


def test_a_report_with_a_generated_summary(site: Site) -> None:
    summary = site.get("/api/reports/RPT000124").json()["summary"]
    assert (summary["source"], summary["page_from"], summary["page_to"]) == (
        "generated",
        None,
        None,
    )
    assert ports().models.calls == []  # type: ignore[attr-defined]


def test_a_report_with_no_first_page_box(site: Site) -> None:
    reply = site.get("/api/reports/RPT000601").json()
    check_api("ReportDetail", reply)
    assert (reply["key_facts"], reply["company"], reply["summary"]) == ([], None, None)
    assert not reply["has_summary"]


@pytest.fixture
def passage_reads(site: Site, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The paths of the passage files that the test reads, in their order."""
    get = site.files.get
    paths: list[str] = []

    async def counted(area: Any, path: str) -> bytes:
        if area == "passages":
            paths.append(path)
        return await get(area, path)

    monkeypatch.setattr(site.files, "get", counted)
    return paths


def summary_text(site: Site, number: str = "RPT000123") -> str | None:
    reply = site.get(f"/api/reports/{number}")
    assert reply.status_code == 200
    summary = reply.json()["summary"]
    return summary["text"] if summary else None


def test_a_report_that_is_opened_a_second_time(site: Site, passage_reads: list[str]) -> None:
    first = site.get("/api/reports/RPT000123").json()
    assert first["summary"]["text"] == "Text 2 of RPT000123."
    assert site.get("/api/reports/RPT000123").json() == first
    assert passage_reads == ["RPT000123/v1.json"]


def test_a_report_that_was_loaded_again(site: Site, passage_reads: list[str]) -> None:
    assert summary_text(site) == "Text 2 of RPT000123."
    # A run that stopped left version 1 unfinished, and the next run writes its file again.
    site.run(put_summary, site.files, "RPT000123_v1_0002", "Text of the second run.")
    site.run(change, site.files, CATALOGUE, "RPT000123", load_job_id="load_20250926_02")
    assert summary_text(site) == "Text of the second run."

    # One part of the key changes at each step: the version, then the summary passage.
    site.run(put_summary, site.files, "RPT000123_v2_0002", "Text of version 2.")
    site.run(change, site.files, CATALOGUE, "RPT000123", version=2)
    assert summary_text(site) is None  # the file of version 2 has another passage
    site.run(change, site.files, CATALOGUE, "RPT000123", summary_passage_id="RPT000123_v2_0002")
    assert summary_text(site) == "Text of version 2."
    site.run(put_summary, site.files, "RPT000123_v2_0003", "Another passage of version 2.")
    site.run(change, site.files, CATALOGUE, "RPT000123", summary_passage_id="RPT000123_v2_0003")
    assert summary_text(site) == "Another passage of version 2."
    assert summary_text(site) == "Another passage of version 2."
    assert passage_reads == ["RPT000123/v1.json", "RPT000123/v1.json", *["RPT000123/v2.json"] * 3]


def test_a_kept_summary_of_a_report_that_the_user_may_no_longer_read(
    site: Site, clock: TestClock, passage_reads: list[str]
) -> None:
    for number in ("RPT000123", "RPT000124"):
        assert summary_text(site, number) == f"Text 2 of {number}."
    clock.advance(days=1)  # Sample Pipelines Co. is restricted now, and RPT000123 names it
    site.run(site.files.stat, "facts", RESTRICTED)
    reply = site.get("/api/reports/RPT000123")
    failed(reply, 403, "restricted")
    assert "Text 2" not in reply.text

    grant(site, "trading", ["ficc"])
    reply = site.get("/api/reports/RPT000124")
    failed(reply, 404, "not_found")
    assert "Text 2" not in reply.text
    assert len(passage_reads) == 2


def test_the_summary_used_longest_ago_goes_first(
    site: Site, passage_reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert lookups._SUMMARIES_KEPT == 256  # the number of docs/specs/11-lookups.md
    monkeypatch.setattr(lookups, "_SUMMARIES_KEPT", 2)
    site.run(put_summary, site.files, "RPT000125_v1_0001", "Text of RPT000125.")
    site.run(change, site.files, CATALOGUE, "RPT000125", summary_passage_id="RPT000125_v1_0001")
    opened = ["RPT000123", "RPT000124", "RPT000123", "RPT000125", "RPT000123", "RPT000124"]
    for number in opened:
        assert summary_text(site, number)
    # RPT000123 is the older one and was used last, so RPT000124 went when RPT000125 came.
    read = ["RPT000123", "RPT000124", "RPT000125", "RPT000124"]
    assert passage_reads == [f"{number}/v1.json" for number in read]


def test_a_summary_that_the_file_does_not_hold_is_not_kept(
    site: Site, passage_reads: list[str]
) -> None:
    site.run(change, site.files, CATALOGUE, "RPT000125", summary_passage_id="RPT000125_v1_0001")
    assert summary_text(site, "RPT000125") is None  # no passage file
    site.run(put_summary, site.files, "RPT000125_v1_0009", "Another passage.")
    assert summary_text(site, "RPT000125") is None  # a file with no such passage
    site.run(put_summary, site.files, "RPT000125_v1_0001", "Text of RPT000125.")
    assert summary_text(site, "RPT000125") == "Text of RPT000125."
    assert passage_reads == ["RPT000125/v1.json"] * 3


async def test_the_kept_summaries_of_two_file_stores_are_apart(ports: Ports) -> None:
    """The same row in two stores, as in two tests: each store gives its own text."""
    passage_id = "RPT000123_v1_0002"
    row = CatalogDocument.model_validate(document("RPT000123", summary_passage_id=passage_id))
    for text in ("Text of the first store.", "Text of the second store."):
        store = MemoryFileStore()
        await put_summary(store, passage_id, text)
        set_ports(replace(ports, files=store))
        summary = await lookups._summary(row)
        assert summary and summary.text == text


def test_a_withdrawn_report(site: Site) -> None:
    async def withdraw() -> None:
        path = "metadata/publishing.jsonl"
        rows = await rows_of(site.files, path, "raw")
        rows[0]["withdrawn"] = True
        await put_rows(site.files, path, rows, "raw")

    assert site.get("/api/reports/RPT000123").status_code == 200
    site.run(withdraw)
    failed(site.get("/api/reports/RPT000123"), 404, "not_found")
    failed(site.get("/api/reports/RPT000123/file"), 404, "not_found")
    assert "RPT000123" not in ids(site)


def file_of(site: Site, number: str, tag: str = "") -> Any:
    """The reply of `getReportFile`. With a tag: to a page that holds a file with that tag."""
    headers = {"If-None-Match": tag} if tag else {}
    return site.client.get(f"/api/reports/{number}/file", headers=headers)


def test_the_report_file(site: Site) -> None:
    reply = site.get("/api/reports/RPT000123/file")
    assert reply.content.startswith(b"%PDF")
    assert reply.headers["content-type"] == "application/pdf"
    assert reply.headers["content-disposition"] == "inline"
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert reply.headers["cache-control"] == "no-store"
    assert reply.headers["etag"] == f'"{hashlib.sha256(reply.content).hexdigest()}"'
    site.run(put_rows, site.files, CATALOGUE, [document("RPT999999")])
    failed(site.get("/api/reports/RPT999999/file"), 404, "not_found")


def test_a_file_that_was_replaced_and_not_loaded(site: Site) -> None:
    async def replace() -> None:
        restricted = await site.files.get("raw", "reports/RPT000301.pdf")
        await site.files.put("raw", "reports/RPT000124.pdf", restricted, overwrite=True)

    loaded = site.get("/api/reports/RPT000124/file")
    assert loaded.status_code == 200
    site.run(replace)
    failed(site.get("/api/reports/RPT000124/file"), 404, "not_found")
    # A page that holds the file that was loaded shows that file: the other bytes reach nobody.
    assert file_of(site, "RPT000124", loaded.headers["etag"]).status_code == 304


@pytest.fixture
def no_raw_read(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    get = site.files.get

    async def guarded(area: Any, path: str) -> bytes:
        assert area != "raw", "a byte of the file was read"
        return await get(area, path)

    monkeypatch.setattr(site.files, "get", guarded)


@pytest.mark.usefixtures("no_raw_read")
def test_a_path_in_the_identifier(site: Site) -> None:
    for number in ("..%2Fmetadata", "RPT000123.pdf", "RPT%20000123"):
        failed(site.get(f"/api/reports/{number}/file"), 404, "not_found")
    failed(site.get("/api/reports/RPT000301/file"), 403, "restricted")


def test_a_request_with_the_tag_of_the_file(site: Site, request: pytest.FixtureRequest) -> None:
    tag = file_of(site, "RPT000123").headers["etag"]
    request.getfixturevalue("no_raw_read")  # from here a read of the file fails the request
    # As a browser can send it: alone, as a weak tag, and in a list.
    for sent in (tag, f"W/{tag}", f'"0", {tag}', f'W/"0",W/{tag}'):
        reply = file_of(site, "RPT000123", sent)
        assert (reply.status_code, reply.content) == (304, b""), sent
        assert (reply.headers["etag"], reply.headers["cache-control"]) == (tag, "no-store")
        # It passed the envelope of every request, and the compression left it as it is.
        assert len(reply.headers["x-request-id"]) == 32
        assert reply.headers["x-content-type-options"] == "nosniff"
        assert "content-encoding" not in reply.headers


def test_a_tag_of_a_report_that_the_user_may_no_longer_read(
    site: Site, clock: TestClock, request: pytest.FixtureRequest
) -> None:
    numbers = ("RPT000123", "RPT000124", "RPT000202")
    tags = {number: file_of(site, number).headers["etag"] for number in numbers}
    path = "metadata/publishing.jsonl"
    rows = site.run(rows_of, site.files, path, "raw")
    site.run(put_rows, site.files, path, [rows[0] | {"withdrawn": True}, *rows[1:]], "raw")
    clock.advance(days=1)  # Sample Pipelines Co. is restricted now, and RPT000202 is on it
    site.run(site.files.stat, "facts", RESTRICTED)
    request.getfixturevalue("no_raw_read")  # from here a read of the file fails the request

    for number, status, error in (
        ("RPT000123", 404, "not_found"),
        ("RPT000202", 403, "restricted"),
    ):
        reply = file_of(site, number, tags[number])  # withdrawn, and restricted
        failed(reply, status, error)
        assert "etag" not in reply.headers  # a refusal does not say that the tag was right
    assert file_of(site, "RPT000124", tags["RPT000124"]).status_code == 304
    grant(site, "trading", ["ficc"])
    failed(file_of(site, "RPT000124", tags["RPT000124"]), 404, "not_found")


def test_a_tag_of_another_file(site: Site) -> None:
    first = file_of(site, "RPT000124")
    tag = first.headers["etag"]
    # The tag of another report, any tag, and the hash with no quotes: none names this file.
    for sent in (file_of(site, "RPT000123").headers["etag"], "*", tag.strip('"')):
        reply = file_of(site, "RPT000124", sent)
        assert (reply.status_code, reply.content) == (200, first.content), sent
        assert reply.headers["etag"] == tag

    content = b"%PDF loaded again"
    loaded = hashlib.sha256(content).hexdigest()
    site.run(site.files.put, "raw", "reports/RPT000124.pdf", content, overwrite=True)
    site.run(change, site.files, CATALOGUE, "RPT000124", file_hash=loaded)
    reply = file_of(site, "RPT000124", tag)
    assert (reply.status_code, reply.content) == (200, content)
    assert reply.headers["etag"] == f'"{loaded}"'


# --- What a role may read ---------------------------------------------------------


@pytest.mark.usefixtures("no_raw_read")
def test_a_link_to_a_report(site: Site) -> None:
    grant(site, "trading", ["ficc"])
    # The last one is restricted as well: the rule on access comes first.
    for number in ("RPT000123", "RPT999999", "RPT000301"):
        failed(site.get(f"/api/reports/{number}"), 404, "not_found")
        failed(site.get(f"/api/reports/{number}/file"), 404, "not_found")
    assert ids(site) == ["RPT000602"]


def test_a_role_with_one_research_area(site: Site) -> None:
    """Scenario: A role with one research area. And: A user with one research area (14)."""
    grant(site, "sales", ["equity"])
    assert not {"RPT000601", "RPT000602"} & set(ids(site))
    assert site.get("/api/reports/facets").json()["research_areas"] == ["equity"]


def test_a_role_with_some_report_types(site: Site) -> None:
    grant(site, "marketing", ["equity", "economics", "ficc"], ["Rates note"])
    assert ids(site) == ["RPT000602"]
    failed(site.get("/api/reports/RPT000123"), 404, "not_found")


def test_a_role_with_no_row(site: Site) -> None:
    site.user = ANALYST.model_copy(update={"role": "administrator"})
    assert ids(site) == []
    facets = site.get("/api/reports/facets").json()
    assert not any(facets.values())


def test_a_newer_report_that_the_user_may_not_read(site: Site) -> None:
    site.run(change, site.files, CATALOGUE, "RPT000124", doc_kind="Event note")
    grant(site, "sales", ["equity"], ["Company report"])
    assert site.get("/api/reports/RPT000123").json()["newer_report"] is None
    row = site.get("/api/coverage").json()["rows"][2]
    assert (row["ticker"], row["last_report_id"]) == ("ZZRL", "RPT000123")


# --- Coverage --------------------------------------------------------------------


def coverage(site: Site, **query: Any) -> dict[str, Any]:
    reply = site.get("/api/coverage", **query)
    assert reply.status_code == 200
    check_api("CoverageList", reply.json())
    found: dict[str, Any] = reply.json()
    return found


def tickers(reply: dict[str, Any]) -> list[str]:
    return [row["ticker"] for row in reply["rows"]]


def test_a_restricted_row(site: Site) -> None:
    reply = coverage(site)
    assert tickers(reply) == ["ZZBK", "ZZPL", "ZZRL", "ZZRH", "ZZ"]
    bank = reply["rows"][0]
    shown = {field: value for field, value in bank.items() if value is not None}
    assert shown == {
        "company_key": BANK,
        "company_name": "Sample Bank Co.",
        "ticker": "ZZBK",
        "sector": "Banks",
        "restricted": True,
    }
    assert reply["restricted_count"] == 1
    assert [(one["rating_code"], one["count"]) for one in reply["rating_mix"]] == [
        (code(1), 1),
        (code(2), 2),
        (code(3), 0),
        (code(4), 1),
    ]
    assert reply["as_of"] == "2025-09-26"
    assert "Banks" not in reply["facets"]["sectors"]
    assert code(3) not in [one["rating_code"] for one in reply["facets"]["ratings"]]


def test_a_row_of_the_coverage_list(site: Site) -> None:
    rail = coverage(site)["rows"][2]
    assert rail["rating_name"] == name(1)
    assert (rail["price_target"], rail["previous_price_target"]) == (38.0, 36.0)
    assert (rail["last_report_id"], rail["analyst_name"]) == ("RPT000124", "Analyst A")
    assert rail["last_report_at"] == "2025-09-26T06:00:00Z"


def test_a_model_score_beside_a_rating(site: Site) -> None:
    async def leave_out_one() -> None:
        rows = await rows_of(site.files, "model_scores.jsonl")
        assert BANK in [row["company_key"] for row in rows]  # the list has the restricted company
        await put_rows(site.files, "model_scores.jsonl", rows[:1] + rows[3:])

    site.run(leave_out_one)
    reply = coverage(site)
    scores = {row["ticker"]: row["model_score"] for row in reply["rows"]}
    assert scores == {"ZZBK": None, "ZZPL": None, "ZZRL": 0.62, "ZZRH": None, "ZZ": None}
    assert reply["model_scores_as_of"] == "2025-09-26"
    assert coverage(site, analyst="an_02")["model_scores_as_of"] is None  # no score is shown


def test_the_rating_filter(site: Site) -> None:
    reply = coverage(site, rating=code(3))  # the rating of the restricted company in the file
    assert (reply["rows"], reply["restricted_count"]) == ([], 0)
    reply = coverage(site, analyst="an_02")
    assert (tickers(reply), reply["restricted_count"]) == (["ZZ"], 0)
    reply = coverage(site, sector="Banks")
    assert (tickers(reply), reply["restricted_count"]) == (["ZZBK"], 1)


def test_the_filter_on_my_names(site: Site, clock: TestClock) -> None:
    assert tickers(coverage(site, mine=True)) == ["ZZPL", "ZZRL", "ZZRH"]
    clock.set(clock.moment.replace(day=27))  # Sample Pipelines Co. is restricted now
    site.run(site.files.stat, "facts", RESTRICTED)
    reply = coverage(site, mine=True)
    assert (tickers(reply), reply["restricted_count"]) == (["ZZRL", "ZZRH"], 0)
    site.user = KEEPER
    assert coverage(site, mine=True)["rows"] == []
    assert put(site, [BANK, RAIL]).status_code == 200
    reply = coverage(site, mine=True)
    assert (tickers(reply), reply["restricted_count"]) == (["ZZBK", "ZZRL"], 1)


def test_a_company_on_two_lists(site: Site) -> None:
    async def add() -> None:
        rows = await rows_of(site.files, "coverage.jsonl")
        twice = [row | {"analyst_key": "an_02"} for row in rows if row["analyst_key"] == "an_01"]
        again = [row | {"analyst_key": "an_01"} for row in rows if row["company_key"] == BANK]
        await put_rows(site.files, "coverage.jsonl", [*rows, *twice, *again])

    site.run(add)
    reply = coverage(site)
    assert tickers(reply).count("ZZBK") == 1 and tickers(reply).count("ZZRL") == 2
    assert reply["restricted_count"] == 1


def test_the_box_of_a_report_that_names_a_restricted_company(site: Site, clock: TestClock) -> None:
    clock.advance(days=1)  # Sample Pipelines Co. is restricted now, and RPT000123 names it
    site.run(site.files.stat, "facts", RESTRICTED)
    failed(site.get("/api/reports/RPT000123"), 403, "restricted")
    assert "RPT000123" not in ids(site)

    facts = site.get("/api/reports/RPT000124").json()["key_facts"]
    assert {"name": "previous_price_target", "value": "$36.00", "page": 1} in facts
    rail = next(row for row in coverage(site)["rows"] if row["ticker"] == "ZZRL")
    assert (rail["previous_price_target"], rail["last_report_id"]) == (36.0, "RPT000124")

    async def stated(company_key: str) -> list[Any]:
        held = current_snapshot()
        found = []
        for lookup in (lookups.price_target, lookups.rating_history):
            found += (await lookup(held, "analyst", company_key)).facts
        return [fact for fact in found if fact.source.kind == "report_box"]

    found = site.run(stated, RAIL)
    assert [fact.value for fact in found if "price_target" in fact.type] == [36.0, 34.0, 36.0, 38.0]
    # A box holds its own company only, and those of the restricted company give nothing.
    assert {fact.company_key for fact in found} == {RAIL}
    assert site.run(stated, PIPELINES) == []


def test_a_report_box_of_a_version_that_is_not_live(site: Site) -> None:
    async def add() -> None:
        rows = await rows_of(site.files, CATALOGUE)
        live = next(row for row in rows if row["document_id"] == "RPT000123")
        replaced = live | {"status": "replaced"}
        live["version"] = 2
        # Version 3 never went live, and RPT000126 is not in the catalogue.
        never = live | {"version": 3, "status": "loading"}
        unknown = document("RPT000126", published_at="2025-09-26T08:00:00Z")
        boxes = [
            one for one in await rows_of(site.files, BOXES) if one["document_id"] != "RPT000123"
        ]
        boxes = [
            box(replaced, 4, 91.0),
            box(never, 4, 93.0),
            box(unknown, 4, 94.0),
            box(live, 1, 36.0),
            *boxes,
        ]
        await put_rows(site.files, CATALOGUE, [replaced, *rows, never])
        await put_rows(site.files, BOXES, boxes)

    site.run(add)
    # The previous target of the coverage list, and the key facts of the report and of a newer one.
    assert coverage(site)["rows"][2]["previous_price_target"] == 36.0
    for number, target, previous in (
        ("RPT000123", "$36.00", "$34.00"),
        ("RPT000124", "$38.00", "$36.00"),
    ):
        facts = site.get(f"/api/reports/{number}").json()["key_facts"]
        values = {fact["name"]: fact["value"] for fact in facts}
        assert (values["price_target"], values["previous_price_target"]) == (target, previous)

    async def stated() -> list[Any]:
        held = current_snapshot()
        found = []
        for lookup in (lookups.current_rating, lookups.price_target, lookups.rating_history):
            found += (await lookup(held, "analyst", RAIL)).facts
        return found

    found = site.run(stated)
    assert {fact.value for fact in found if fact.type == "previous_rating"} == {code(2)}
    assert {fact.value for fact in found if fact.type == "previous_price_target"} == {36.0}
    history = [fact for fact in found if fact.source.kind == "report_box"]
    assert {fact.value for fact in history} == {code(1), code(2), 34.0, 36.0, 38.0}


def test_the_coverage_screen_without_access(site: Site) -> None:
    grant(site, "trading", ["economics"])
    reply = coverage(site)
    assert (reply["rows"], reply["rating_mix"], reply["restricted_count"]) == ([], [], 0)
    assert reply["facets"] == {"sectors": [], "ratings": [], "analysts": []}


def test_the_report_types_do_not_matter_for_the_coverage_list(site: Site) -> None:
    grant(site, "marketing", ["equity"], ["Sector note"])
    rail = coverage(site)["rows"][2]
    assert rail["price_target"] == 38.0
    # The boxes and the reports of another type are left out.
    assert (rail["previous_price_target"], rail["last_report_id"]) == (None, None)


# --- "My names" and the type-ahead ---------------------------------------------------


def put(site: Site, keys: list[str]) -> Any:
    return site.client.put("/api/my-list", json={"company_keys": keys})


KEPT = lookups.user_list_path(KEEPER)


def my_names(site: Site) -> list[str]:
    reply = site.get("/api/my-list")
    assert reply.status_code == 200
    return [one["ticker"] for one in reply.json()["companies"]]


def put_file(site: Site, company_keys: Any) -> None:
    """A list file that this run of the application did not write: it is there at the start."""
    content = json.dumps({"company_keys": company_keys}).encode()
    site.run(site.files.put, "facts", KEPT, content, overwrite=True)


@pytest.fixture
def list_reads(site: Site, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The paths of the list files of users that the test reads, in their order."""
    get = site.files.get
    paths: list[str] = []

    async def counted(area: Any, path: str) -> bytes:
        if path.startswith("user_lists/"):
            paths.append(path)
        return await get(area, path)

    monkeypatch.setattr(site.files, "get", counted)
    return paths


def test_a_linked_account_tries_to_change_its_list(site: Site) -> None:
    reply = site.get("/api/my-list").json()
    check_api("MyList", reply)
    assert not reply["editable"]
    assert [one["company_key"] for one in reply["companies"]] == [RAIL, HOLDINGS, PIPELINES]
    failed(put(site, [RAIL]), 403, "list_not_editable")
    assert site.run(site.files.list, "facts", "user_lists/") == []


def test_no_coverage_list_is_loaded(site: Site) -> None:
    site.run(put_rows, site.files, "coverage.jsonl", [])
    reply = coverage(site)
    assert (reply["as_of"], reply["rows"], reply["restricted_count"]) == ("", [], 0)
    # The linked account keeps its own list then: it follows nothing.
    assert site.get("/api/my-list").json() == {"editable": True, "companies": []}
    assert put(site, [RAIL]).json()["editable"]
    assert [one["company_key"] for one in site.get("/api/my-list").json()["companies"]] == [RAIL]


def test_the_list_that_a_user_keeps(site: Site) -> None:
    site.user = KEEPER
    assert site.get("/api/my-list").json() == {"editable": True, "companies": []}
    # A restricted company is listed like any other, with no mark. A key given twice is kept once.
    reply = put(site, [RAIL, BANK, RAIL])
    check_api("MyList", reply.json())
    assert [one["ticker"] for one in reply.json()["companies"]] == ["ZZRL", "ZZBK"]
    assert put(site, [BANK]).status_code == 200
    assert [one["ticker"] for one in site.get("/api/my-list").json()["companies"]] == ["ZZBK"]


def test_an_unknown_company(site: Site) -> None:
    site.user = KEEPER
    failed(put(site, [RAIL, "ZZNO:XZZA"]), 422, "invalid_request")
    assert site.run(site.files.list, "facts", "user_lists/") == []


def test_another_users_list(site: Site) -> None:
    """Scenario: Another user's list: a request cannot name one."""
    site.user = KEEPER
    assert put(site, [RAIL]).status_code == 200
    (info,) = site.run(site.files.list, "facts", "user_lists/")
    assert info.path == f"user_lists/{KEEPER.user_key}.json"
    site.user = KEEPER.model_copy(update={"user_key": "u_sample0p03"})
    assert site.get("/api/my-list", user_key=KEEPER.user_key).json()["companies"] == []
    other = {"company_keys": [], "user_key": KEEPER.user_key}
    failed(site.client.put("/api/my-list", json=other), 422, "invalid_request")
    # Each of the two kept lists goes to its own user.
    assert put(site, [BANK]).status_code == 200
    assert my_names(site) == ["ZZBK"]
    site.user = KEEPER
    assert my_names(site) == ["ZZRL"]


def test_the_list_of_a_user_is_read_once(site: Site, list_reads: list[str]) -> None:
    site.user = KEEPER
    put_file(site, [RAIL])
    for _ in range(2):
        assert my_names(site) == ["ZZRL"]
    # The other uses: the filter of the coverage list, and the starters with their lookup.
    assert tickers(coverage(site, mine=True)) == ["ZZRL"]
    assert site.get("/api/starters", screen="coverage").json()["items"]
    assert list_reads == [KEPT]


def test_a_user_without_a_list_file(site: Site, list_reads: list[str]) -> None:
    site.user = KEEPER
    for _ in range(2):
        assert site.get("/api/my-list").json() == {"editable": True, "companies": []}
    assert coverage(site, mine=True)["rows"] == []
    assert list_reads == [KEPT]
    assert site.run(site.files.list, "facts", "user_lists/") == []


def test_a_changed_list_is_used_at_once(site: Site, list_reads: list[str]) -> None:
    site.user = KEEPER
    put_file(site, [RAIL])
    assert my_names(site) == ["ZZRL"]
    for company_keys, shown in (([BANK, RAIL], ["ZZBK", "ZZRL"]), ([], []), ([RAIL], ["ZZRL"])):
        assert put(site, company_keys).status_code == 200
        assert my_names(site) == shown
        assert tickers(coverage(site, mine=True)) == shown
    assert list_reads == [KEPT]  # the read before the first change, and none after a change
    assert json.loads(site.run(site.files.get, "facts", KEPT)) == {"company_keys": [RAIL]}


def test_a_list_that_could_not_be_stored(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.user = KEEPER
    assert put(site, [RAIL]).status_code == 200

    async def refuse(*_: Any, **__: Any) -> None:
        raise Unavailable("The file store did not answer.")

    with monkeypatch.context() as broken:
        broken.setattr(site.files, "put", refuse)
        failed(put(site, [BANK]), 500, "service_problem")
    assert my_names(site) == ["ZZRL"]


def test_a_save_whose_reply_was_lost(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    site.user = KEEPER
    assert put(site, [RAIL]).status_code == 200
    stored = site.files.put

    async def lost(*args: Any, **values: Any) -> None:
        await stored(*args, **values)
        raise Unavailable("The reply of the file store was lost.")

    with monkeypatch.context() as broken:
        broken.setattr(site.files, "put", lost)
        failed(put(site, [BANK]), 500, "service_problem")
    # The store holds the new list, so the next use reads it and does not give the old one.
    assert my_names(site) == ["ZZBK"]


def test_a_company_of_a_kept_list_becomes_restricted(
    site: Site, clock: TestClock, list_reads: list[str]
) -> None:
    def starters_on_it() -> list[str]:
        texts = [one["text"] for one in site.get("/api/starters", screen="ask").json()["items"]]
        assert texts
        return [text for text in texts if "ZZPL" in text or "Pipelines" in text]

    site.user = KEEPER
    assert put(site, [PIPELINES, RAIL]).status_code == 200
    reply = coverage(site, mine=True)
    assert (tickers(reply), reply["restricted_count"]) == (["ZZPL", "ZZRL"], 0)
    assert [row["rating_code"] for row in reply["rows"]] == [code(2), code(1)]
    assert starters_on_it()
    clock.set(clock.moment.replace(day=27))  # Sample Pipelines Co. is restricted now
    site.run(site.files.stat, "facts", RESTRICTED)
    reply = coverage(site, mine=True)
    assert (tickers(reply), reply["restricted_count"]) == (["ZZPL", "ZZRL"], 1)
    assert [row["rating_code"] for row in reply["rows"]] == [None, code(1)]
    assert not starters_on_it()

    # The same list, and a role that may not read equity research.
    row = {"role": "trading", "research_areas": ["economics"], "doc_kinds": None}
    site.run(put_rows, site.files, ENTITLEMENTS, [row])
    site.user = KEEPER.model_copy(update={"role": "trading"})
    assert coverage(site, mine=True)["rows"] == []
    assert my_names(site) == ["ZZPL", "ZZRL"]  # listed like any other company, with no mark
    assert list_reads == []  # the kept list at every use, and the rules of that moment on it


def test_the_oldest_kept_list_goes_first(
    site: Site, list_reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert lookups._USER_LISTS_KEPT == 1024  # the number of docs/specs/11-lookups.md
    monkeypatch.setattr(lookups, "_USER_LISTS_KEPT", 2)
    users = [KEEPER.model_copy(update={"user_key": f"u_sample0p0{n}"}) for n in (2, 3, 4)]
    for user in (users[0], users[1], users[2], users[1], users[0]):
        site.user = user
        assert my_names(site) == []
    # The second user was kept when the third came, and the first, the oldest, was not.
    read = [users[0], users[1], users[2], users[0]]
    assert list_reads == [lookups.user_list_path(user) for user in read]
    # A changed list keeps its place: the older list of the third user does not go for it.
    assert put(site, [RAIL]).status_code == 200
    site.user = users[2]
    assert my_names(site) == []
    assert len(list_reads) == len(read)


def test_a_list_file_that_is_not_valid_is_not_kept(site: Site, list_reads: list[str]) -> None:
    site.user = KEEPER
    put_file(site, RAIL)  # one key, and no list of keys
    failed(site.get("/api/my-list"), 500, "service_problem")
    put_file(site, [RAIL])
    assert my_names(site) == ["ZZRL"]
    assert list_reads == [KEPT, KEPT]


def typed(site: Site, text: str) -> list[str]:
    reply = site.get("/api/companies", q=text)
    assert reply.status_code == 200
    return [item["ticker"] for item in reply.json()["items"]]


def test_a_ticker_prefix(site: Site) -> None:
    assert typed(site, "zzr") == ["ZZRH", "ZZRL"]


def test_the_groups_and_the_length_of_the_type_ahead(site: Site) -> None:
    async def add() -> None:
        rows = await rows_of(site.files, "companies.jsonl")
        for number in range(12):
            ticker = f"ZZQ{number:02}"
            rows.append(
                rows[0]
                | {"company_key": f"{ticker}:XZZA", "ticker": ticker, "name": f"Sample Q{number}"}
                | {"aliases": ["Rail Q"] if number == 11 else []}
            )
        await put_rows(site.files, "companies.jsonl", rows)

    site.run(add)
    assert len(typed(site, "zz")) == 10
    # An alias that starts with the text comes before a name that holds it.
    assert typed(site, "RAIL") == ["ZZQ11", "ZZRH", "ZZRL"]


def test_one_character(site: Site) -> None:
    failed(site.get("/api/companies", q="z"), 422, "invalid_request")


def test_only_companies_with_a_report(site: Site) -> None:
    def offered() -> set[str]:
        items = site.get("/api/companies", q="sample", with_reports="true").json()["items"]
        return {item["company_key"] for item in items}

    async def add() -> None:
        rows = await rows_of(site.files, "companies.jsonl")
        new = {"company_key": "ZZNW:XZZA", "ticker": "ZZNW", "name": "Sample New Co."}
        await put_rows(site.files, "companies.jsonl", [*rows, rows[0] | new | {"aliases": []}])

    site.run(add)
    assert "ZZNW" in typed(site, "sample")
    assert RAIL in offered()
    assert BANK not in offered()  # restricted
    # Each company that is offered gives a report, and each one that is left out gives none.
    for item in site.get("/api/companies", q="sample").json()["items"]:
        key = item["company_key"]
        assert (key in offered()) == bool(site.get("/api/reports", company=key).json()["total"])


def test_a_restricted_company(site: Site) -> None:
    reply = site.get("/api/companies", q="sample bank").json()
    assert reply == {"items": [{"company_key": BANK, "name": "Sample Bank Co.", "ticker": "ZZBK"}]}


# --- A reply as it is sent (docs/specs/09-web-ui.md) ---------------------------------


def as_sent(site: Site, path: str, accepts: str = "gzip") -> tuple[Any, bytes]:
    """The reply, and its bytes as the server sent them: the client unpacks nothing."""
    with site.client.stream("GET", path, headers={"Accept-Encoding": accepts}) as reply:
        return reply, b"".join(reply.iter_raw())


def test_a_json_reply_of_the_api_is_sent_compressed(site: Site) -> None:
    for path in ("/api/coverage", "/api/reports"):
        reply, sent = as_sent(site, path)
        assert reply.headers["content-encoding"] == "gzip", path
        assert reply.headers["vary"] == "Accept-Encoding"
        assert reply.headers["content-length"] == str(len(sent))
        # It passed the envelope of every request: the headers of an API reply are on it.
        assert reply.headers["cache-control"] == "no-store"
        assert len(reply.headers["x-request-id"]) == 32
        # A request that does not accept gzip gets the same JSON, as it is.
        plain, whole = as_sent(site, path, "identity")
        assert "content-encoding" not in plain.headers
        assert plain.headers["content-length"] == str(len(whole))
        assert gzip.decompress(sent) == whole
        assert len(sent) * 2 < len(whole)
    # A reply under 1,000 bytes goes out as it is, also to a request that accepts gzip.
    small, sent = as_sent(site, "/api/my-list")
    assert "content-encoding" not in small.headers
    assert small.headers["content-length"] == str(len(sent))
    assert json.loads(sent) == site.get("/api/my-list").json()


def test_a_fault_in_the_compression(site: Site, monkeypatch: pytest.MonkeyPatch) -> None:
    """The envelope of every request is around the compression: it replies to the fault."""

    def fault(*_: Any, **__: Any) -> bytes:
        raise RuntimeError("no memory")

    monkeypatch.setattr(gzip, "compress", fault)
    reply = site.get("/api/coverage")
    failed(reply, 500, "service_problem")
    assert len(reply.headers["x-request-id"]) == 32
    assert reply.headers["cache-control"] == "no-store"


def test_the_file_of_a_report_is_not_compressed(site: Site) -> None:
    """Scenario: The stream of a turn and the file of a report are not compressed. Here the
    file; the stream is in tests/turns/test_turns.py."""
    reply, sent = as_sent(site, "/api/reports/RPT000123/file")
    assert reply.headers["content-type"] == "application/pdf"
    assert "content-encoding" not in reply.headers
    assert reply.headers["content-length"] == str(len(sent))
    assert len(sent) > 1000  # a JSON reply of this size is compressed
    assert sent == site.run(site.files.get, "raw", "reports/RPT000123.pdf")
