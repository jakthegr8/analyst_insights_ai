"""The fixture set of docs/specs/02-interfaces-and-fakes.md: fixed, invented, and whole."""

import email
import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app import clock
from app.models.answer import Claim
from app.models.input import (
    AccountsFile,
    Analyst,
    Company,
    CoverageRow,
    EntitlementRow,
    EstimateRow,
    GlossaryTerm,
    ModelScoreRow,
    PublishingRecord,
    Rating,
    RestrictedRow,
    StarterTemplate,
)
from fixtures import build
from fixtures.reports import REPORTS
from tests.conftest import FIXED_NOW, ROOT

FIXTURES = ROOT / "fixtures"
FACTS = FIXTURES / "store" / "facts"
RAW = FIXTURES / "store" / "raw"
DOCUMENT_IDS = [report.document_id for report in REPORTS]


def _rows(file: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in file.read_text().splitlines() if line.strip()]


def _parsed(document_id: str) -> dict[str, Any]:
    """The parsed file of a report: its name is the hash of the PDF."""
    digest = hashlib.sha256((RAW / "reports" / f"{document_id}.pdf").read_bytes()).hexdigest()
    parsed: dict[str, Any] = json.loads((FIXTURES / "parsed" / f"{digest}.json").read_text())
    return parsed


def _texts(document_id: str, kind: str = "paragraph") -> list[str]:
    return [e["text"] for e in _parsed(document_id)["elements"] if e["kind"] == kind]


def _tables(document_id: str) -> list[dict[str, Any]]:
    return [e for e in _parsed(document_id)["elements"] if e["kind"] == "table"]


def _box(document_id: str) -> dict[str, str]:
    """The first-page box of a company report: the first table, of two columns."""
    table = _tables(document_id)[0]
    assert table["page"] == 1 and table["header_rows"] == 0
    return {label: value for label, value in table["rows"]}


def _web_page(file: Path) -> str:
    """The HTML of a saved web page, also from inside an archive file."""
    if file.suffix == ".html":
        return file.read_text()
    archive = email.message_from_bytes(file.read_bytes())
    parts = [part for part in archive.walk() if part.get_content_type() == "text/html"]
    payload = parts[0].get_payload(decode=True)
    assert isinstance(payload, bytes)
    return payload.decode("utf-8")


# --- No real name -------------------------------------------------------------

_ENDING = re.compile(r"\b(?:Co\.|Inc\.|Corp\.|Ltd\.|PLC|LLC|Corporation|Incorporated|Company)")
_NAME_WORD = re.compile(r"^[A-Z][A-Za-z0-9&'\-]*$")
_TICKERS = (
    re.compile(r"\b([A-Z0-9.]{1,8}):[A-Z]{4}\b"),  # a company key
    re.compile(r"(?:Co\.|Inc\.|Corp\.|Ltd\.)\s+\(([A-Z0-9.]+)[,)]"),  # "… Co. (ZZRL)"
    re.compile(r"[Tt]icker\W+([A-Z0-9.]+)\b"),  # a field or a row of the box
    re.compile(r"Ticker</th><td>([A-Z0-9.]+)"),
)


def other_names(text: str) -> list[str]:
    """Company names that do not start with "Sample", and tickers that do not start with "ZZ"."""
    found = []
    for ending in _ENDING.finditer(text):
        name: list[str] = []
        for word in reversed(text[max(0, ending.start() - 80) : ending.start()].split()):
            start = re.split(r"[\"(>\[{]", word)[-1]  # a name can start after a quote or a tag
            if not _NAME_WORD.match(start):
                break
            name.insert(0, start)
            if start != word:
                break
        if name and "Sample" not in name:
            found.append(" ".join([*name, ending.group()]))
    for pattern in _TICKERS:
        found += [m.group(1) for m in pattern.finditer(text) if not m.group(1).startswith("ZZ")]
    return found


def _text_of(file: Path) -> str:
    if file.suffix == ".pdf":
        try:
            reader = PdfReader(file)
        except PdfReadError:
            return file.read_text()  # the text file with the ending of a PDF
        if reader.is_encrypted:
            return ""  # nobody keeps its password; it is a copy of the pages of RPT000401
        return "\n".join(page.extract_text() for page in reader.pages)
    if file.suffix == ".mhtml":
        return _web_page(file)
    return file.read_text()


def test_the_fixtures_hold_no_real_name() -> None:
    """Scenario: The fixtures hold no real name."""
    files = [
        file
        for file in sorted(FIXTURES.rglob("*"))
        if file.is_file() and "__pycache__" not in file.parts
    ]
    assert len(files) > 40
    found = {str(file.relative_to(ROOT)): other_names(_text_of(file)) for file in files}
    assert {file: names for file, names in found.items() if names} == {}


def test_the_name_check_finds_another_name() -> None:
    text = "Loans at Other Rail Co. (OTRL) grew. Its key is OTRL:XZZA. Sample Rail Co. (ZZRL) too."
    assert other_names(text) == ["Other Rail Co.", "OTRL", "OTRL"]
    assert other_names('{"ticker": "OT", "name": "Sample Zinc Co."}') == ["OT"]
    assert other_names("<tr><th>Ticker</th><td>OTRL</td></tr>") == ["OTRL"]
    assert other_names('Sample Research | Company report. "ticker": null') == []


def test_no_password_is_written_in_a_fixture() -> None:
    """Scenario: A test signs in with a password. The fixtures hold hashes only."""
    accounts = AccountsFile.model_validate_json((FACTS / "identity" / "accounts.json").read_text())
    assert [account.sign_in_name for account in accounts.accounts] == ["p01", "p02", "p03", "p04"]
    assert len({account.password_hash for account in accounts.accounts}) == 4
    for file in FIXTURES.rglob("*"):
        if file.is_file() and file.suffix in {".json", ".jsonl", ".txt", ".md", ".html"}:
            assert not re.search(r'"password"\s*:', file.read_text()), file


# --- The lists ----------------------------------------------------------------


def test_the_three_added_lists_are_valid() -> None:
    companies = {row["company_key"] for row in _rows(FACTS / "companies.jsonl")}
    restricted = {row["company_key"] for row in _rows(FACTS / "restricted.jsonl")}
    estimates = [EstimateRow.model_validate(row) for row in _rows(FACTS / "estimates.jsonl")]
    scores = [ModelScoreRow.model_validate(row) for row in _rows(FACTS / "model_scores.jsonl")]
    glossary = [
        GlossaryTerm.model_validate(row)
        for row in json.loads((FACTS / "ref" / "glossary.json").read_text())
    ]

    assert {row.company_key for row in estimates} <= companies
    assert {row.company_key for row in scores} <= companies
    # For the rule on a restricted company: each list holds a value that must not show.
    assert restricted & {row.company_key for row in estimates}
    assert restricted & {row.company_key for row in scores}
    # An estimate that replaced another value, and one that replaced none.
    assert any(row.previous_value not in (None, row.value) for row in estimates)
    assert any(row.previous_value is None for row in estimates)
    # A company with a rating and no score: the answer and the screen say so.
    assert companies - {row.company_key for row in scores}
    assert len({row.company_key for row in scores}) == len(scores)
    assert len({term.term.casefold() for term in glossary}) == len(glossary)


def test_the_lists_are_valid() -> None:
    companies = [Company.model_validate(row) for row in _rows(FACTS / "companies.jsonl")]
    analysts = [Analyst.model_validate(row) for row in _rows(FACTS / "analysts.jsonl")]
    coverage = [CoverageRow.model_validate(row) for row in _rows(FACTS / "coverage.jsonl")]
    restricted = [RestrictedRow.model_validate(row) for row in _rows(FACTS / "restricted.jsonl")]
    entitlements = [
        EntitlementRow.model_validate(row) for row in _rows(FACTS / "entitlements.jsonl")
    ]
    scale = [
        Rating.model_validate(row)
        for row in json.loads((FACTS / "ref" / "rating_scale.json").read_text())
    ]
    templates = [
        StarterTemplate.model_validate(row)
        for row in json.loads((FACTS / "ref" / "templates.json").read_text())
    ]

    keys = {company.company_key for company in companies}
    assert keys == {"ZZRL:XZZA", "ZZRH:XZZA", "ZZPL:XZZA", "ZZBK:XZZA", "ZZ:XZZA"}
    shared_alias = [
        company.company_key for company in companies if "Sample Rail" in company.aliases
    ]
    assert sorted(shared_alias) == ["ZZRH:XZZA", "ZZRL:XZZA"]  # for the clarification

    assert [analyst.name for analyst in analysts] == ["Analyst A", "Analyst B"]
    assert {row.company_key for row in coverage} == keys
    assert len([row for row in coverage if row.price is not None]) == 3
    assert {row.rating_code for row in coverage} <= {rating.code for rating in scale}
    assert {row.analyst_key for row in coverage} <= {analyst.analyst_key for analyst in analysts}

    periods = {row.company_key: (row.effective_from, row.effective_to) for row in restricted}
    assert periods["ZZBK:XZZA"][1] is None
    assert clock.from_text(periods["ZZPL:XZZA"][0]) == FIXED_NOW + timedelta(days=1)
    assert clock.from_text(periods["ZZBK:XZZA"][0]) < FIXED_NOW

    areas = {row.role: row.research_areas for row in entitlements}
    assert areas == {"analyst": ["equity", "economics", "ficc"], "sales": ["equity"]}

    assert len(scale) == 4
    assert [rating.rated for rating in sorted(scale, key=lambda r: r.order)] == [True] * 3 + [False]

    # The ask screen: one template for a new report, and three that any day can answer.
    for screen, count in (("ask", 4), ("report", 2), ("coverage", 2)):
        assert len([template for template in templates if template.screen == screen]) == count
    always = [template for template in templates if template.trigger == "always"]
    assert all("{" in t.text for t in always if t.screen == "ask"), "an ask starter names a company"
    triggers = [template.trigger for template in templates]
    assert triggers.count("new_report_last_7_days") == 1
    assert triggers.count("rating_change_last_7_days") == 1


def test_the_accounts() -> None:
    accounts = AccountsFile.model_validate_json((FACTS / "identity" / "accounts.json").read_text())
    shape = {a.sign_in_name: (a.role, a.side, a.analyst_key) for a in accounts.accounts}
    assert shape == {
        "p01": ("analyst", "sell", "an_01"),
        "p02": ("analyst", "buy", None),
        "p03": ("analyst", "sell", None),
        "p04": ("sales", "none", None),
    }
    assert all(a.status == "active" and not a.must_change_password for a in accounts.accounts)


# --- The reports --------------------------------------------------------------


def test_the_built_files_are_those_of_the_build() -> None:
    """A change of `fixtures/reports.py` without a new build fails here."""
    assert build.differences(build.build(REPORTS)) == []


def test_there_are_ten_reports() -> None:
    files = sorted(file.name for file in (RAW / "reports").iterdir())
    assert [name for name in files if name.endswith(".pdf")] == [f"{d}.pdf" for d in DOCUMENT_IDS]
    assert len(DOCUMENT_IDS) == 10
    pages = [name for name in files if not name.endswith(".pdf")]
    assert len(pages) == 9 and [name for name in pages if name.endswith(".mhtml")] == [
        "RPT000201.mhtml"
    ]
    assert not [name for name in pages if name.startswith("RPT000401")]

    records = [
        PublishingRecord.model_validate(row) for row in _rows(RAW / "metadata" / "publishing.jsonl")
    ]
    assert [record.document_id for record in records] == [
        document_id for document_id in DOCUMENT_IDS if document_id != "RPT000401"
    ]
    assert len(list((FIXTURES / "parsed").glob("*.json"))) == 10


@pytest.mark.parametrize("document_id", DOCUMENT_IDS)
def test_a_report_and_its_parsed_file(document_id: str) -> None:
    reader = PdfReader(RAW / "reports" / f"{document_id}.pdf")
    parsed = _parsed(document_id)
    assert not reader.is_encrypted
    assert len(reader.pages) == parsed["page_count"]
    # Every page has text: no page is under the 100 characters of the `no_text` rule.
    assert min(len(page.extract_text()) for page in reader.pages) >= 100

    elements = parsed["elements"]
    assert [element["order"] for element in elements] == list(range(len(elements)))
    assert [element["page"] for element in elements] == sorted(e["page"] for e in elements)
    assert elements[1]["kind"] == "title"
    for element in elements:
        assert element["kind"] in {
            "title",
            "heading",
            "paragraph",
            "table",
            "figure",
            "page_header",
            "page_footer",
        }
        if element["kind"] == "table":
            assert element["text"] == "" and len({len(row) for row in element["rows"]}) == 1
        else:
            assert element["text"] and element["rows"] is None
    # The words of the parsed file are the words of the PDF.
    first_page = " ".join(reader.pages[0].extract_text().split())
    assert " ".join(_texts(document_id)[1].split()[:8]) in first_page


@pytest.mark.parametrize("file", sorted((RAW / "reports").glob("*.*html")), ids=lambda f: f.name)
def test_a_web_page_holds_its_report(file: Path) -> None:
    page = _web_page(file)
    assert f'data-document-id="{file.stem}"' in page
    assert "<script" not in page and "http" not in page.replace(build.SITE, "")


def test_the_reports_show_what_they_are_built_for() -> None:
    scale = build.rating_scale()

    # RPT000123: a box with every field, a web page that agrees, a summary, a "$ millions" table.
    box = _box("RPT000123")
    assert list(box) == [
        "Rating",
        "Price target",
        "Currency",
        "Horizon",
        "Price",
        "Price date",
        "Ticker",
        "Exchange",
        "Sector",
    ]
    assert box["Rating"] == scale[0]["name"] and box["Price target"] == "$36.00"
    page = (RAW / "reports" / "RPT000123.html").read_text()
    assert all(f"<th>{label}</th><td>{value}</td>" in page for label, value in box.items())
    assert "Summary" in _texts("RPT000123", "heading")
    assert _tables("RPT000123")[1]["rows"][0][0] == "$ millions"
    assert {"Disclosures", "Legal notice"} <= set(_texts("RPT000123", "heading"))

    # RPT000124: newer, another price target, no summary, a web page that differs.
    newer = _box("RPT000124")
    assert newer["Price target"] == "$38.00" and newer["Ticker"] == box["Ticker"]
    assert "<td>$37.00</td>" in (RAW / "reports" / "RPT000124.html").read_text()
    assert "Summary" not in _texts("RPT000124", "heading")
    by_id = {report.document_id: report for report in REPORTS}
    assert by_id["RPT000123"].published_at < by_id["RPT000124"].published_at
    assert clock.from_text(by_id["RPT000124"].published_at) < FIXED_NOW
    # The coverage list holds the newer target, so the number of RPT000123 is stale.
    coverage = {row["company_key"]: row for row in _rows(FACTS / "coverage.jsonl")}
    assert coverage["ZZRL:XZZA"]["price_target"] == 38.0

    # RPT000125: the words of management, two speakers, a chart, a table over the cap.
    assert any(text.startswith("Management said") for text in _texts("RPT000125"))
    assert any("The CFO said" in text and "We think" in text for text in _texts("RPT000125"))
    assert len(_texts("RPT000125", "figure")) == 1
    cells = sum(len(row) for row in _tables("RPT000125")[1]["rows"])
    assert cells * 1.3 > 1024  # the count of the fake models: words times 1.3

    # RPT000201: over 12 months before the fixed clock.
    assert clock.from_text(by_id["RPT000201"].published_at) < FIXED_NOW - timedelta(days=366)

    # RPT000202: a paragraph that RPT000123 also holds, word for word.
    shared = set(_texts("RPT000123")) & set(_texts("RPT000202")) - {"Analyst A"}
    assert len(shared) == 1 and len(shared.pop()) > 200

    # RPT000401: a ticker of two letters.
    assert _box("RPT000401")["Ticker"] == "ZZ" and "Price target" not in _box("RPT000401")

    # RPT000501: both companies, legal pages and disclosure parts.
    sector_note = " ".join(_texts("RPT000501"))
    assert "Sample Rail Co." in sector_note and "Sample Bank Co." in sector_note
    assert {"Disclosures", "Legal notice"} <= set(_texts("RPT000501", "heading"))
    assert not by_id["RPT000501"].box

    # RPT000601: no box, a forecast table with three header rows, a range.
    (forecasts,) = _tables("RPT000601")
    assert forecasts["header_rows"] == 3
    labels = [row[0] for row in forecasts["rows"]]
    assert "Unemployment rate (%)" in labels and "Policy rate" in labels
    assert any("3.50 - 3.75%" in text for text in _texts("RPT000601"))
    economics = by_id["RPT000601"]
    assert (economics.box, economics.company_key, economics.sector) == (None, None, None)

    # RPT000602: percent and bp, a rating word, the rail company, two tables side by side.
    rates = " ".join(_texts("RPT000602"))
    assert "25bp" in rates and "4.00%" in rates and "Sample Rail Co." in rates
    assert f"to {scale[0]['name'].lower()} " in rates
    left, right = _tables("RPT000602")
    assert left["page"] == right["page"]
    assert [row[0] for row in left["rows"]] == [row[0] for row in right["rows"]]
    assert left["rows"] != right["rows"]


# --- The files of the fakes, and the bad files ----------------------------------


def test_the_canned_replies_and_the_patterns() -> None:
    for file in (FIXTURES / "models").glob("*.jsonl"):
        for row in _rows(file):
            assert set(row) == {"match", "reply"} and row["match"]
    canned, *_ = _rows(FIXTURES / "models" / "writer.jsonl")
    (claim,) = [Claim.model_validate(item) for item in canned["reply"]]
    # The claim states a number that no passage has: the number check drops the sentence.
    stated = "41%"
    assert stated in claim.text
    assert not any(stated in text for text in _texts("RPT000123"))

    lines = (FIXTURES / "models" / "personal_patterns.txt").read_text().splitlines()
    patterns = [line.split("\t") for line in lines if line and not line.startswith("#")]
    assert {category for category, _ in patterns} == {"government_id", "bank_account"}
    assert re.search(dict(patterns)["government_id"], "my number is ZZID-123-45-6789.")
    assert re.search(dict(patterns)["bank_account"], "pay to ZZ12SAMP0123456789 today")
    phrases = (FIXTURES / "models" / "attack_phrases.txt").read_text().splitlines()
    assert len([line for line in phrases if line and not line.startswith("#")]) >= 3


def test_the_bad_files() -> None:
    with pytest.raises(PdfReadError):
        PdfReader(FIXTURES / "bad" / "not_a_pdf.pdf")
    assert PdfReader(FIXTURES / "bad" / "encrypted.pdf").is_encrypted

    first, second = _rows(FIXTURES / "bad" / "restricted_invalid_row.jsonl")
    RestrictedRow.model_validate(first)
    with pytest.raises(ValidationError):
        RestrictedRow.model_validate(second)
