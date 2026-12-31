"""The one function that queries the index, and the evidence gate.

Rules: docs/specs/05-index.md (the clauses) and docs/specs/06-answering.md (the gate).
"""

import asyncio
import calendar
import re
from collections.abc import Awaitable, Sequence

from app import clock
from app.answer.reader import Passage
from app.answer.state import Answer, declined, is_generated
from app.models.answer import EvidenceGate
from app.models.records import ClauseModel, Retrieved
from app.ports import ports
from app.settings import settings
from contracts.ports import Clause, SearchHit, SearchQuery, Unavailable

# A word that can be the name of a company: a capital first, not at the start of the question, and
# a small letter, so "EPS" and "FY2026" are none.
NAME = re.compile(r"(?<=[\w,;:] )[\"“'(]?([A-Z]\w*[a-z]\w*)")
# Such words that name no company. A rate table heads its rows "United States" and "Target": it
# does not hold the "Treasury" of a question on the yield of the US 10-year Treasury.
_NO_COMPANY = frozenset(
    "Fed Federal Reserve Treasury Treasuries BoC BoE BoJ GoC GoCs Gilt Gilts Bund Bunds January "
    "February March April May June July August September October November December".split()
)

# A question that asks about a chart. A wrong match only lets the charts back into the search.
_CHART = re.compile(r"\b(?:charts?|graphs?|figures?|exhibits?|plots?|diagrams?)\b", re.I)


def evidence_only(question: str) -> list[Clause]:
    """The clause that keeps the charts and the generated summaries out of an evidence search.

    Both are stored as no number source, and nothing else is. A chart holds no words of the
    report, and no sentence may rest on a generated summary. On the live store they took a
    quarter of the 50 places that the ranker reads; a chart was the best hit of 1 search in 300
    (turn records of 2026-12-26). A question that asks about a chart gets no such clause.
    """
    return [] if _CHART.search(question) else [Clause("number_source", "eq", True)]


class RankerDown(Exception):
    """The ranker gave no score, so the gate cannot pass. Holds the hits to show, in fused order."""

    def __init__(self, passages: list[Passage]) -> None:
        super().__init__()
        self.passages = passages


def _window_start() -> str:
    """The time some months ago (a setting), at the same day of the month where it exists."""
    now = clock.now()
    months = now.year * 12 + now.month - 1 - settings.current_view_months
    year, month = months // 12, months % 12 + 1
    day = min(now.day, calendar.monthrange(year, month)[1])
    return clock.to_text(now.replace(year=year, month=month, day=day))


def _clauses(
    a: Answer,
    company_keys: Sequence[str],
    *,
    disclosure: bool,
    document_id: str | None,
    published_from: str | None,
) -> list[Clause]:
    """The filter of a query, with the lists of this moment."""
    snapshot = a.reader.snapshot
    row = snapshot.entitlement(a.user.role)
    if row is None:  # a role with no row gets no query
        raise declined("no_evidence")
    clauses = [
        Clause("collection", "in", ["published"]),
        Clause("research_area", "in", list(row.research_areas)),
    ]
    if row.doc_kinds is not None:
        clauses.append(Clause("doc_kind", "in", list(row.doc_kinds)))
    if restricted := snapshot.restricted_keys():
        clauses.append(Clause("company_keys", "none_in", sorted(restricted)))
        tickers = {key.partition(":")[0].lower() for key in restricted}
        clauses.append(Clause("tickers", "none_in", sorted(tickers)))
    if not disclosure:
        clauses.append(Clause("content_type", "not_in", ["disclosure"]))
    if company_keys:
        clauses.append(Clause("company_keys", "any_in", list(company_keys)))
    if document_id:
        clauses.append(Clause("document_id", "eq", document_id))
    if published_from:
        clauses.append(Clause("published_at", "gte", published_from))
    return clauses


async def embedding(a: Answer, text: str) -> list[float] | None:
    """The embedding of a text, which a turn asks for once. A fault is not kept: the queries of
    this search run on the words only, and the next search of the turn asks again."""
    if text not in a.vectors:
        try:
            (a.vectors[text],) = await ports().models.embed([text])
        except Unavailable:
            a.degrade("embedding_unavailable")
    return a.vectors.get(text)


async def _send(
    question: str,
    vector: Sequence[float] | None,
    clauses: Sequence[Clause],
    content_types: Sequence[str] = (),
) -> list[SearchHit]:
    """One hybrid query, as the index gets it. It leaves no trace in the turn: `read` does."""
    return await ports().search.query(
        SearchQuery(
            text=question,
            vector=vector,
            filter=clauses,
            content_types=content_types,
            vector_k=settings.vector_k,
            rank_top=settings.rank_top,
            top=settings.rank_top,
        )
    )


async def query(
    a: Answer,
    question: str,
    company_keys: Sequence[str],
    *,
    content_types: Sequence[str] = (),
) -> tuple[list[SearchHit], int]:
    """One hybrid query. Gives the hits that the user may see now, each text once, best first, and
    the number of all hits."""
    clauses = _clauses(a, company_keys, disclosure=False, document_id=None, published_from=None)
    await a.status("searching")
    with a.timed("search"):
        vector = await embedding(a, question)
    return await read(a, _send(question, vector, clauses, content_types), clauses, content_types)


async def read(
    a: Answer,
    reply: Awaitable[list[SearchHit]],
    clauses: Sequence[Clause],
    content_types: Sequence[str] = (),
) -> tuple[list[SearchHit], int]:
    """Wait for the reply to one query, and give what `query` gives. Only from here on the query
    counts: the record gets its filter, its hits and its fault."""
    with a.timed("search"):
        recorded = [ClauseModel(field=c.field, op=c.op, value=c.value) for c in clauses]
        if content_types:
            recorded.append(ClauseModel(field="content_type", op="in", value=list(content_types)))
        a.outcome.filters.append(recorded)
        try:
            hits = await reply
        except Unavailable:
            a.degrade("search_unavailable")
            raise declined("service_problem") from None

    kept: list[SearchHit] = []
    texts: set[str] = set()
    for hit in hits:
        passage = hit.passage
        a.outcome.retrieved.append(
            Retrieved(
                passage_id=passage["passage_id"],
                document_id=passage["document_id"],
                version=passage["version"],
                fused_score=hit.fused_score,
                ranker_score=hit.ranker_score,
                sent=False,
            )
        )
        if not a.reader.passage_is_live(passage):
            continue
        if a.reader.passage_is_restricted(passage):
            a.hit("passages")
            continue
        if is_generated(passage) and not content_types:  # it may be found, but not cited
            continue
        text = " ".join(passage["answer_text"].split())
        if text and text in texts:
            continue
        texts.add(text)
        kept.append(hit)
    if any(hit.ranker_score is None for hit in kept):
        a.degrade("ranker_unavailable")
        _record_gate(a, len(hits), [], None)
        # They are shown as passages of the reports, and a generated summary is not one.
        raise RankerDown([hit.passage for hit in kept if not is_generated(hit.passage)])
    return kept, len(hits)


def gate(
    a: Answer,
    hits: Sequence[SearchHit],
    found: int,
    *,
    drop_under: float,
    pass_at: float | None = None,
) -> list[SearchHit]:
    """The evidence gate: the hits to use, or none when no hit is good enough."""
    pass_at = settings.gate_pass if pass_at is None else pass_at
    scores = [hit.ranker_score or 0.0 for hit in hits]
    kept = [hit for hit, score in zip(hits, scores, strict=True) if score >= drop_under]
    if not any(score >= pass_at for score in scores):
        kept = []
    _record_gate(a, found, kept, max(scores, default=None))
    return kept


def _record_gate(a: Answer, found: int, kept: Sequence[SearchHit], top: float | None) -> None:
    """The result of every gate of the turn as one: a plan has more than one search."""
    assert a.checks
    before = a.checks.evidence_gate
    tops = [score for score in (top, before.top_score if before else None) if score is not None]
    a.checks.evidence_gate = EvidenceGate(
        passed=bool(kept) or (before is not None and before.passed),
        top_score=max(tops, default=None),
        kept=len(kept) + (before.kept if before else 0),
        dropped=found - len(kept) + (before.dropped if before else 0),
    )


def _is_on(names: Sequence[str], best: SearchHit) -> bool:
    text = f"{best.passage['title']}\n{best.passage['text']}".casefold()
    return any(name.casefold() in text for name in names)


def _rests_on_older(a: Answer, window_start: str | None, *, alone: bool) -> None:
    """What the user gets comes from the query without the window: the notice goes before it.
    Not when an earlier search of the turn found evidence in the window, and this search does
    not stand alone: the notice says that the sources are older."""
    a.older_than = window_start
    if alone or not a.in_window:
        a.start_with("older_evidence")


def _rests_on_window(a: Answer) -> None:
    """The evidence of this search is of the last months: a notice of an earlier search of the
    turn would be false for it. A sentence on an older passage keeps its label."""
    a.in_window = True
    a.start_without("older_evidence")


async def evidence(
    a: Answer,
    question: str,
    company_keys: Sequence[str],
    limit: int,
    *,
    current: bool = False,
    disclosure: bool = False,
    document_id: str | None = None,
    older_only: bool = False,
) -> list[Passage]:
    """The passages that passed the gate, best first: `limit` at most, and none without a pass.

    On the current view, the query on the last months and the query without that window leave at
    the same time, so that the second one costs no wait of its own. It counts, and enters the
    record, only when the gate of the first fails.

    A question that names a company which no list has gets no clause on the company, so the last
    months can pass the gate with tables of other companies. They then count only when the best
    one names what the question names, or when no older report passes.

    `older_only`: the last months passed the gate, and the writer found no answer in them. Only
    the query without that window runs, and only its older passages count."""
    # shortcut: both queries always leave together. Measured on 2026-12-25 from a laptop: together
    # they take 0.43 s where one after the other takes 0.67 s, but the reply on the last months
    # comes 0.14 s later than alone. In the region a query is about 0.17 s shorter (an estimate:
    # no long round trip), so the gain there is about 0.07 s when the window holds nothing (8 in
    # 10 then), against a loss of 0.14 s when it holds the evidence. Send them one after the other
    # when the records show that about 3 in 10 find their evidence there: such a turn holds one
    # filter set, with `published_at`, and a gate that passed. Go back as well when the search
    # step grows with the number of users: the search unit ranks about one request at a time (a
    # reply took 0.43 s with 2 at once, 0.61 s with 4 and 1.04 s with 8, all of them ranked), and
    # a search that ends on the window closes the connection of the other query, so the next
    # search opens one.
    start = _window_start()
    windows = [start, None] if current and not older_only else [None]
    names = [] if company_keys or document_id else NAME.findall(question)
    names = [name for name in names if name not in _NO_COMPANY]
    on_others: list[SearchHit] = []
    filters = [
        _clauses(
            a,
            company_keys,
            disclosure=disclosure,
            document_id=document_id,
            published_from=published_from,
        )
        + evidence_only(question)
        for published_from in windows
    ]
    await a.status("searching")
    with a.timed("search"):
        vector = await embedding(a, question)
    sent = [asyncio.create_task(_send(question, vector, clauses)) for clauses in filters]
    try:
        for published_from, clauses, reply in zip(windows, filters, sent, strict=True):
            if reply is not sent[0]:  # the stream names every query that counts
                await a.status("searching")
            older = older_only or (current and published_from is None)
            try:
                hits, found = await read(a, reply, clauses)
            except RankerDown as down:
                if older:
                    # Its hits are shown as passages, and no score says which one is good. The
                    # gate of the window has read the newer ones, and it did not pass.
                    down.passages = [p for p in down.passages if p["published_at"] < start]
                    if not down.passages:
                        return []
                    # The caller shows these passages, and nothing of an earlier search.
                    _rests_on_older(a, start, alone=True)
                elif current:
                    _rests_on_window(a)
                raise
            if kept := gate(a, hits, found, drop_under=settings.gate_drop):
                if older:
                    # As above: the notice says that the sources are older, so each one is.
                    kept = [hit for hit in kept if hit.passage["published_at"] < start]
                    if not kept:
                        break
                    _rests_on_older(a, start, alone=older_only)
                elif current:
                    if names and not _is_on(names, kept[0]):
                        on_others = kept
                        continue
                    _rests_on_window(a)
                return [hit.passage for hit in kept[:limit]]
        if on_others:
            _rests_on_window(a)
        return [hit.passage for hit in on_others[:limit]]
    finally:
        # No query outlives its search: one that was not read is stopped, and its fault ignored.
        for reply in sent:
            reply.cancel()
        await asyncio.gather(*sent, return_exceptions=True)
