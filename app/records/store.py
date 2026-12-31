"""Turn records and event records, and the index of the turn records.

Each record is written once, through `FileStore.put(..., overwrite=False)`, and
never changed. Rules: docs/specs/08-turns-and-records.md.
"""

import asyncio
import contextlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import Literal

from app import clock
from app.log import log_fault
from app.models.base import Model
from app.models.records import EventRecord, HiddenConversation, IndexedTurn, TurnIndex, TurnRecord
from app.ports import ports
from contracts.ports import FileExists, PortError

WRITE_TRIES = 3  # docs/specs/08-turns-and-records.md, "The record cannot be written"
# The record files that the start reads at the same time. From a measured start of about 850
# records: 154 seconds one at a time, 11 seconds 16 at a time.
START_READS = 16
# shortcut: the start reads the event files of these days only, so the rating of an older turn does
# not show after a restart. Keep the ratings in the index file of a day when users miss them.
RATING_DAYS = 30


@dataclass(frozen=True)
class Entry:
    """What the index holds of a turn record. The rest is read from its file."""

    turn_id: str
    conversation_id: str
    user_key: str
    created_at: datetime
    path: str
    question: str | None  # as recorded: personal data is already replaced
    document_id: str | None  # the report of the scope
    searched: bool  # a topic search, not a question
    notes_file: str | None = None  # of a turn on notes: where its question and answer are stored


_entries: dict[str, Entry] = {}
_conversations: dict[str, list[Entry]] = {}
_hidden: set[str] = set()  # the conversations that their user deleted
_ratings: dict[str, Literal["up", "down"]] = {}  # by `turn_id`: the newest rating
# The turns of each UTC day that may still need its index file.
_open_days: dict[str, list[IndexedTurn]] = {}


# --- Writing ----------------------------------------------------------------


async def write_once(path: str, record: Model) -> None:
    """Write a new file of the area `records`. The third failure is raised."""
    content = json.dumps(record.as_json(), ensure_ascii=False, indent=2).encode()
    files = ports().files
    for tries in range(1, WRITE_TRIES + 1):
        try:
            await files.put("records", path, content, overwrite=False)
            return
        except FileExists:
            # A try that failed may still have stored the file.
            if tries > 1 and await files.get("records", path) == content:
                return
            raise
        except Exception:
            if tries == WRITE_TRIES:
                raise


async def save_turn_record(record: TurnRecord) -> None:
    """Write `records/turns/<yyyy>/<mm>/<dd>/<turn_id>.json`, by the UTC date of `created_at`."""
    path = f"turns/{clock.from_text(record.created_at):%Y/%m/%d}/{record.turn_id}.json"
    await write_once(path, record)
    turn = _indexed(record)
    _add(turn, path)
    _open_days.setdefault(_day_of(path), []).append(turn)


async def save_event(event: EventRecord) -> None:
    """Write `records/events/<yyyy>/<mm>/<dd>/<event_id>.json`, by the UTC date of `at`."""
    await write_once(f"events/{clock.from_text(event.at):%Y/%m/%d}/{event.event_id}.json", event)
    _rate(event)


def _rate(event: EventRecord) -> None:
    if event.feedback is None:
        return
    if event.feedback.rating == "none":
        _ratings.pop(event.turn_id, None)
    else:
        _ratings[event.turn_id] = event.feedback.rating


def ratings_of(turn_ids: Iterable[str]) -> dict[str, Literal["up", "down"]]:
    return {turn_id: _ratings[turn_id] for turn_id in turn_ids if turn_id in _ratings}


async def hide_conversation(conversation_id: str, user_key: str) -> None:
    """Write `records/hidden/<conversation_id>.json`. The turn records stay as they are."""
    at = clock.to_text(clock.now())
    mark = HiddenConversation(
        record_version=1, conversation_id=conversation_id, user_key=user_key, at=at
    )
    with contextlib.suppress(FileExists):  # a second delete at the same moment
        await write_once(f"hidden/{conversation_id}.json", mark)
    _hidden.add(conversation_id)


def is_hidden(conversation_id: str) -> bool:
    return conversation_id in _hidden


# --- The index ----------------------------------------------------------------


def _indexed(record: TurnRecord) -> IndexedTurn:
    return IndexedTurn(
        turn_id=record.turn_id,
        conversation_id=record.conversation_id,
        user_key=record.user_key,
        created_at=record.created_at,
        question=record.shown.question,
        document_id=record.shown.scope.document_id if record.shown.scope else None,
        searched=record.shown.action == "topic_search",
        notes_file=record.notes_file,
    )


def _add(turn: IndexedTurn, path: str) -> None:
    entry = Entry(
        turn_id=turn.turn_id,
        conversation_id=turn.conversation_id,
        user_key=turn.user_key,
        created_at=clock.from_text(turn.created_at),
        path=path,
        question=turn.question,
        document_id=turn.document_id,
        searched=turn.searched,
        notes_file=turn.notes_file,
    )
    _entries[entry.turn_id] = entry
    turns = _conversations.setdefault(entry.conversation_id, [])
    turns.append(entry)
    turns.sort(key=lambda turn: turn.created_at)


def entry(turn_id: str) -> Entry | None:
    return _entries.get(turn_id)


def conversation(conversation_id: str) -> list[Entry]:
    """The recorded turns of a conversation, oldest first. Empty for an unknown one."""
    return list(_conversations.get(conversation_id, ()))


def conversations_of(user_key: str) -> list[list[Entry]]:
    """The conversations of a user, newest first, without those that the user deleted."""
    own = [
        turns
        for conversation_id, turns in _conversations.items()
        if turns[0].user_key == user_key and conversation_id not in _hidden
    ]
    return sorted(own, key=lambda turns: turns[0].created_at, reverse=True)


async def read_record(path: str) -> TurnRecord:
    return TurnRecord.model_validate_json(await ports().files.get("records", path))


# --- The index files ------------------------------------------------------------


def _day_of(path: str) -> str:
    """`turns/2025/09/26/<turn_id>.json` as `2025/09/26`."""
    return path.removeprefix("turns/")[:10]


def _today() -> str:
    return f"{clock.now():%Y/%m/%d}"


async def _read_index_files() -> dict[str, IndexedTurn]:
    """The path of a turn record to what the index file of its day holds of it."""
    kept: dict[str, IndexedTurn] = {}
    for chunk in batched(await ports().files.list("records", "index/"), START_READS):
        contents = await asyncio.gather(*(ports().files.get("records", f.path) for f in chunk))
        for file, content in zip(chunk, contents, strict=True):
            day = file.path.removeprefix("index/").removesuffix(".json")
            try:
                turns = TurnIndex.model_validate_json(content).turns
            except ValueError as fault:  # the start reads the records of that day
                log_fault(fault, index=day)
            else:
                kept |= {f"turns/{day}/{turn.turn_id}.json": turn for turn in turns}
    return kept


async def _read_ratings() -> None:
    """The ratings of the last days. A rating that cannot be read is logged and does not show."""
    first = f"events/{clock.now() - timedelta(days=RATING_DAYS):%Y/%m/%d}"
    paths = [f.path for f in await ports().files.list("records", "events/") if f.path >= first]
    events = []
    for chunk in batched(paths, START_READS):
        contents = await asyncio.gather(
            *(ports().files.get("records", path) for path in chunk), return_exceptions=True
        )
        for path, content in zip(chunk, contents, strict=True):
            try:
                if isinstance(content, BaseException):
                    raise content
                events.append(EventRecord.model_validate_json(content))
            except (ValueError, PortError) as fault:
                log_fault(fault, event_id=Path(path).stem)
    for event in sorted(events, key=lambda event: clock.from_text(event.at)):
        _rate(event)


async def index_closed_days() -> None:
    """Write the index file of each UTC day that is over, once.

    A record that comes after the file of its day is read by each start. A fault of the store
    is logged, and the next call tries again: the records hold everything that the file holds.
    """
    for day in [day for day in _open_days if day < _today()]:
        turns = _open_days.pop(day)
        try:
            await write_once(f"index/{day}.json", TurnIndex(record_version=1, turns=turns))
        except FileExists:
            pass
        except PortError as fault:
            _open_days[day] = turns + _open_days.get(day, [])
            log_fault(fault, index=day)
            return


# --- The start --------------------------------------------------------------------


async def startup(add_cost: Callable[[datetime, float], None]) -> None:
    """Build the index of the turns. `add_cost` gets the time and the cost of each record read.

    A turn of an index file costs no read. Every other record is read, `START_READS` at a time:
    those of today, and those that came after the index file of their day.
    """
    _entries.clear()
    _conversations.clear()
    _open_days.clear()
    _hidden.clear()
    _ratings.clear()
    # The names are enough: no file of a deleted conversation is read.
    _hidden.update(Path(f.path).stem for f in await ports().files.list("records", "hidden/"))
    await _read_ratings()
    kept = await _read_index_files()
    indexed_days = {_day_of(path) for path in kept}
    for chunk in batched(await ports().files.list("records", "turns/"), START_READS):
        # The reads of a chunk end in any order. Each result is used in the listed order, so the
        # index, the log and the cost of the day are those of a start that reads one at a time.
        unread = [file.path for file in chunk if file.path not in kept]
        results = await asyncio.gather(
            *(read_record(path) for path in unread), return_exceptions=True
        )
        read = dict(zip(unread, results, strict=True))
        for file in chunk:
            if file.path in kept:
                _add(kept[file.path], file.path)
                continue
            result = read[file.path]
            if isinstance(result, ValueError):  # one file that is not valid does not stop the start
                log_fault(result, turn_id=Path(file.path).stem)
            elif isinstance(result, BaseException):
                raise result  # any other fault stops the start, and no later chunk is read
            else:
                turn = _indexed(result)
                _add(turn, file.path)
                if _day_of(file.path) not in indexed_days:
                    _open_days.setdefault(_day_of(file.path), []).append(turn)
                add_cost(clock.from_text(result.created_at), result.cost_usd)
    await index_closed_days()
