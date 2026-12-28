"""The search service is kept awake while people use the application."""

import asyncio
from typing import Any

import pytest

from app import warm
from app.auth import sessions
from app.models.api import User
from app.ports import Ports
from contracts.ports import Unavailable


class _Stop(Exception):
    pass


async def test_a_search_at_start_and_then_only_while_a_session_is_open(
    ports: Ports, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Any] = []
    waits: list[float] = []

    async def query(query: Any) -> list[Any]:
        seen.append(query)
        raise Unavailable("down")  # a fault does not end the rounds

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 3:  # nobody was signed in until now
            assert len(seen) == 1
            user = User(
                user_key="u", display_name="p", role="analyst", side="none", analyst_key=None
            )
            sessions.start(user, "hash", False)
        if len(waits) == 4:
            raise _Stop

    monkeypatch.setattr(ports.search, "query", query)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    sessions.end_all()
    try:
        with pytest.raises(_Stop):
            await warm._watch()
    finally:
        sessions.end_all()
    assert waits == [180, 1, 1, 180]
    assert len(seen) == 2 and not any(one.use_ranker for one in seen)


async def test_a_stop_ends_the_rounds(ports: Ports) -> None:
    warm.startup()
    await asyncio.sleep(0)
    await warm.shutdown()
    assert warm._task is None
