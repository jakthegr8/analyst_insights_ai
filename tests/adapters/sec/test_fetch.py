"""The release tool (docs/specs/18-releases.md), on a stand-in for the SEC: no test calls it."""

import argparse
import asyncio
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from app.adapters.sec import fetch
from app.adapters.sec.edgar import Edgar
from app.models.loading import StatedResults
from app.ports import ports
from contracts.ports import FileMissing, Unavailable
from tests.contract.schemas import check
from tests.loading.conftest import World, world

__all__ = ["world"]

RAIL = {
    "cik": 11,
    "company_key": "ZZRL:XZZA",
    "company_name": "Sample Rail Co.",
    "ticker": "ZZRL",
    "sec_name": "SAMPLE RAIL CO",
    "sec_ticker": "ZZRL",
}
BANK = {**RAIL, "cik": 33, "company_key": "ZZBK:XZZA", "company_name": "Sample Bank Corp."}
BANK["ticker"] = "ZZBK"
RELEASE = """<html><body><p>Sample Rail Co. reports second quarter 2025 results</p>
<table><tr><td></td><td colspan="2">Q2 2025</td><td colspan="2">Q2 2024</td></tr>
<tr><td>Adjusted EPS</td><td>$</td><td>0.64</td><td>$</td><td>0.55</td></tr>
ROWS</table></body></html>""".replace("ROWS", "<tr><td>Another line</td><td>1</td></tr>" * 200)
STATEMENTS = "<p>Condensed consolidated financial statements for the second quarter 2025</p>"
SAID = {
    "quarter": 2,
    "fiscal_year": 2025,
    "measures": [
        {"name": "Adjusted EPS", "kind": "eps", "unit": "per_share", "page": 1, "actual": 0.64}
    ],
}
NAMES = {
    "fields": ["cik", "name", "ticker", "exchange"],
    "data": [
        [11, "SAMPLE RAIL CO", "ZZRL", "NYSE"],
        [22, "Another Foundry Inc", "ZZPL", "NYSE"],
        [33, "Sample Bank Corp", "ZZBK", "NYSE"],
    ],
}


class Sec:
    """The two hosts of the SEC, with one filing of one exhibit for each company."""

    def __init__(self) -> None:
        self.page = RELEASE
        self.status = 200
        self.asked: list[tuple[str, Mapping[str, str]]] = []

    async def get(self, url: str, headers: Mapping[str, str]) -> tuple[int, bytes]:
        self.asked.append((url, headers))
        if "company_tickers" in url:
            body = json.dumps(NAMES)
        elif "/submissions/" in url:
            recent = {
                "form": ["8-K", "8-K", "10-Q", "8-K"],
                "filingDate": ["2025-07-24", "2025-07-10", "2025-07-24", "2024-07-24"],
                "acceptanceDateTime": ["2025-07-24T11:00:00.000Z"] * 4,
                "items": ["2.02,9.01", "5.02", "", "2.02"],
                "accessionNumber": [f"0000000011-25-00000{n}" for n in range(1, 5)],
            }
            body = json.dumps({"filings": {"recent": recent, "files": []}})
        elif url.endswith("-index.htm"):
            body = (
                "<table><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th>"
                "<th>Size</th></tr>"
                "<tr><td>1</td><td>8-K</td><td>cover.htm iXBRL</td><td>8-K</td><td>50387</td></tr>"
                "<tr><td>2</td><td>EX-99.1</td><td>release.htm</td><td>EX-99.1</td>"
                "<td>1002840</td></tr></table>"
            )
        else:
            body = self.page
        return self.status, body.encode()


@pytest.fixture
def sec(world: World, monkeypatch: pytest.MonkeyPatch) -> Sec:
    async def structured(*_: Any, **__: Any) -> Any:
        calls.append(1)
        return type("Reply", (), {"data": StatedResults.model_validate(SAID).model_dump()})

    calls: list[int] = []
    monkeypatch.setattr(ports().models, "structured", structured)
    monkeypatch.setattr("app.adapters.sec.edgar._WAIT_S", 0)
    monkeypatch.setattr("app.adapters.sec.edgar._BUSY_S", 0)
    stand_in = Sec()
    stand_in.calls = calls  # type: ignore[attr-defined]
    return stand_in


def run(sec: Sec, folder: Path, *rows: dict[str, Any], **options: Any) -> int:
    path = folder / "companies.jsonl"
    path.write_text("".join(f"{json.dumps(row)}\n" for row in rows))
    arguments: dict[str, Any] = {
        "match": None,
        "companies": path,
        "only": [],
        "since": "2025-07-01",
        "dry_run": False,
    }
    namespace = argparse.Namespace(**(arguments | options))
    return asyncio.run(fetch._run(namespace, Edgar(sec.get, "contact@example.com")))


def stored() -> list[dict[str, Any]]:
    try:
        content = asyncio.run(ports().files.get("facts", "releases.jsonl"))
    except FileMissing:
        return []
    return [json.loads(line) for line in content.splitlines()]


def last_job() -> dict[str, Any]:
    async def read() -> bytes:
        files = ports().files
        jobs = sorted(info.path for info in await files.list("records", "fetches/"))
        return await files.get("records", jobs[-1])

    found: dict[str, Any] = json.loads(asyncio.run(read()))
    return found


@pytest.fixture(autouse=True)
def _no_sample_releases(world: World) -> None:
    async def empty() -> None:
        await ports().files.put("facts", "releases.jsonl", b"", overwrite=True)

    asyncio.run(empty())


def test_a_run_reads_each_release_once(sec: Sec, tmp_path: Path) -> None:
    assert run(sec, tmp_path, RAIL) == 0
    (row,) = stored()
    check("loading", "release", row)
    assert (row["document_id"], row["published_at"]) == (
        "SEC-0000000011-25-000001",
        "2025-07-24T11:00:00Z",
    )
    assert row["url"].endswith("/11/000000001125000001/release.htm")
    assert (row["measures"][0]["actual"], row["measures"][0]["year_ago"]) == (0.64, 0.55)
    check("loading", "fetch_job", last_job())
    assert last_job()["counts"]["copied"] == 1
    assert "contact@example.com" in sec.asked[0][1]["User-Agent"]
    assert "contact@example.com" not in json.dumps([row, last_job()])
    assert run(sec, tmp_path, RAIL) == 0
    assert last_job()["counts"] == {"copied": 0, "unchanged": 1, "skipped": 0, "failed": 0}
    assert len(sec.calls) == 1  # type: ignore[attr-defined]


def test_a_count_with_no_model(sec: Sec, tmp_path: Path) -> None:
    assert run(sec, tmp_path, RAIL, dry_run=True) == 0
    assert last_job()["counts"]["skipped"] == 1
    assert (stored(), sec.calls) == ([], [])  # type: ignore[attr-defined]


def test_a_filing_with_the_statements_of_the_company(sec: Sec, tmp_path: Path) -> None:
    sec.page = STATEMENTS
    assert run(sec, tmp_path, RAIL) == 0
    assert (stored(), last_job()["files"], sec.calls) == ([], [], [])  # type: ignore[attr-defined]


def test_a_restricted_company_is_not_asked_for(sec: Sec, tmp_path: Path) -> None:
    assert run(sec, tmp_path, BANK) == 0
    assert (sec.asked, stored()) == ([], [])


def test_the_sec_cannot_be_read(sec: Sec, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run(sec, tmp_path, RAIL)
    sec.status = 403
    assert run(sec, tmp_path, RAIL) == 2
    assert last_job()["error"] == "source_unavailable"
    assert len(stored()) == 1


def test_a_release_that_the_model_could_not_read(
    sec: Sec, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def down(*_: Any, **__: Any) -> Any:
        raise Unavailable

    monkeypatch.setattr(ports().models, "structured", down)
    assert run(sec, tmp_path, RAIL) == 1
    assert last_job()["files"][0]["reason"] == "read_failed"
    assert stored() == []


def test_two_companies_with_nearly_one_name(sec: Sec, tmp_path: Path) -> None:
    path = tmp_path / "match.jsonl"
    assert run(sec, tmp_path, match=path) == 0
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    # ZZPL is another company at the SEC, ZZRH has nearly the name of ZZRL, ZZBK is restricted.
    assert rows == [RAIL]


def test_no_contact(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delenv("SEC_CONTACT", raising=False)
    monkeypatch.setattr(fetch, "configure", lambda: None)  # else later tests log to a closed stream
    assert fetch.main(["--match", "x"]) == 2
    assert "SEC_CONTACT" in capsys.readouterr().err
