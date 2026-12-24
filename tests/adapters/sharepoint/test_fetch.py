"""The fetch tool (docs/specs/12-sharepoint-intake.md). Each scenario has a test of its name.

The tool runs from its command line on the in-memory file store. `Drive` of the conftest stands
in for Microsoft Graph and for the download host, and records every request.
"""

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from app.adapters.sharepoint import fetch, scheduled
from app.adapters.sharepoint.graph import Reply, Transport
from app.cli import load as load_tool
from app.loading.lists import CannotLoad
from app.loading.runs import claim_run, open_runs
from app.ports import ports as current_ports
from app.settings import settings
from contracts.ports import Unavailable
from tests.adapters.sharepoint.conftest import (
    API,
    DOWNLOADS,
    DRIVE,
    DRIVE_ID,
    LIST,
    PDF,
    TOKEN,
    Tool,
    listing,
)
from tests.conftest import TestClock
from tests.contract.schemas import check
from tests.loading.conftest import World, reworded

SAMPLES = Path(__file__).resolve().parents[3] / "fixtures" / "store" / "raw" / "reports"
ROW = {
    "document_id": "RPT000123",
    "published_at": "2025-09-25T11:30:00Z",
    "doc_kind": "Company report",
    "research_area": "equity",
    "sector": "Transportation",
    "ticker": "ZZRL",
    "exchange": "XZZA",
    "lead_analyst_key": "an_01",
    "title": "ZZRL: the title of a sample row",
}
JOB = "fetch_20250926_01"


class Stopped(BaseException):
    """The process of a run was stopped: no code of the tool handles it."""


def record(*rows: dict[str, Any]) -> bytes:
    return "".join(f"{json.dumps(row)}\n" for row in rows).encode()


def item(name: str, **values: Any) -> dict[str, Any]:
    """A drive item of a file, as a test writes it into a reply of its own."""
    return {"id": "01ITEM0001", "name": name, "size": 3, "cTag": "c1", "file": {}, **values}


def sample(document_id: str) -> bytes:
    """A report of the fixtures, which the fake parser knows."""
    return (SAMPLES / f"{document_id}.pdf").read_bytes()


def load(world: World) -> dict[str, Any]:
    """One run of the loader after the tool: the outcome of each report."""
    return asyncio.run(world.run())


def puts(tool: Tool, monkeypatch: pytest.MonkeyPatch, refuse: str = "") -> list[tuple[str, ...]]:
    """Record the writes of the store, and refuse those to the path `refuse`."""
    written: list[tuple[str, ...]] = []
    put = tool.store.put

    async def recording(area: str, path: str, data: bytes, *, overwrite: bool = False) -> Any:
        if path == refuse:
            raise Unavailable("switched off")
        written.append((area, path, f"overwrite={overwrite}"))
        return await put(area, path, data, overwrite=overwrite)

    monkeypatch.setattr(tool.store, "put", recording)
    return written


# --- Requirement: The tool reads one SharePoint folder and never changes it -----------


def test_every_request_is_a_read(tool: Tool) -> None:
    """And no test calls Microsoft Graph: `Drive` is the transport of every test here."""
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.put("Reports/2025/RPT000124.pdf")
    tool.drive.put("Reports/publishing.jsonl", record(ROW))
    assert tool.run() == 0
    # Two list calls, and a content call and a download for each of the three files.
    assert len(tool.drive.requests) == 8
    assert {request.method for request in tool.drive.requests} == {"GET"}
    # The interface of the transport has one call, and that call reads.
    assert [name for name in vars(Transport) if not name.startswith("_")] == ["get"]


def test_a_folder_with_more_than_one_page(tool: Tool) -> None:
    for number in range(450):
        tool.drive.put(f"Reports/RPT{number:06d}.pdf")
    assert tool.run() == 0
    pages = [request.url for request in tool.drive.sent("/children")]
    assert pages == [
        f"{DRIVE}/root:/Reports:/{LIST}",
        f"{DRIVE}/root:/Reports:/{LIST}&$skiptoken=200",
        f"{DRIVE}/root:/Reports:/{LIST}&$skiptoken=400",
    ]
    assert len(tool.job["files"]) == 450 and tool.job["counts"]["copied"] == 450


@pytest.mark.parametrize("cause", ["refused", "SHAREPOINT_DRIVE_ID", "SHAREPOINT_FOLDER"])
def test_the_folder_cannot_be_read(
    tool: Tool, cause: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Microsoft Graph refuses the list call, or a value of the environment is missing."""
    tool.drive.put("Reports/RPT000123.pdf")
    if cause == "refused":
        tool.drive.plan("/children", Reply(403))
    else:
        monkeypatch.delenv(cause)
    assert tool.run() == 2
    check("loading", "fetch_job", tool.job)
    assert (tool.job["error"], tool.job["files"]) == ("source_unavailable", [])
    assert tool.job["counts"] == {"copied": 0, "unchanged": 0, "skipped": 0, "failed": 0}
    assert tool.raw() == set()
    assert len(tool.drive.requests) == (1 if cause == "refused" else 0)
    assert "the folder could not be read" in capsys.readouterr().err
    assert asyncio.run(open_runs()) == []  # the run ended: the loader is not kept waiting


@pytest.mark.parametrize("value", ["sample-secret-value", ""])
def test_a_client_secret_in_the_environment(
    tool: Tool, value: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("AZURE_CLIENT_SECRET", value)
    tool.drive.put("Reports/RPT000123.pdf")
    assert tool.run() == 2
    assert tool.drive.requests == [] and tool.raw() == set()
    assert tool.job["error"] == "source_unavailable"
    shown = capsys.readouterr()
    assert "AZURE_CLIENT_SECRET is set" in shown.err
    assert "sample-secret-value" not in shown.out + shown.err + json.dumps(tool.job)


@pytest.mark.parametrize(
    "broken",
    [
        "the second page",
        "a folder below",
        "a refusal with a list in its body",
        "no JSON",
        "no list",
        "an item with no name",
        "a size that is text",
        "the token",
        "no reply",
        "asked to wait three times",
    ],
)
def test_a_list_that_is_not_whole_copies_nothing(
    tool: Tool, broken: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Step 1 ends before step 3 starts: a folder that is half read is not half copied."""
    for number in range(250):
        tool.drive.put(f"Reports/RPT{number:06d}.pdf")
    tool.drive.put("Reports/2025/RPT000999.pdf")
    plans: dict[str, tuple[str, Reply | BaseException]] = {
        "the second page": ("$skiptoken", Reply(500)),
        "a folder below": ("/items/", Reply(404)),
        "a refusal with a list in its body": ("/children", Reply(403, listing(item("a.pdf")).body)),
        "no JSON": ("/children", Reply(200, b"<html>gateway</html>")),
        "no list": ("/children", Reply(200, b'{"value": {"name": "RPT000123.pdf"}}')),
        "an item with no name": ("/children", listing({"id": "01ITEM0001", "size": 3})),
        "a size that is text": ("/children", listing(item("RPT000123.pdf", size="3"))),
        "no reply": ("/children", Unavailable("no reply")),
    }

    async def no_token() -> str:
        raise Unavailable("no sign-in")

    if broken == "the token":
        monkeypatch.setattr(tool.drive, "token", no_token)
    elif broken == "asked to wait three times":
        for _ in range(3):
            tool.drive.plan("/children", Reply(429, retry_after="1"))
    else:
        tool.drive.plan(*plans[broken])
    assert tool.run() == 2
    assert (tool.job["error"], tool.job["files"]) == ("source_unavailable", [])
    assert tool.raw() == set() and not tool.drive.sent("/content")


# --- Requirement: Only a report file with a valid name is copied ----------------------


def test_a_pdf_and_its_web_page(tool: Tool) -> None:
    tool.drive.put("Reports/RPT000123.pdf", b"%PDF-1.7 the report")
    tool.drive.put("Reports/RPT000123.MHTML", b"MIME-Version: 1.0")
    tool.drive.put("Reports/RPT000124.Html", b"<html></html>")
    assert tool.run() == 0
    assert tool.raw("reports/RPT000123.pdf") == b"%PDF-1.7 the report"
    assert tool.raw("reports/RPT000123.mhtml") == b"MIME-Version: 1.0"
    assert tool.raw("reports/RPT000124.html") == b"<html></html>"
    assert tool.raw() == {
        "reports/RPT000123.pdf",
        "reports/RPT000123.mhtml",
        "reports/RPT000124.html",
        fetch.STATE,
    }
    assert tool.job["counts"] == {"copied": 3, "unchanged": 0, "skipped": 0, "failed": 0}


def test_a_name_with_a_space(tool: Tool) -> None:
    tool.drive.put("Reports/RPT 000123.pdf")
    assert tool.run() == 0
    assert tool.outcomes() == [("RPT 000123.pdf", "skipped", "invalid_name")]
    assert tool.raw() == set() and not tool.drive.sent("/content")


@pytest.mark.parametrize(
    "name",
    [
        "../RPT000123.pdf",
        "..\\RPT000123.pdf",
        "2025/RPT000123.pdf",
        "RPT000123\n.pdf",
        "RPT000123\x00.pdf",
        "RPT000123.pdf.html",
        "RPT000123..pdf",
        "ＲＰＴ000123.pdf",
        ".pdf",
        f"{'R' * 65}.pdf",
    ],
)
def test_a_name_that_is_no_document_id_reaches_no_path_of_the_store(
    tool: Tool, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The name of a file comes from outside. It is tested before it is a part of a path."""
    tool.drive.plan("/children", listing(item(name)))
    written = puts(tool, monkeypatch)
    assert tool.run() == 0
    assert tool.outcomes() == [(name, "skipped", "invalid_name")]
    assert len(tool.drive.requests) == 1  # the list call, and no download
    assert [path for area, path, _ in written if area == "raw"] == []


def test_a_spreadsheet_in_the_folder(tool: Tool) -> None:
    tool.drive.put("Reports/notes.xlsx", b"PK a sample sheet")
    assert tool.run() == 0
    assert tool.outcomes() == [("notes.xlsx", "skipped", "not_a_report_file")]
    assert tool.job["files"][0]["size"] == 17
    assert tool.raw() == set() and not tool.drive.sent("/content")


def test_an_item_that_is_no_file_is_no_report_file(tool: Tool) -> None:
    """A notebook is a package: it has the ending of no report, and here even that of one."""
    notebook = {"id": "01ITEM0001", "name": "RPT000123.pdf", "size": 3, "package": {"type": "x"}}
    tool.drive.plan("/children", listing(notebook))
    assert tool.run() == 0
    assert tool.outcomes() == [("RPT000123.pdf", "skipped", "not_a_report_file")]
    assert len(tool.drive.requests) == 1


def test_the_same_name_in_two_folders(tool: Tool) -> None:
    """The folder paths go from A to Z, and letter case does not count."""
    tool.drive.put("Reports/Beta/RPT000123.pdf", b"%PDF-1.7 of the second folder")
    tool.drive.put("Reports/alpha/RPT000123.pdf", b"%PDF-1.7 of the first folder")
    assert tool.run() == 0
    assert tool.raw("reports/RPT000123.pdf") == b"%PDF-1.7 of the first folder"
    assert tool.outcomes() == [
        ("RPT000123.pdf", "copied", None),
        ("RPT000123.pdf", "skipped", "duplicate_name"),
    ]
    assert len(tool.drive.sent("/content")) == 1


def test_two_names_that_differ_only_in_letter_case_are_one_stored_name(tool: Tool) -> None:
    """A file store may ignore letter case: the second file would replace the first there."""
    tool.drive.put("Reports/2025/RPT000123.pdf", b"%PDF-1.7 of the first folder")
    tool.drive.put("Reports/2026/rpt000123.pdf", b"%PDF-1.7 of the second folder")
    assert tool.run() == 0
    assert tool.outcomes() == [
        ("RPT000123.pdf", "copied", None),
        ("rpt000123.pdf", "skipped", "duplicate_name"),
    ]
    assert tool.raw() == {"reports/RPT000123.pdf", fetch.STATE}
    assert len(tool.drive.sent("/content")) == 1


def test_the_set_folder_comes_before_a_folder_below_it(tool: Tool) -> None:
    """And two endings that differ only in letter case give one stored name."""
    tool.drive.put("Reports/0-first/RPT000123.pdf", b"%PDF-1.7 of a folder below")
    tool.drive.put("Reports/RPT000123.pdf", b"%PDF-1.7 of the set folder")
    tool.drive.put("Reports/RPT000124.PDF", b"%PDF-1.7 with the ending in capitals")
    tool.drive.put("Reports/RPT000124.pdf", b"%PDF-1.7 with the ending in small letters")
    assert tool.run() == 0
    assert tool.raw("reports/RPT000123.pdf") == b"%PDF-1.7 of the set folder"
    assert tool.outcomes() == [
        ("RPT000123.pdf", "copied", None),
        ("RPT000124.PDF", "copied", None),
        ("RPT000124.pdf", "skipped", "duplicate_name"),
        ("RPT000123.pdf", "skipped", "duplicate_name"),
    ]


def test_a_file_that_is_flagged_as_malware_is_not_downloaded(tool: Tool) -> None:
    tool.drive.put("Reports/RPT000123.pdf", malware=True)
    tool.drive.put("Reports/RPT000124.pdf", malware=None)  # the property with the value null
    assert tool.run() == 0
    assert tool.outcomes() == [
        ("RPT000123.pdf", "skipped", "malware_flagged"),
        ("RPT000124.pdf", "copied", None),
    ]
    assert len(tool.drive.sent("/content")) == 1 and tool.raw("reports/RPT000123.pdf") is None


def test_a_file_over_50_mb_is_not_downloaded(tool: Tool, monkeypatch: pytest.MonkeyPatch) -> None:
    assert settings.upload_max_bytes == 50 * 1024 * 1024
    tool.drive.put("Reports/RPT000123.pdf", size=50 * 1024 * 1024 + 1)
    assert tool.run() == 0
    assert tool.outcomes() == [("RPT000123.pdf", "skipped", "too_large")]
    assert tool.job["files"][0]["size"] == 50 * 1024 * 1024 + 1
    assert not tool.drive.sent("/content") and tool.raw() == set()
    # A file of exactly the limit is copied. The limit of this test is the size of the sample.
    monkeypatch.setattr(settings, "upload_max_bytes", len(PDF))
    tool.drive.put("Reports/RPT000123.pdf", size=None)
    tool.drive.put("Reports/RPT000124.pdf", PDF + b"!")
    assert tool.run() == 0
    assert tool.outcomes() == [
        ("RPT000123.pdf", "copied", None),
        ("RPT000124.pdf", "skipped", "too_large"),
    ]


@pytest.mark.parametrize(
    ("values", "reason"),
    [
        ({"name": "notes.xlsx", "size": 10**9}, "not_a_report_file"),
        ({"name": "RPT 000123.pdf", "size": 10**9}, "invalid_name"),
        ({"size": 10**9}, "malware_flagged"),
        ({"malware": None, "size": 10**9}, "too_large"),
        ({"malware": None}, "duplicate_name"),
    ],
)
def test_the_first_row_that_fits_gives_the_reason(
    tool: Tool, values: dict[str, Any], reason: str
) -> None:
    """The second file has every fault of the table that follows the one of its reason."""
    first = item("RPT000123.pdf", malware={})
    tool.drive.plan("/children", listing(first, {**first, "id": "01ITEM0002", **values}))
    assert tool.run() == 0
    assert sorted(entry[2] or "" for entry in tool.outcomes()) == sorted(
        ["malware_flagged", reason]
    )
    assert tool.job["counts"]["skipped"] == 2 and len(tool.drive.requests) == 1


# --- Requirement: The publishing record is copied when it is valid --------------------


def test_a_new_publishing_record(tool: Tool) -> None:
    tool.drive.put("Reports/publishing.jsonl", record(ROW))
    assert tool.run() == 0
    assert tool.raw("metadata/publishing.jsonl") == record(ROW)
    assert tool.outcomes() == [("publishing.jsonl", "copied", None)]
    # The same `cTag`: no download. A new one: the record is written over the stored one.
    assert tool.run() == 0
    assert tool.outcomes() == [("publishing.jsonl", "unchanged", None)]
    assert len(tool.drive.sent("/content")) == 1
    newer = record(ROW, {**ROW, "document_id": "RPT000124", "withdrawn": True})
    tool.drive.put("Reports/publishing.jsonl", newer)
    assert tool.run() == 0
    assert tool.raw("metadata/publishing.jsonl") == newer
    assert tool.outcomes() == [("publishing.jsonl", "copied", None)]


def test_a_publishing_record_with_an_invalid_row(
    tool: Tool, capsys: pytest.CaptureFixture[str]
) -> None:
    stored = record(ROW)
    asyncio.run(tool.store.put("raw", "metadata/publishing.jsonl", stored))
    rows = [{**ROW, "document_id": f"RPT{number:06d}"} for number in range(1, 10)]
    del rows[6]["research_area"]  # row 7
    tool.drive.put("Reports/publishing.jsonl", record(*rows))
    tool.drive.put("Reports/RPT000123.pdf")
    assert tool.run() == 1
    assert tool.raw("metadata/publishing.jsonl") == stored
    assert tool.outcomes() == [
        ("publishing.jsonl", "failed", "invalid_publishing_record"),
        ("RPT000123.pdf", "copied", None),
    ]
    assert tool.raw("reports/RPT000123.pdf") == PDF
    # The line number and the rule, and no content of the row.
    shown = capsys.readouterr()
    assert "line 7: research_area: missing" in shown.err
    assert "RPT000007" not in shown.out + shown.err and ROW["title"] not in shown.out + shown.err
    # The record is not in the state file: the next run reads it again.
    assert tool.run() == 1
    assert tool.outcomes()[0] == ("publishing.jsonl", "failed", "invalid_publishing_record")
    assert len(tool.drive.sent("/content")) == 3


def test_a_publishing_record_with_two_rows_for_one_report(
    tool: Tool, world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    """Each row is valid, and the list check lets the file pass. The loader does not: it stops
    before the first report. So the tool keeps the stored record."""
    stored = tool.raw("metadata/publishing.jsonl")
    twice = record(ROW, {**ROW, "withdrawn": True})
    tool.drive.put("Reports/publishing.jsonl", twice)
    assert tool.run() == 1
    assert stored and tool.raw("metadata/publishing.jsonl") == stored
    assert tool.outcomes() == [("publishing.jsonl", "failed", "invalid_publishing_record")]
    assert "line 2: document_id: more_than_one_row" in capsys.readouterr().err
    # The reason for the rule: with this record in place, the loader loads nothing.
    asyncio.run(tool.store.put("raw", "metadata/publishing.jsonl", twice, overwrite=True))
    with pytest.raises(CannotLoad, match="two rows have one document_id"):
        load(world)


def test_the_same_name_in_a_folder_below(tool: Tool) -> None:
    tool.drive.put("Reports/2025/publishing.jsonl", record(ROW))
    assert tool.run() == 0
    assert tool.outcomes() == [("publishing.jsonl", "skipped", "not_a_report_file")]
    assert tool.raw() == set() and not tool.drive.sent("/content")


def test_a_folder_with_no_publishing_record_changes_nothing(tool: Tool) -> None:
    asyncio.run(tool.store.put("raw", "metadata/publishing.jsonl", record(ROW)))
    tool.drive.put("Reports/RPT000123.pdf")
    assert tool.run() == 0
    assert tool.raw("metadata/publishing.jsonl") == record(ROW)


def test_the_publishing_record_is_copied_before_the_reports(tool: Tool) -> None:
    """A withdrawal in it then acts before the copies of the run. The names follow from A to Z."""
    tool.drive.put("Reports/Bbb000001.pdf")
    tool.drive.put("Reports/publishing.jsonl", record(ROW))
    tool.drive.put("Reports/aaa000001.pdf")
    assert tool.run() == 0
    assert [name for name, _, _ in tool.outcomes()] == [
        "publishing.jsonl",
        "aaa000001.pdf",
        "Bbb000001.pdf",
    ]


@pytest.mark.parametrize(
    ("options", "outcome"),
    [
        ({"malware": True}, ("skipped", "malware_flagged")),
        ({"size": 10**9}, ("skipped", "too_large")),
    ],
)
def test_a_publishing_record_that_is_flagged_or_too_large_is_not_downloaded(
    tool: Tool, options: dict[str, Any], outcome: tuple[str, str]
) -> None:
    tool.drive.put("Reports/publishing.jsonl", record(ROW), **options)
    assert tool.run() == 0
    assert tool.outcomes() == [("publishing.jsonl", *outcome)]
    assert tool.raw() == set() and not tool.drive.sent("/content")


# --- Requirement: A file that did not change is not downloaded again --------------------


def test_a_second_run(tool: Tool) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.put("Reports/RPT000123.html", b"<html></html>")
    tool.drive.put("Reports/2025/RPT000124.pdf")
    assert tool.run() == 0
    first = len(tool.drive.requests)
    assert tool.run() == 0
    assert [outcome for _, outcome, _ in tool.outcomes()] == ["unchanged"] * 3
    # No download: no content call, and no request to the download host.
    second = tool.drive.requests[first:]
    assert len(second) == 2 and all(request.url.endswith(f"/{LIST}") for request in second)


def test_the_state_file_holds_the_last_copy_of_each_stored_name(tool: Tool) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    assert tool.run() == 0
    assert json.loads(tool.raw(fetch.STATE)) == {
        "reports/RPT000123.pdf": {
            "item_id": "01ITEM0001",
            "ctag": '"c:{01ITEM0001},1"',
            "size": len(PDF),
        }
    }


def test_a_file_with_no_ctag_is_copied_at_each_run(tool: Tool) -> None:
    """Nothing then says that the content is the same."""
    file = tool.drive.put("Reports/RPT000123.pdf")
    for _ in range(2):
        untagged = item("RPT000123.pdf", id=file.id, size=len(PDF), cTag=None)
        tool.drive.plan("/children", listing(untagged))
        assert tool.run() == 0
        assert tool.outcomes() == [("RPT000123.pdf", "copied", None)]
    assert len(tool.drive.sent("/content")) == 2


def test_a_file_is_replaced_in_sharepoint(tool: Tool, world: World) -> None:
    asyncio.run(world.only())
    first = sample("RPT000123")
    tool.drive.put("Reports/RPT000123.pdf", first)
    assert tool.run() == 0
    assert load(world)["RPT000123"].outcome == "loaded"
    parsed = asyncio.run(world.parser.parse(first))

    # Saved again: other bytes with the same text.
    saved_again = first + b"% saved again\n"
    world.parser.documents[hashlib.sha256(saved_again).hexdigest()] = parsed
    tool.drive.put("Reports/RPT000123.pdf", saved_again)
    assert tool.run() == 0
    assert tool.outcomes() == [("RPT000123.pdf", "copied", None)]
    assert tool.raw("reports/RPT000123.pdf") == saved_again
    assert load(world)["RPT000123"].outcome == "unchanged_text"

    # Corrected: other text.
    corrected = first + b"% corrected\n"
    changed = reworded("39%", "38%")(parsed)
    world.parser.documents[hashlib.sha256(corrected).hexdigest()] = changed
    tool.drive.put("Reports/RPT000123.pdf", corrected)
    assert tool.run() == 0
    assert tool.raw("reports/RPT000123.pdf") == corrected
    assert load(world)["RPT000123"].outcome == "new_version"


@pytest.mark.parametrize("lost", ["missing", "not readable"])
def test_the_state_file_is_lost(tool: Tool, world: World, lost: str) -> None:
    asyncio.run(world.only())
    for document_id in ("RPT000123", "RPT000124"):
        tool.drive.put(f"Reports/{document_id}.pdf", sample(document_id))
    assert tool.run() == 0
    assert {outcome.outcome for outcome in load(world).values()} == {"loaded"}
    if lost == "missing":
        del tool.store._files["raw", fetch.STATE]
    else:
        asyncio.run(tool.store.put("raw", fetch.STATE, b'{"reports/', overwrite=True))
    assert tool.run() == 0
    assert tool.job["counts"] == {"copied": 2, "unchanged": 0, "skipped": 0, "failed": 0}
    again = load(world)
    assert len(again) == 2 and {outcome.outcome for outcome in again.values()} == {"unchanged"}
    assert tool.run() == 0 and tool.job["counts"]["unchanged"] == 2  # the state file is back


# --- Requirement: A copy is complete or absent ----------------------------------------


def test_a_download_that_stops_early(tool: Tool) -> None:
    content = b"%PDF-1.7 the report that stops early"
    tool.drive.put("Reports/RPT000123.pdf", content)
    tool.drive.put("Reports/RPT000124.pdf")
    tool.drive.plan("/download/", Reply(200, content[: len(content) // 2]))
    assert tool.run() == 1
    assert tool.outcomes() == [
        ("RPT000123.pdf", "failed", "size_mismatch"),
        ("RPT000124.pdf", "copied", None),
    ]
    assert tool.raw() == {"reports/RPT000124.pdf", fetch.STATE}
    # The file is not in the state file: the next run copies it.
    assert tool.run() == 0
    assert tool.outcomes() == [
        ("RPT000123.pdf", "copied", None),
        ("RPT000124.pdf", "unchanged", None),
    ]
    assert tool.raw("reports/RPT000123.pdf") == content


def test_no_more_than_the_size_and_one_byte_is_read(tool: Tool) -> None:
    """A file that is longer than its size is not written either."""
    tool.drive.put("Reports/RPT000123.pdf", b"x" * 1000, size=10)
    tool.drive.put("Reports/RPT000124.pdf")
    assert tool.run() == 1
    assert tool.outcomes() == [
        ("RPT000123.pdf", "failed", "size_mismatch"),
        ("RPT000124.pdf", "copied", None),
    ]
    assert tool.raw("reports/RPT000123.pdf") is None
    downloads = [request.limit for request in tool.drive.requests if "/children" not in request.url]
    assert downloads == [11, 11, len(PDF) + 1, len(PDF) + 1]
    # A page of the list has a limit of its own.
    assert [request.limit for request in tool.drive.sent("/children")] == [16 * 1024 * 1024]


def test_a_file_with_no_size_is_not_copied(tool: Tool) -> None:
    tool.drive.plan("/children", listing(item("RPT000123.pdf", size=None)))
    assert tool.run() == 1
    assert tool.outcomes() == [("RPT000123.pdf", "failed", "size_mismatch")]
    assert tool.job["files"][0]["size"] is None
    assert len(tool.drive.requests) == 1 and tool.raw() == set()


def test_the_service_asks_the_tool_to_wait(tool: Tool) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.plan("/content", Reply(429, retry_after="2"))
    assert tool.run() == 0
    assert tool.raw("reports/RPT000123.pdf") == PDF
    assert tool.drive.waits == [2]


@pytest.mark.parametrize(
    ("replies", "waits", "outcome"),
    [
        ([Reply(503), Reply(503)], [5, 5], ("copied", None)),
        ([Reply(429, retry_after="0"), Reply(503, retry_after="7")], [0, 7], ("copied", None)),
        ([Reply(429, retry_after="soon"), Reply(429, retry_after="-1")], [5, 5], ("copied", None)),
        ([Reply(429, retry_after="3")] * 3, [3, 3], ("failed", "download_failed")),
        ([Reply(503)] * 3, [5, 5], ("failed", "download_failed")),
    ],
)
@pytest.mark.parametrize("part", ["/content", "/download/"])
def test_a_request_has_three_tries(
    tool: Tool, part: str, replies: list[Reply], waits: list[int], outcome: tuple[str, str | None]
) -> None:
    """The time of `Retry-After`, or 5 seconds without one. No wait after the last try."""
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.put("Reports/RPT000124.pdf")
    for reply in replies:
        tool.drive.plan(part, reply)
    assert tool.run() == (1 if outcome[0] == "failed" else 0)
    assert tool.outcomes() == [("RPT000123.pdf", *outcome), ("RPT000124.pdf", "copied", None)]
    assert tool.drive.waits == waits
    tries = [request for request in tool.drive.sent(part) if "01ITEM0001" in request.url]
    assert len(tries) == 3


@pytest.mark.parametrize("fault", [Reply(404), Reply(500), Reply(302), Unavailable("no reply")])
@pytest.mark.parametrize("part", ["/content", "/download/"])
def test_a_download_that_fails_does_not_stop_the_run(
    tool: Tool, part: str, fault: Reply | Unavailable
) -> None:
    """Only a wait that the service asks for gets a new try."""
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.put("Reports/RPT000124.pdf")
    tool.drive.plan(part, fault)
    assert tool.run() == 1
    assert tool.outcomes() == [
        ("RPT000123.pdf", "failed", "download_failed"),
        ("RPT000124.pdf", "copied", None),
    ]
    assert tool.raw() == {"reports/RPT000124.pdf", fetch.STATE} and tool.drive.waits == []


def test_a_file_is_added_to_the_state_file_only_after_the_write_to_the_store(
    tool: Tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`FileStore.put` raises for one file: the run goes on, and the state file leaves it out."""
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.put("Reports/RPT000124.pdf")
    written = puts(tool, monkeypatch, refuse="reports/RPT000123.pdf")
    assert tool.run() == 1
    assert tool.outcomes() == [
        ("RPT000123.pdf", "failed", "store_failed"),
        ("RPT000124.pdf", "copied", None),
    ]
    assert list(json.loads(tool.raw(fetch.STATE))) == ["reports/RPT000124.pdf"]
    assert written == [
        ("facts", f"runs/{JOB}.json", "overwrite=False"),
        ("raw", "reports/RPT000124.pdf", "overwrite=True"),
        ("raw", fetch.STATE, "overwrite=True"),
        ("records", f"fetches/{JOB}.json", "overwrite=False"),
    ]


def test_a_state_file_that_cannot_be_written_fails_the_file(
    tool: Tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    puts(tool, monkeypatch, refuse=fetch.STATE)
    assert tool.run() == 1
    assert tool.outcomes() == [("RPT000123.pdf", "failed", "store_failed")]


def test_a_run_that_cannot_go_on_still_ends(
    tool: Tool, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The store fails while the state file is read. The job file is written all the same, so
    the loader that the schedule starts next does not find an open run."""
    tool.drive.put("Reports/RPT000123.pdf")
    get = tool.store.get

    async def failing(area: str, path: str) -> Any:
        if path == fetch.STATE:
            raise Unavailable("switched off")
        return await get(area, path)

    monkeypatch.setattr(tool.store, "get", failing)
    assert tool.run() == 1
    assert "The run stopped: a service failed (Unavailable)." in capsys.readouterr().err
    assert (tool.job["error"], tool.job["files"]) == (None, [])
    assert tool.raw() == set() and asyncio.run(open_runs()) == []


def test_a_run_that_stopped(tool: Tool, clock: TestClock) -> None:
    for number in range(300):
        tool.drive.put(f"Reports/RPT{number:06d}.pdf")
    tool.drive.plan("/content", Stopped(), after=100)
    with pytest.raises(Stopped):
        tool.run()
    assert len(tool.raw() - {fetch.STATE}) == 100
    # The run left no job file. It counts as stopped after 5 minutes without its `seen_at`.
    assert tool.run() == 3
    clock.advance(minutes=6)
    assert tool.run() == 0
    assert tool.job["counts"] == {"copied": 200, "unchanged": 100, "skipped": 0, "failed": 0}
    assert len(tool.raw() - {fetch.STATE}) == 300


async def test_a_run_writes_seen_at_while_it_works(
    tool: Tool, clock: TestClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A long run stays open: the loader does not start in the middle of it."""
    monkeypatch.setattr(settings, "run_seen_every_s", 0)
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.plan("/content", Reply(429))
    still_open: list[str] = []

    async def wait(seconds: float) -> None:
        """6 minutes later the run is open only when it wrote `seen_at` in between."""
        clock.advance(minutes=6)
        for _ in range(100):
            if runs := await open_runs():
                still_open.extend(run.job_id for run in runs)
                return
            await asyncio.sleep(0)

    monkeypatch.setattr(tool.drive, "wait", wait)
    job = await fetch.run()
    assert job.counts["copied"] == 1
    assert still_open == [job.fetch_job_id]


# --- Requirement: The tool never deletes ------------------------------------------------


def test_a_file_is_removed_from_the_folder(tool: Tool, world: World) -> None:
    asyncio.run(world.only())
    tool.drive.put("Reports/RPT000123.pdf", sample("RPT000123"))
    assert tool.run() == 0
    assert load(world)["RPT000123"].outcome == "loaded"
    tool.drive.remove("Reports/RPT000123.pdf")
    assert tool.run() == 0
    assert tool.job["files"] == []
    assert tool.raw("reports/RPT000123.pdf") == sample("RPT000123")
    assert load(world)["RPT000123"].outcome == "unchanged"
    (row,) = asyncio.run(world.catalogue("RPT000123"))
    assert row["status"] == "live"


def test_a_file_is_renamed_in_the_folder(tool: Tool, world: World) -> None:
    asyncio.run(world.only())
    tool.drive.put("Reports/RPT000123.pdf", sample("RPT000123"))
    assert tool.run() == 0
    assert load(world)["RPT000123"].outcome == "loaded"
    tool.drive.rename("Reports/RPT000123.pdf", "Reports/RPT000999.pdf")
    assert tool.run() == 0
    assert tool.outcomes() == [("RPT000999.pdf", "copied", None)]
    assert tool.raw("reports/RPT000999.pdf") == tool.raw("reports/RPT000123.pdf")
    outcome = load(world)["RPT000999"]
    assert (outcome.outcome, outcome.duplicate_of) == ("duplicate_content", "RPT000123")


def test_a_run_writes_to_its_own_paths_and_to_no_other(
    tool: Tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The store has no delete, and neither has the transport: a run only adds and replaces."""
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.put("Reports/publishing.jsonl", record(ROW))
    written = puts(tool, monkeypatch)
    assert tool.run() == 0
    assert written == [
        ("facts", f"runs/{JOB}.json", "overwrite=False"),
        ("raw", "metadata/publishing.jsonl", "overwrite=True"),
        ("raw", fetch.STATE, "overwrite=True"),
        ("raw", "reports/RPT000123.pdf", "overwrite=True"),
        ("raw", fetch.STATE, "overwrite=True"),
        ("records", f"fetches/{JOB}.json", "overwrite=False"),
    ]


# --- Requirement: Each run writes one fetch job -----------------------------------------


def test_the_job_file(tool: Tool, clock: TestClock) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    assert tool.run() == 0
    clock.advance(seconds=90)
    tool.drive.put("Reports/RPT000124.pdf")
    tool.drive.put("Reports/RPT000125.pdf")
    tool.drive.put("Reports/RPT 000126.pdf")
    tool.drive.put("Reports/2025/RPT000124.pdf")
    tool.drive.put("Reports/2025/notes.xlsx", b"PK a sample sheet")
    tool.drive.plan(f"{tool.drive.files['Reports/RPT000125.pdf'].id}/content", Reply(404))
    assert tool.run() == 1
    check("loading", "fetch_job", tool.job)
    assert len(tool.job["files"]) == len(tool.drive.files) == 6
    assert tool.job["counts"] == {"copied": 1, "unchanged": 1, "skipped": 3, "failed": 1}
    assert tool.job["fetch_job_id"] == "fetch_20250926_02"
    assert (tool.job["started_at"], tool.job["ended_at"]) == ("2025-09-26T09:01:30Z",) * 2
    assert (tool.job["folder"], tool.job["error"]) == ("/Reports", None)
    assert tool.job["files"][0] == {
        "name": "RPT 000126.pdf",
        "outcome": "skipped",
        "reason": "invalid_name",
        "size": len(PDF),
    }


def test_the_job_file_is_written_once(tool: Tool, capsys: pytest.CaptureFixture[str]) -> None:
    """`overwrite=False`: a job file that exists is not written over."""
    asyncio.run(tool.store.put("records", f"fetches/{JOB}.json", b"the job of another run"))
    tool.drive.put("Reports/RPT000123.pdf")
    assert fetch.main([]) == 1
    assert tool.store._files["records", f"fetches/{JOB}.json"][0] == b"the job of another run"
    assert "a service failed (FileExists)" in capsys.readouterr().err


def test_no_file_name_and_no_part_of_the_sign_in_is_printed_or_logged(
    tool: Tool, capsys: pytest.CaptureFixture[str], log_lines: list[dict[str, Any]]
) -> None:
    rows = [ROW, {**ROW, "document_id": "RPT 000124"}]
    tool.drive.put("Reports/publishing.jsonl", record(*rows))
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.put("Reports/RPT 000124.pdf")
    tool.drive.put("Reports/RPT000125.pdf")
    tool.drive.put("Reports/2025/notes.xlsx", b"PK a sample sheet")
    tool.drive.plan(f"{tool.drive.files['Reports/RPT000125.pdf'].id}/content", Reply(403))
    assert tool.run() == 1
    printed = capsys.readouterr()
    assert printed.out == f"{JOB}: 1 copied, 0 unchanged, 2 skipped, 2 failed\n"
    assert printed.err == "The publishing record, line 2: document_id: string_pattern_mismatch\n"
    assert [line["event"] for line in log_lines] == ["start", "service_fault", "fetch"]
    fault, ended = log_lines[1:]
    assert fault == {
        "level": "warning",
        "event": "service_fault",
        "service": "SharePoint",
        "error": None,
        "status": 403,
    }
    assert ended == {
        "level": "info",
        "event": "fetch",
        "fetch_job_id": JOB,
        "counts": {"copied": 1, "unchanged": 0, "skipped": 2, "failed": 2},
    }
    shown = printed.out + printed.err + json.dumps(log_lines)
    for part in (
        "RPT",
        "notes",
        "xlsx",
        TOKEN,
        "Bearer",
        DRIVE_ID,
        "example",
        "Analyst",
        "tempauth",
    ):
        assert part not in shown
    # The job file names the files, as its format asks. It holds no token and no address.
    job = json.dumps(tool.job)
    assert "notes.xlsx" in job
    for part in (TOKEN, DRIVE_ID, "example", "Analyst", "tempauth", "01ITEM"):
        assert part not in job


def test_fetch_then_load(tool: Tool, world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """The schedule starts both, and the loader loads what the tool copied."""
    monkeypatch.setattr(load_tool, "build_ports", current_ports)
    monkeypatch.setattr(load_tool, "configure", lambda: None)
    asyncio.run(world.only())
    for document_id in ("RPT000123", "RPT000124", "RPT000125"):
        tool.drive.put(f"Reports/{document_id}.pdf", sample(document_id))
    assert scheduled.main() == 0
    fetched = json.loads(tool.store._files["records", f"fetches/{JOB}.json"][0])
    assert fetched["counts"]["copied"] == 3
    loaded = json.loads(tool.store._files["records", "loads/load_20250926_01.json"][0])
    assert {outcome["document_id"]: outcome["outcome"] for outcome in loaded["outcomes"]} == {
        "RPT000123": "loaded",
        "RPT000124": "loaded",
        "RPT000125": "loaded",
    }


# --- Requirement: One run works at a time, and a schedule starts it ---------------------


@pytest.mark.parametrize("other", ["load", "fetch"])
def test_the_loader_is_at_work(tool: Tool, other: Any, capsys: pytest.CaptureFixture[str]) -> None:
    """A run of the loader is open, or one of the tool itself."""
    asyncio.run(claim_run(other))
    tool.drive.put("Reports/RPT000123.pdf")
    assert tool.run() == 3
    check("loading", "fetch_job", tool.job)
    assert tool.drive.requests == [] and tool.raw() == set()
    assert (tool.job["error"], tool.job["files"]) == ("already_running", [])
    assert "another run is open" in capsys.readouterr().err


def test_the_folder_could_not_be_read(tool: Tool, monkeypatch: pytest.MonkeyPatch) -> None:
    """Under the schedule: the exit code 2 of the tool does not start the loader."""
    started: list[Any] = []
    monkeypatch.setattr(load_tool, "main", started.append)
    tool.drive.plan("/children", Reply(403))
    assert scheduled.main() == 2
    assert started == []


@pytest.mark.parametrize(
    ("fetched", "loaded", "code"),
    [(0, 0, 0), (1, 0, 1), (0, 1, 1), (1, 3, 3), (2, None, 2), (3, None, 3)],
)
def test_the_schedule_starts_the_loader_after_the_exit_code_0_or_1(
    fetched: int, loaded: int | None, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[Any] = []

    def loader(argv: list[str]) -> int | None:
        started.append(argv)
        return loaded

    monkeypatch.setattr(fetch, "main", lambda argv: fetched)
    monkeypatch.setattr(load_tool, "main", loader)
    assert scheduled.main() == code
    assert started == ([] if loaded is None else [[]])


# --- What keeps the calls safe ------------------------------------------------------------


def test_the_token_goes_to_no_other_host(tool: Tool) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    assert tool.run() == 0
    hosts = [urlsplit(request.url).netloc for request in tool.drive.requests]
    assert hosts == ["graph.microsoft.com", "graph.microsoft.com", "downloads.example"]
    for request in tool.drive.requests[:2]:
        assert request.headers == {"Authorization": f"Bearer {TOKEN}"}
    assert tool.drive.requests[2].headers == {}
    assert tool.drive.requests[2].url.startswith(f"{DOWNLOADS}/download/01ITEM0001?")


@pytest.mark.parametrize(
    "location",
    [
        "https://graph.microsoft.com.attacker.example/v1.0/me",
        "https://graph.microsoft.com@attacker.example/v1.0/me",
        "https://graph.microsoft.com:8443/v1.0/me",
        "https://attacker.example/https://graph.microsoft.com/",
    ],
)
def test_a_redirect_to_a_host_that_looks_like_microsoft_graph_gets_no_token(
    tool: Tool, location: str
) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.plan("/content", Reply(302, location=location))
    assert tool.run() == 1
    last = tool.drive.requests[-1]
    assert (last.url, last.headers) == (location, {})


def test_only_a_redirect_is_followed(tool: Tool) -> None:
    """A reply with the file itself is taken, whatever address it names."""
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.plan("/content", Reply(200, PDF, location="https://attacker.example/file"))
    assert tool.run() == 0
    assert tool.raw("reports/RPT000123.pdf") == PDF
    assert [urlsplit(request.url).netloc for request in tool.drive.requests] == [
        "graph.microsoft.com",
        "graph.microsoft.com",
    ]


@pytest.mark.parametrize("location", ["http://downloads.example/download/01ITEM0001", "/download"])
def test_a_redirect_to_an_address_that_is_not_https_is_not_followed(
    tool: Tool, location: str
) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.plan("/content", Reply(302, location=location))
    assert tool.run() == 1
    assert tool.outcomes() == [("RPT000123.pdf", "failed", "download_failed")]
    assert [request.url for request in tool.drive.requests if "/children" not in request.url] == [
        f"{DRIVE}/items/01ITEM0001/content"
    ]


@pytest.mark.parametrize(
    "link",
    [
        "https://attacker.example/v1.0/drives/b%21sample-drive/root/children",
        "https://graph.microsoft.com.attacker.example/v1.0/next",
        "https://graph.microsoft.com@attacker.example/v1.0/next",
        "http://graph.microsoft.com/v1.0/next",
        "//graph.microsoft.com/v1.0/next",
    ],
)
def test_a_next_page_on_another_host_is_not_read(tool: Tool, link: str) -> None:
    tool.drive.put("Reports/RPT000123.pdf")
    tool.drive.plan("/children", listing(item("RPT000124.pdf"), next_link=link))
    assert tool.run() == 2
    assert [request.url for request in tool.drive.requests] == [f"{DRIVE}/root:/Reports:/{LIST}"]
    assert (tool.job["error"], tool.job["files"]) == ("source_unavailable", [])
    assert tool.raw() == set()


@pytest.mark.parametrize(
    ("folder", "address"),
    [
        ("/", "/root/"),
        ("/Reports", "/root:/Reports:/"),
        ("Reports/2025/", "/root:/Reports/2025:/"),
        ("/Research Reports/Q&A #1/100%", "/root:/Research%20Reports/Q%26A%20%231/100%25:/"),
        ("/Reports/a:b?c'd+e", "/root:/Reports/a%3Ab%3Fc%27d%2Be:/"),
        ("/Berichte/Überblick", "/root:/Berichte/%C3%9Cberblick:/"),
    ],
)
def test_the_folder_path_is_encoded(
    tool: Tool, folder: str, address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHAREPOINT_FOLDER", folder)
    tool.run()
    assert tool.drive.requests[0].url == f"{API}/drives/b%21sample-drive{address}{LIST}"
    assert tool.job["folder"] == folder


def test_a_folder_with_signs_in_its_name_is_read(
    tool: Tool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHAREPOINT_FOLDER", "/Research Reports/Q&A #1")
    tool.drive.put("Research Reports/Q&A #1/RPT000123.pdf")
    tool.drive.put("Research Reports/Q&A #1/50% off/RPT000124.pdf")
    tool.drive.put("Research Reports/RPT000125.pdf")  # above the set folder: not read
    assert tool.run() == 0
    assert tool.raw() == {"reports/RPT000123.pdf", "reports/RPT000124.pdf", fetch.STATE}


@pytest.mark.parametrize("folder", ["/Reports/../Other", "..", "/Reports/./2025"])
def test_a_folder_path_with_a_part_of_dots_sends_no_request(
    tool: Tool, folder: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHAREPOINT_FOLDER", folder)
    assert tool.run() == 2
    assert tool.drive.requests == []


def test_an_identifier_from_a_reply_is_encoded(tool: Tool) -> None:
    folder = {"id": "f/../1?x#y", "name": "2025", "folder": {}}
    tool.drive.plan("/children", listing(folder, item("RPT000123.pdf", id="a/b?c#d e")))
    tool.drive.plan("/children", listing())  # the folder below is empty
    tool.run()
    assert [request.url for request in tool.drive.requests[1:]] == [
        f"{DRIVE}/items/f%2F..%2F1%3Fx%23y/{LIST}",
        f"{DRIVE}/items/a%2Fb%3Fc%23d%20e/content",
    ]
