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
        """`runner.startup()` with the gate in place, and with whatever it raises."""
        self._monkeypatch.setattr(self._files, "get", self._read)
        task = asyncio.create_task(runner.startup())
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
        await runner.startup()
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


# --- The index files of the days that are over --------------------------------------------

INDEX = "index/2025/09/26.json"


async def test_a_day_that_is_over_costs_one_read(
    paths: list[str], loaded: Any, gate: Gate, clock: Any
) -> None:
    """Scenario: A start after a day that is over."""
    await runner.startup()
    before = store.conversations_of(P01.user_key)
    assert await loaded.stat("records", INDEX) is None  # the day still runs
    clock.advance(days=1)
    await runner.startup()  # reads each record, and writes the file
    assert await loaded.stat("records", INDEX)

    await gate.start()

    assert gate.rounds == [[INDEX]]
    assert store.conversations_of(P01.user_key) == before
    assert limits.spent_today() == 0


async def test_a_record_after_the_index_file_of_its_day_is_read(
    paths: list[str], loaded: Any, gate: Gate, clock: Any
) -> None:
    clock.advance(days=1)
    await runner.startup()
    late = json.loads(await loaded.get("records", paths[0])) | {"turn_id": "turn_late"}
    path = "turns/2025/09/26/turn_late.json"
    await loaded.put("records", path, json.dumps(late).encode())

    await gate.start()

    assert gate.rounds == [[INDEX], [path]]
    assert all(store.entry(turn_id(one)) for one in [*paths, path])


async def test_an_index_file_that_is_not_valid_is_not_used(
    paths: list[str], loaded: Any, clock: Any, log_lines: Any
) -> None:
    await loaded.put("records", INDEX, b"private words")
    clock.advance(days=1)
    await runner.startup()
    assert all(store.entry(turn_id(path)) for path in paths)
    assert [line["index"] for line in log_lines if line["event"] == "error"] == ["2025/09/26"]
    assert "private" not in str(log_lines)


async def test_a_running_application_writes_the_index_of_yesterday(
    paths: list[str], loaded: Any, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    await runner.startup()
    clock.advance(days=1)
    put = loaded.put

    async def fails(area: str, path: str, *rest: Any, **named: Any) -> Any:
        if path == INDEX:
            raise Unavailable("files")
        return await put(area, path, *rest, **named)

    with monkeypatch.context() as down:
        down.setattr(loaded, "put", fails)
        turn = runner.start(P01, TurnRequest(origin="ask", question="Why?"))
        await runner.wait_for_all()
    assert turn.shown.status == "answered"  # the fault costs the user nothing
    assert await loaded.stat("records", INDEX) is None

    runner.start(P01, TurnRequest(origin="ask", question="Why?"))
    await runner.wait_for_all()
    held = json.loads(await loaded.get("records", INDEX))
    assert {one["turn_id"] for one in held["turns"]} == {turn_id(path) for path in paths}
