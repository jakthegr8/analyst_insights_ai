"""The adapters that the conformance test set runs on. A later adapter adds one line here."""

import os
from collections.abc import AsyncIterator, Callable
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

# The live services, only when asked for: `./check.sh` needs no Azure service.
LIVE_AZURE = os.environ.get("AIA_LIVE_AZURE") == "1"
# What only the Azure search does has no fake to run on.
collect_ignore = [] if LIVE_AZURE else ["test_search_azure.py"]
if LIVE_AZURE:
    from tests.ports import azure_live

    FILE_STORES["azure"] = azure_live.file_store
    PARSERS["azure"] = azure_live.parser
    SEARCHES["azure"] = azure_live.search
    MODELS["azure"] = azure_live.models


async def _removed(adapter: object, name: str) -> None:
    if name == "azure":
        await azure_live.remove(adapter)


@pytest.fixture(params=FILE_STORES)
async def file_store(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[FileStore]:
    store = FILE_STORES[request.param](tmp_path)
    yield store
    await _removed(store, request.param)


@pytest.fixture(params=PARSERS)
async def parser(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[Parser]:
    adapter = PARSERS[request.param](tmp_path)
    yield adapter
    await _removed(adapter, request.param)


@pytest.fixture(params=SEARCHES)
async def search(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[Search]:
    adapter = SEARCHES[request.param](tmp_path)
    yield adapter
    await _removed(adapter, request.param)


@pytest.fixture(params=MODELS)
async def models(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[Models]:
    adapter = MODELS[request.param](tmp_path)
    yield adapter
    await _removed(adapter, request.param)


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
