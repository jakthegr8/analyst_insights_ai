"""The fetch tool: copies the report files of one SharePoint folder to `raw` of the file store.

    uv run python -m app.adapters.sharepoint.fetch

The environment names the folder (`SHAREPOINT_DRIVE_ID`, `SHAREPOINT_FOLDER`) and the sign-in.
The tool reads the folder and never changes it. It writes through `FileStore` and deletes
nothing. Rules: docs/specs/12-sharepoint-intake.md. The steps have the names of its table
"The steps".

It prints counts, and no file name and no part of the sign-in. Exit code: 0 when no file failed,
1 when one failed or the file store stopped the run, 2 when the folder could not be read, 3 when
another run was open. The job file `records/fetches/<fetch_job_id>.json` holds the outcome of
each file. The tool does not start the loader: `scheduled.py` starts both.
"""

import argparse
import asyncio
import contextlib
import dataclasses
import os
import sys
from collections import Counter
from typing import Literal, get_args

from pydantic import BaseModel, TypeAdapter, ValidationError

from app import __version__, clock, prompts
from app.adapters.sharepoint.graph import Graph, Item, connect
from app.loading.runs import claim_run, keep_seen, open_runs
from app.log import configure, log
from app.main import and_close, build_ports
from app.models.base import DocumentId
from app.models.loading import FetchedFile, FetchJob, RunStart
from app.policy.lists import LIST_FILES, read_list
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import FileMissing, PortError, Unavailable

STATE = "metadata/source_state.json"
_REPORTS = "reports/"
_ENDINGS = (".pdf", ".html", ".mhtml")
_DOCUMENT_ID = TypeAdapter(DocumentId)
# The publishing record: its place in `raw`, and the rules of the list check. One rule more: the
# loader stops on a record with two rows for one report, so the tool does not put one in place.
_RECORD = dataclasses.replace(LIST_FILES["publishing"], unique="document_id")
_RECORD_NAME = "publishing.jsonl"


class Copy(BaseModel):
    """What the state file holds for a stored name: the last copy."""

    item_id: str
    ctag: str | None
    size: int


_STATE = TypeAdapter(dict[str, Copy])


def _order(item: Item) -> tuple[bool, list[str], str]:
    """The folder paths from A to Z, and the names in a folder.

    The publishing record goes first: a withdrawal in it then acts before the copies of the
    run, and not after them.
    """
    record = item.name == _RECORD_NAME and not item.below
    return not record, [part.casefold() for part in item.below], item.name.casefold()


def _target(item: Item) -> tuple[str | None, str | None]:
    """The path in `raw` that a file is copied to, or the reason why it is no report file."""
    if item.name == _RECORD_NAME and not item.below:
        return _RECORD.path, None
    ending = next((e for e in _ENDINGS if item.name[-len(e) :].lower() == e), None)
    if ending is None or not item.is_file:
        return None, "not_a_report_file"
    document_id = item.name[: -len(ending)]
    try:
        # The name comes from outside. The pattern lets no path through.
        _DOCUMENT_ID.validate_python(document_id)
    except ValidationError:
        return None, "invalid_name"
    return f"{_REPORTS}{document_id}{ending}", None


async def _read_state() -> dict[str, Copy]:
    try:
        return _STATE.validate_json(await ports().files.get("raw", STATE))
    except (FileMissing, ValidationError):
        return {}  # lost, or not readable: every file is copied again


async def _copy(
    graph: Graph, drive_id: str, item: Item, path: str, state: dict[str, Copy]
) -> tuple[str, str | None]:
    """Step 3. The store gets the whole file or nothing; then the state file gets the copy."""
    if item.size is None:
        return "failed", "size_mismatch"
    try:
        # One byte more than the size shows a file that is longer. No more is read.
        data = await graph.content(drive_id, item.id, item.size + 1)
    except Unavailable:
        return "failed", "download_failed"
    if len(data) != item.size:
        return "failed", "size_mismatch"
    if path == _RECORD.path:
        failures = read_list(_RECORD, data)[1]
        for failure in sorted(failures, key=lambda one: one.line):
            print(f"The publishing record, line {failure.line}: {failure.rule}", file=sys.stderr)
        if failures:
            return "failed", "invalid_publishing_record"
    try:
        await ports().files.put("raw", path, data, overwrite=True)
        state[path] = Copy(item_id=item.id, ctag=item.ctag, size=item.size)
        # shortcut: the state file is written whole after each copy, so that a run that stops
        # keeps its copies. Write it once for a group of files when a first run copies thousands.
        await ports().files.put("raw", STATE, _STATE.dump_json(state), overwrite=True)
    except Exception:  # whatever `FileStore.put` raised: the run goes on with the next file
        return "failed", "store_failed"
    return "copied", None


async def _one(
    graph: Graph, drive_id: str, item: Item, state: dict[str, Copy], taken: set[str]
) -> tuple[str, str | None]:
    """Steps 2 and 3 for one file: its outcome and the reason. The first test that fits."""
    path, reason = _target(item)
    if path is None:
        return "skipped", reason
    # A file store may ignore letter case: two such names are one file there.
    duplicate = path.casefold() in taken
    taken.add(path.casefold())
    if item.malware:
        return "skipped", "malware_flagged"
    if item.size is not None and item.size > settings.upload_max_bytes:
        return "skipped", "too_large"
    if duplicate:
        return "skipped", "duplicate_name"
    known = state.get(path)
    if known and known.ctag is not None and known.ctag == item.ctag:
        return "unchanged", None
    return await _copy(graph, drive_id, item, path, state)


async def _fetch(
    job_id: str, folder: str, files: list[FetchedFile]
) -> Literal["source_unavailable"] | None:
    """Steps 1 to 3. `files` gets one entry for each file of step 1. Returns the error."""
    async with contextlib.AsyncExitStack() as held:
        try:
            if "AZURE_CLIENT_SECRET" in os.environ:
                raise Unavailable("AZURE_CLIENT_SECRET is set, and the tool uses no client secret.")
            drive_id = os.environ.get("SHAREPOINT_DRIVE_ID", "")
            if not drive_id or not folder:
                raise Unavailable("SHAREPOINT_DRIVE_ID and SHAREPOINT_FOLDER must be set.")
            graph = await held.enter_async_context(connect())
            listed = await graph.files(drive_id, folder)
        except Unavailable as error:
            # The text is one of this package: a status or the class of an error.
            print(f"{job_id}: the folder could not be read. {error}", file=sys.stderr)
            return "source_unavailable"
        state = await _read_state()
        taken: set[str] = set()
        for item in sorted(listed, key=_order):
            outcome, reason = await _one(graph, drive_id, item, state, taken)
            entry = {"name": item.name, "outcome": outcome, "reason": reason, "size": item.size}
            files.append(FetchedFile.model_validate(entry))
    return None


async def _end(
    run: RunStart,
    folder: str,
    files: list[FetchedFile],
    error: Literal["source_unavailable", "already_running"] | None = None,
) -> FetchJob:
    """Step 4. Write the job file: it ends the run."""
    found = Counter(file.outcome for file in files)
    outcomes = get_args(FetchedFile.model_fields["outcome"].annotation)
    job = FetchJob(
        fetch_job_id=run.job_id,
        started_at=run.started_at,
        ended_at=clock.to_text(clock.now()),
        folder=folder,
        error=error,
        counts={name: found[name] for name in outcomes},
        files=files,
    )
    path = f"fetches/{job.fetch_job_id}.json"
    await ports().files.put("records", path, job.model_dump_json().encode(), overwrite=False)
    log("fetch", fetch_job_id=job.fetch_job_id, counts=job.counts)
    return job


async def run() -> FetchJob:
    """One run of the tool, from its claim to its job file."""
    folder = os.environ.get("SHAREPOINT_FOLDER", "")
    started = await claim_run("fetch")
    if any(other.job_id != started.job_id for other in await open_runs()):
        return await _end(started, folder, [], "already_running")
    files: list[FetchedFile] = []
    async with keep_seen(started):
        try:
            error = await _fetch(started.job_id, folder, files)
        except Exception:
            await _end(started, folder, files)  # a run that cannot go on still ends
            raise
        return await _end(started, folder, files, error)


async def _run() -> int:
    job = await run()
    print(f"{job.fetch_job_id}: " + ", ".join(f"{n} {name}" for name, n in job.counts.items()))
    if job.error == "already_running":
        print(f"{job.fetch_job_id}: another run is open. Nothing was done.", file=sys.stderr)
        return 3
    if job.error:
        return 2
    return 1 if job.counts["failed"] else 0


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(
        prog="python -m app.adapters.sharepoint.fetch",
        description="Copies the report files of one SharePoint folder to the file store.",
    ).parse_args(argv)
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
        return asyncio.run(and_close(_run()))
    except PortError as error:
        print(f"The run stopped: a service failed ({type(error).__name__}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
