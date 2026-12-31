"""The draft of an initiation report, from the notes of its owner and one model.

Rules: docs/specs/19-notes-and-drafts.md, "The draft is written from notes and one model only".
"""

import asyncio
import uuid
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from app import clock, texts
from app.answer.notes import passages_on
from app.answer.pipeline import TurnContext, TurnOutcome
from app.answer.search import RankerDown
from app.answer.state import Answer, Declined, Finished
from app.answer.writing import write
from app.log import log, log_fault
from app.models.answer import Checks, SentenceCounts, Turn
from app.models.api import TurnRequest, User
from app.models.notes import (
    Draft,
    DraftSection,
    DraftSentence,
    DraftSource,
    NavModel,
    NavResult,
    NoteQuote,
    SectionKey,
)
from app.models.records import Control
from app.notes import cost, names, nav, store
from app.notes.store import Shelf
from app.turns.release import LiveTurn
from contracts.ports import Unavailable, Usage

TITLES: dict[SectionKey, str] = {
    "summary": "Summary",
    "rating_and_target": "Rating and price target",
    "company": "Company",
    "industry": "Industry",
    "management": "Management",
    "mine": "The mine and its operations",
    "financial_position": "Financial position",
    "valuation": "Valuation",
    "risks": "Risks",
    "missing": "What is missing",
    "sources": "Sources",
}
# The question that each section answers from the notes.
_ASKED: dict[SectionKey, str] = {
    "company": "What does {company} do, what does it own, and what is its strategy?",
    "industry": "What do the notes say about the supply, the demand and the market of {metal}?",
    "management": "Who runs {company}, and what is said of the management and its record?",
    "mine": "What do the notes say about the mine, its production, its costs and its plan?",
    "financial_position": "What do the notes say about the debt, the cash and the financing of "
    "{company}?",
    "risks": "What are the risks for {company} and its mine: permits, costs, delays, financing?",
}
NO_SOURCE = "No source found in your notes"
_AT_ONE_TIME = 3

_tasks: set[asyncio.Task[None]] = set()


async def startup() -> None:
    """A draft that a stop cut off is not written on: its owner starts another one."""
    _tasks.clear()
    for held in store.shelves():
        for draft in list(held.drafts.values()):
            if draft.status == "writing":
                await store.save_draft(held, draft.model_copy(update={"status": "failed"}))


async def shutdown() -> None:
    """A draft that is stopped here is `failed` after the next start."""
    for task in list(_tasks):
        task.cancel()
    await asyncio.gather(*_tasks, return_exceptions=True)


async def wait() -> None:
    """Until no draft is being written: for the tests."""
    while _tasks:
        await asyncio.wait(_tasks)


async def start(held: Shelf, user: User, model: NavModel, result: NavResult) -> Draft:
    # What the notes proposed and the owner did not take is no part of the draft.
    bare = model.model_copy(
        update={
            "inputs": [one.model_copy(update={"proposals": []}) for one in model.inputs],
            "refused": [],
        }
    )
    draft = Draft(
        draft_id=store.new_id("D"),
        created_at=clock.to_text(clock.now()),
        status="writing",
        model=bare,
        result=result,
        sections=[],
        sources=[],
    )
    await store.save_draft(held, draft)
    task = asyncio.create_task(_run(held, user, draft))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return draft


async def _run(held: Shelf, user: User, draft: Draft) -> None:
    began = clock.now()
    try:
        written = await _written(user, draft)
    except (Unavailable, Declined, RankerDown):
        written = draft.model_copy(update={"status": "failed"})
    except Exception as fault:
        log_fault(fault, draft_id=draft.draft_id)
        written = draft.model_copy(update={"status": "failed"})
    async with held.lock:
        if draft.draft_id in held.drafts:  # its owner may have deleted it in the meantime
            alive = all(
                (note := held.notes.get(source.note_id)) and not note.deleted_at
                for source in written.sources
            )
            if not alive:  # a note was deleted while the draft was written
                written = draft.model_copy(update={"status": "failed"})
            await store.save_draft(held, written)
    spent = round((clock.now() - began).total_seconds() * 1000)
    log("draft_written", draft_id=draft.draft_id, result=written.status, duration_ms=spent)


# --- The sentences -------------------------------------------------------------------------


class _Sources:
    """The notes that the draft cites, each with one number and all its places."""

    def __init__(self) -> None:
        self.found: dict[str, DraftSource] = {}

    def cite(self, note_id: str, title: str, event_date: str, place: str) -> int:
        source = self.found.get(note_id)
        if source is None:
            source = DraftSource(
                no=len(self.found) + 1, note_id=note_id, title=title, event_date=event_date,
                places=[],
            )  # fmt: skip
            self.found[note_id] = source
        if place and place not in source.places:
            source.places.append(place)
        return source.no


async def _no_stream(name: str, data: Mapping[str, Any]) -> None:
    pass


def _answer(user: User, question: str, company_key: str) -> Answer:
    """An answer that no browser reads: a section gets the search, the writer and the checks of an
    answer, and leaves no turn."""
    shown = Turn(
        turn_id=str(uuid.uuid4()),
        conversation_id=str(uuid.uuid4()),
        created_at=clock.to_text(clock.now()),
        origin="ask",
        question=question,
        action=None,
        scope=None,
        status="running",
        path="J",
        label=texts.TEXTS["label"],
        source_line=None,
        blocks=[],
        sources=[],
        facts=[],
        decline=None,
        checks=None,
        suggestions=[],
        record_saved_at=None,
        evidence_from="notes",
    )
    control = Control(
        snapshot_at=shown.created_at, snapshot_age_s=0, restricted_hits=[], degraded=[]
    )
    context = TurnContext(
        turn=LiveTurn(shown=shown, emit=_no_stream),
        user=user,
        request=TurnRequest(origin="ask", question=question, sources="notes"),
    )
    answer = Answer(context, _no_stream, TurnOutcome(decline_reason=None, control=control))
    answer.question, answer.company_keys = question, [company_key]
    answer.checks = shown.checks = Checks(
        prompt_attack="passed",
        personal_data="passed",
        restricted_list="clear",
        evidence_gate=None,
        sentences=SentenceCounts(released=0, removed=0),
    )
    return answer


async def _section(user: User, model: NavModel, key: SectionKey) -> Turn:
    """The sentences of one section, as an answer to its question."""
    question = _ASKED[key].format(company=model.company.name, metal=model.metal)
    a = _answer(user, question, model.company.company_key)
    try:
        passages = await passages_on(a, question, a.company_keys)
        if passages and not await write(
            a, "answer", passages, said=[], stopped=NO_SOURCE, of_notes=True
        ):
            raise Unavailable("The writer or its check did not answer")
    except Finished:
        pass  # a sentence was stopped: those before it stay
    except Declined as end:
        if end.decline.reason == "service_problem":
            raise
    finally:
        for role, tokens in a.outcome.tokens.items():
            name = a.outcome.models[role].rsplit(" ", 1)
            cost.add(
                Usage(name[0], name[-1], tokens["input"], tokens["output"], tokens["cached"])
            )
    return a.shown


async def _written(user: User, draft: Draft) -> Draft:
    model, result = draft.model, draft.result
    slots = asyncio.Semaphore(_AT_ONE_TIME)

    async def one(key: SectionKey) -> Turn:
        async with slots:
            return await _section(user, model, key)

    answers = dict(zip(_ASKED, await asyncio.gather(*map(one, _ASKED)), strict=True))
    sources = _Sources()
    sentences: dict[SectionKey, list[DraftSentence]] = {
        key: _sentences(answers[key], sources) for key in _ASKED
    }
    # Sections can start with the same sentence: the summary says it once.
    first = list({held[0].text: held[0] for held in sentences.values() if held}.values())
    sentences["mine"] += _of_mine(model)
    sentences["financial_position"] += _of_finances(model)
    valuation = [_of_value(model, result), *_of_inputs(model, sources)]
    sentences["valuation"] = valuation
    sentences["summary"] = [*first, valuation[0]]

    missing = ["Rating and price target: to be set by the analyst."]
    missing += [
        f"{TITLES[key]}: {NO_SOURCE.lower()}." for key in _ASKED if not _has_sentence(answers[key])
    ]
    typed = [names.LABELS[one.name].lower() for one in model.inputs if one.source is None]
    if typed:
        missing.append(f"Inputs that you typed, with no note as their source: {', '.join(typed)}.")
    sentences["missing"] = [DraftSentence(text=text, citations=[]) for text in missing]

    sections = []
    for key in TITLES:
        held = sentences.get(key, [])
        found = held or (key == "sources" and sources.found)
        state: Literal["written", "no_source", "blank"] = "written" if found else "no_source"
        if key == "rating_and_target":
            state = "blank"
        sections.append(DraftSection(key=key, state=state, sentences=held))
    return draft.model_copy(
        update={"status": "ready", "sections": sections, "sources": list(sources.found.values())}
    )


def _has_sentence(shown: Turn) -> bool:
    return any(block.kind == "sentence" for block in shown.blocks)


def _sentences(shown: Turn, sources: _Sources) -> list[DraftSentence]:
    by_no = {source.no: source for source in shown.sources}
    found = []
    for block in shown.blocks:
        if block.kind != "sentence":
            continue
        cited = [by_no[no] for no in block.citations]
        numbers = []
        for one in cited:
            if one.note_id and one.published_at:
                day = one.published_at[:10]
                numbers.append(sources.cite(one.note_id, one.title or "", day, one.place or ""))
        found.append(DraftSentence(text=block.text, citations=list(dict.fromkeys(numbers))))
    return found


def _of_mine(model: NavModel) -> list[DraftSentence]:
    output = nav.by_year(model, "output")
    last = model.first_year + model.years - 1
    text = (
        f"The model has a payable output of {names.number(sum(output))} million {model.unit} of "
        f"{model.metal.lower()} from {model.first_year} to {last}, and capital spending of "
        f"{names.SYMBOL[model.currency]}"
        f"{names.number(sum(nav.by_year(model, 'capital_spending')))} million."
    )
    return [DraftSentence(text=text, citations=[])]


def _of_finances(model: NavModel) -> list[DraftSentence]:
    debt = nav.single(model, "net_debt")
    name = "net cash" if debt < 0 else "net debt"
    text = (
        f"The model uses {name} of {names.SYMBOL[model.currency]}{names.number(abs(debt))} million "
        f"and {names.number(nav.single(model, 'shares'))} million diluted shares."
    )
    return [DraftSentence(text=text, citations=[])]


def _of_value(model: NavModel, result: NavResult) -> DraftSentence:
    money = names.SYMBOL[model.currency]
    text = (
        f"At a discount rate of {names.number(nav.single(model, 'discount_rate'))}%, the model "
        f"gives a NAV of {money}{names.number(result.nav_company, 0)} million for the company, or "
        f"{money}{result.nav_per_share:,.2f} a share."
    )
    return DraftSentence(text=text.replace(f"{money}-", f"-{money}"), citations=[])


def _of_inputs(model: NavModel, sources: _Sources) -> list[DraftSentence]:
    """Cites the notes of the approved inputs, so that the list of sources holds them."""
    cited: Sequence[NoteQuote] = [one.source for one in model.inputs if one.source]
    if not cited:
        return []
    numbers = [sources.cite(s.note_id, s.title, s.event_date, s.place) for s in cited]
    text = "The approved inputs of the model come from the notes of the analyst."
    return [DraftSentence(text=text, citations=list(dict.fromkeys(numbers)))]
