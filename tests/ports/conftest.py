"""The adapters that the conformance test set runs on. A later adapter adds one line here."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from app.adapters.fake_files import MemoryFileStore
from app.adapters.fake_models import FakeModels
from app.adapters.fake_parser import FakeParser
from app.adapters.fake_search import FakeSearch
from app.adapters.local_files import LocalFolderFileStore
from contracts.ports import FileStore, Models, Parser, Search

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"

# Adapter name to a builder of an empty adapter. The argument is a folder of the test.
FILE_STORES: dict[str, Callable[[Path], FileStore]] = {
    "memory": lambda folder: MemoryFileStore(),
    "local": lambda folder: LocalFolderFileStore(folder),
}
PARSERS: dict[str, Callable[[Path], Parser]] = {
    "fake": lambda folder: FakeParser(FIXTURES / "parsed"),
}
SEARCHES: dict[str, Callable[[Path], Search]] = {
    "fake": lambda folder: FakeSearch(),
}
MODELS: dict[str, Callable[[Path], Models]] = {
    "fake": lambda folder: FakeModels(FIXTURES / "models"),
}


@pytest.fixture(params=FILE_STORES)
def file_store(request: pytest.FixtureRequest, tmp_path: Path) -> FileStore:
    return FILE_STORES[request.param](tmp_path)


@pytest.fixture(params=PARSERS)
def parser(request: pytest.FixtureRequest, tmp_path: Path) -> Parser:
    return PARSERS[request.param](tmp_path)


@pytest.fixture(params=SEARCHES)
def search(request: pytest.FixtureRequest, tmp_path: Path) -> Search:
    return SEARCHES[request.param](tmp_path)


@pytest.fixture(params=MODELS)
def models(request: pytest.FixtureRequest, tmp_path: Path) -> Models:
    return MODELS[request.param](tmp_path)


@pytest.fixture
def passage(models: Models) -> Callable[..., Any]:
    """`await passage(4, "Some text.", sector="Energy")`: a passage with its vector."""

    async def build(sequence: int, text: str, **fields: Any) -> dict[str, Any]:
        document_id = fields.get("document_id", "RPT000123")
        version = fields.get("version", 1)
        (vector,) = await models.embed([text])
        return {
            "passage_id": f"{document_id}_v{version}_{sequence:04}",
            "document_id": document_id,
            "version": version,
            "load_job_id": "load_01",
            "collection": "published",
            "content_type": "prose",
            "company_keys": ["ZZRL:XZZA"],
            "research_area": "equity",
            "sector": "Transportation",
            "region": "Region A",
            "doc_kind": "Company report",
            "language": "en",
            "author_ids": ["an_01"],
            "tickers": ["zzrl"],
            "published_at": "2025-09-25T11:30:00Z",
            "as_of": "2025-09-25",
            "report_date": "2025-09-25",
            "report_currency": "USD",
            "title": "A sample title",
            "text": text,
            "text_exact": text,
            "answer_text": text,
            "page_from": 1,
            "page_to": 1,
            "draft": False,
            "number_source": True,
            "view": "firm",
            "vector": vector,
            **fields,
        }

    return build
