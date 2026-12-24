"""The catalogue, the report boxes and the passage files that a load of the fixtures leaves.

In the format of contracts/schemas/loading.schema.json. The tests of the lookups and of the
policy snapshot put them in the store themselves: they do not need the loader.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

from contracts.ports import Area, FileStore
from tests.contract.schemas import check

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "fixtures" / "store"
SCALE: list[dict[str, Any]] = json.loads((STORE / "facts/ref/rating_scale.json").read_text())
RAIL, HOLDINGS, PIPELINES = "ZZRL:XZZA", "ZZRH:XZZA", "ZZPL:XZZA"
BANK, ZINC = "ZZBK:XZZA", "ZZ:XZZA"

Row = dict[str, Any]
CATALOGUE, BOXES = "catalog/documents.jsonl", "report_box.jsonl"


def code(order: int) -> str:
    """The code of a rating, by its place in the rating scale."""
    return str(SCALE[order - 1]["code"])


def name(order: int) -> str:
    return str(SCALE[order - 1]["name"])


def document(document_id: str, **values: Any) -> Row:
    """One live row of the catalogue."""
    company_keys = values.get("company_keys", [RAIL])
    row = {
        "document_id": document_id,
        "version": 1,
        "status": "live",
        "file_hash": "0" * 64,
        "text_hash": None,
        "metadata_hash": "0" * 64,
        "loader_version": "1",
        "format": "pdf",
        "load_job_id": "load_20250926_01",
        "loaded_at": "2025-09-26T08:00:00Z",
        "published_at": "2025-09-01T08:00:00Z",
        "report_date": values.get("published_at", "2025-09-01")[:10],
        "title": f"Title of {document_id}",
        "doc_kind": "Company report",
        "collection": "published",
        "company_keys": company_keys,
        "named_company_keys": company_keys,
        "tickers": [key.split(":")[0].lower() for key in company_keys],
        "research_area": "equity",
        "sector": "Transportation",
        "region": "Region A",
        "language": "en",
        "author_ids": ["an_01"],
        "page_count": 5,
        "has_html": True,
        "has_analyst_summary": True,
        "summary_passage_id": None,
        **values,
    }
    check("loading", "catalog_document", row)
    return row


def box(document: Row, order: int, target: float | None, **values: Any) -> Row:
    reading = {
        "rating_code": code(order),
        "price_target": target,
        "currency": "USD",
        "horizon": "12 months",
        "price": None,
        "price_date": None,
        "ticker": None,
        "exchange": None,
        "sector": None,
        **values,
    }
    row = {
        "document_id": document["document_id"],
        "version": document["version"],
        "company_key": document["company_keys"][0],
        "published_at": document["published_at"],
        "page": 1,
        "box": reading,
        "pdf_reading": reading,
        "html_reading": None,
        "differences": [],
    }
    check("loading", "report_box", row)
    return row


def _loaded() -> tuple[dict[str, Row], list[Row]]:
    """The ten sample reports, as fixtures/reports.py and publishing.jsonl describe them."""
    documents: dict[str, Row] = {}
    for line in (STORE / "raw/metadata/publishing.jsonl").read_text().splitlines():
        record = json.loads(line)
        ticker, number = record["ticker"], record["document_id"]
        documents[number] = document(
            number,
            company_keys=[f"{ticker}:{record['exchange']}"] if ticker else [],
            author_ids=[record["lead_analyst_key"]],
            **{
                field: record[field]
                for field in (
                    "published_at",
                    "title",
                    "doc_kind",
                    "research_area",
                    "sector",
                    "region",
                )
            },
        )
    documents["RPT000401"] = document(
        "RPT000401",
        company_keys=[ZINC],
        published_at="2025-09-12T00:00:00Z",
        sector="Materials",
        region=None,
        author_ids=["an_02"],
        has_html=False,
    )
    for number, row in documents.items():
        pdf = (STORE / f"raw/reports/{number}.pdf").read_bytes()
        row["file_hash"] = hashlib.sha256(pdf).hexdigest()
    documents["RPT000123"]["named_company_keys"] = [RAIL, PIPELINES]
    documents["RPT000123"]["summary_passage_id"] = "RPT000123_v1_0002"
    documents["RPT000124"] |= {
        "summary_passage_id": "RPT000124_v1_0002",
        "has_analyst_summary": False,
    }
    documents["RPT000501"]["named_company_keys"] = [RAIL, BANK]
    documents["RPT000602"]["named_company_keys"] = [RAIL]
    boxes = [
        box(documents["RPT000123"], 1, 36.0, price=30.0, price_date="2025-09-24"),
        box(documents["RPT000124"], 1, 38.0, price=30.4, price_date="2025-09-25"),
        box(documents["RPT000125"], 2, 34.0, price=29.1, price_date="2025-08-06"),
        box(documents["RPT000201"], 2, 49.0),
        box(documents["RPT000202"], 2, 52.0),
        box(documents["RPT000301"], 3, 15.0),
        box(documents["RPT000401"], 4, None, price=4.2, horizon=None),
    ]
    return documents, boxes


async def put_rows(files: FileStore, path: str, rows: list[Row], area: Area = "facts") -> None:
    content = "".join(json.dumps(row) + "\n" for row in rows)
    await files.put(area, path, content.encode(), overwrite=True)


async def rows_of(files: FileStore, path: str, area: Area = "facts") -> list[Row]:
    return [json.loads(line) for line in (await files.get(area, path)).decode().splitlines()]


async def put_loaded(files: FileStore) -> None:
    documents, boxes = _loaded()
    await put_rows(files, CATALOGUE, list(documents.values()))
    await put_rows(files, BOXES, boxes)
    for number in ("RPT000123", "RPT000124"):
        # Only the parts of a passage file that `getReport` reads.
        passages = [
            {
                "index_doc": {
                    "passage_id": f"{number}_v1_000{seq}",
                    "answer_text": f"Text {seq} of {number}.",
                    "page_from": seq,
                    "page_to": seq + 1,
                }
            }
            for seq in (1, 2)
        ]
        content = json.dumps({"passages": passages}).encode()
        await files.put("passages", f"{number}/v1.json", content, overwrite=True)


async def put_summary(files: FileStore, passage_id: str, text: str) -> None:
    """The passage file of the document and version that the identifier names, with one passage."""
    number, version, _ = passage_id.split("_")
    passage = {"passage_id": passage_id, "answer_text": text, "page_from": 2, "page_to": 3}
    content = json.dumps({"passages": [{"index_doc": passage}]}).encode()
    await files.put("passages", f"{number}/{version}.json", content, overwrite=True)


async def change(files: FileStore, path: str, document_id: str, **values: Any) -> None:
    """Change one row of the catalogue."""
    rows = await rows_of(files, path)
    await put_rows(
        files, path, [row | values if row["document_id"] == document_id else row for row in rows]
    )
