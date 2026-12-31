"""The loader: from a report file in `raw` to live passages in the index.

Rules: docs/specs/04-loading.md. The steps have the names of its table "The steps".

shortcut: the catalogue and the report boxes are each one file that is written whole at every
change. Write them once for a group of reports when the catalogue passes some thousands of rows.
"""

import asyncio
import contextlib
import hashlib
import json
import logging
import re
from base64 import b64decode, b64encode
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Sequence
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
from datetime import date
from io import BytesIO
from typing import Any, get_args

from pypdf import PdfReader
from pypdf.errors import PyPdfError

from app import clock, prompts
from app.facts import companies as matching
from app.loading import box as boxes
from app.loading import results, review
from app.loading.enrich import describe, summarise
from app.loading.first_pages import prompt_version, read_first_pages
from app.loading.lists import CannotLoad, Lists, read_lists, read_rows
from app.loading.runs import claim_run, keep_seen, open_runs
from app.loading.split import Draft, body, normalised_text, sentences, split, texts_of, view_of
from app.log import log
from app.models.base import Model
from app.models.input import Company, PublishingRecord
from app.models.loading import (
    CatalogDocument,
    EmbeddingInfo,
    FirstPages,
    LoadJob,
    LoadOutcome,
    ParserInfo,
    Passage,
    PassageEntry,
    PassageFile,
    ReportBox,
    ReportResults,
    RunStart,
)
from app.policy import snapshot
from app.ports import ports
from app.settings import settings
from contracts.ports import Clause, FileMissing, ParsedDocument, ParsedElement, PortError

CATALOGUE, REPORT_BOXES = "catalog/documents.jsonl", "report_box.jsonl"
RESULTS = "results.jsonl"
# In place of the loader version, while the passages of a withdrawn version are deleted: it tells
# this row from one that a stopped run left and that was never live.
_WITHDRAWN = "withdrawn"
_REPORTS = "reports/"
# The fields that a catalogue row and its passages share, `load_job_id` aside.
_SHARED = (
    "document_id",
    "version",
    "collection",
    "research_area",
    "sector",
    "region",
    "doc_kind",
    "language",
    "author_ids",
    "published_at",
    "report_date",
)
_DOCUMENT_ID = re.compile(r"[A-Za-z0-9_\-]{1,64}")
_AS_OF = re.compile(r"\bas of (\d{4}-\d{2}-\d{2})\b", re.I)
_TICKER = re.compile(r"[a-z0-9.\-]{1,12}")
_MIDNIGHT = re.compile(r"T00:00:00(?:\.0+)?Z$")

# pypdf warns with bytes of the file, and no content of a report goes to the output.
logging.getLogger("pypdf").setLevel(logging.CRITICAL)


class Failed(Exception):
    """The report gets the outcome `failed` with this reason."""


@dataclass(frozen=True)
class Source:
    """A PDF of `raw/reports/` with what belongs to it (step 1)."""

    path: str
    document_id: str
    record: PublishingRecord | None
    record_line: bytes
    page_path: str | None  # the saved web page


@dataclass(frozen=True)
class Tags:
    """What step 5 finds about a report."""

    title: str
    company: Company | None
    ticker: str | None
    currency: str | None
    shared: dict[str, Any]  # the fields that the catalogue row and every passage share
    box: ReportBox | None
    named: list[str]  # the companies that the whole parsed text names
    # Only the catalogue row holds these three.
    report_reason: str | None = None
    industry: str | None = None
    first_pages: FirstPages | None = None  # None: no model could read them


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_ROW_TAGS = ("report_reason", "industry")


def _loaded_part(line: bytes) -> bytes:
    """The row of a publishing record without the tags that no passage holds: a change of those
    asks for no new load. A row without them stays byte for byte, as its stored hash has it."""
    record = json.loads(line) if line else {}
    if not record.keys() & {*_ROW_TAGS}:
        return line
    kept = {name: value for name, value in record.items() if name not in _ROW_TAGS}
    return json.dumps(kept).encode()


def _passage_path(document_id: str, version: int) -> str:
    return f"{document_id}/v{version}.json"


def _parsed_path(file_hash: str) -> str:
    return f"parsed/{file_hash}.json"


def parsed_from(content: bytes) -> ParsedDocument:
    """The result of the parser from the bytes of `parsed_bytes`."""
    stored = json.loads(content)
    return ParsedDocument(
        **{
            **stored,
            "elements": tuple(
                ParsedElement(
                    **{
                        **element,
                        "rows": element["rows"] and tuple(map(tuple, element["rows"])),
                        "image": element["image"] and b64decode(element["image"]),
                    }
                )
                for element in stored["elements"]
            ),
        }
    )


def parsed_bytes(parsed: ParsedDocument) -> bytes:
    elements = [
        {**asdict(element), "image": element.image and b64encode(element.image).decode()}
        for element in parsed.elements
    ]
    return json.dumps({**asdict(replace(parsed, elements=())), "elements": elements}).encode()


async def read_parsed(file_hash: str) -> ParsedDocument:
    """The stored result of the parser. `FileMissing` when none is stored."""
    return parsed_from(await ports().files.get("passages", _parsed_path(file_hash)))


async def _parse(file_hash: str, data: bytes) -> ParsedDocument:
    """The elements of a report: the stored result of the parser, or a new one, which is stored.

    A later load of the same file, after a change of the split or of the company list, then
    costs no parser call: the parser was the largest cost of a load.

    shortcut: a stored result is used whatever the version of the parser is. Remove the files
    under `parsed/` of the area `passages` to read the reports with a new parser.
    """
    try:
        return await read_parsed(file_hash)
    except FileMissing:
        parsed = await ports().parser.parse(data)
        body = parsed_bytes(parsed)
        await ports().files.put("passages", _parsed_path(file_hash), body, overwrite=True)
        return parsed


def check_pdf(
    data: bytes, *, max_bytes: int | None = None, max_pages: int | None = None
) -> str | None:
    """Why the parser may not get the file, or None (step 3). The limits are those of a report
    when none is given."""
    if len(data) > (max_bytes or settings.upload_max_bytes):
        return "too_large"
    try:
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            return "encrypted"
        if len(reader.pages) > (max_pages or settings.upload_max_pages):
            return "too_many_pages"
    except PyPdfError:
        return "not_a_pdf"
    return None


async def _detect(lists: Lists) -> list[Source]:
    """Step 1. A withdrawal goes first, then the earlier publication, then the lower identifier."""
    paths = [info.path for info in await ports().files.list("raw", _REPORTS)]
    held = set(paths)
    sources = []
    for path in paths:
        if not path.lower().endswith(".pdf"):
            continue
        document_id = path.removeprefix(_REPORTS)[: -len(".pdf")]
        record, line = lists.publishing.get(document_id, (None, b""))
        pages = [f"{_REPORTS}{document_id}{ending}" for ending in (".html", ".mhtml")]
        page = next((page for page in pages if page in held), None)
        sources.append(Source(path, document_id, record, line, page))

    def order(source: Source) -> tuple[bool, bool, float, str]:
        record = source.record
        # The time of a report with no record is known only after the parse: it goes last.
        published = clock.from_text(record.published_at).timestamp() if record else 0.0
        return not (record and record.withdrawn), record is None, published, source.document_id

    return sorted(sources, key=order)


# The step of the report that a task loads, and the locks that the task holds until its report
# is done: each task has its own, because a run loads several reports at the same time.
_STEP: ContextVar[str] = ContextVar("load_step", default="")
_HELD: ContextVar[contextlib.AsyncExitStack] = ContextVar("load_held")


class Loader:
    """One run over the reports. It holds the catalogue and the report boxes in memory.

    `load` can run for several reports at the same time (`load_concurrency`). Three things keep
    that safe: one writer of the catalogue and of the boxes at a time, one loader of the same
    content at a time, and a limit on the model calls that are open.
    """

    def __init__(self, job_id: str, force: Collection[str], companies: bytes) -> None:
        self.job_id = job_id
        # What decides the tags of a report: the rules of the loader and the company list.
        self.loader_version = f"{settings.loader_version}+{_sha256(companies)[:16]}"
        self.force = force
        self.index_ready = False
        self._replaced: dict[str, CatalogDocument] = {}  # versions that still have passages
        self._writes = asyncio.Lock()
        self._same_content: dict[tuple[str, str], asyncio.Lock] = {}
        self._model_calls = asyncio.Semaphore(4 * settings.load_concurrency)

    @property
    def step(self) -> str:
        """For the error of a file: which step failed."""
        return _STEP.get()

    @step.setter
    def step(self, name: str) -> None:
        _STEP.set(name)

    async def start(self) -> list[Source]:
        self.lists = await read_lists()
        self.catalogue = [
            row for row, _ in await read_rows("facts", CATALOGUE, CatalogDocument, optional=True)
        ]
        self.boxes = [
            row for row, _ in await read_rows("facts", REPORT_BOXES, ReportBox, optional=True)
        ]
        self.open_items = await review.open_items()
        sources = await _detect(self.lists)
        if set(self.force) - {source.document_id for source in sources}:
            raise CannotLoad("A report that --force names is not in raw/reports/.")
        return sources

    async def load(self, source: Source) -> LoadOutcome:
        """Take one file to its outcome. A fault of one file never stops the run."""
        self.step = "read"
        data = b""
        try:
            async with contextlib.AsyncExitStack() as held:
                _HELD.set(held)
                data = await ports().files.get("raw", source.path)
                return await self._decide(source, data)
        except Failed as reason:
            error = str(reason)
        except Exception as fault:
            # The step and the class only: the message of a fault can quote the file.
            error = f"{self.step}: {type(fault).__name__}"
        return self._outcome(source, _sha256(data), "failed", error=error)

    async def clear(self, source: Source, outcome: LoadOutcome) -> LoadOutcome:
        """Take the version that this load replaced out of the index.

        The web application answers from the old version until it reads the catalogue again. After
        this wait it has read it, or it refuses to answer from a list that is so old.
        """
        if not (old := self._replaced.pop(source.document_id, None)):
            return outcome
        await asyncio.sleep(settings.snapshot_stale_after_s)
        try:
            await self._remove(old, "replaced")
        except Exception as fault:
            error = f"remove: {type(fault).__name__}"
            return self._outcome(source, outcome.file_hash, "failed", error=error)
        return outcome

    def _outcome(self, source: Source, file_hash: str, outcome: str, **values: Any) -> LoadOutcome:
        empty = {"version": None, "duplicate_of": None, "passage_count": None, "error": None}
        return LoadOutcome.model_validate(
            {
                "document_id": source.document_id,
                "file_hash": file_hash,
                "outcome": outcome,
                **empty,
                **values,
            }
        )

    # --- steps 2 to 4: what to do with the file -----------------------------------

    async def _decide(self, source: Source, data: bytes) -> LoadOutcome:
        if not _DOCUMENT_ID.fullmatch(source.document_id) or not source.path.endswith(".pdf"):
            raise Failed("invalid_name")
        self.step = "queue"
        file_hash = _sha256(data)
        page = await ports().files.get("raw", source.page_path) if source.page_path else None
        metadata_hash = _sha256(_loaded_part(source.record_line) + (page or b""))
        rows = [row for row in self.catalogue if row.document_id == source.document_id]
        rows.sort(key=lambda row: row.version)
        live = next((row for row in rows if row.status == "live"), None)

        if source.record and source.record.withdrawn:
            await self._withdraw(rows)
            version = rows[-1].version if rows else None
            return self._outcome(source, file_hash, "withdrawn", version=version)
        # A run that stopped, or a delete that failed, after a newer version went live.
        self.step = "remove"
        for row in rows[:-1]:
            if row.status == "loading":
                await self._remove(row, "replaced")
        # A withdrawal that failed and is taken back leaves a version that was live. Answers name
        # its passages, so nothing else gets its number.
        if rows and rows[-1].status == "loading" and rows[-1].loader_version == _WITHDRAWN:
            await self._remove(rows[-1], "withdrawn")
            rows[-1] = rows[-1].model_copy(update={"status": "withdrawn"})
        self.step = "queue"
        if twin := await self._twin(source, "file_hash", file_hash):
            return await self._duplicate(source, file_hash, twin, rows)

        # A version that a stopped run left behind is loaded again as the same version.
        unfinished = bool(rows) and rows[-1].status == "loading"
        version = (rows[-1].version + (not unfinished)) if rows else 1
        must_load = (
            live is None
            or unfinished
            or source.document_id in self.force
            # shortcut: a change of the company list loads every report again, with its model
            # calls; `--tag-again` does that work with no model call.
            or live.loader_version != self.loader_version
            or live.metadata_hash != metadata_hash
        )
        if live and not must_load:
            tags = {name: getattr(source.record, name, None) for name in _ROW_TAGS}
            if live.first_pages:
                tags["report_reason"] = tags["report_reason"] or live.first_pages.report_type
            if tags != {name: getattr(live, name) for name in _ROW_TAGS}:
                live = live.model_copy(update=tags)
                await self._save_row(live)
        if live and not must_load and live.file_hash == file_hash:
            return self._outcome(source, file_hash, "unchanged", version=live.version)

        self.step = "sanitise"
        if reason := await asyncio.to_thread(check_pdf, data):
            raise Failed(reason)
        self.step = "parse"
        parsed = await _parse(file_hash, data)
        text = normalised_text(parsed)
        if len(text) < settings.no_text_chars_per_page * parsed.page_count:
            detail = {"characters": len(text), "pages": parsed.page_count}
            await self._review("no_text", source, version, detail)
            raise Failed("no_text")
        text_hash = _sha256(text.encode())
        if twin := await self._twin(source, "text_hash", text_hash):
            return await self._duplicate(source, file_hash, twin, rows)
        if live and not must_load and live.text_hash == text_hash:
            await self._save_row(live.model_copy(update={"file_hash": file_hash}))
            return self._outcome(source, file_hash, "unchanged_text", version=live.version)

        hashes = {"file_hash": file_hash, "text_hash": text_hash, "metadata_hash": metadata_hash}
        count, missing = await self._load_version(source, version, parsed, page, hashes, live)
        return self._outcome(
            source,
            file_hash,
            "loaded" if version == 1 else "new_version",
            version=version,
            passage_count=count,
            error=missing,
        )

    async def _twin(self, source: Source, field: str, value: str) -> str | None:
        """The live report with the same content under another identifier.

        A report with the same content that another task loads right now is waited for, so of
        two such reports one is loaded and the other is its duplicate, never both.
        """
        same = self._same_content.setdefault((field, value), asyncio.Lock())
        await _HELD.get().enter_async_context(same)
        return self._live_twin(source, field, value)

    def _live_twin(self, source: Source, field: str, value: str) -> str | None:
        for row in self.catalogue:
            if row.status == "live" and row.document_id != source.document_id:
                if getattr(row, field) == value:
                    return row.document_id
        return None

    async def _duplicate(
        self, source: Source, file_hash: str, twin: str, rows: list[CatalogDocument]
    ) -> LoadOutcome:
        if rows and rows[-1].status == "loading":  # no later run would take it up
            self.step = "remove"
            await self._remove(rows[-1], "replaced")
        await self._review("duplicate_content", source, None, {"duplicate_of": twin})
        return self._outcome(source, file_hash, "duplicate_content", duplicate_of=twin)

    async def _withdraw(self, rows: list[CatalogDocument]) -> None:
        self.step = "withdraw"
        for row in rows:
            if row.status in ("live", "loading"):
                # Not live before the delete: a report that comes back after a delete that failed
                # is then loaded again, and is never `unchanged` with no passages.
                if row.status == "live":
                    mark = {"status": "loading", "loader_version": _WITHDRAWN}
                    await self._save_row(row.model_copy(update=mark))
                await self._remove(row, "withdrawn")

    # --- steps 5 to 9 -------------------------------------------------------------

    async def _load_version(
        self,
        source: Source,
        version: int,
        parsed: ParsedDocument,
        page: bytes | None,
        hashes: dict[str, str],
        live: CatalogDocument | None,
    ) -> tuple[int, str | None]:
        """Load one version. Returns its passage count and a note on missing model texts."""
        self.step = "tag"
        tags = await self._tag(source, version, parsed, page)
        self.step = "split"
        analysts = {analyst.name for analyst in self.lists.analysts}
        drafts, stored_parts = await split(parsed, analysts)

        self.step = "enrich"
        # One description for each table and chart, also when it is cut. They are asked for at
        # the same time, within the limit on open model calls of the run.
        described: dict[int, tuple[ParsedElement, str]] = {}
        for draft in drafts:
            if draft.source:
                described.setdefault(draft.source.order, (draft.source, draft.caption))

        async def description(element: ParsedElement, caption: str) -> str | None:
            async with self._model_calls:
                return await describe(element, caption)

        texts = await asyncio.gather(*(description(*one) for one in described.values()))
        descriptions: dict[int, str | None] = dict(zip(described, texts, strict=True))
        entries = [
            await self._entry(tags, seq, draft, descriptions)
            for seq, draft in enumerate(drafts, start=1)
        ]
        analyst_summary = next(
            (e.index_doc.passage_id for e in entries if e.index_doc.content_type == "doc_summary"),
            None,
        )
        summary_id = analyst_summary
        notes = ["first_pages_missing"] if tags.first_pages is None else []
        if missing := sum(text is None for text in descriptions.values()):
            notes.append(f"descriptions_missing: {missing}")
        if analyst_summary is None:
            summary_id, reason = await self._add_summary(tags, entries, parsed.page_count)
            if reason == "unavailable":
                notes.append("summary_missing")
            elif reason:
                await self._review("summary_rejected", source, version, {"check": reason})

        self.step = "embed"
        if entries:
            vectors = await ports().models.embed([entry.index_doc.text for entry in entries])
            for entry, vector in zip(entries, vectors, strict=True):
                entry.index_doc.vector = vector

        # The restricted screen of a report uses these keys, and the PDF shows all of its text:
        # also the headings, the page headers and footers and the parts that no passage holds.
        named = dict.fromkeys(key for entry in entries for key in entry.index_doc.company_keys)
        named.update(dict.fromkeys(tags.named))
        row = CatalogDocument(
            **tags.shared,
            report_reason=tags.report_reason,
            industry=tags.industry,
            first_pages=tags.first_pages,
            tickers=tickers_of(tags.ticker, []),
            **hashes,
            status="loading",
            loader_version=self.loader_version,
            format="pdf",
            loaded_at=clock.to_text(clock.now()),
            title=tags.title,
            company_keys=[tags.company.company_key] if tags.company else [],
            named_company_keys=list(named),
            page_count=parsed.page_count,
            has_html=page is not None,
            has_analyst_summary=analyst_summary is not None,
            summary_passage_id=summary_id,
        )
        file = PassageFile(
            document_id=source.document_id,
            version=version,
            load_job_id=self.job_id,
            file_hash=hashes["file_hash"],
            text_hash=hashes["text_hash"],
            page_count=parsed.page_count,
            token_count=sum(e.tokens for e in entries if e.index_doc.answer_text),
            parser=ParserInfo(name=parsed.parser_name, version=parsed.parser_version),
            # The interface gives no model name for `embed`: the name of the adapter stands for it.
            embedding=EmbeddingInfo(model=ports().adapters["models"], dimensions=1024),
            passage_count=len(entries),
            passages=entries,
            stored_parts=stored_parts,
        )
        await self._push(source, row, file, tags.box, live)
        return len(entries), "; ".join(notes) or None

    async def _push(
        self,
        source: Source,
        row: CatalogDocument,
        file: PassageFile,
        report_box: ReportBox | None,
        live: CatalogDocument | None,
    ) -> None:
        """The push of step 8, and step 9.

        The index holds passages of a version only while its row is `loading` or `live`. The live
        version keeps its passages until the new one is live. So a report can be answered at
        every point, and the next run takes up a run that stops at any place in between.
        """
        self.step = "push"
        search = ports().search
        async with self._writes:  # the first two reports of a run do not both create the index
            if not self.index_ready:
                await search.ensure_index()
                self.index_ready = True
        # A stopped run can have pushed more passages of this version than there are now.
        await self._delete_passages(row.document_id, row.version)
        await self._save_row(row)
        path = _passage_path(row.document_id, row.version)
        await ports().files.put("passages", path, file.model_dump_json().encode(), overwrite=True)
        if file.passages:
            await search.upsert([entry.index_doc.as_json() for entry in file.passages])

        self.step = "verify"
        found = await _count(row.document_id, row.version)
        if found != file.passage_count:
            detail = {"expected": file.passage_count, "found": found}
            await self._review("count_mismatch", source, row.version, detail)
            raise Failed("count_mismatch")
        await self._save_box(row, report_box)
        await self._save_row(
            row.model_copy(update={"status": "live", "loaded_at": clock.to_text(clock.now())}),
            replaced=live,
        )
        if live:
            self._replaced[source.document_id] = live

    async def _tag(
        self, source: Source, version: int, parsed: ParsedDocument, page: bytes | None
    ) -> Tags:
        """Step 5: what the publishing record gives, else the box, else the first pages."""
        record = source.record
        first_page = [element for element in parsed.elements if element.page == 1]
        header = next((e.text for e in first_page if e.kind == "page_header"), "")
        # "<publisher> | <report type> | <report date>"
        parts = [part.strip() for part in header.split("|")]
        try:
            printed_date = date.fromisoformat(parts[-1]).isoformat()
        except ValueError:
            printed_date = None
        doc_kind = record.doc_kind if record else (parts[-2] if len(parts) > 1 else "")
        if not doc_kind:
            raise Failed("no_report_type")

        async with self._model_calls:
            sectors = sorted({one.sector for one in self.lists.companies if one.sector})
            first_pages = await read_first_pages(parsed, sectors)
        said = first_pages or FirstPages(prompt_version="none")
        printed_date = printed_date or said.report_date
        report_date = printed_date or (record.published_at[:10] if record else None)
        if not report_date:
            raise Failed("no_report_date")
        published_at = record.published_at if record else f"{report_date}T00:00:00Z"
        # A record at midnight states a day and no time. The day that the report prints is right.
        if record and _MIDNIGHT.search(published_at) and published_at[:10] != report_date:
            published_at = f"{report_date}T00:00:00Z"
            await self._review("date_difference", source, version, {"fields": ["published_at"]})

        # An economics or FICC report has no box, and none is looked for.
        with_box = record is None or record.research_area == "equity"
        tables = boxes.pdf_tables(parsed) if with_box else []
        pdf, unread = boxes.read_box(tables, self.lists.ratings)
        has_box = bool(unread) or any(value is not None for value in pdf.model_dump().values())
        html = None
        if has_box and page is not None and source.page_path:
            html_tables = boxes.html_tables(source.page_path, page)
            html = boxes.read_box(html_tables, self.lists.ratings)[0]
        differences = boxes.differences(pdf, html)
        if unread:
            detail: dict[str, Any] = {"reason": "not_read", "fields": unread}
            await self._review("box_difference", source, version, detail)
        if differences:
            detail = {"reason": "readings_differ", "fields": differences}
            await self._review("box_difference", source, version, detail)
        if with_box and not has_box and record and record.ticker:
            await self._review("box_difference", source, version, {"reason": "no_box"})

        ticker, exchange = pdf.ticker, pdf.exchange
        if record and record.ticker:
            ticker, exchange = record.ticker, record.exchange
        company = self._company(ticker, exchange)
        title = (record.title if record else None) or said.headline
        title = title or next(
            (e.text.strip() for e in body(parsed) if e.kind == "title"), source.document_id
        )
        named = named_companies([title, *_whole_text(parsed)])
        if not ticker:
            company = self._stated_company(said, named)
            ticker = company.ticker if company else said.ticker
        elif not company:
            detail = {"ticker": ticker, "exchange": exchange}
            await self._review("company_not_found", source, version, detail)
        area = record.research_area if record else ("equity" if pdf.ticker else None)
        if area is None:
            await self._review("research_area_missing", source, version, {})

        lines = {element.text.strip() for element in first_page if element.kind == "paragraph"}
        lines.update(said.analysts)
        printed = [a.analyst_key for a in self.lists.analysts if a.name in lines]
        lead = [record.lead_analyst_key] if record else []
        report_box = None
        if has_box:
            report_box = ReportBox(
                document_id=source.document_id,
                version=version,
                company_key=company.company_key if company else None,
                published_at=published_at,
                page=1,
                box=pdf,
                pdf_reading=pdf,
                html_reading=html,
                differences=differences,
            )
        return Tags(
            title=title,
            company=company,
            ticker=ticker,
            currency=pdf.currency,
            shared={
                "document_id": source.document_id,
                "version": version,
                "load_job_id": self.job_id,
                "collection": "published",
                "research_area": area,
                "sector": (record.sector if record else None)
                or pdf.sector
                or (company.sector if company else None)
                or said.sector,
                "region": record.region if record else None,
                "doc_kind": doc_kind,
                "language": (record.language if record else None) or "en",
                "author_ids": list(dict.fromkeys(lead + printed)),
                "published_at": published_at,
                "report_date": report_date,
            },
            box=report_box,
            named=named,
            report_reason=(record.report_reason if record else None) or said.report_type,
            industry=record.industry if record else None,
            first_pages=first_pages,
        )

    def _company(self, ticker: str | None, exchange: str | None) -> Company | None:
        """The one company of the company list with the ticker, and the exchange when stated."""
        found = [
            company
            for company in self.lists.companies
            if company.ticker == ticker and exchange in (None, company.exchange)
        ]
        return found[0] if len(found) == 1 else None

    def _stated_company(self, said: FirstPages, named: Collection[str]) -> Company | None:
        """The one company of the list that the first pages state: by its name, or by its ticker
        when the report names it too. Two companies of two countries can have one ticker."""
        by_name = named_companies([said.company_name or ""])
        found = [
            company
            for company in self.lists.companies
            if company.company_key in by_name
            or (company.ticker == said.ticker and company.company_key in named)
        ]
        return found[0] if len(found) == 1 else None

    async def _entry(
        self,
        tags: Tags,
        seq: int,
        draft: Draft,
        descriptions: dict[int, str | None],
        *,
        generated: bool = False,
    ) -> PassageEntry:
        """The passage of a draft: its key, header, companies and dates (steps 6 and 7)."""
        shared, company = tags.shared, tags.company
        keys = [company.company_key] if company else []
        description = descriptions.get(draft.source.order) if draft.source else None
        cells = texts_of(draft.source) if draft.source else []
        texts = [tags.title, *draft.section_path, description or "", draft.answer_text, *cells]
        keys = list(dict.fromkeys(keys + named_companies(texts, tags.named)))

        header = _header(tags, draft.section_path, draft.page_from, draft.page_to)
        # A description that repeats the caption is not written twice.
        search_text = dict.fromkeys(filter(None, (description, draft.search_text)))
        text = "\n".join((header, *search_text))
        stated = set(_AS_OF.findall(draft.answer_text))
        passage = Passage(
            **shared,
            passage_id=f"{shared['document_id']}_v{shared['version']}_{seq:04d}",
            content_type=draft.content_type,
            company_keys=keys,
            tickers=tickers_of(tags.ticker, keys),
            report_currency=tags.currency,
            as_of=stated.pop() if len(stated) == 1 else shared["report_date"],
            title=tags.title,
            text=text,
            text_exact=text,
            answer_text=draft.answer_text,
            page_from=draft.page_from,
            page_to=draft.page_to,
            draft=False,
            number_source=bool(draft.answer_text) and not generated,
            view=draft.view,
        )
        return PassageEntry(
            seq=seq,
            section_path=draft.section_path,
            tokens=await ports().models.count_tokens(draft.answer_text or text),
            index_doc=passage,
        )

    async def _add_summary(
        self, tags: Tags, entries: list[PassageEntry], page_count: int
    ) -> tuple[str | None, str]:
        """Add the generated summary, for a report whose analyst wrote none, to the entries.

        Its passage and "", or None and why there is none.
        """
        held = [e for e in entries if e.index_doc.number_source]
        analysis = [e for e in held if e.index_doc.content_type != "disclosure"]
        prose = [e for e in analysis if e.index_doc.content_type != "table"] or analysis
        passages, tokens = {}, 0
        for entry in prose:  # a very long report is summarised from its first part
            tokens += entry.tokens
            if tokens > settings.whole_report_max_tokens:
                break
            section = entry.section_path[-1] if entry.section_path else ""
            passages[entry.index_doc.passage_id] = {**entry.index_doc.as_json(), "section": section}
        if not passages:
            return None, ""
        # The check reads what the summary was written from, and no more: the passages of a
        # long report beyond the limit would go to the model once for each sentence.
        summary, reason = await summarise(tags.title, passages)
        if not summary:
            return None, reason
        draft = Draft(
            content_type="doc_summary",
            section_path=[],
            page_from=1,
            page_to=page_count,
            answer_text=summary,
            search_text=summary,
            view=view_of(sentences(summary)),
        )
        entry = await self._entry(tags, entries[-1].seq + 1, draft, {}, generated=True)
        entries.append(entry)
        return entry.index_doc.passage_id, ""

    async def add_summary(self, source: Source, row: CatalogDocument) -> str:
        """Write the summary that a live version misses, from its passage file. The version, its
        other passages and the loader version stay. The outcome, as the job file counts it."""
        path = _passage_path(row.document_id, row.version)
        file = PassageFile.model_validate_json(await ports().files.get("passages", path))
        if not file.passages:
            return "rejected"
        tags = Tags(
            title=row.title,
            company=next(
                (c for c in self.lists.companies if c.company_key in row.company_keys), None
            ),
            ticker=row.tickers[0].upper() if row.tickers else None,
            currency=file.passages[0].index_doc.report_currency,
            shared={name: getattr(row, name) for name in _SHARED} | {"load_job_id": self.job_id},
            box=None,
            named=row.named_company_keys,
        )
        summary_id, reason = await self._add_summary(tags, file.passages, row.page_count)
        if summary_id is None:
            if reason == "unavailable":
                return "failed"
            await self._review("summary_rejected", source, row.version, {"check": reason})
            return "rejected"
        entry = file.passages[-1]
        [entry.index_doc.vector] = await ports().models.embed([entry.index_doc.text])
        file.load_job_id = self.job_id  # the application reads a changed file by its run
        file.passage_count += 1
        file.token_count += entry.tokens
        await ports().search.upsert([entry.index_doc.as_json()])
        await ports().files.put("passages", path, file.model_dump_json().encode(), overwrite=True)
        # The row is last: a run that stops before it writes the summary again, on the same key.
        keys = [*row.named_company_keys, *entry.index_doc.company_keys]
        written = {
            "named_company_keys": list(dict.fromkeys(keys)),
            "summary_passage_id": summary_id,
            "load_job_id": self.job_id,
        }
        await self._save_row(row.model_copy(update=written))
        for item in self.open_items:
            if (item.kind, item.document_id) == ("summary_rejected", row.document_id):
                note = f"{self.job_id} wrote the summary."
                await review.close_item(item.review_id, "loader", note)
        return "summarised"

    async def read_again(self, source: Source, row: CatalogDocument) -> str:
        """Read the first pages of a live version again, and write what follows from them: in its
        row, and in the fields and the header of its passages. The version and the loader version
        stay, and no parser is called. The outcome, as the job file counts it."""
        page = await ports().files.get("raw", source.page_path) if source.page_path else None
        try:
            tags = await self._tag(source, row.version, await read_parsed(row.file_hash), page)
        except Failed:
            return "failed"
        if tags.first_pages is None:
            return "failed"
        path = _passage_path(row.document_id, row.version)
        file = PassageFile.model_validate_json(await ports().files.get("passages", path))
        own = [tags.company.company_key] if tags.company else []
        # The company of an earlier reading goes, unless the report names it.
        gone = {*row.company_keys} - {*own, *tags.named}
        moved = []
        for entry in file.passages:
            passage = entry.index_doc
            header = _header(tags, entry.section_path, passage.page_from, passage.page_to)
            text = "\n".join((header, *passage.text.split("\n")[1:]))
            if text != passage.text:
                moved.append(passage)
            if passage.as_of == row.report_date:
                passage.as_of = tags.shared["report_date"]
            for name in (*_SHARED, "load_job_id"):
                setattr(passage, name, tags.shared[name])
            kept = [key for key in passage.company_keys if key not in gone]
            passage.company_keys = list(dict.fromkeys([*own, *kept]))
            passage.tickers = tickers_of(tags.ticker, passage.company_keys)
            passage.title, passage.text, passage.text_exact = tags.title, text, text
        if moved:  # the header is a part of what the vector stands for
            vectors = await ports().models.embed([passage.text for passage in moved])
            for passage, vector in zip(moved, vectors, strict=True):
                passage.vector = vector
        file.load_job_id = self.job_id  # the application reads a changed file by its run
        if file.passages:
            await ports().search.upsert([entry.index_doc.as_json() for entry in file.passages])
        await ports().files.put("passages", path, file.model_dump_json().encode(), overwrite=True)
        # The row is last: a run that stops before it reads the report again.
        named = [key for key in (*own, *row.named_company_keys, *tags.named) if key not in gone]
        written = {
            **{name: tags.shared[name] for name in (*_SHARED, "load_job_id")},
            "title": tags.title,
            "company_keys": own,
            "named_company_keys": list(dict.fromkeys(named)),
            "tickers": tickers_of(tags.ticker, []),
            "report_reason": tags.report_reason,
            "industry": tags.industry,
            "first_pages": tags.first_pages,
        }
        row = row.model_copy(update=written)
        await self._save_box(row, tags.box)
        await self._save_row(row)
        return "read"

    # --- the files that the loader writes -------------------------------------------

    async def _remove(self, row: CatalogDocument, status: str) -> None:
        """Take a version that is no longer live out of the index, then give it its last status."""
        await self._delete_passages(row.document_id, row.version)
        await self._save_row(row.model_copy(update={"status": status}))

    async def _delete_passages(self, document_id: str, version: int) -> None:
        """Take a version out of the index. Its passage file names every passage it had."""
        try:
            content = await ports().files.get("passages", _passage_path(document_id, version))
        except FileMissing:
            return
        ids = [entry["index_doc"]["passage_id"] for entry in json.loads(content)["passages"]]
        await ports().search.delete(ids)

    async def _save_row(
        self, row: CatalogDocument, *, replaced: CatalogDocument | None = None
    ) -> None:
        """One write of the catalogue: the new row, and the row that it replaces.

        The replaced row is `loading` until its passages are out of the index.
        """
        changed = {(row.document_id, row.version): row}
        if replaced:
            old = replaced.model_copy(update={"status": "loading"})
            changed[old.document_id, old.version] = old
        async with self._writes:  # a write of another report in between would be lost
            rows = [r for r in self.catalogue if (r.document_id, r.version) not in changed]
            rows = sorted([*rows, *changed.values()], key=lambda r: (r.document_id, r.version))
            await _write_rows(CATALOGUE, rows)
            self.catalogue = rows

    async def _save_box(self, row: CatalogDocument, report_box: ReportBox | None) -> None:
        key = (row.document_id, row.version)
        async with self._writes:
            rows = [r for r in self.boxes if (r.document_id, r.version) != key]
            if report_box:
                rows.append(report_box)
            if rows != self.boxes:
                await _write_rows(REPORT_BOXES, rows)
                self.boxes = rows

    async def _review(
        self, kind: str, source: Source, version: int | None, detail: dict[str, Any]
    ) -> None:
        """Open a review item, unless the same one is still open from an earlier run."""
        same = (kind, source.document_id, version, detail)
        if all((i.kind, i.document_id, i.version, i.detail) != same for i in self.open_items):
            self.open_items.append(await review.write_item(*same))


def _header(tags: Tags, section_path: Sequence[str], page_from: int, page_to: int) -> str:
    """The first line of the text of a passage."""
    company = tags.company
    parts = (
        f"{company.name} ({company.ticker})" if company else tags.ticker,
        tags.title,
        tags.shared["report_date"],
        tags.shared["doc_kind"],
        " > ".join(section_path),
        f"page {page_from}" if page_to == page_from else f"pages {page_from}-{page_to}",
    )
    return " | ".join(filter(None, parts))


def tickers_of(ticker: str | None, company_keys: Sequence[str]) -> list[str]:
    """In lower case: the ticker of the report, then those of the companies."""
    found = [ticker or "", *(key.split(":")[0] for key in company_keys)]
    return [t for t in dict.fromkeys(map(str.lower, found)) if _TICKER.fullmatch(t)]


def _texts(entry: dict[str, Any]) -> list[str]:
    """The texts of an entry of a passage file, which hold its header, title and description."""
    passage = entry["index_doc"]
    return [*entry["section_path"], passage["text"], passage["answer_text"]]


def _whole_text(parsed: ParsedDocument) -> list[str]:
    return [text for element in parsed.elements for text in texts_of(element)]


def named_companies(texts: Sequence[str], report_names: Collection[str] = ()) -> list[str]:
    """The companies with a strong match. The bar keeps a name from running over two texts.

    A row of a table may hold no more than the ticker. A ticker of 3 letters or more in capitals
    counts there for a company in `report_names`, also when it is an abbreviation.
    """
    mentions = matching.find_companies("\n|\n".join(filter(None, texts)))
    return [
        key
        for m in mentions
        for key in m.company_keys
        if m.strength == "strong"
        or (key in report_names and len(m.text) > 2 and m.text == m.text.upper())
    ]


async def _write_rows(path: str, rows: Sequence[Model]) -> None:
    content = "".join(f"{row.model_dump_json()}\n" for row in rows)
    await ports().files.put("facts", path, content.encode(), overwrite=True)


async def _count(document_id: str, version: int) -> int:
    clauses = [Clause("document_id", "eq", document_id), Clause("version", "eq", version)]
    return await ports().search.count(clauses)


async def _load_all(job_id: str, force: Collection[str], outcomes: list[LoadOutcome]) -> None:
    try:
        # Read before the snapshot reads it: a list that is replaced in between makes the next
        # run load the reports again, and never leaves them under the hash of a newer list.
        companies = await ports().files.get("facts", "companies.jsonl")
    except FileMissing:
        raise CannotLoad("facts/companies.jsonl does not exist.") from None
    await snapshot.startup()  # `find_companies` reads the lists that the snapshot holds
    try:
        try:
            # With no company list a passage would miss its companies, and so the restricted filter.
            snapshot.current_snapshot()
        except snapshot.SnapshotStale:
            raise CannotLoad("A list file is missing or not valid. Check the lists.") from None
        loader = Loader(job_id, force, companies)
        sources = await loader.start()
        gate = asyncio.Semaphore(settings.load_concurrency)  # it lets the tasks in in their order

        async def one(source: Source) -> None:
            async with gate:
                outcome = await loader.load(source)
            outcomes.append(await loader.clear(source, outcome))  # the next load does not wait

        await asyncio.gather(*(one(source) for source in sources))
        place = {source.document_id: number for number, source in enumerate(sources)}
        outcomes.sort(key=lambda outcome: place[outcome.document_id])
    finally:
        await snapshot.shutdown()


async def _rebuild_index(counts: dict[str, int]) -> None:
    """Fill the index from the passage files of the live versions. No model is called."""
    counts.update(rebuilt=0, failed=0)
    await ports().search.ensure_index()
    for row, _ in await read_rows("facts", CATALOGUE, CatalogDocument, optional=True):
        if row.status != "live":
            continue
        try:
            path = _passage_path(row.document_id, row.version)
            passages = json.loads(await ports().files.get("passages", path))["passages"]
        except FileMissing:
            counts["failed"] += 1
            continue
        if passages:
            await ports().search.upsert([entry["index_doc"] for entry in passages])
        whole = await _count(row.document_id, row.version) == len(passages)
        counts["rebuilt" if whole else "failed"] += 1


async def _tag_again(job_id: str, counts: dict[str, int]) -> None:
    """Find the companies of the live reports again, in their stored text, after a change of the
    company list or of the matching rule. No parser and no model is called.

    A tag goes only when nothing in the report names the company now: not the passage file, and
    not the stored result of the parser, which also holds the page headers and footers. With no
    such result every tag stays.
    shortcut: a company that enters the list and that only a page header or footer names is not
    found. `--force` loads such a report again.
    """
    counts.update(tagged=0, failed=0)
    companies = await ports().files.get("facts", "companies.jsonl")
    await snapshot.startup()
    try:
        snapshot.current_snapshot()  # no valid lists: `SnapshotStale`, and nothing is written
        loader = Loader(job_id, (), companies)
        loader.catalogue = [
            row for row, _ in await read_rows("facts", CATALOGUE, CatalogDocument, optional=True)
        ]
        for row in list(loader.catalogue):
            # A raised setting asks for a whole load: the row keeps its version, so it gets one.
            if row.status != "live" or not row.loader_version.startswith(
                f"{settings.loader_version}+"
            ):
                continue
            path = _passage_path(row.document_id, row.version)
            try:
                file = json.loads(await ports().files.get("passages", path))
            except FileMissing:
                counts["failed"] += 1
                continue
            file["load_job_id"] = job_id  # the application reads a changed file by its run
            whole = [row.title, *(part["text"] for part in file["stored_parts"])]
            for entry in file["passages"]:
                whole += _texts(entry)
            named = named_companies(whole)
            if gone := {*row.named_company_keys} - {*named, *row.company_keys}:
                try:
                    whole += _whole_text(await read_parsed(row.file_hash))
                    named = named_companies(whole)
                except FileMissing:
                    named += gone
                gone -= {*named}
            for entry in file["passages"]:
                passage = entry["index_doc"]
                keys = [key for key in passage["company_keys"] if key not in gone]
                keys = list(dict.fromkeys(keys + named_companies(_texts(entry), named)))
                tickers = [*row.tickers, *tickers_of(None, keys)]
                passage["tickers"] = list(dict.fromkeys(tickers))
                passage |= {"company_keys": keys, "load_job_id": job_id}
                named += keys
            # The row is last: a run that stops before it does the report again.
            if file["passages"]:
                await ports().search.upsert([entry["index_doc"] for entry in file["passages"]])
            await ports().files.put("passages", path, json.dumps(file).encode(), overwrite=True)
            tagged = {
                "named_company_keys": list(dict.fromkeys(named)),
                "loader_version": loader.loader_version,
                "load_job_id": job_id,
            }
            await loader._save_row(row.model_copy(update=tagged))
            counts["tagged"] += 1
    finally:
        await snapshot.shutdown()


async def _add_summaries(job_id: str, counts: dict[str, int]) -> None:
    """Write the summary of each live report that has none, after a change of the summariser or
    of its checks. No parser is called, and no other text of the report is written again."""
    counts.update(summarised=0, rejected=0, failed=0)
    await _add_to_live(job_id, counts, Loader.add_summary, lambda row: not row.summary_passage_id)


async def _read_pages(job_id: str, counts: dict[str, int]) -> None:
    """Read the first pages of each live report that this version of the prompt did not read."""
    counts.update(read=0, failed=0)
    now = prompt_version()

    def is_due(row: CatalogDocument) -> bool:
        return row.first_pages is None or row.first_pages.prompt_version != now

    await _add_to_live(job_id, counts, Loader.read_again, is_due)


async def _read_results(only: Collection[str], counts: dict[str, int]) -> None:
    """Read the results of each live quarterly report that this version of the prompt did not
    read, or of the reports `only`, also when they were read. One file holds the rows."""
    counts.update(read=0, no_results=0, failed=0)
    now = prompts.system_prompt(results.PROMPT)[0]
    catalogue = [row for row, _ in await read_rows("facts", CATALOGUE, CatalogDocument)]
    live = {(row.document_id, row.version): row for row in catalogue if row.status == "live"}
    if set(only) - {document_id for document_id, _ in live}:
        raise CannotLoad("A report that --read-results names is not live.")
    stored = await read_rows("facts", RESULTS, ReportResults, optional=True)
    held = {(row.document_id, row.version): row for row, _ in stored}
    held = {key: row for key, row in held.items() if key in live}
    due = [
        (key, row)
        for key, row in live.items()
        if (key[0] in only if only else row.is_quarterly)
        and (only or key not in held or held[key].prompt_version != now)
    ]
    gate, writes = asyncio.Semaphore(settings.load_concurrency), asyncio.Lock()

    async def one(key: tuple[str, int], row: CatalogDocument) -> None:
        async with gate:
            try:
                found = await results.read_results(row, await read_parsed(row.file_hash))
            except PortError:  # the other reports go on, and the next run does this one
                counts["failed"] += 1
                return
            async with writes:
                held[key] = found
                await _write_rows(RESULTS, [held[one] for one in sorted(held)])
            counts["read" if found.measures else "no_results"] += 1

    await asyncio.gather(*(one(key, row) for key, row in due))


async def _add_to_live(
    job_id: str,
    counts: dict[str, int],
    work: Callable[[Loader, Source, CatalogDocument], Awaitable[str]],
    is_due: Callable[[CatalogDocument], bool],
) -> None:
    """Do `work` on each live report that is due, and count its outcomes."""
    companies = await ports().files.get("facts", "companies.jsonl")
    await snapshot.startup()  # `find_companies` reads the lists that the snapshot holds
    try:
        snapshot.current_snapshot()  # no valid lists: `SnapshotStale`, and nothing is written
        loader = Loader(job_id, (), companies)
        sources = {source.document_id: source for source in await loader.start()}
        gate = asyncio.Semaphore(settings.load_concurrency)

        async def one(row: CatalogDocument) -> None:
            async with gate:
                try:
                    outcome = await work(loader, sources[row.document_id], row)
                except PortError:  # the other reports go on, and the next run does this one
                    outcome = "failed"
            counts[outcome] += 1

        due = [row for row in loader.catalogue if row.status == "live" and is_due(row)]
        await asyncio.gather(*(one(row) for row in due if row.document_id in sources))
    finally:
        await snapshot.shutdown()


async def _end(
    run: RunStart, counts: dict[str, int], outcomes: list[LoadOutcome], *, refused: bool = False
) -> LoadJob:
    """Write the job file: it ends the run."""
    job = LoadJob(
        load_job_id=run.job_id,
        started_at=run.started_at,
        ended_at=clock.to_text(clock.now()),
        error="already_running" if refused else None,
        counts=counts,
        outcomes=outcomes,
    )
    path = f"loads/{job.load_job_id}.json"
    await ports().files.put("records", path, job.model_dump_json().encode())
    log("load", load_job_id=job.load_job_id, counts=counts)
    return job


async def run(
    *,
    force: Collection[str] = (),
    rebuild_index: bool = False,
    tag_again: bool = False,
    add_summaries: bool = False,
    read_pages: bool = False,
    read_results: Collection[str] | None = None,
) -> LoadJob:
    """One run of the tool, from its claim to its job file."""
    started = await claim_run("load")
    if any(other.job_id != started.job_id for other in await open_runs()):
        return await _end(started, {}, [], refused=True)
    counts: dict[str, int] = {}
    outcomes: list[LoadOutcome] = []
    async with keep_seen(started):
        try:
            if rebuild_index:
                await _rebuild_index(counts)
            elif tag_again:
                await _tag_again(started.job_id, counts)
            elif add_summaries:
                await _add_summaries(started.job_id, counts)
            elif read_pages:
                await _read_pages(started.job_id, counts)
            elif read_results is not None:
                await _read_results(read_results, counts)
            else:
                await _load_all(started.job_id, force, outcomes)
        except Exception:
            await _end(started, _counts(outcomes), outcomes)
            raise
        return await _end(started, counts or _counts(outcomes), outcomes)


def _counts(outcomes: list[LoadOutcome]) -> dict[str, int]:
    found = Counter(outcome.outcome for outcome in outcomes)
    return {name: found[name] for name in get_args(LoadOutcome.model_fields["outcome"].annotation)}
