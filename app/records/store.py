"""Turn records and event records. Stub: S6 builds it.

Each record is written once, through `FileStore.put(..., overwrite=False)`, and
never changed. Rules: docs/specs/08-turns-and-records.md.
"""

from app.models.records import EventRecord, TurnRecord


async def save_turn_record(record: TurnRecord) -> None:
    """Write `records/turns/<yyyy>/<mm>/<dd>/<turn_id>.json`, by the UTC date of `created_at`."""
    raise NotImplementedError("S6 builds save_turn_record")


async def save_event(event: EventRecord) -> None:
    """Write `records/events/<yyyy>/<mm>/<dd>/<event_id>.json`, by the UTC date of `at`."""
    raise NotImplementedError("S6 builds save_event")


async def startup() -> None:
    """Called once by `app/main.py` when the application starts: history and the cost of the day."""


async def shutdown() -> None:
    """Called once by `app/main.py` when the application stops."""
