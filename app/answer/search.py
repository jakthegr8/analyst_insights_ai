"""The one function that queries the index, and the evidence gate.

Rules: docs/specs/05-index.md (the clauses) and docs/specs/06-answering.md (the gate).
"""

import calendar
from collections.abc import Sequence

from app import clock
from app.answer.state import Answer, Passage, declined
from app.models.answer import EvidenceGate
from app.models.records import ClauseModel, Retrieved
from app.ports import ports
from app.settings import settings
from contracts.ports import Clause, SearchHit, SearchQuery, Unavailable


class RankerDown(Exception):
    """The ranker gave no score, so the gate cannot pass. Holds the hits in fused order."""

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
    snapshot = a.snapshot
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


def is_generated(passage: Passage) -> bool:
    """True for a stored summary that a model wrote: it is no words of the report, so no sentence
    may rest on it."""
    return passage["content_type"] == "doc_summary" and not passage["number_source"]


async def query(
    a: Answer,
    question: str,
    company_keys: Sequence[str],
    *,
    disclosure: bool = False,
    document_id: str | None = None,
    published_from: str | None = None,
    content_types: Sequence[str] = (),
) -> tuple[list[SearchHit], int]:
    """One hybrid query. Gives the hits that the user may see now, each text once, best first, and
    the number of all hits."""
    clauses = _clauses(
        a,
        company_keys,
        disclosure=disclosure,
        document_id=document_id,
        published_from=published_from,
    )
    await a.status("searching")
    with a.timed("search"):
        vector = None
        try:
            (vector,) = await ports().models.embed([question])
        except Unavailable:
            a.degrade("embedding_unavailable")
        recorded = [ClauseModel(field=c.field, op=c.op, value=c.value) for c in clauses]
        if content_types:
            recorded.append(ClauseModel(field="content_type", op="in", value=list(content_types)))
        a.outcome.filters.append(recorded)
        try:
            hits = await ports().search.query(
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
        if not a.passage_is_live(passage):
            continue
        if a.passage_is_restricted(passage):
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
        raise RankerDown([hit.passage for hit in kept])
    return kept, len(hits)


def gate(a: Answer, hits: Sequence[SearchHit], found: int, *, drop_under: float) -> list[SearchHit]:
    """The evidence gate: the hits to use, or none when no hit is good enough."""
    scores = [hit.ranker_score or 0.0 for hit in hits]
    kept = [hit for hit, score in zip(hits, scores, strict=True) if score >= drop_under]
    if not any(score >= settings.gate_pass for score in scores):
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


async def evidence(
    a: Answer,
    question: str,
    company_keys: Sequence[str],
    limit: int,
    *,
    current: bool = False,
    disclosure: bool = False,
    document_id: str | None = None,
) -> list[Passage]:
    """The passages that passed the gate, best first: `limit` at most, and none without a pass."""
    windows = [_window_start(), None] if current else [None]
    for published_from in windows:
        hits, found = await query(
            a,
            question,
            company_keys,
            disclosure=disclosure,
            document_id=document_id,
            published_from=published_from,
        )
        if kept := gate(a, hits, found, drop_under=settings.gate_drop):
            if current and published_from is None:
                a.older_than = windows[0]
                a.start_with("older_evidence")
            return [hit.passage for hit in kept[:limit]]
    return []
