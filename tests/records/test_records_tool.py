"""The records tool (docs/specs/08-turns-and-records.md)."""

import json
from typing import Any

import pytest

from app.cli import records as tool
from tests.contract.schemas import check
from tests.turns.support import P01, P02, answers, as_user, declines, records


@pytest.fixture
def run(web: Any, ports: Any, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setattr(tool, "build_ports", lambda: ports)
    monkeypatch.setattr(tool, "configure", lambda: None)
    return lambda *arguments: tool.main(list(arguments))


def test_a_compliance_officer_asks_for_a_turn(
    web: Any, run: Any, loaded: Any, run_as: Any, capsys: Any, log_lines: Any
) -> None:
    """Scenario: A compliance officer asks for a turn."""
    run_as(answers())
    turn = web.ask_and_wait()
    assert run("turn", turn.turn_id, "--by", "Engineer A") == 0
    (record,) = records(loaded, "turns").values()
    assert json.loads(capsys.readouterr().out) == record
    ((path, event),) = records(loaded, "admin").items()
    check("records", "admin_event", event)
    assert path == f"admin/2025/09/26/{event['event_id']}.json"
    assert (event["action"], event["turn_id"], event["user_key"], event["by"]) == (
        "turn_read",
        turn.turn_id,
        P01.user_key,
        "Engineer A",
    )
    (line,) = [line for line in log_lines if line["event"] == "admin"]
    assert "Engineer A" not in str(line)


def test_the_name_is_left_out(web: Any, run: Any, loaded: Any, run_as: Any, capsys: Any) -> None:
    """Scenario: The name is left out."""
    run_as(answers())
    turn_id = web.ask_and_wait().turn_id
    with pytest.raises(SystemExit) as stop:
        run("turn", turn_id)
    assert stop.value.code != 0
    assert run("turn", turn_id, "--by", " ") == 1
    assert run("turn", "no-such-turn", "--by", "Engineer A") == 1
    assert capsys.readouterr().out == ""
    assert not records(loaded, "admin")


def test_no_record_is_printed_when_the_event_cannot_be_written(
    web: Any, run: Any, loaded: Any, run_as: Any, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contracts.ports import Unavailable

    async def fails(*args: Any, **values: Any) -> None:
        raise Unavailable("off")

    run_as(answers())
    turn_id = web.ask_and_wait().turn_id
    monkeypatch.setattr(loaded, "put", fails)
    assert run("turn", turn_id, "--by", "Engineer A") == 1
    assert capsys.readouterr().out == ""


def test_two_feedback_events_on_one_turn(
    web: Any, run: Any, loaded: Any, run_as: Any, capsys: Any, clock: Any
) -> None:
    """Scenario: Two feedback events on one turn."""
    run_as(answers("Giraffes recovered."))
    turn_id = web.ask_and_wait("Where are the zebras?").turn_id
    liked = web.ask_and_wait(headers=as_user(P02)).turn_id
    run_as(declines("no_evidence"))
    web.ask_and_wait()
    for rating, reason in (("up", None), ("down", "wrong_fact")):
        clock.advance(seconds=1)
        body = {"rating": rating, "reason": reason, "comment": "private words"}
        web.post(f"/api/turns/{turn_id}/feedback", json=body)
    web.post(f"/api/turns/{liked}/feedback", json={"rating": "up"}, headers=as_user(P02))
    taken_back = web.ask_and_wait().turn_id
    for rating in ("up", "none"):
        clock.advance(seconds=1)
        web.post(f"/api/turns/{taken_back}/feedback", json={"rating": rating})
    clock.advance(days=2)
    run_as(declines("no_evidence"))
    web.ask_and_wait()  # outside the range

    assert run("feedback", "--from", "2025-09-25", "--to", "2025-09-26") == 0
    out = capsys.readouterr().out
    assert json.loads(out) == {
        "from": "2025-09-25",
        "to": "2025-09-26",
        "turns": 4,
        "up": 1,
        "down": 1,
        "reasons": {"none": 1, "wrong_fact": 1},
        "paths": {
            "A": {"turns": 2, "up": 1, "down": 1},
            "none": {"turns": 2, "up": 0, "down": 0},
        },
        "down_turn_ids": [turn_id],
    }
    assert not any(word in out for word in ("Giraffes", "zebras", "private"))
    assert not records(loaded, "admin")
