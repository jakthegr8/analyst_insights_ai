"""One running answer: what it has found, the screens, and the release of its parts.

Every block leaves through `release_block`, after its checks (decision D-07).
"""

import asyncio
import logging
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Any, Literal, NoReturn

from app import clock, texts
from app.answer import templates
from app.answer.words import plain, quote
from app.facts import companies as matching
from app.facts import lookups
from app.log import log
from app.models.answer import (
    Block,
    Checks,
    Decline,
    DeclineReason,
    Fact,
    FactSource,
    NewerReportRef,
    Offer,
    ReportHit,
    Source,
    StatedValues,
    View,
)
from app.models.input import Company
from app.models.loading import CatalogDocument, PassageFile, ReportBox, ReviewItem
from app.policy import snapshot as policy
from app.ports import ports
from app.turns import release
from app.turns.release import Emit
from contracts.ports import PortError, Usage

if TYPE_CHECKING:
    from app.answer.pipeline import TurnContext, TurnOutcome

Passage = Mapping[str, Any]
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


def section(passage: Passage) -> str:
    """The heading that a passage stands under, or an empty text. Only the header line that the
    loader writes over the text of a passage has it (`_passage` of app/loading/load.py)."""
    header = str(passage.get("text") or "").partition("\n")[0]
    after = header.partition(f" | {passage['doc_kind']} | ")[2]
    return after.rpartition(" | ")[0].rpartition(" > ")[2]


class Answer:
    def __init__(self, context: "TurnContext", emit: Emit, outcome: "TurnOutcome") -> None:
        self.user = context.user
        self.request = context.request
        self.turn = context.turn
        self.shown = context.turn.shown
        self.emit = emit
        self.outcome = outcome
        self.question = ""  # as the search and the writer get it: the standalone question
        self.company_keys: list[str] = []  # the companies of the turn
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
        self._current: dict[str, StatedValues | None] = {}

    # --- The lists in force ------------------------------------------------------

    @property
    def snapshot(self) -> policy.Snapshot:
        """The snapshot of this moment: a grant or a restriction may change during a turn."""
        return policy.current_snapshot()

    def company(self, key: str) -> Company | None:
        return next((c for c in policy.current_lists().companies if c.company_key == key), None)

    def company_name(self, key: str) -> str:
        """`Sample Rail Co. (ZZRL)`."""
        ticker = key.partition(":")[0]
        company = self.company(key)
        return f"{company.name} ({ticker})" if company else ticker

    def live_report(self, document_id: str) -> CatalogDocument | None:
        """The live version of a report that the user may read."""
        snapshot = self.snapshot
        return next(
            (
                row
                for row in policy.current_lists().catalogue
                if row.document_id == document_id
                and snapshot.is_live(row.document_id, row.version)
                and snapshot.may_read(self.user.role, row.research_area, row.doc_kind)
            ),
            None,
        )

    def box(self, document_id: str, version: int) -> ReportBox | None:
        return next(
            (
                box
                for box in policy.current_lists().report_boxes
                if (box.document_id, box.version) == (document_id, version)
            ),
            None,
        )

    def rating_name(self, code: str | None) -> str | None:
        ratings = policy.current_lists().ratings
        return next((rating.name for rating in ratings if rating.code == code), None)

    def reads_equity(self) -> bool:
        row = self.snapshot.entitlement(self.user.role)
        return row is not None and "equity" in row.research_areas

    # --- The restricted screen ------------------------------------------------------

    def any_restricted(self, company_keys: Sequence[str]) -> bool:
        return not self.snapshot.restricted_keys().isdisjoint(company_keys)

    def passage_is_restricted(self, passage: Passage) -> bool:
        """By the keys that the loader gave it, and by its words: a name that entered the company
        list after the load is in no key."""
        restricted = self.snapshot.restricted_keys()
        return lookups.names_restricted(
            restricted, passage["company_keys"], passage["tickers"]
        ) or self.names_restricted(f"{passage['text']}\n|\n{passage['answer_text']}")

    def names_restricted(self, text: str) -> bool:
        """Check 6: the matching rule finds a restricted company in the text."""
        return any(
            self.any_restricted(mention.company_keys)
            for mention in matching.find_companies(text)
            if mention.strength == "strong"
        )

    def screened(self, text: str | None) -> str | None:
        """The text, or None when it names a restricted company."""
        if text and self.names_restricted(text):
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

    # --- Facts --------------------------------------------------------------------------

    def add_facts(self, facts: Sequence[Fact]) -> list[Fact]:
        """Put facts on the facts card, with identifiers of this turn. Gives them as added."""
        card = self.shown.facts
        ids: dict[str, str] = {}
        added = []
        for fact in facts:
            source = fact.source.model_copy(
                update={"input_fact_ids": [ids[key] for key in fact.source.input_fact_ids]}
            )
            new = fact.model_copy(update={"source": source, "fact_id": f"f{len(card) + 1}"})
            same = next(
                (f for f in card if f.model_copy(update={"fact_id": new.fact_id}) == new), None
            )
            if same is None:
                card.append(new)
            ids[fact.fact_id] = (same or new).fact_id
            added.append(same or new)
        return added + self._add_upsides(added)

    def _add_upsides(self, facts: Sequence[Fact]) -> list[Fact]:
        """The one calculation: the upside of a target and a price of one source."""
        card = self.shown.facts
        done = {key for fact in card if fact.type == "upside" for key in fact.source.input_fact_ids}
        added = []
        for target in facts:
            if target.type != "price_target" or target.fact_id in done:
                continue
            price = next(
                (
                    fact
                    for fact in facts
                    if fact.type == "price"
                    and fact.value
                    and (fact.company_key, fact.currency, fact.source)
                    == (target.company_key, target.currency, target.source)
                ),
                None,
            )
            if price is None:
                continue
            ratio = Decimal(str(target.value)) / Decimal(str(price.value)) - 1
            value = (ratio * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
            added.append(
                Fact(
                    fact_id=f"f{len(card) + 1}",
                    type="upside",
                    company_key=target.company_key,
                    value=float(value),
                    unit="percent",
                    currency=None,
                    period=None,
                    as_of=price.as_of,
                    label=f"{value}%",
                    source=FactSource(
                        kind="calculation",
                        document_id=None,
                        page=None,
                        input_fact_ids=[target.fact_id, price.fact_id],
                    ),
                )
            )
            card.append(added[-1])
        return added

    def box_facts(self, row: CatalogDocument) -> list[Fact]:
        """What the first-page box of one report states."""
        found = self.box(row.document_id, row.version)
        if found is None:
            return []
        box = found.box
        money = {"unit": "per_share", "currency": box.currency}
        values: list[tuple[str, Any, str | None, str, dict[str, Any]]] = [
            ("rating", box.rating_code, self.rating_name(box.rating_code), row.report_date, {}),
            ("price_target", box.price_target, None, row.report_date, money),
            ("horizon", box.horizon, box.horizon, row.report_date, {}),
            ("price", box.price, None, box.price_date or row.report_date, money),
        ]
        facts = [
            Fact.model_validate(
                {
                    "fact_id": f"f{number}",
                    "type": type_,
                    "company_key": found.company_key,
                    "value": value,
                    "unit": None,
                    "currency": None,
                    "period": None,
                    "as_of": as_of,
                    "label": label or templates.money(value, box.currency),
                    "source": {
                        "kind": "report_box",
                        "document_id": row.document_id,
                        "page": found.page,
                        "input_fact_ids": [],
                    },
                    **unit,
                }
            )
            for number, (type_, value, label, as_of, unit) in enumerate(values, start=1)
            if value is not None
        ]
        return self.add_facts(facts)

    async def current(self, company_key: str | None) -> StatedValues | None:
        """The rating and the target of the coverage list, for a user who may read equity."""
        if company_key is None or not self.reads_equity():
            return None
        if company_key not in self._current:
            found = await lookups.current_rating(self.snapshot, self.user.role, company_key)
            facts = {f.type: f for f in found.facts if f.source.kind == "coverage_list"}
            rating, target = facts.get("rating"), facts.get("price_target")
            newest = rating or target
            self._current[company_key] = (
                StatedValues(
                    rating_name=rating.label if rating else None,
                    price_target=float(target.value) if target else None,
                    currency=target.currency if target else None,
                    as_of=newest.as_of,
                )
                if newest
                else None
            )
        return self._current[company_key]

    # --- Sources ---------------------------------------------------------------------------

    def can_open(self, document_id: str) -> bool:
        """Whether `getReport` gives the report. One that names a restricted company may be cited,
        but it does not open."""
        try:
            lookups.readable_report(self.snapshot, self.user.role, document_id)
        except (lookups.ReportNotFound, lookups.ReportRestricted):
            return False
        return True

    async def _send_source(self, key: tuple[str, bool], source: Source) -> int:
        # A source does not change after it is sent: this is the value at the time of the answer.
        source.can_open = source.document_id is None or self.can_open(source.document_id)
        self.shown.sources.append(source)
        self._sources[key] = source.no
        await self.emit("source", source.as_json())
        return source.no

    async def cite_passage(self, passage: Passage, wanted: str, *, stale: bool = False) -> int:
        """The number of the source of a passage. It is sent when it is new.

        A source does not change after it is sent, so a passage that is cited with and without
        the label `stale_number` is two sources.
        """
        key = (passage["passage_id"], stale)
        if key in self._sources:
            return self._sources[key]
        document_id, version = passage["document_id"], passage["version"]
        box = self.box(document_id, version)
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
                    rating_name=self.rating_name(box.box.rating_code),
                    price_target=box.box.price_target,
                    currency=box.box.currency,
                    as_of=passage["report_date"],
                ),
                current=await self.current(box.company_key) if stale and box else None,
                newer_report=await self._newer_report(document_id),
                label=None,
                whole_report=is_generated(passage),
            ),
        )

    async def _newer_report(self, document_id: str) -> NewerReportRef | None:
        row = self.live_report(document_id)
        if row is None or not row.company_keys:
            return None
        found = await lookups.report_list(
            self.snapshot, self.user.role, company=row.company_keys[0], page_size=1
        )
        for newest in found.items:
            if clock.from_text(newest.published_at) > clock.from_text(row.published_at):
                return NewerReportRef(
                    document_id=newest.document_id, published_at=newest.published_at
                )
        return None

    async def cite_fact(self, fact: Fact) -> int:
        # One source for a row of the model scores list: its score, factors and changes.
        row_of = f"model_scores {fact.company_key}" if fact.source.kind == "model_scores" else None
        key = (row_of or fact.fact_id, False)
        if key in self._sources:
            return self._sources[key]
        document_id = fact.source.document_id
        row = self.live_report(document_id) if document_id else None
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
                label=f"{origin} {templates.day(fact.as_of)}",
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

    def fact_is_live(self, fact: Fact) -> bool:
        """Check 8 for a fact that a report states."""
        document_id = fact.source.document_id
        return document_id is None or self.live_report(document_id) is not None

    def passage_is_live(self, passage: Passage) -> bool:
        """Check 8 for a passage."""
        snapshot = self.snapshot
        return snapshot.is_live(passage["document_id"], passage["version"]) and snapshot.may_read(
            self.user.role, passage["research_area"], passage["doc_kind"]
        )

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
        if self.names_restricted(text.removeprefix(restricted_tickers)) or (
            passage and self.passage_is_restricted(passage)
        ):
            await self.stop_restricted()
        if not all(map(self.fact_is_live, facts)) or (
            passage and not self.passage_is_live(passage)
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
                or not self.passage_is_live(passage)
                or self.passage_is_restricted(passage)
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
