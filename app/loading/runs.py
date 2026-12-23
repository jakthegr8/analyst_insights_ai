"""One run of the loader or of the fetch tool at a time.

Rules: docs/specs/04-loading.md, "One run works at a time". The file store has no lock and no
delete, so a claim is a file that is written once, and a run ends with its job file.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Literal

from app import clock
from app.models.loading import RunStart
from app.ports import ports
from app.settings import settings
from contracts.ports import FileExists, PortError

# The folder of `records` that holds the job files of a prefix.
_JOBS = {"load": "loads", "fetch": "fetches"}


def _path(job_id: str) -> str:
    return f"runs/{job_id}.json"


async def claim_run(prefix: Literal["load", "fetch"]) -> RunStart:
    """Take the lowest free identifier `<prefix>_<yyyymmdd>_<nn>` of the UTC day.

    The claim is the write of `facts/runs/<job_id>.json` with `overwrite=False`.
    """
    number = 1
    while True:
        moment = clock.now()
        now = clock.to_text(moment)
        run = RunStart(job_id=f"{prefix}_{moment:%Y%m%d}_{number:02d}", started_at=now, seen_at=now)
        try:
            await ports().files.put("facts", _path(run.job_id), run.model_dump_json().encode())
            return run
        except FileExists:
            number += 1


async def open_runs() -> list[RunStart]:
    """Every run with no job file whose `seen_at` is less than 5 minutes old."""
    files = ports().files
    stopped_after = timedelta(seconds=settings.run_stopped_after_s)
    found = []
    for info in await files.list("facts", "runs/"):
        run = RunStart.model_validate_json(await files.get("facts", info.path))
        if clock.now() - clock.from_text(run.seen_at) >= stopped_after:
            continue
        folder = _JOBS[run.job_id.split("_")[0]]
        if await files.stat("records", f"{folder}/{run.job_id}.json") is None:
            found.append(run)
    return found


@contextlib.asynccontextmanager
async def keep_seen(run: RunStart) -> AsyncIterator[None]:
    """Write `seen_at` again each minute, for as long as the block runs.

    shortcut: a run that could not write for 5 minutes counts as stopped and still goes on; let
    it stop itself when the file store proves to fail for that long.
    """

    async def beat() -> None:
        while True:
            await asyncio.sleep(settings.run_seen_every_s)
            seen = run.model_copy(update={"seen_at": clock.to_text(clock.now())})
            with contextlib.suppress(PortError):  # the next write tries again
                await ports().files.put(
                    "facts", _path(run.job_id), seen.model_dump_json().encode(), overwrite=True
                )

    task = asyncio.create_task(beat())
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
