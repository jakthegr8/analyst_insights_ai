"""The policy snapshot (decision D-05), and the rows of every list in force.

Rules: docs/specs/01-input.md, docs/specs/11-lookups.md and
docs/specs/13-users-and-entitlements.md. The policy events:
docs/specs/08-turns-and-records.md.

`refresh()` is one check of the list files: it reads a file again when its entity
tag changed. The application makes one each few seconds. A command-line tool and
a test call `startup()` before the first use and `shutdown()` after the last.
"""

import asyncio
import contextlib
import dataclasses
import hashlib
import logging
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Protocol

from app import clock
from app.log import log
from app.models.base import ResearchArea, Role
from app.models.input import Company, EntitlementRow
from app.models.records import ListStatus, PolicyEvent
from app.policy.lists import (
    LIST_FILES,
    LOADER_FILES,
    Failure,
    ListFile,
    Lists,
    read_list,
    unknown_companies,
)
from app.ports import ports
from app.settings import settings
from contracts.ports import FileExists, FileMissing, PortError

_LOG_STALE_EVERY = timedelta(minutes=1)


class SnapshotStale(Exception):
    """No check of the list files was confirmed for 60 seconds: nothing may be answered."""


class Snapshot(Protocol):
    """The lists in force. The two restricted calls read the clock at each call."""

    built_at: datetime

    def is_restricted(self, company_key: str) -> bool:
        """True while a row of the restricted list applies to the company, by the clock."""
        ...

    def restricted_keys(self) -> frozenset[str]:
        """Every company that is restricted now, by the clock."""
        ...

    def is_live(self, document_id: str, version: int | None = None) -> bool:
        """True when the report has a live version; with `version`, when that version is live."""
        ...

    def entitlement(self, role: Role) -> EntitlementRow | None:
        """The row of the role, or None: a role with no row reads nothing."""
        ...

    def may_read(self, role: Role, research_area: ResearchArea | None, doc_kind: str) -> bool:
        """The only code that decides whether a role may read a report."""
        ...

    def list_status(self) -> Sequence[ListStatus]:
        """Each list file as this build found it: the `lists` of its policy event."""
        ...


class _Snapshot:
    """One build. It does not change: a later build is another object."""

    def __init__(self, built_at: datetime, lists: Lists, status: Sequence[ListStatus]) -> None:
        self.built_at = built_at
        self._periods = [
            (
                row.company_key,
                clock.from_text(row.effective_from),
                clock.from_text(row.effective_to) if row.effective_to else None,
            )
            for row in lists.restricted
        ]
        withdrawn = {row.document_id for row in lists.publishing if row.withdrawn}
        self._live = {
            row.document_id: row.version
            for row in lists.catalogue
            if row.status == "live" and row.document_id not in withdrawn
        }
        self._entitlements = {row.role: row for row in lists.entitlements}
        self._status = tuple(status)

    def is_restricted(self, company_key: str) -> bool:
        return company_key in self.restricted_keys()

    def restricted_keys(self) -> frozenset[str]:
        now = clock.now()
        return frozenset(
            key for key, start, end in self._periods if start <= now and (end is None or now < end)
        )

    def is_live(self, document_id: str, version: int | None = None) -> bool:
        live = self._live.get(document_id)
        return live is not None and version in (None, live)

    def entitlement(self, role: Role) -> EntitlementRow | None:
        return self._entitlements.get(role)

    def may_read(self, role: Role, research_area: ResearchArea | None, doc_kind: str) -> bool:
        row = self.entitlement(role)
        return (
            row is not None
            and research_area in row.research_areas
            and (row.doc_kinds is None or doc_kind in row.doc_kinds)
        )

    def list_status(self) -> Sequence[ListStatus]:
        return self._status


@dataclasses.dataclass
class _State:
    lists: Lists = dataclasses.field(default_factory=Lists)
    # By the field of `Lists`: the file as the last check found it.
    status: dict[str, ListStatus] = dataclasses.field(default_factory=dict)
    read: frozenset[str] = frozenset()  # the lists that were valid at least once
    snapshot: _Snapshot | None = None
    confirmed_at: datetime | None = None
    stale_logged_at: datetime | None = None
    event_id: str | None = None
    unwritten: list[PolicyEvent] = dataclasses.field(default_factory=list)


_state = _State()
_watcher: asyncio.Task[None] | None = None


def _is_stale() -> bool:
    confirmed = _state.confirmed_at
    limit = timedelta(seconds=settings.snapshot_stale_after_s)
    return confirmed is None or clock.now() - confirmed >= limit


def current_snapshot() -> Snapshot:
    """The snapshot in force. Raises `SnapshotStale` after 60 seconds without a confirmed check."""
    if _state.snapshot is None or _is_stale():
        raise SnapshotStale
    return _state.snapshot


def current_lists() -> Lists:
    """The rows in force, for every module of the core.

    The rows are not screened. The caller screens each one with the snapshot: the restricted
    companies, the live versions and what the role may read.
    """
    return _state.lists


def was_read(name: str) -> bool:
    """True when the list with this field name of `Lists` was valid at least once."""
    return name in _state.read


async def _look(
    file: ListFile, before: ListStatus | None, companies: Sequence[Company]
) -> tuple[ListStatus, Any] | None:
    """The file as it is now with its rows, or None when its entity tag did not change.

    The rows are None for a file that is missing or not valid. `companies` is the company list
    in force: a restricted row that names no company of it would restrict nothing.
    """
    files = ports().files
    info = await files.stat(file.area, file.path)
    if before is not None and before.etag == (info.etag if info else None):
        return None
    content = None
    if info:
        with contextlib.suppress(FileMissing):  # taken away since `stat`
            content = await files.get(file.area, file.path)
    if info is None or content is None:
        missing = ListStatus(
            path=file.name,
            etag=None,
            file_hash=None,
            size=None,
            modified_at=None,
            rows=None,
            valid=False,
        )
        return missing, None
    rows, failures = read_list(file, content)
    if file is LIST_FILES["restricted"]:
        failures += unknown_companies(rows, companies)
    if failures:
        _log_failure(file, failures[0], len(failures))
    status = ListStatus(
        path=file.name,
        etag=info.etag,
        file_hash=hashlib.sha256(content).hexdigest(),
        size=len(content),
        modified_at=info.modified_at,
        rows=None if failures else len(rows),
        valid=not failures,
    )
    return status, None if failures else tuple(row.value for row in rows)


def _log_failure(file: ListFile, first: Failure, count: int) -> None:
    log(
        "policy",
        level=logging.WARNING,
        path=file.name,
        line=first.line,
        rule=first.rule,
        failures=count,
    )


async def _check() -> None:
    checked_at = clock.now()
    status = dict(_state.status)
    rows: dict[str, Any] = {}
    changed = set()
    # A fault of the store ends the check here, and nothing of it is used.
    for name, file in (LIST_FILES | LOADER_FILES).items():
        before = status.get(name)
        if name == "restricted" and "companies" in changed:  # `companies` comes first
            before = None  # valid or not depends on the company list as well
        companies = rows.get("companies", _state.lists.companies)
        found = await _look(file, before, companies)
        if found:
            changed.add(name)
            status[name], read = found
            if read is not None:
                rows[name] = read

    if changed:
        _state.status = status
        _state.lists = dataclasses.replace(_state.lists, **rows)
        _state.read |= rows.keys()
        listed = [status[name] for name in LIST_FILES]
        _state.snapshot = _Snapshot(checked_at, _state.lists, listed)
        if changed & LIST_FILES.keys():
            _state.event_id = str(uuid.uuid4())
            _state.unwritten.append(
                PolicyEvent(
                    record_version=1,
                    event_id=_state.event_id,
                    snapshot_at=clock.to_text(checked_at),
                    lists=listed,
                )
            )
        _log_policy("built")

    # Withdrawals come from the publishing record. A store without one has none, but one that
    # cannot be read may hide one.
    publishing = status["publishing"]
    if (
        status["restricted"].valid
        and status["entitlements"].valid
        and (publishing.valid or publishing.etag is None)
    ):
        _state.confirmed_at = checked_at
        _state.stale_logged_at = None


async def _write_events() -> None:
    """The events that are not in the store yet: a fault of the store does not lose one."""
    while _state.unwritten:
        event = _state.unwritten[0]
        day = clock.from_text(event.snapshot_at).strftime("%Y/%m/%d")
        with contextlib.suppress(FileExists):  # a write that ended in a fault had arrived
            await ports().files.put(
                "records",
                f"policy/{day}/{event.event_id}.json",
                event.model_dump_json().encode(),
                overwrite=False,
            )
        _state.unwritten.pop(0)


def _log_policy(result: str, *, level: int = logging.INFO) -> None:
    snapshot = _state.snapshot
    log(
        "policy",
        level=level,
        result=result,
        snapshot_at=clock.to_text(snapshot.built_at) if snapshot else None,
        restricted=len(snapshot.restricted_keys()) if snapshot else None,
        event_id=_state.event_id,
    )


async def refresh() -> None:
    """One check of the list files. It never raises: a check that fails confirms nothing."""
    for step in (_check, _write_events):
        try:
            await step()
        except Exception as fault:  # the next check tries again
            level = logging.WARNING if isinstance(fault, PortError) else logging.ERROR
            log("policy", level=level, result="check_failed", error=type(fault).__name__)
    if _is_stale():
        now = clock.now()
        logged = _state.stale_logged_at
        if logged is None or now - logged >= _LOG_STALE_EVERY:
            _state.stale_logged_at = now
            _log_policy("stale", level=logging.ERROR)


async def _watch() -> None:
    while True:
        # Half of the period: a change is then in use within the whole period.
        await asyncio.sleep(settings.snapshot_check_every_s / 2)
        await refresh()


async def startup() -> None:
    """Called once by `app/main.py` at start: the first build, then the checks."""
    global _state, _watcher
    await shutdown()
    _state = _State()
    await refresh()
    _watcher = asyncio.create_task(_watch())


async def shutdown() -> None:
    """Called once by `app/main.py` when the application stops."""
    global _state, _watcher
    if _watcher:
        _watcher.cancel()
    _watcher = None
    _state = _State()
