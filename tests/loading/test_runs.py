"""One run works at a time (docs/specs/04-loading.md)."""

import asyncio
import json
from typing import Any

import pytest

from app import clock as app_clock
from app.loading import load
from app.loading.lists import CannotLoad
from app.loading.runs import claim_run, keep_seen, open_runs
from app.policy import snapshot
from app.settings import settings
from tests.contract.schemas import check
from tests.loading.conftest import World


async def test_a_second_run_during_a_load(world: World) -> None:
    """The exit code 3 is tested in tests/loading/test_tools.py."""
    first = await claim_run("load")
    assert first.job_id == "load_20250926_01"
    before = set(world.files._files)
    assert not await world.run()
    job = json.loads(await world.files.get("records", "loads/load_20250926_02.json"))
    check("loading", "load_job", job)
    assert job["error"] == "already_running" and job["outcomes"] == []
    assert world.no_calls()
    assert set(world.files._files) - before == {
        ("facts", "runs/load_20250926_02.json"),
        ("records", "loads/load_20250926_02.json"),
    }


async def test_an_open_fetch_run_stops_a_load_and_a_rebuild(world: World) -> None:
    await claim_run("fetch")
    for options in ({}, {"rebuild_index": True}):
        await world.run(**options)
        assert world.job.error == "already_running"
    assert world.no_calls()


async def test_a_run_that_died(world: World, clock: Any) -> None:
    await claim_run("load")
    clock.advance(minutes=4, seconds=59)
    await world.run()
    assert world.job.error == "already_running"
    clock.advance(minutes=1, seconds=1)
    outcomes = await world.run()
    assert outcomes and {o.outcome for o in outcomes.values()} == {"loaded"}


async def test_two_runs_start_in_the_same_second(world: World) -> None:
    await world.only("RPT000123")
    jobs = await asyncio.gather(load.run(), load.run())
    assert len({job.load_job_id for job in jobs}) == 2
    assert sum(job.error is None for job in jobs) <= 1


async def test_a_run_is_open_until_its_job_file(world: World) -> None:
    run = await claim_run("fetch")
    check("loading", "run_start", run.as_json())
    assert await open_runs() == [run]
    await world.files.put("records", f"fetches/{run.job_id}.json", b"{}")
    assert await open_runs() == []


async def test_a_run_writes_seen_at_while_it_works(
    world: World, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "run_seen_every_s", 0)
    run = await claim_run("load")
    async with keep_seen(run):
        clock.advance(minutes=6)
        while not await open_runs():
            await asyncio.sleep(0)
    (seen,) = await open_runs()
    assert seen.seen_at == app_clock.to_text(clock.moment) and seen.started_at == run.started_at


async def test_a_run_that_cannot_work_still_ends(world: World) -> None:
    """A list that is not valid stops the run before the first file, and leaves no open run."""
    await world.files.put("raw", "metadata/publishing.jsonl", b'{"x": 1}\n', overwrite=True)
    with pytest.raises(CannotLoad, match="publishing.jsonl, line 1"):
        await world.run()
    assert await open_runs() == [] and world.no_calls()
    assert not await world.rows("facts", "catalog/documents.jsonl")


async def test_nothing_is_loaded_while_the_lists_are_not_valid(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stale() -> None:
        raise snapshot.SnapshotStale

    monkeypatch.setattr(snapshot, "current_snapshot", stale)
    with pytest.raises(CannotLoad):
        await world.run()
    assert world.no_calls()
