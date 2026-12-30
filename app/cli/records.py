"""The records tool: one turn for a compliance officer, and the feedback of some days.

    uv run python -m app.cli.records turn <turn_id> --by "Engineer A"
    uv run python -m app.cli.records feedback --from 2025-09-22 --to 2025-09-28

Rules: docs/specs/08-turns-and-records.md, "A turn of another user is read with a tool".

shortcut: the name after --by is typed and not verified; a review screen for compliance comes
with the admin application.
"""

import argparse
import asyncio
import json
import sys
import uuid
from collections import Counter
from datetime import date
from typing import Any

from pydantic import ValidationError

from app import __version__, clock, prompts
from app.log import configure, log
from app.main import and_close, build_ports
from app.models.records import AdminEvent, EventRecord
from app.ports import ports, set_ports
from app.records import store
from app.settings import settings
from contracts.ports import PortError


class RecordsError(Exception):
    """The tool prints no record."""


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli.records", description="Records.")
    commands = parser.add_subparsers(dest="command", required=True)
    turn = commands.add_parser("turn", help="print the record of one turn")
    turn.add_argument("turn_id")
    turn.add_argument("--by", required=True, help="the person who asked for the record")
    feedback = commands.add_parser("feedback", help="count the feedback on the turns of some days")
    feedback.add_argument("--from", dest="first", type=date.fromisoformat, required=True)
    feedback.add_argument("--to", dest="last", type=date.fromisoformat, required=True)
    return parser.parse_args(argv)


async def _turn(turn_id: str, by: str) -> dict[str, Any]:
    files = await ports().files.list("records", "turns/")
    path = next((f.path for f in files if f.path.endswith(f"/{turn_id}.json")), None)
    if path is None:
        raise RecordsError("No record has this turn_id.")
    record = await store.read_record(path)
    now = clock.now()
    try:
        event = AdminEvent(
            record_version=1,
            event_id=str(uuid.uuid4()),
            at=clock.to_text(now),
            by=by.strip(),
            action="turn_read",
            user_key=record.user_key,
            turn_id=record.turn_id,
            detail={},
        )
    except ValidationError as error:
        raise RecordsError("The name after --by needs 1 to 100 characters.") from error
    await store.write_once(f"admin/{now:%Y/%m/%d}/{event.event_id}.json", event)
    log("admin", event_id=event.event_id, action=event.action)
    return record.as_json()


async def _feedback(first: date, last: date) -> dict[str, Any]:
    """The turns of the UTC days, each with its newest feedback, whenever that was given."""
    files = ports().files
    turns = {}
    for file in await files.list("records", "turns/"):
        # `turns/<yyyy>/<mm>/<dd>/...`: the order of the text is the order of the days.
        if f"{first:%Y/%m/%d}" <= file.path[6:16] <= f"{last:%Y/%m/%d}":
            record = await store.read_record(file.path)
            turns[record.turn_id] = record
    newest: dict[str, EventRecord] = {}
    for file in await files.list("records", "events/"):
        if file.path[7:17] < f"{first:%Y/%m/%d}":
            continue
        event = EventRecord.model_validate_json(await files.get("records", file.path))
        turn = turns.get(event.turn_id)
        if event.feedback is None or turn is None or event.user_key != turn.user_key:
            continue
        held = newest.get(event.turn_id)
        if held is None or clock.from_text(event.at) >= clock.from_text(held.at):
            newest[event.turn_id] = event

    ratings, reasons = Counter[str](), Counter[str]()
    paths: dict[str, Counter[str]] = {}
    down = []
    for turn_id, record in turns.items():
        path = paths.setdefault(record.shown.path or "none", Counter(turns=0, up=0, down=0))
        path["turns"] += 1
        if turn_id not in newest or (feedback := newest[turn_id].feedback) is None:
            continue
        if feedback.rating == "none":  # the user took the rating back
            continue
        ratings[feedback.rating] += 1
        path[feedback.rating] += 1
        reasons[feedback.reason or "none"] += 1
        if feedback.rating == "down":
            down.append(turn_id)
    return {
        "from": first.isoformat(),
        "to": last.isoformat(),
        "turns": len(turns),
        "up": ratings["up"],
        "down": ratings["down"],
        "reasons": dict(sorted(reasons.items())),
        "paths": dict(sorted(paths.items())),
        "down_turn_ids": sorted(down),
    }


async def _run(arguments: argparse.Namespace) -> dict[str, Any]:
    if arguments.command == "turn":
        return await _turn(arguments.turn_id, arguments.by)
    return await _feedback(arguments.first, arguments.last)


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments(argv)
    configure()
    set_ports(build_ports())
    log(
        "start",
        app=__version__,
        loader=settings.loader_version,
        prompts=prompts.versions(),
        adapters=dict(ports().adapters),
    )
    try:
        print(json.dumps(asyncio.run(and_close(_run(arguments))), ensure_ascii=False, indent=2))
    except RecordsError as error:
        print(error, file=sys.stderr)
        return 1
    except PortError as error:
        print(f"The file store failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
