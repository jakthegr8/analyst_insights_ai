"""The life of a turn: a background task, its events in memory, its record.

Rules: docs/specs/08-turns-and-records.md. A turn does not depend on its stream: the task runs
to its end whether or not a browser reads the events.
"""

import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app import __version__, clock, texts
from app.answer import pipeline
from app.answer.pipeline import TurnContext, TurnOutcome
from app.log import log, log_fault
from app.models.answer import Decline, Suggestion, Turn
from app.models.api import Error, ErrorDetail, TurnRequest, User
from app.models.records import Control, TurnRecord, Versions
from app.notes import turns as note_turns
from app.policy.snapshot import SnapshotStale, current_lists
from app.ports import ports
from app.records import history, store
from app.settings import OWN_VIEW_PATTERNS, OWN_VIEW_RATING_FORMS, settings
from app.suggestions import engine
from app.turns import limits
from app.turns.release import LiveTurn

# Where the application runs says nothing about an answer.
_NOT_IN_HASH = {"adapters", "store_root", "fixtures_dir", "web_dist", "content_security_policy"}


@dataclass
class RunningTurn:
    """A turn in memory: until 10 minutes after its end."""

    user_key: str
    conversation_id: str
    shown: Turn
    events: list[tuple[str, str]] = field(
        default_factory=list
    )  # name and JSON; the id is the place
    changed: asyncio.Event = field(default_factory=asyncio.Event)
    ended_at: datetime | None = None

    async def emit(self, name: str, data: Mapping[str, Any]) -> None:
        self.events.append((name, json.dumps(data, ensure_ascii=False)))
        # Wakes every reader of the stream. The next event gets a new signal.
        self.changed.set()
        self.changed = asyncio.Event()


_turns: dict[str, RunningTurn] = {}
_tasks: set[asyncio.Task[None]] = set()


def reset() -> None:
    """The state of a start."""
    _turns.clear()
    _tasks.clear()


async def startup() -> None:
    """Called once by `app/main.py` when the application starts: history and the cost of the day."""
    limits.reset()
    reset()
    await store.startup(limits.add_cost)


async def wait_for_all() -> None:
    """At a stop: every running turn ends and writes its record."""
    if _tasks:
        await asyncio.wait(_tasks)


def find(turn_id: str) -> RunningTurn | None:
    """A turn that runs, or that ended in the last 10 minutes."""
    oldest = clock.now() - timedelta(seconds=settings.turn_events_kept_s)
    for key, turn in list(_turns.items()):
        if turn.ended_at and turn.ended_at < oldest:
            del _turns[key]
    return _turns.get(turn_id)


def owns_conversation(user_key: str, conversation_id: str) -> bool:
    """Also false for a conversation that its user deleted."""
    if store.is_hidden(conversation_id):
        return False
    if recorded := store.conversation(conversation_id):
        return recorded[0].user_key == user_key
    return any(  # its first turn still runs
        turn.conversation_id == conversation_id and turn.user_key == user_key
        for turn in _turns.values()
    )


def without_record(conversation_id: str) -> list[RunningTurn]:
    """The turns of a conversation that run, and those that failed in the last 10 minutes."""
    find("")  # drops the turns that ended long ago
    return [
        turn
        for turn in _turns.values()
        if turn.conversation_id == conversation_id and not store.entry(turn.shown.turn_id)
    ]


def shown_now(turn: RunningTurn) -> Turn:
    """A turn with no record, as it may be shown now."""
    if turn.ended_at:
        return history.screen(turn.shown)
    # The answer is complete before the suggestions and the record are: the turn still runs.
    return turn.shown.model_copy(update={"status": "running", "record_saved_at": None})


def owns_turn(user_key: str, turn_id: str) -> bool:
    found = store.entry(turn_id) or find(turn_id)
    return (
        found is not None
        and found.user_key == user_key
        and not store.is_hidden(found.conversation_id)
    )


# --- The stream --------------------------------------------------------------------


def as_event(number: int, name: str, data: str) -> str:
    return f"id: {number}\nevent: {name}\ndata: {data}\n\n"


async def stream(turn: RunningTurn, after: int) -> AsyncIterator[str]:
    """The events after the id `after`, then each new one, until the turn has ended."""
    sent = after
    while True:
        changed = turn.changed  # before the events are read: an event of meanwhile is not missed
        for name, data in turn.events[sent:]:
            sent += 1
            yield as_event(sent, name, data)
        if turn.ended_at and sent >= len(turn.events):
            return
        try:
            await asyncio.wait_for(changed.wait(), settings.stream_quiet_comment_s)
        except TimeoutError:
            yield ": the turn is running\n\n"


# --- The turn --------------------------------------------------------------------------


def start(user: User, request: TurnRequest) -> RunningTurn:
    """Create the turn and run it as a background task. The request is valid and accepted."""
    find("")  # drops the turns that ended long ago
    created_at = clock.now()
    shown = Turn(
        turn_id=str(uuid.uuid4()),
        conversation_id=request.conversation_id or str(uuid.uuid4()),
        created_at=clock.to_text(created_at),
        origin=request.origin,
        # The raw question is in no turn that a record, a stream or a later turn can read, however
        # this one ends. The personal-data check sets the question when it has finished.
        question="[removed]" if request.question else None,
        action=request.action,
        scope=request.scope,
        status="running",
        path=None,
        label=texts.TEXTS["label"],
        source_line=None,
        blocks=[],
        sources=[],
        facts=[],
        decline=None,
        checks=None,
        suggestions=[],
        record_saved_at=None,
        company_key=request.company_key,
        evidence_from=request.sources,
    )
    turn = RunningTurn(user.user_key, shown.conversation_id, shown)
    _turns[shown.turn_id] = turn
    context = TurnContext(
        turn=LiveTurn(shown=shown, emit=turn.emit),
        user=user,
        request=request,
        from_suggestion=engine.from_click(request.suggestion_id, request.question),
    )
    task = asyncio.create_task(_run(turn, context, created_at))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return turn


async def _run(turn: RunningTurn, context: TurnContext, created_at: datetime) -> None:
    shown = turn.shown
    try:
        await _add_history(context)
        outcome = await _answer(context)
        began = clock.now()
        # The user can turn them off: then no call is made. The starters under small talk need none.
        # None after an answer from notes: a suggestion holds words of what it rests on.
        of_notes = shown.evidence_from != "reports"
        if not of_notes and (context.request.suggestions or shown.path == "H"):
            shown.suggestions = await engine.suggest(context, outcome)
        outcome.timings_ms["suggestions"] = _ms(began)
        if shown.suggestions:
            await turn.emit("suggestions", {"items": [s.as_json() for s in shown.suggestions]})
        cost = cost_usd(outcome)
        limits.add_cost(created_at, cost)
        shown.record_saved_at = clock.to_text(clock.now())
        record = _record(context, outcome, created_at, cost)
        if of_notes:  # a record is never erased, so it holds no word of a note
            path, file_hash = await note_turns.save(turn.user_key, shown)
            record = note_turns.without_words(record, path, file_hash)
        await store.save_turn_record(record)
        result: str = outcome.decline_reason or "answered"
        last, data = "done", shown.as_json()
    except Exception as fault:
        log_fault(fault, turn_id=shown.turn_id)
        shown.status = "failed"
        shown.record_saved_at = None
        result = "failed"
        code = "service_problem"
        error = Error(error=ErrorDetail(code=code, message=texts.ERROR_MESSAGES[code]))
        last, data = "failed", error.as_json()
    log(
        "turn",
        turn_id=shown.turn_id,
        user_key=turn.user_key,
        path=shown.path,
        result=result,
        duration_ms=_ms(created_at),
    )
    turn.ended_at = clock.now()
    await turn.emit(last, data)
    await store.index_closed_days()  # after `done`: no user waits for it


async def _add_history(context: TurnContext) -> None:
    earlier = store.conversation(context.turn.shown.conversation_id)
    if context.request.sources == "reports":  # no word of a note reaches an answer from reports
        earlier = [entry for entry in earlier if not entry.notes_file]
    if not earlier:
        return
    try:
        context.history = await history.read_turns(earlier[-settings.router_history_turns :])
    except SnapshotStale:
        pass  # `run_turn` asks for the snapshot first and declines


async def _answer(context: TurnContext) -> TurnOutcome:
    shown = context.turn.shown
    try:
        return await pipeline.run_turn(context, context.turn.emit)
    except Exception as fault:  # `run_turn` never raises; a turn still ends in a record if it does
        log_fault(fault, turn_id=shown.turn_id)
        shown.status = "declined"
        if shown.decline is None:
            shown.decline = Decline(
                reason="service_problem", text=texts.text("decline.service_problem"), offer=None
            )
            await context.turn.emit("decline", shown.decline.as_json())
        control = Control(
            snapshot_at=shown.created_at, snapshot_age_s=0, restricted_hits=[], degraded=[]
        )
        return TurnOutcome(decline_reason=shown.decline.reason, control=control)


def _ms(since: datetime) -> int:
    return round((clock.now() - since).total_seconds() * 1000)


# --- Suggestions for an answer that has ended ---------------------------------------------


async def suggest_later(user: User, entry: store.Entry) -> list[Suggestion]:
    """The follow-ups of a recorded turn: those it was shown with, otherwise new ones.

    The record is written once and stays as it is. A click on one of them is in the record of
    the turn that it starts. The passages are read from the sources of the turn: a quote is
    shorter than the text that the suggester reads in a running turn.
    """
    if entry.notes_file:
        return []
    record = await store.read_record(entry.path)
    shown = history.screen(record.shown, record.router)
    if shown.suggestions or limits.spent_today() >= settings.cost_cap_usd_per_day:
        return shown.suggestions
    began = clock.now()
    companies = {row.document_id: row.company_keys for row in current_lists().catalogue}
    outcome = TurnOutcome(
        decline_reason=None,
        control=record.control,
        router=record.router,
        passages=[
            {
                "passage_id": source.passage_id,
                "document_id": source.document_id,
                "title": source.title,
                "report_date": source.published_at,
                "answer_text": source.quote,
                "company_keys": companies.get(source.document_id or "", []),
            }
            for source in shown.sources
            if source.kind == "passage"
        ],
    )

    async def no_stream(name: str, data: Mapping[str, Any]) -> None:
        pass

    context = TurnContext(
        turn=LiveTurn(shown=shown, emit=no_stream),
        user=user,
        request=TurnRequest(origin=shown.origin, scope=shown.scope),
    )
    items = await engine.suggest(context, outcome)
    cost = cost_usd(outcome)
    limits.add_cost(began, cost)
    log(
        "suggestions",
        turn_id=shown.turn_id,
        user_key=user.user_key,
        count=len(items),
        cost_usd=round(cost, 6),
        duration_ms=_ms(began),
    )
    return items


# --- The record --------------------------------------------------------------------------


def cost_usd(outcome: TurnOutcome) -> float:
    """Tokens times the price of the model of each role. A model with no price costs 0.
    A cached input token costs the price of `cached_input` when the model has one."""
    total = 0.0
    for role, tokens in outcome.tokens.items():
        model = outcome.models.get(role, "").rsplit(" ", 1)[0]  # "<name> <version>"
        prices = settings.model_prices_usd_per_token.get(model, {})
        input_price = prices.get("input", 0)
        cached = tokens.get("cached", 0)
        total += (
            (tokens["input"] - cached) * input_price
            + cached * prices.get("cached_input", input_price)
            + tokens["output"] * prices.get("output", 0)
        )
    return total


def _settings_hash() -> str:
    values = settings.model_dump(mode="json", exclude=_NOT_IN_HASH)
    values["own_view"] = [
        OWN_VIEW_PATTERNS,
        OWN_VIEW_RATING_FORMS,
    ]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def _record(
    context: TurnContext, outcome: TurnOutcome, created_at: datetime, cost: float
) -> TurnRecord:
    shown, user = context.turn.shown, context.user
    return TurnRecord(
        record_version=1,
        turn_id=shown.turn_id,
        conversation_id=shown.conversation_id,
        user_key=user.user_key,
        role=user.role,
        side=user.side,
        analyst_key=user.analyst_key,
        created_at=shown.created_at,
        ended_at=clock.to_text(clock.now()),
        from_suggestion=context.from_suggestion,
        router=outcome.router,
        plan=outcome.plan,
        filters=outcome.filters,
        retrieved=outcome.retrieved,
        claims=outcome.claims,
        shown=shown,
        decline_reason=outcome.decline_reason,
        control=outcome.control,
        versions=Versions(
            app=__version__,
            prompts=outcome.prompts,
            settings_hash=_settings_hash(),
            models=outcome.models,
            adapters=dict(ports().adapters),
        ),
        timings_ms={**outcome.timings_ms, "total": _ms(created_at)},
        tokens=outcome.tokens,
        cost_usd=cost,
    )
