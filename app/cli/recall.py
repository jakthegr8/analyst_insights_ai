"""Measures whether the search returns the page that holds the answer.

    uv run python -m app.cli.recall cases --from records --out <file> [--day 2026/12/25 ...]
    uv run python -m app.cli.recall cases --from passages --count N --out <file> [--seed 1]
    uv run python -m app.cli.recall run --cases <file> --out <folder> [--no-evidence-filter]

`cases` writes one case a line: a question and the pages that answer it (the gold pages). From
the turn records, the pages are those that the released sentences of an answer cite. From the
passages, a model writes one question for each sampled passage. `run` sends each question to the
index as an evidence search does, with no router and no writer, and writes `results.jsonl` and
`summary.json` to `--out`.

Real cases and results hold real names: `--out` must be outside the repository, and the tool
prints counts only. eval/README.md gives the format of a case. This tool is not in `eval/`,
because no module there may import the application.

Exit code: 0 when the work was done, 1 when the tool stopped.
"""

import argparse
import asyncio
import json
import re
import statistics
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from random import Random
from typing import Any

from app import __version__, prompts
from app.answer.search import evidence_only
from app.answer.state import is_generated
from app.loading import load
from app.loading.lists import read_rows
from app.log import configure, log
from app.main import and_close, build_ports
from app.models.loading import CatalogDocument, Passage, PassageEntry, PassageFile
from app.models.records import TurnRecord
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import Area, Clause, PortError, SearchHit, SearchQuery, Unavailable

ROOT = Path(__file__).resolve().parents[2]
Json = Mapping[str, Any]
_READS = 16  # files read at the same time: a passage file is large
_PROSE_MIN_TOKENS = 100  # a shorter prose passage seldom holds a fact to ask for
_PER_REPORT = 2  # sampled passages of one report, so that the cases spread over the reports
_PASSAGE_ID = re.compile(r"(.+)_v(\d+)_\d{4}")  # <document_id>_v<version>_<seq>
_RATES = ("found", "gate", "sent")  # what a result says of its case, each counted in the summary

_REPLY = {
    "type": "object",
    "additionalProperties": False,
    "required": ["question"],
    "properties": {"question": {"type": "string"}},
}
_SYSTEM = (
    "You write a test question for the search of a research assistant. The user message is "
    "JSON with one passage of a research report. `text` starts with a header line that names "
    "the company, the title of the report and its date. `answer_text` is the passage as the "
    "report prints it.\n\n"
    "Write ONE question as an equity research analyst would type it: short, in the words of "
    "the trade. This passage alone must answer it, so ask for something specific that the "
    "passage states, and not for a summary. Name the company or its ticker in the question. "
    "Do not copy a whole phrase of the passage: say it in other words.\n\n"
    'Reply with JSON: {"question": "..."}'
)


class Stopped(Exception):
    """The tool cannot do its work. The text goes to the console: it holds no content of a case."""


def _in_repository(path: Path) -> bool:
    """True inside this working tree, or inside a checkout that this working tree lies in. The
    rule of `eval/run.py`, which this tool may not import.

    shortcut: a checkout in another folder of the machine is not found. Ask git for the list of
    its working trees if results are ever written to one.
    """
    checkouts = [ROOT, *(folder for folder in ROOT.parents if (folder / ".git").exists())]
    return any(path.resolve().is_relative_to(checkout) for checkout in checkouts)


# --- The store -------------------------------------------------------------------------


async def _read_each[T](area: Area, paths: Iterable[str], parse: Callable[[bytes], T]) -> list[T]:
    """Each file, parsed, in the order of the paths."""
    gate = asyncio.Semaphore(_READS)

    async def one(path: str) -> T:
        async with gate:
            return parse(await ports().files.get(area, path))

    return list(await asyncio.gather(*(one(path) for path in paths)))


def _passage_file(content: bytes) -> PassageFile:
    """A passage file without its vectors: 1,024 numbers a passage, which no case needs."""
    data = json.loads(content)
    for entry in data["passages"]:
        entry["index_doc"].pop("vector", None)
    return PassageFile.model_validate(data)


# --- The cases -------------------------------------------------------------------------


def _case(
    id_: str, source: str, question: str, company_keys: Sequence[str], gold: Sequence[Passage]
) -> dict[str, Any]:
    pages: dict[str, set[int]] = {}
    for passage in gold:
        of_report = pages.setdefault(passage.document_id, set())
        of_report.update(range(passage.page_from, passage.page_to + 1))
    return {
        "id": id_,
        "source": source,
        "kind": gold[0].content_type,
        "question": question,
        "company_keys": list(company_keys),
        "gold": [{"document_id": key, "pages": sorted(found)} for key, found in pages.items()],
    }


def _cited(record: TurnRecord) -> list[str]:
    """The passages that the released sentences of an answer cite.

    None of a question on one open report. It was searched in that report only, and it often
    names no company: the search over all reports cannot find its pages.
    """
    if record.decline_reason or record.shown.scope:
        return []
    return [key for result in record.claims if result.released for key in result.claim.passage_ids]


def from_records(
    records: Iterable[TurnRecord], passages: Mapping[str, Passage]
) -> list[dict[str, Any]]:
    """One case for each question text: the first turn wins. `passages` is by passage_id."""
    cases: dict[str, dict[str, Any]] = {}
    for record in records:
        router = record.router
        question = router.standalone_question if router else record.shown.question
        # A recall run leaves the disclosure parts out, so it can never find a page of them.
        gold = [
            passages[key]
            for key in _cited(record)
            if key in passages and passages[key].content_type != "disclosure"
        ]
        if question and gold and question not in cases:
            keys = router.companies if router else []
            cases[question] = _case(f"rec-{len(cases) + 1:04d}", "records", question, keys, gold)
    return list(cases.values())


async def _from_records(days: Sequence[str]) -> list[dict[str, Any]]:
    prefixes = [f"turns/{day}/" for day in days] or ["turns/"]
    listed = [await ports().files.list("records", prefix) for prefix in prefixes]
    paths = [file.path for files in listed for file in files]
    records = await _read_each("records", paths, TurnRecord.model_validate_json)
    cited = (_PASSAGE_ID.fullmatch(key) for record in records for key in _cited(record))
    versions = sorted({found.group(1, 2) for found in cited if found})
    cited_files = [f"{document_id}/v{version}.json" for document_id, version in versions]
    files = await _read_each("passages", cited_files, _passage_file)
    by_id = {entry.index_doc.passage_id: entry.index_doc for f in files for entry in f.passages}
    return from_records(records, by_id)


def sample(entries: Sequence[PassageEntry], count: int, seed: int) -> list[PassageEntry]:
    """`count` passages, the same ones for the same seed: half prose and half tables, and at most
    two of one report."""
    wanted = {"prose": count - count // 2, "table": count // 2}
    reports: Counter[str] = Counter()
    taken = []
    for entry in Random(seed).sample(entries, len(entries)):
        kind, report = entry.index_doc.content_type, entry.index_doc.document_id
        long_enough = kind == "table" or entry.tokens >= _PROSE_MIN_TOKENS
        if wanted.get(kind) and long_enough and reports[report] < _PER_REPORT:
            wanted[kind] -= 1
            reports[report] += 1
            taken.append(entry)
    return taken


async def _from_passages(count: int, seed: int) -> list[dict[str, Any]]:
    rows = await read_rows("facts", load.CATALOGUE, CatalogDocument, optional=True)
    paths = [f"{row.document_id}/v{row.version}.json" for row, _ in rows if row.status == "live"]
    files = await _read_each("passages", paths, _passage_file)
    cases: list[dict[str, Any]] = []
    # shortcut: one model call at a time. Send a few together when the wait gets long.
    for entry in sample([entry for file in files for entry in file.passages], count, seed):
        passage = entry.index_doc
        prompt = {"text": passage.text, "answer_text": passage.answer_text}
        user = json.dumps(prompt, ensure_ascii=False)
        try:
            reply = await ports().models.structured("describer", _SYSTEM, user, _REPLY)
        except Unavailable:
            # The same seed gives the same passages, so a passage that the content filter stops
            # would stop every run: it is left out, and the cases of the other calls are kept.
            continue
        cases.append(
            _case(
                f"gen-{len(cases) + 1:04d}",
                "generated",
                reply.data["question"],
                passage.company_keys,
                [passage],
            )
        )
    return cases


async def _cases(options: argparse.Namespace) -> int:
    if options.source == "records":
        cases = await _from_records(options.day)
    else:
        cases = await _from_passages(options.count, options.seed)
    if not cases:
        raise Stopped("No case was built: nothing is written")
    lines = "".join(json.dumps(case, ensure_ascii=False) + "\n" for case in cases)
    options.out.parent.mkdir(parents=True, exist_ok=True)  # a model call wrote each case
    options.out.write_text(lines, encoding="utf-8")
    print(f"{len(cases)} cases")
    return 0


# --- The run ---------------------------------------------------------------------------


def read_cases(file: Path) -> list[Json]:
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
        cases: list[Json] = [json.loads(line) for line in lines if line.strip()]
    except (OSError, ValueError):
        raise Stopped("The cases file cannot be read") from None
    if not cases:
        raise Stopped("The cases file holds no case")
    return cases


async def measure(case: Json, *, evidence_filter: bool) -> dict[str, Any]:
    """One query, as `evidence` of app/answer/search.py sends it, and where the gold pages are.

    shortcut: no user asks, so no clause of an entitlement or of the restricted list is sent, a
    passage that is not live stays, and the query on the last months of a question on the current
    view is left out. Build the policy snapshot here when the recall of one role is the question.
    """
    question = case["question"]
    (vector,) = await ports().models.embed([question])
    clauses = [
        Clause("collection", "in", ["published"]),
        Clause("content_type", "not_in", ["disclosure"]),
    ]
    if case["company_keys"]:
        clauses.append(Clause("company_keys", "any_in", list(case["company_keys"])))
    if evidence_filter:
        clauses += evidence_only(question)
    hits = await ports().search.query(
        SearchQuery(
            text=question,
            vector=vector,
            filter=clauses,
            vector_k=settings.vector_k,
            rank_top=settings.rank_top,
            top=settings.rank_top,
        )
    )
    gold = {one["document_id"]: set(one["pages"]) for one in case["gold"]}

    def is_gold(hit: SearchHit) -> bool:
        passage = hit.passage
        pages = range(passage["page_from"], passage["page_to"] + 1)
        return not gold.get(passage["document_id"], set()).isdisjoint(pages)

    def score(hit: SearchHit) -> float:
        return hit.ranker_score or 0.0

    # What the writer would get: as `_read` and `gate` of app/answer/search.py. A generated
    # summary and a second passage with the same text are dropped before the gate.
    kept: list[SearchHit] = []
    texts: set[str] = set()
    for hit in hits:
        text = " ".join(hit.passage["answer_text"].split())
        if is_generated(hit.passage) or (text and text in texts):
            continue
        texts.add(text)
        kept.append(hit)
    passed = any(score(hit) >= settings.gate_pass for hit in kept)
    to_writer = [hit for hit in kept if score(hit) >= settings.gate_drop]
    to_writer = to_writer[: settings.writer_passages_report_question]
    rank = next((place for place, hit in enumerate(hits, start=1) if is_gold(hit)), None)
    return {
        "id": case["id"],
        "source": case["source"],
        "kind": case["kind"],
        "found": rank is not None,
        "rank": rank,
        "gate": passed,
        "sent": passed and any(map(is_gold, to_writer)),
        "hits": [
            {
                name: hit.passage[name]
                for name in ("passage_id", "document_id", "page_from", "page_to", "content_type")
            }
            | {"ranker_score": hit.ranker_score}
            for hit in hits
        ],
    }


def _numbers(rows: Sequence[Json]) -> dict[str, Any]:
    numbers: dict[str, Any] = {"cases": len(rows)}
    for name in _RATES:
        numbers[name] = sum(row[name] for row in rows)
        numbers[f"{name}_rate"] = round(numbers[name] / len(rows), 3)
    ranks = [row["rank"] for row in rows if row["found"]]
    numbers["median_rank"] = statistics.median(ranks) if ranks else None
    return numbers


def _split(rows: Sequence[Json], name: str) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[Json]] = {}
    for row in rows:
        groups.setdefault(row[name], []).append(row)
    return {value: _numbers(group) for value, group in sorted(groups.items())}


async def _run(options: argparse.Namespace) -> int:
    cases = read_cases(options.cases)
    if ports().adapters["search"] == "fake":
        # The fake index is in the memory of this process: it is filled from the passage files,
        # as at the start of the application.
        if (await load.run(rebuild_index=True)).error:
            raise Stopped("Another load run is open: the fake index is not filled")
    options.out.mkdir(parents=True, exist_ok=True)
    rows = []
    with (options.out / "results.jsonl").open("x", encoding="utf-8") as file:
        # One query at a time: the search unit ranks about one request at a time.
        for case in cases:
            row = await measure(case, evidence_filter=not options.no_evidence_filter)
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
            file.flush()  # a run that is cut keeps the results that it has
            rows.append(row)
    overall, by_source, by_kind = _numbers(rows), _split(rows, "source"), _split(rows, "kind")
    summary = {
        "evidence_filter": not options.no_evidence_filter,
        "all": overall,
        "by_source": by_source,
        "by_kind": by_kind,
    }
    (options.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    lines = {"all": overall}
    lines |= {f"source {value}": numbers for value, numbers in by_source.items()}
    lines |= {f"kind {value}": numbers for value, numbers in by_kind.items()}
    for name, numbers in lines.items():
        rates = (f"{rate} {numbers[rate]} ({numbers[f'{rate}_rate']:.0%})" for rate in _RATES)
        median = numbers["median_rank"]
        print(f"{name}: {numbers['cases']} cases, {', '.join(rates)}, median rank {median}")
    return 0


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.recall", description="Measures the page recall of the search."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    cases = commands.add_parser("cases", help="write cases from turn records or from passages")
    cases.add_argument("--from", dest="source", choices=("records", "passages"), required=True)
    cases.add_argument("--out", type=Path, required=True, help="the file of the cases")
    cases.add_argument("--day", nargs="+", default=[], metavar="YYYY/MM/DD", help="records only")
    cases.add_argument("--count", type=int, help="passages: the number of cases")
    cases.add_argument("--seed", type=int, default=1, help="passages: which ones are sampled")
    run = commands.add_parser("run", help="query the index with the question of each case")
    run.add_argument("--cases", type=Path, required=True, help="the file of the cases")
    run.add_argument("--out", type=Path, required=True, help="the folder of the results")
    run.add_argument("--no-evidence-filter", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    options = _arguments(argv)
    configure()
    is_run = options.command == "run"
    out: Path = options.out
    written = [out / "results.jsonl", out / "summary.json"] if is_run else [out]
    try:
        # Real cases and results hold real names, as the results of the runner do.
        if _in_repository(out):
            raise Stopped("--out must be outside the repository")
        if any(file.exists() for file in written):
            raise Stopped("--out holds an earlier output: choose another place")
        if not is_run and options.source == "passages" and not options.count:
            raise Stopped("--count is needed with --from passages")
        set_ports(build_ports())
        log(
            "start",
            app=__version__,
            loader=settings.loader_version,
            prompts=prompts.versions(),
            adapters=dict(ports().adapters),
        )
        return asyncio.run(and_close((_run if is_run else _cases)(options)))
    except Stopped as stop:
        print(f"The tool stopped. {stop}", file=sys.stderr)
    except PortError as error:
        print(f"The tool stopped: a service failed ({type(error).__name__}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
