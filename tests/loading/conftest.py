"""Fixtures of session S3: the fakes with the fixture store, and doubles of three seams.

`find_companies`, the snapshot and `system_prompt` belong to other sessions. The doubles keep
these tests on the code of the loader alone.
"""

import contextlib
import dataclasses
import hashlib
import json
import re
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from app import prompts
from app.adapters.fake_parser import FakeParser
from app.facts import companies
from app.facts.companies import CompanyMention
from app.loading import load
from app.models.loading import LoadJob, LoadOutcome
from app.policy import snapshot
from app.ports import Ports, set_ports
from app.settings import settings
from contracts.ports import Clause, ParsedDocument, ParsedElement, Unavailable


class RecordingParser:
    """The fake parser, with a record of its calls and with documents of a test."""

    def __init__(self, fake: FakeParser) -> None:
        self.fake = fake
        self.calls: list[str] = []
        self.documents: dict[str, ParsedDocument] = {}
        self.unavailable: set[str] = set()

    async def parse(self, pdf: bytes) -> ParsedDocument:
        key = hashlib.sha256(pdf).hexdigest()
        self.calls.append(key)
        if key in self.unavailable:
            raise Unavailable("switched off")
        return self.documents.get(key) or await self.fake.parse(pdf)


class World:
    """The store and the fakes, with what a test does to them and looks at."""

    def __init__(self, ports: Ports, parser: RecordingParser) -> None:
        self.ports = ports
        self.files: Any = ports.files
        self.search: Any = ports.search
        self.models: Any = ports.models
        self.parser = parser

    async def run(self, **options: Any) -> dict[str, LoadOutcome]:
        self.job: LoadJob = await load.run(**options)
        return {outcome.document_id: outcome for outcome in self.job.outcomes}

    async def pdf(self, document_id: str) -> bytes:
        data: bytes = await self.files.get("raw", f"reports/{document_id}.pdf")
        return data

    async def put_pdf(
        self, document_id: str, data: bytes, parsed: ParsedDocument | None = None
    ) -> None:
        await self.files.put("raw", f"reports/{document_id}.pdf", data, overwrite=True)
        if parsed:
            self.parser.documents[hashlib.sha256(data).hexdigest()] = parsed

    async def edit(
        self, document_id: str, change: Callable[[ParsedDocument], ParsedDocument]
    ) -> None:
        """Replace a report by a file with other bytes whose elements went through `change`."""
        data = await self.pdf(document_id)
        parsed = await self.parser.parse(data)
        await self.put_pdf(document_id, data + b"% saved again\n", change(parsed))

    async def rows(self, area: str, path: str) -> list[dict[str, Any]]:
        if await self.files.stat(area, path) is None:
            return []
        return [json.loads(line) for line in (await self.files.get(area, path)).splitlines()]

    async def catalogue(self, document_id: str) -> list[dict[str, Any]]:
        rows = await self.rows("facts", "catalog/documents.jsonl")
        return [row for row in rows if row["document_id"] == document_id]

    async def boxes(self, document_id: str) -> list[dict[str, Any]]:
        rows = await self.rows("facts", "report_box.jsonl")
        return [row for row in rows if row["document_id"] == document_id]

    async def set_record(self, document_id: str, **values: Any) -> None:
        """Change the publishing record of a report, or add one from that of RPT000123."""
        path = "metadata/publishing.jsonl"
        rows = await self.rows("raw", path)
        found = next((row for row in rows if row["document_id"] == document_id), None)
        if found is None:
            found = {**rows[0], "document_id": document_id}
            rows.append(found)
        found.update(values)
        content = "\n".join(json.dumps(row) for row in rows).encode()
        await self.files.put("raw", path, content, overwrite=True)

    async def only(self, *document_ids: str) -> None:
        """Keep these reports in `raw` and no other. The store has no delete of its own."""
        for area, path in list(self.files._files):
            if area == "raw" and path.startswith("reports/"):
                if Path(path).stem not in document_ids:
                    del self.files._files[area, path]

    async def passages(self, document_id: str, version: int = 1) -> list[dict[str, Any]]:
        file = await self.passage_file(document_id, version)
        return [entry["index_doc"] for entry in file["passages"]]

    async def passage_file(self, document_id: str, version: int = 1) -> dict[str, Any]:
        content = await self.files.get("passages", f"{document_id}/v{version}.json")
        file: dict[str, Any] = json.loads(content)
        return file

    async def reviews(self, kind: str | None = None) -> list[dict[str, Any]]:
        items = [
            json.loads(await self.files.get("facts", info.path))
            for info in await self.files.list("facts", "review/rv_")
        ]
        return [item for item in items if kind in (None, item["kind"])]

    def indexed(self) -> set[str]:
        """The keys of the index, read without a call."""
        return set(self.search._passages)

    async def count(self, document_id: str, version: int) -> int:
        clauses = [Clause("document_id", "eq", document_id), Clause("version", "eq", version)]
        count: int = await self.search.count(clauses)
        return count

    def forget_calls(self) -> None:
        for fake in (self.parser, self.models, self.search):
            fake.calls.clear()

    def no_calls(self) -> bool:
        return not (self.parser.calls or self.models.calls or self.search.calls)


def element(kind: str, text: str = "", page: int = 1, **values: Any) -> ParsedElement:
    return ParsedElement(kind=kind, page=page, order=0, text=text, **values)  # type: ignore[arg-type]


def document(elements: Sequence[ParsedElement], pages: int = 1) -> ParsedDocument:
    ordered = tuple(dataclasses.replace(e, order=order) for order, e in enumerate(elements))
    return ParsedDocument(pages, ordered, "test", "1")


def reworded(old: str, new: str) -> Callable[[ParsedDocument], ParsedDocument]:
    """A change for `World.edit`."""

    def change(parsed: ParsedDocument) -> ParsedDocument:
        found = [dataclasses.replace(e, text=e.text.replace(old, new)) for e in parsed.elements]
        assert any(a != b for a, b in zip(found, parsed.elements, strict=True))
        return document(found, parsed.page_count)

    return change


@pytest.fixture
def world(ports: Ports, fixtures_dir: Path) -> World:
    """Not async, so that a test of a tool, which starts its own event loop, can use it too."""
    store = fixtures_dir / "store"
    for file in sorted(store.rglob("*")):
        if file.is_file():
            area, _, path = file.relative_to(store).as_posix().partition("/")
            # The in-memory store never waits: one step runs the call to its end.
            with contextlib.suppress(StopIteration):
                ports.files.put(area, path, file.read_bytes()).send(None)  # type: ignore
    parser = RecordingParser(FakeParser(fixtures_dir / "parsed"))
    in_use = dataclasses.replace(ports, parser=parser)
    set_ports(in_use)
    return World(in_use, parser)


@pytest.fixture(autouse=True)
def seams(fixtures_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    content = (fixtures_dir / "store" / "facts" / "companies.jsonl").read_text()
    rows = [json.loads(line) for line in content.splitlines()]

    def find_companies(text: str) -> list[CompanyMention]:
        """Names, aliases and tickers as strong matches; a bare short ticker is a weak one."""
        found = []
        for word in {word for row in rows for word in (row["name"], *row["aliases"])}:
            keys = tuple(r["company_key"] for r in rows if word in (r["name"], *r["aliases"]))
            for match in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I):
                found.append(CompanyMention(*match.span(), match[0], keys, "strong"))
        for row in rows:
            for match in re.finditer(rf"(?<!\w){row['ticker']}(?!\w)", text):
                short = len(row["ticker"]) < 3 and text[match.start() - 1] != "("
                key = (row["company_key"],)
                strength: Any = "weak" if short else "strong"
                found.append(CompanyMention(*match.span(), match[0], key, strength))
        return sorted(found, key=lambda mention: mention.start)

    async def nothing() -> None:
        return None

    monkeypatch.setattr(companies, "find_companies", find_companies)
    monkeypatch.setattr(snapshot, "startup", nothing)
    monkeypatch.setattr(snapshot, "shutdown", nothing)
    monkeypatch.setattr(snapshot, "current_snapshot", lambda: None)
    # No application reads the catalogue here, so a run does not wait for one.
    monkeypatch.setattr(settings, "snapshot_stale_after_s", 0)
    monkeypatch.setattr(prompts, "system_prompt", lambda name: ("1", f"The prompt {name}"))
    yield
