"""Turn records and event records, and the index of the turn records.

Each record is written once, through `FileStore.put(..., overwrite=False)`, and
never changed. Rules: docs/specs/08-turns-and-records.md.
"""

import asyncio
import json
import logging
import traceback
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from pathlib import Path

from app import clock
from app.log import log
from app.models.base import Model
from app.models.records import EventRecord, TurnRecord
from app.ports import ports
from app.turns import limits
from contracts.ports import FileExists

WRITE_TRIES = 3  # docs/specs/08-turns-and-records.md, "The record cannot be written"
# The record files that the start reads at the same time. From a measured start of about 850
# records: 154 seconds one at a time, 11 seconds 16 at a time.
START_READS = 16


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


_entries: dict[str, Entry] = {}
_conversations: dict[str, list[Entry]] = {}


def log_fault(fault: Exception, turn_id: str | None = None) -> None:
    """The `error` line: the class and the places of the stack, no message and no value."""
    stack = [
        f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
        for frame in traceback.extract_tb(fault.__traceback__)
    ]
    log("error", level=logging.ERROR, turn_id=turn_id, error=type(fault).__name__, stack=stack)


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
    _add(record, path)


async def save_event(event: EventRecord) -> None:
    """Write `records/events/<yyyy>/<mm>/<dd>/<event_id>.json`, by the UTC date of `at`."""
    await write_once(f"events/{clock.from_text(event.at):%Y/%m/%d}/{event.event_id}.json", event)


# --- The index ----------------------------------------------------------------


def _add(record: TurnRecord, path: str) -> None:
    entry = Entry(
        turn_id=record.turn_id,
        conversation_id=record.conversation_id,
        user_key=record.user_key,
        created_at=clock.from_text(record.created_at),
        path=path,
        question=record.shown.question,
        document_id=record.shown.scope.document_id if record.shown.scope else None,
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
    """The conversations of a user, newest first."""
    own = [turns for turns in _conversations.values() if turns[0].user_key == user_key]
    return sorted(own, key=lambda turns: turns[0].created_at, reverse=True)


async def read_record(path: str) -> TurnRecord:
    return TurnRecord.model_validate_json(await ports().files.get("records", path))


# --- Start and stop -------------------------------------------------------------


async def startup() -> None:
    """Called once by `app/main.py` when the application starts: history and the cost of the day.

    shortcut: the start reads every record file, `START_READS` at a time; fine for the record
    count of a pilot. Keep an index file, or use the database of versions A and B, when the start
    takes over 30 seconds.
    """
    from app.turns import runner  # the runner imports this module

    _entries.clear()
    _conversations.clear()
    limits.reset()
    runner.reset()
    for chunk in batched(await ports().files.list("records", "turns/"), START_READS):
        # The reads of a chunk end in any order. Each result is used in the listed order, so the
        # index, the log and the cost of the day are those of a start that reads one at a time.
        results = await asyncio.gather(
            *(read_record(file.path) for file in chunk), return_exceptions=True
        )
        for file, result in zip(chunk, results, strict=True):
            if isinstance(result, ValueError):  # one file that is not valid does not stop the start
                log_fault(result, Path(file.path).stem)
            elif isinstance(result, BaseException):
                raise result  # any other fault stops the start, and no later chunk is read
            else:
                _add(result, file.path)
                limits.add_cost(clock.from_text(result.created_at), result.cost_usd)


async def shutdown() -> None:
    """Called once by `app/main.py` when the application stops: every turn gets its record."""
    from app.turns import runner

    await runner.wait_for_all()
