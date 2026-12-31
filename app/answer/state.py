"""One running answer: what it has found, the screens, and the release of its parts.

Every block leaves through `release_block`, after its checks (decision D-07).
"""

import asyncio
import logging
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import TYPE_CHECKING, Literal, NoReturn

from app import clock, texts
from app.answer.facts_card import FactsCard
from app.answer.reader import Passage, Reader, is_of_note
from app.answer.words import plain, quote
from app.facts import lookups, values
from app.log import log
from app.models.answer import (
    Block,
    Checks,
    Decline,
    DeclineReason,
    Fact,
    NewerReportRef,
    Offer,
    ReportHit,
    Source,
    StatedValues,
    View,
)
from app.models.loading import CatalogDocument, PassageFile, ReviewItem
from app.notes import places
from app.policy import snapshot as policy
from app.ports import ports
from app.turns import release
from app.turns.release import Emit
from contracts.ports import PortError, Usage

if TYPE_CHECKING:
    from app.answer.pipeline import TurnContext, TurnOutcome

Labels = list[
    Literal["stale_number", "older_evidence", "calculated", "partial", "mixed_attribution"]
]
NoticeKind = Literal[
    "sentence_removed", "older_evidence", "partial_summary", "passage_only", "answer_stopped"
]
Degraded = Literal[
    "router_unavailable",
    "writer_unavailable",
    "support_unavailable",
    "ranker_unavailable",
    "embedding_unavailable",
    "search_unavailable",
    "passage_only_setting",
    "path_off",
]
HitPoint = Literal["question", "router_output", "passages", "sentence"]


class Declined(Exception):
    """Ends the turn with a decline. `run_turn` sends it."""

    def __init__(self, reason: DeclineReason, text: str, offer: Offer | None = None) -> None:
        super().__init__(reason)
        self.decline = Decline(reason=reason, text=text, offer=offer)


class Finished(Exception):
    """Ends the turn as answered: no further block follows."""


def declined(reason: DeclineReason, offer: Offer | None = None) -> Declined:
    """The decline whose text has the name of its reason."""
    return Declined(reason, texts.text(f"decline.{reason}"), offer)


def is_generated(passage: Passage) -> bool:
    """True for a stored summary that a model wrote: it is no words of the report, so no sentence
    may rest on it."""
    return passage["content_type"] == "doc_summary" and not passage["number_source"]


def headings(passage: Passage) -> str:
    """The headings that a passage stands under, the widest one first, or an empty text. Only the
    header line that the loader writes over the text of a passage has them (`_passage` of
    app/loading/load.py)."""
    header = str(passage.get("text") or "").partition("\n")[0]
    after = header.partition(f" | {passage['doc_kind']} | ")[2]
    return after.rpartition(" | ")[0]


def section(passage: Passage) -> str:
    """The heading that a passage stands under, or an empty text."""
    return headings(passage).rpartition(" > ")[2]


class Answer:
    def __init__(self, context: "TurnContext", emit: Emit, outcome: "TurnOutcome") -> None:
        self.user = context.user
        self.request = context.request
        self.turn = context.turn
        self.shown = context.turn.shown
        self.reader = Reader(context.user)
        self.card = FactsCard(self.shown, self.reader)
        self.emit = emit
        self.outcome = outcome
        self.question = ""  # as the search and the writer get it: the standalone question
        self.company_keys: list[str] = []  # the companies of the turn
        # The question asks for the view of an outside publisher, and not for that of the firm too.
        self.asks_outside_view = False
        self.checks: Checks | None = None
        self.older_than: str | None = None  # set when the answer rests on the older evidence
        self.in_window = False  # set when a search found its evidence in the last months
        # A fact of a list lookup: what the list says of it, by its identifier.
        self.list_notes: dict[str, list[str]] = {}
        self.vectors: dict[str, list[float]] = {}  # a text to its embedding: asked for once
        # The report of the scope and the read of its passage file, started beside the router.
        self.read_ahead: tuple[CatalogDocument, asyncio.Future[PassageFile]] | None = None
        self._waiting: list[NoticeKind] = []  # notices that go out with the first block
        self._sources: dict[tuple[str, bool], int] = {}

    # --- The screen ---------------------------------------------------------------------

    def screened(self, text: str | None) -> str | None:
        """The text, or None when it names a restricted company."""
        if text and self.reader.names_restricted(text):
            self.hit("passages")
            return None
        return text

    # --- The record --------------------------------------------------------------------

    def hit(self, point: HitPoint) -> None:
        if point not in self.outcome.control.restricted_hits:
            self.outcome.control.restricted_hits.append(point)

    def degrade(self, mode: Degraded) -> None:
        if mode not in self.outcome.control.degraded:
            self.outcome.control.degraded.append(mode)

    def used(self, role: str, usage: Usage) -> None:
        self.outcome.models[role] = f"{usage.model} {usage.model_version}"
        tokens = self.outcome.tokens.setdefault(role, {"input": 0, "output": 0, "cached": 0})
        tokens["input"] += usage.input_tokens
        tokens["output"] += usage.output_tokens
        tokens["cached"] += usage.cached_input_tokens

    @contextmanager
    def timed(self, step: str) -> Iterator[None]:
        began = clock.now()
        try:
            yield
        finally:
            spent = (clock.now() - began).total_seconds() * 1000
            self.outcome.timings_ms[step] = self.outcome.timings_ms.get(step, 0) + spent

    async def open_review(
        self, kind: Literal["restricted_in_answer", "own_view_in_answer"], claim_no: int
    ) -> None:
        """The item names the turn and the claim. The text of the claim is in the turn record."""
        item = ReviewItem(
            review_id=f"rv_{uuid.uuid4().hex}",
            opened_at=clock.to_text(clock.now()),
            kind=kind,
            document_id=None,
            version=None,
            turn_id=self.shown.turn_id,
            detail={"claim": claim_no},
        )
        try:
            await ports().files.put(
                "facts",
                f"review/{item.review_id}.json",
                item.model_dump_json().encode(),
                overwrite=False,
            )
        except PortError as fault:  # the sentence is stopped all the same, and the record has it
            log(
                "error",
                level=logging.ERROR,
                turn_id=self.shown.turn_id,
                error=type(fault).__name__,
            )

    # --- Sources ---------------------------------------------------------------------------

    async def _send_source(self, key: tuple[str, bool], source: Source) -> int:
        # A source does not change after it is sent: this is the value at the time of the answer.
        source.can_open = source.document_id is None or self.reader.can_open(source.document_id)
        self.shown.sources.append(source)
        self._sources[key] = source.no
        await self.emit("source", source.as_json())
        return source.no

    async def cite_passage(self, passage: Passage, wanted: str, *, stale: bool = False) -> int:
        """The number of the source of a passage. It is sent when it is new.

        A source does not change after it is sent, so a passage that is cited with and without
        the label `stale_number` is two sources.
        """
        if is_of_note(passage):
            return await self._cite_note(passage, wanted)
        key = (passage["passage_id"], stale)
        if key in self._sources:
            return self._sources[key]
        document_id, version = passage["document_id"], passage["version"]
        box = self.reader.box(document_id, version)
        analysts = {a.analyst_key: a.name for a in policy.current_lists().analysts}
        author = next(iter(passage["author_ids"]), None)
        return await self._send_source(
            key,
            Source(
                no=len(self.shown.sources) + 1,
                kind="passage",
                passage_id=passage["passage_id"],
                fact_id=None,
                document_id=document_id,
                version=version,
                title=self.screened(passage["title"]),
                doc_kind=passage["doc_kind"],
                published_at=passage["published_at"],
                page_from=passage["page_from"],
                page_to=passage["page_to"],
                quote=self.screened(quote(passage["answer_text"], wanted)),
                analyst_name=analysts.get(author) if author else None,
                stated=box
                and StatedValues(
                    rating_name=self.reader.rating_name(box.box.rating_code),
                    price_target=box.box.price_target,
                    currency=box.box.currency,
                    as_of=passage["report_date"],
                ),
                current=await self.reader.current(box.company_key) if stale and box else None,
                newer_report=self._newer_report(document_id),
                label=None,
                whole_report=is_generated(passage),
            ),
        )

    async def _cite_note(self, passage: Passage, wanted: str) -> int:
        """Two sentences on two paragraphs of one passage have two sources: each opens its place."""
        note = self.reader.note(passage)
        page_from, page_to, text = passage["page_from"], passage["page_to"], passage["answer_text"]
        if note and (line := places.nearest(note, page_from, page_to, wanted)):
            page_from = page_to = line[0]
            text = line[1]
        key = (f"{passage['passage_id']} {page_from}", False)
        if key in self._sources:
            return self._sources[key]
        return await self._send_source(
            key,
            Source(
                no=len(self.shown.sources) + 1,
                kind="note",
                passage_id=passage["passage_id"],
                fact_id=None,
                document_id=None,
                version=passage["version"],
                title=self.screened(passage["title"]),
                doc_kind=passage["doc_kind"],
                published_at=passage["published_at"],
                page_from=page_from,
                page_to=page_to,
                quote=self.screened(quote(text, wanted)),
                analyst_name=None,
                stated=None,
                current=None,
                newer_report=None,
                label=None,
                note_id=passage["document_id"],
                place=places.place(note, page_from, page_to) if note else None,
                seconds=places.seconds(note, page_from) if note else None,
            ),
        )

    def _newer_report(self, document_id: str) -> NewerReportRef | None:
        row = self.reader.live_report(document_id)
        if row is None or not row.company_keys:
            return None
        newest = lookups.newest_report(self.reader.snapshot, self.user.role, row.company_keys[0])
        if newest is None or clock.from_text(newest.published_at) <= clock.from_text(
            row.published_at
        ):
            return None
        return NewerReportRef(document_id=newest.document_id, published_at=newest.published_at)

    async def cite_fact(self, fact: Fact) -> int:
        # One source for a row of the model scores list: its score, factors and changes.
        row_of = f"model_scores {fact.company_key}" if fact.source.kind == "model_scores" else None
        key = (row_of or fact.fact_id, False)
        if key in self._sources:
            return self._sources[key]
        document_id = fact.source.document_id
        row = self.reader.live_report(document_id) if document_id else None
        origin = {
            "coverage_list": "Coverage list, as of",
            "report_box": "First page of the report of",
            "catalogue": "List of reports, as of",
            "calculation": "Calculated from the price target and the price of",
            "estimates_list": "Estimates list, as of",
            "model_scores": "Model scores list, as of",
            "glossary": "Glossary, as of",
        }[fact.source.kind]
        return await self._send_source(
            key,
            Source(
                no=len(self.shown.sources) + 1,
                kind="fact",
                passage_id=None,
                fact_id=fact.fact_id,
                document_id=document_id,
                version=row.version if row else None,
                title=self.screened(row.title) if row else None,
                doc_kind=row.doc_kind if row else None,
                published_at=row.published_at if row else None,
                page_from=fact.source.page,
                page_to=fact.source.page,
                quote=None,
                analyst_name=None,
                stated=None,
                current=None,
                newer_report=None,
                label=f"{origin} {values.day(fact.as_of)}",
            ),
        )

    # --- Events and blocks --------------------------------------------------------------------

    async def status(self, step: str) -> None:
        await self.emit("status", {"step": step})

    async def source_line(self, text: str) -> None:
        if self.shown.source_line is None and self.screened(text):
            self.shown.source_line = text
            await self.emit("source_line", {"text": text})

    def start_with(self, notice: NoticeKind) -> None:
        """The answer starts with this notice. It goes out with the first block."""
        if notice not in self._waiting:
            self._waiting.append(notice)

    def start_without(self, notice: NoticeKind) -> None:
        """Take back a notice that still waits: it would be false for what comes."""
        if notice in self._waiting:
            self._waiting.remove(notice)

    async def release(
        self,
        kind: Literal["sentence", "passage", "report_hit", "notice"],
        text: str,
        *,
        citations: Sequence[int] = (),
        view: View | None = None,
        labels: Labels | None = None,
        notice: NoticeKind | None = None,
        report_hit: ReportHit | None = None,
    ) -> int:
        while self._waiting:
            await self.notice(self._waiting.pop(0))
        block = Block(
            seq=len(self.shown.blocks) + 1,
            kind=kind,
            text=text,
            citations=list(dict.fromkeys(citations)),
            view=view,
            labels=labels or [],
            notice_kind=notice,
            report_hit=report_hit,
        )
        await release.release_block(self.turn, block)
        return block.seq

    async def notice(self, kind: NoticeKind) -> None:
        await self.release("notice", texts.text(f"notice.{kind}"), notice=kind)

    def count(self, *, released: bool) -> None:
        assert self.checks
        if released:
            self.checks.sentences.released += 1
        else:
            self.checks.sentences.removed += 1

    @property
    def released(self) -> int:
        return self.checks.sentences.released if self.checks else 0

    async def code_sentence(
        self,
        text: str,
        facts: Sequence[Fact] = (),
        *,
        passage: Passage | None = None,
        labels: Labels | None = None,
        restricted_tickers: str = "",
    ) -> None:
        """Release a sentence that code wrote or stored, after the checks 6, 8 and 10.

        `restricted_tickers`: the start of the one sentence that may name a restricted company,
        with its ticker and the word "restricted" only (contracts.md, section 12, Q103).
        """
        text = plain(text)
        if self.reader.names_restricted(text.removeprefix(restricted_tickers)) or (
            passage and self.reader.passage_is_restricted(passage)
        ):
            await self.stop_restricted()
        if not all(map(self.reader.fact_is_live, facts)) or (
            passage and not self.reader.passage_is_live(passage)
        ):
            self.count(released=False)
            await self.notice("sentence_removed")
            return
        view = passage["view"] if passage else None
        if view == "mixed":
            view, labels = None, [*(labels or []), "mixed_attribution"]
        citations = [await self.cite_fact(fact) for fact in facts]
        if passage:
            citations.append(await self.cite_passage(passage, text))
        await self.release("sentence", text, citations=citations, view=view, labels=labels)
        self.count(released=True)

    async def stop_restricted(self) -> NoReturn:
        """The end of an answer whose next sentence is about a restricted company."""
        assert self.checks
        self.checks.restricted_list = "blocked"
        self.hit("sentence")
        if self.released:
            await self.notice("answer_stopped")
            raise Finished
        raise Declined("restricted", texts.text("decline.restricted_content"))

    async def show_passages(self, passages: Sequence[Passage]) -> None:
        """The answer when no sentence can be written: up to 5 passages with their sources."""
        older = self.older_than or ""
        if older and (
            "older_evidence" in self._waiting
            or any(block.notice_kind == "older_evidence" for block in self.shown.blocks)
        ):
            # The notice says that the sources are older. The query without the window also gives
            # hits of the last months that passed the drop mark: they do not stand under it.
            passages = [passage for passage in passages if passage["published_at"] < older]
        self.start_with("passage_only")
        sent = 0
        for passage in passages[:5]:
            text = passage["answer_text"].strip()
            if (
                not text
                or not self.reader.passage_is_live(passage)
                or self.reader.passage_is_restricted(passage)
                or not self.screened(text)
            ):
                continue
            labels: Labels = ["mixed_attribution"] if passage["view"] == "mixed" else []
            if older and passage["published_at"] < older:
                labels.append("older_evidence")
            await self.release(
                "passage",
                text,
                citations=[await self.cite_passage(passage, self.question)],
                view=None if passage["view"] == "mixed" else passage["view"],
                labels=labels,
            )
            sent += 1
        if not sent and not self.released:
            raise Declined("no_evidence", texts.text("decline.nothing_passed"))
