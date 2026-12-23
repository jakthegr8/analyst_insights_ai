"""One run of the loader or of the fetch tool at a time. Stub: S3 builds it.

Rules: docs/specs/04-loading.md, "One run works at a time".
"""

from typing import Literal

from app.models.loading import RunStart


async def claim_run(prefix: Literal["load", "fetch"]) -> RunStart:
    """Take the lowest free identifier `<prefix>_<yyyymmdd>_<nn>` of the UTC day.

    The claim is the write of `facts/runs/<job_id>.json` with `overwrite=False`.
    """
    raise NotImplementedError("S3 builds claim_run")


async def open_runs() -> list[RunStart]:
    """Every run with no job file whose `seen_at` is less than 5 minutes old."""
    raise NotImplementedError("S3 builds open_runs")
