"""Checks the live reports after a load: the index, the vectors and the text of the passages.

    uv run python -m app.cli.audit                    # counts for each check
    uv run python -m app.cli.audit --out <file>       # and one line for each finding
    uv run python -m app.cli.audit --sample 200       # look up more passages by their vector

Rules: docs/specs/04-loading.md, "The live reports can be audited". It changes no report and no
passage. The one model call is the embedding of the sampled passages. It prints counts only. A
finding quotes the report, so `--out` must be outside the repository.

Exit code: 0 when no check found a fault, 1 when one did or the tool stopped.
"""

import argparse
import asyncio
import json
import math
import re
import sys
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from io import BytesIO
from pathlib import Path
from random import Random
from typing import Any

from pypdf import PdfReader

from app import __version__, prompts
from app.answer.numbers import rows_over_values
from app.answer.state import is_generated
from app.cli.recall import Stopped, in_repository
from app.loading import load
from app.loading.lists import CannotLoad, read_rows
from app.loading.runs import open_runs
from app.loading.split import body, sentences, split, texts_of
from app.log import configure, log
from app.main import and_close, build_ports
from app.models.input import Analyst
from app.models.loading import CatalogDocument
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import Clause, FileMissing, ParsedDocument, PortError, SearchQuery

CHECKS = {
    "count": "the index and the passage file do not hold the same number of passages",
    "vector": "a vector has the wrong size, or not the length 1 that the model gives",
    "lookup": "a sampled passage is not the nearest one to a new vector of its own text",
    "old_split": "the splitter of today gives other passages: load the report again",
    "lost_text": "a sentence or a table row of the parser result is in no passage",
    "lost_heading": "a passage holds text without its headings, or a row without its columns",
    "no_picture": "a chart with a caption has no picture: its description knows the caption only",
    "lost_page": "the parser result misses much of the text of a PDF page",
}
_UNCHECKED = "unchecked"  # no fault of the store: a file or a page that this tool cannot read
_REPORTS = 8  # checked at the same time
_WORD = re.compile(r"\w+")
# Measured on the 275 live reports of 2026-12-26: 99.5% of the pages hold 0.70 of their words or
# more, and a page whose elements are taken away holds 0.56 at the median. What stays under the
# limit is most often a chart, whose printed labels the parser does not give.
_PAGE_SHARE = 0.7
_PAGE_WORDS = 20  # a page with fewer words, such as a cover, says nothing
_PAGES_BEFORE = 2  # a table over a page break stands on the page of its first part

Finding = dict[str, Any]
Json = Mapping[str, Any]


def _finding(check: str, document_id: str | None, text: str, page: int | None = None) -> Finding:
    return {"check": check, "document_id": document_id, "page": page, "text": text}


def _plain(*texts: str) -> str:
    """In lower case with single spaces. The bar between two cells is left out."""
    return " ".join(" ".join(texts).replace("|", " ").split()).lower()


def _words(texts: Iterable[str]) -> list[str]:
    return _WORD.findall(" ".join(texts).lower())


# --- The checks of one report ----------------------------------------------------------


def bad_vector(vector: Sequence[float] | None) -> bool:
    # `not <`: a value that is no number fails too.
    size_fits = vector is not None and len(vector) == settings.embedding_dimensions
    return not (size_fits and abs(math.hypot(*vector or ()) - 1) < 0.01)


def lost_text(
    document_id: str,
    parsed: ParsedDocument,
    entries: Sequence[Json],
    stored: Iterable[str],
    analysts: Collection[str],
) -> list[Finding]:
    """What the parser read and no passage holds, and the text that lost what stands over it.

    It follows the headings with code of its own: a fault of the splitter must not hide itself.

    shortcut: a sentence that is too long for one passage is cut, and is then reported as lost.
    No live report of 2026-12-26 has one.
    """
    passages = []
    for entry in entries:
        doc = entry["index_doc"]
        held = _plain(doc["title"], *entry["section_path"], doc["text"], doc["answer_text"])
        passages.append((doc["passage_id"], held))
    aside = [_plain(text) for text in stored]  # kept and not searched: headings do not matter

    lost: list[Finding] = []
    bare: dict[tuple[str, str], Finding] = {}  # one for each passage and missing heading
    path: list[tuple[int, str]] = []
    titled = False
    for element in body(parsed):
        if element.kind == "title" and not titled:
            titled = True
            continue
        if element.kind in ("heading", "title"):
            level = element.level or 1
            path = [step for step in path if step[0] < level] + [(level, _plain(element.text))]
            continue
        if element.text.strip() in analysts:
            continue  # the author line is a field of the report
        rows = [[cell.replace("\n", " ").strip() for cell in row] for row in element.rows or ()]
        columns = rows[: element.header_rows or rows_over_values(rows)] if rows else []
        over = [text for _, text in path] + [_plain(*row) for row in columns]
        for unit in (*map(_plain, sentences(element.text)), *(_plain(*row) for row in rows)):
            if not _WORD.search(unit) or any(unit in text for text in aside):
                continue
            holders = [(key, held) for key, held in passages if unit in held]
            if not holders:
                lost.append(_finding("lost_text", document_id, unit, element.page))
                continue
            missing = [[text for text in over if text not in held] for _, held in holders]
            if all(missing):
                key, text = holders[0][0], missing[0][0]
                finding = _finding("lost_heading", document_id, f"{key}: {text}", element.page)
                bare.setdefault((key, text), finding)
    return lost + list(bare.values())


def pdf_pages(data: bytes) -> list[list[str] | None]:
    """The words of each page, as the PDF holds them. None for a page that cannot be read."""
    pages: list[list[str] | None] = []
    for page in PdfReader(BytesIO(data)).pages:
        try:
            pages.append(_words([page.extract_text()]))
        except Exception:  # the library has no one class for a damaged page
            pages.append(None)
    return pages


def lost_pages(
    document_id: str, parsed: ParsedDocument, pages: Sequence[Sequence[str] | None]
) -> list[Finding]:
    """The pages of the PDF with many words that the parser result does not hold."""
    on_page: dict[int, set[str]] = {}
    for element in parsed.elements:
        on_page.setdefault(element.page, set()).update(_words(texts_of(element)))
    found = []
    for number, words in enumerate(pages, start=1):
        if words is None:
            found.append(_finding(_UNCHECKED, document_id, "a page that cannot be read", number))
            continue
        near = range(number - _PAGES_BEFORE, number + 1)
        read = set[str]().union(*(on_page.get(page, ()) for page in near))
        missing = [word for word in words if word not in read]
        if len(words) >= _PAGE_WORDS and len(missing) > (1 - _PAGE_SHARE) * len(words):
            text = f"{len(missing)} of {len(words)} words: {' '.join(missing[:40])}"
            found.append(_finding("lost_page", document_id, text, number))
    return found


async def _old_split(
    row: CatalogDocument, parsed: ParsedDocument, entries: Sequence[Json], analysts: set[str]
) -> list[Finding]:
    def shape(content_type: str, path: Sequence[str], text: str) -> tuple[Any, ...]:
        return content_type, tuple(path), text

    live = [
        shape(e["index_doc"]["content_type"], e["section_path"], e["index_doc"]["answer_text"])
        for e in entries
        if not is_generated(e["index_doc"])
    ]
    drafts, _ = await split(parsed, analysts)
    now = [shape(draft.content_type, draft.section_path, draft.answer_text) for draft in drafts]
    if live == now:
        return []
    text = f"{len(set(live) - set(now))} of {len(live)} passages differ"
    return [_finding("old_split", row.document_id, text)]


# --- The run ---------------------------------------------------------------------------


async def _report(
    row: CatalogDocument, analysts: set[str]
) -> tuple[list[Finding], list[Json], int, int]:
    """The findings of a report, its passages without vectors, its count in the index, its pages."""
    key, files = row.document_id, ports().files
    clauses = [Clause("document_id", "eq", key), Clause("version", "eq", row.version)]
    indexed = await ports().search.count(clauses)
    try:
        file = json.loads(await files.get("passages", f"{key}/v{row.version}.json"))
    except FileMissing:
        return [_finding("count", key, "no passage file")], [], indexed, 0
    entries, found = file["passages"], []
    if not indexed == len(entries) == file["passage_count"]:
        text = f"index {indexed}, file {len(entries)}, stated {file['passage_count']}"
        found.append(_finding("count", key, text))
    for entry in entries:
        if bad_vector(entry["index_doc"].pop("vector", None)):
            found.append(_finding("vector", key, entry["index_doc"]["passage_id"]))

    try:
        parsed = await load.read_parsed(row.file_hash)
    except FileMissing:
        found.append(_finding(_UNCHECKED, key, "no stored result of the parser"))
        return found, entries, indexed, 0
    found += await _old_split(row, parsed, entries, analysts)
    if bare := sum(e.kind == "figure" and bool(e.text) and not e.image for e in parsed.elements):
        found.append(_finding("no_picture", key, f"{bare} charts"))
    stored = [part["text"] for part in file["stored_parts"]]
    found += await asyncio.to_thread(lost_text, key, parsed, entries, stored, analysts)
    try:
        data = await files.get("raw", f"reports/{key}.pdf")
    except FileMissing:
        found.append(_finding(_UNCHECKED, key, "no PDF in raw"))
        return found, entries, indexed, 0
    pages = await asyncio.to_thread(pdf_pages, data)
    return found + lost_pages(key, parsed, pages), entries, indexed, len(pages)


async def _lookup(entries: Sequence[Json]) -> list[Finding]:
    """Embed each passage again and ask the index, by the vector alone, for the nearest passage
    of the report. Another passage means that the index holds the vector of another text."""
    texts = [entry["index_doc"]["text"] for entry in entries]
    found = []
    # shortcut: one query at a time, about a quarter of a second each. Send a few together when
    # a large sample takes too long.
    for entry, vector in zip(entries, await ports().models.embed(texts), strict=True):
        doc = entry["index_doc"]
        clauses = [
            Clause("document_id", "eq", doc["document_id"]),
            Clause("version", "eq", doc["version"]),
        ]
        query = SearchQuery(text="", vector=vector, filter=clauses, top=1, use_ranker=False)
        hits = await ports().search.query(query)
        if not hits or hits[0].passage["text"] != doc["text"]:
            nearest = hits[0].passage["passage_id"] if hits else "none"
            text = f"{doc['passage_id']}: the nearest is {nearest}"
            found.append(_finding("lookup", doc["document_id"], text, doc["page_from"]))
    return found


async def audit(sample: int) -> tuple[list[Finding], dict[str, int]]:
    """Every finding on the live reports, and how much was checked."""
    if await open_runs():
        raise Stopped("A load run is open: the counts would change under the audit")
    rows = [
        row
        for row, _ in await read_rows("facts", load.CATALOGUE, CatalogDocument)
        if row.status == "live"
    ]
    analysts = {row.name for row, _ in await read_rows("facts", "analysts.jsonl", Analyst)}
    gate = asyncio.Semaphore(_REPORTS)

    async def one(row: CatalogDocument) -> tuple[list[Finding], list[Json], int, int]:
        async with gate:
            return await _report(row, analysts)

    results = await asyncio.gather(*(one(row) for row in rows))
    found = [finding for findings, *_ in results for finding in findings]
    entries = [entry for _, held, *_ in results for entry in held]
    extra = await ports().search.count() - sum(indexed for _, _, indexed, _ in results)
    if extra:
        found.append(
            _finding("count", None, f"{extra} passages in the index are of no live report")
        )
    sampled = Random(1).sample(entries, min(sample, len(entries)))
    found += await _lookup(sampled)
    pages = sum(pages for *_, pages in results)
    checked = {"reports": len(rows), "passages": len(entries), "pages": pages}
    return found, checked | {"looked up": len(sampled)}


async def _run(options: argparse.Namespace) -> int:
    if ports().adapters["search"] == "fake":
        # The fake index is in the memory of this process: it is filled from the passage files.
        if (await load.run(rebuild_index=True)).error:
            raise Stopped("Another load run is open: the fake index is not filled")
    found, checked = await audit(options.sample)
    if options.out:
        lines = "".join(json.dumps(one, ensure_ascii=False) + "\n" for one in found)
        options.out.write_text(lines, encoding="utf-8")
    print("Checked: " + ", ".join(f"{number} {name}" for name, number in checked.items()))
    findings = Counter(one["check"] for one in found)
    reports = Counter(check for check, _ in {(one["check"], one["document_id"]) for one in found})
    for check, meaning in CHECKS.items():
        if findings[check]:
            print(f"{check}: {findings[check]} in {reports[check]} reports ({meaning})")
        else:
            print(f"{check}: ok")
    if findings[_UNCHECKED]:
        print(f"Not checked: {findings[_UNCHECKED]} files or pages that cannot be read")
    return 1 if any(findings[check] for check in CHECKS) else 0


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.audit", description="Checks the live reports after a load."
    )
    parser.add_argument("--out", type=Path, help="a file for the findings, outside the repository")
    parser.add_argument("--sample", type=int, default=50, help="passages to look up by vector")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    options = _arguments(argv)
    configure()
    try:
        if options.out and in_repository(options.out):
            raise Stopped("--out must be outside the repository")
        if options.out and options.out.exists():
            raise Stopped("--out holds an earlier output: choose another place")
        set_ports(build_ports())
        log(
            "start",
            app=__version__,
            loader=settings.loader_version,
            prompts=prompts.versions(),
            adapters=dict(ports().adapters),
        )
        return asyncio.run(and_close(_run(options)))
    except (Stopped, CannotLoad) as stop:
        print(f"The tool stopped. {stop}", file=sys.stderr)
    except PortError as error:
        print(f"The tool stopped: a service failed ({type(error).__name__}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
