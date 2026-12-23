"""The rate limit and the cost cap (docs/specs/08-turns-and-records.md)."""

import asyncio
from datetime import timedelta
from typing import Any

import pytest

from app.settings import settings
from app.turns import limits, runner
from tests.turns.support import P02, answers, as_user, records

HOURS_TO_MIDNIGHT = 15  # the fixed clock stands at 09:00 UTC


def costs(usd: float) -> Any:
    """An answer with one million writer tokens in all, at a price that gives this cost."""
    tokens = {"writer": {"input": 600_000, "output": 400_000}}
    settings.model_prices_usd_per_token["priced model"] = {
        "input": usd / 1_000_000,
        "output": usd / 1_000_000,
    }
    return answers(models={"writer": "priced model 2025-01"}, tokens=tokens)


@pytest.fixture(autouse=True)
def prices(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "model_prices_usd_per_token", {})


def test_the_eleventh_question_in_a_minute(web: Any, loaded: Any, run_as: Any, clock: Any) -> None:
    """Scenario: The eleventh question in a minute."""
    run_as(answers())
    web.ask_and_wait()
    clock.advance(seconds=20)
    for _ in range(9):
        web.ask_and_wait()
    reply = web.ask()
    assert reply.status_code == 429
    assert reply.json()["error"]["code"] == "rate_limited"
    assert reply.headers["retry-after"] == "40"
    assert len(records(loaded, "turns")) == len(runner._turns) == 10
    assert web.ask(headers=as_user(P02)).status_code == 202  # the limit is per user
    clock.advance(seconds=40)
    assert web.ask().status_code == 202
    assert web.ask().status_code == 429


def test_the_limit_of_a_day(clock: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "turns_per_day", 3)
    limits.reset()
    for _ in range(3):
        assert limits.take_turn("u_1") is None
        clock.advance(minutes=2)
    assert limits.take_turn("u_1") == HOURS_TO_MIDNIGHT * 3600 - 6 * 60
    clock.advance(hours=HOURS_TO_MIDNIGHT)
    assert limits.take_turn("u_1") is None


def test_the_cap_is_reached(web: Any, loaded: Any, run_as: Any, log_lines: Any) -> None:
    """Scenario: The cap is reached."""
    run_as(costs(10))
    web.ask_and_wait()
    web.ask_and_wait(headers=as_user(P02))
    reply = web.ask()
    assert reply.status_code == 429
    assert reply.json()["error"]["code"] == "rate_limited"
    assert reply.headers["retry-after"] == str(HOURS_TO_MIDNIGHT * 3600)
    assert len(records(loaded, "turns")) == 2
    (line,) = [line for line in log_lines if line["event"] == "spend_cap"]
    assert line == {"level": "error", "event": "spend_cap", "cap_usd": 20.0, "spent_usd": 20.0}


def test_a_new_day(web: Any, run_as: Any, clock: Any) -> None:
    """Scenario: A new day."""
    run_as(costs(25))
    web.ask_and_wait()
    assert web.ask().status_code == 429
    clock.advance(hours=HOURS_TO_MIDNIGHT)
    assert web.ask().status_code == 202


async def test_after_a_restart_the_sum_of_the_day_is_read_from_the_records(
    loaded: Any, run_as: Any, clock: Any
) -> None:
    """Scenario: After a restart. The records of the day cost 12, one of the day before 5."""
    from app.models.api import TurnRequest
    from app.records import store
    from tests.turns.support import P01

    limits.reset()
    now = clock.moment
    for moment, usd in ((now - timedelta(days=1), 5), (now, 4), (now, 8)):
        clock.set(moment)
        run_as(costs(usd))
        runner.start(P01, TurnRequest(origin="ask", question="Why?"))
        await runner.wait_for_all()
    limits.reset()
    assert limits.spent_today() == 0
    await store.startup()
    assert limits.spent_today() == pytest.approx(12)
    await asyncio.sleep(0)
