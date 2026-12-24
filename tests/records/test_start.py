"""The start reads the turn records 16 at a time (docs/specs/08-turns-and-records.md)."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.models.api import TurnRequest
from app.records import store
from app.turns import limits, runner
from contracts.ports import FileMissing, Unavailable
from tests.turns.support import P01, answers, records

COUNT = 20  # more than one chunk: 16 records and 4


@pytest.fixture
async def paths(loaded: Any, run_as: Any) -> list[str]:
    """Twenty turn records of one instant, in four conversations, as the store lists them.

    The turns of a conversation have one `created_at`: their order in the index is the order in
    which the start adds them.
    """
    run_as(answers())
    runner.start(P01, TurnRequest(origin="ask", question="Why?"))
    await runner.wait_for_all()
    (first,) = records(loaded, "turns").values()
    for number in range(1, COUNT):
        copy = {
            **first,
            "turn_id": f"turn_{number:02}",
            "conversation_id": f"conversation_{number % 3}",
            "cost_usd": number / 10,
        }
        path = f"turns/2025/09/26/turn_{number:02}.json"
        await loaded.put("records", path, json.dumps(copy).encode())
    return [file.path for file in await loaded.list("records", "turns/")]


class Gate:
    """A gate on every read of the file store, and a start that the test lets through it.

    Each time reads wait at the gate, `start` opens it for the last one first: the reads that
    were in flight together end in the reverse of the listed order.
    """

    def __init__(self, files: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        self.rounds: list[list[str]] = []  # the paths that waited at the gate together
        self.ended: list[str] = []  # the paths in the order in which their reads ended
        self.faults: dict[str, Exception] = {}  # raised in place of the read of a path
        self._held: list[tuple[str, asyncio.Event]] = []
        self._changed = asyncio.Event()  # a read waits at the gate, or the start has ended
        self._files, self._get, self._monkeypatch = files, files.get, monkeypatch

    async def _read(self, area: str, path: str) -> bytes:
        opened = asyncio.Event()
        self._held.append((path, opened))
        self._changed.set()
        await opened.wait()
        self.ended.append(path)
        if path in self.faults:
            raise self.faults[path]
        content: bytes = await self._get(area, path)
        return content

    async def start(self) -> None:
        """`store.startup()` with the gate in place, and with whatever it raises."""
        self._monkeypatch.setattr(self._files, "get", self._read)
        task = asyncio.create_task(store.startup())
        task.add_done_callback(lambda _: self._changed.set())
        while not task.done():
            await self._changed.wait()
            self._changed.clear()
            if self._held:
                self.rounds.append([path for path, _ in self._held])
            while self._held:
                self._held.pop()[1].set()
        await task


@pytest.fixture
def gate(loaded: Any, monkeypatch: pytest.MonkeyPatch) -> Gate:
    return Gate(loaded, monkeypatch)


def built() -> Any:
    """What the start builds: the conversations, the turns of each, and the cost of the day."""
    return store.conversations_of(P01.user_key), limits.spent_today()


def turn_id(path: str) -> str:
    return Path(path).stem


async def test_the_start_has_16_reads_in_flight_and_never_more(
    paths: list[str], gate: Gate
) -> None:
    await gate.start()
    assert gate.rounds == [paths[:16], paths[16:]]
    assert all(store.entry(turn_id(path)) for path in paths)


async def test_reads_that_end_in_reverse_order_give_the_index_of_a_serial_start(
    paths: list[str], gate: Gate, monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as serial:
        serial.setattr(store, "START_READS", 1)  # one record at a time, in the listed order
        await store.startup()
    conversations, spent = expected = built()
    assert len(conversations) == 4 and sum(map(len, conversations)) == COUNT
    assert spent == pytest.approx(19)

    await gate.start()

    assert gate.ended == paths[15::-1] + paths[:15:-1]
    assert built() == expected


async def test_a_record_that_is_not_valid_in_the_middle_is_skipped(
    paths: list[str], loaded: Any, gate: Gate, log_lines: Any
) -> None:
    broken = [paths[7], paths[11]]
    for path in broken:
        await loaded.put("records", path, b"private words", overwrite=True)
    await gate.start()
    # One line for each file, in the listed order, though the read of the second ended first.
    errors = [line["turn_id"] for line in log_lines if line["event"] == "error"]
    assert errors == [turn_id(path) for path in broken]
    assert "private" not in str(log_lines)
    assert [path for path in paths if not store.entry(turn_id(path))] == broken


async def test_another_fault_stops_the_start_with_the_fault_of_the_first_file(
    paths: list[str], gate: Gate
) -> None:
    # The read of the later file ends first: the fault of the earlier file is still the one raised.
    gate.faults = {paths[3]: Unavailable("files"), paths[9]: FileMissing(paths[9])}
    with pytest.raises(Unavailable):
        await gate.start()
    assert gate.rounds == [paths[:16]]  # the chunk ended, and no later chunk was read
    assert [path for path in paths if store.entry(turn_id(path))] == paths[:3]
