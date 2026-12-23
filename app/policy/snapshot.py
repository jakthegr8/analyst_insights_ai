"""The policy snapshot. Stub: S4 builds it (decision D-05).

Rules: docs/specs/01-input.md, docs/specs/11-lookups.md and
docs/specs/13-users-and-entitlements.md.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from app.models.base import ResearchArea, Role
from app.models.input import EntitlementRow
from app.models.records import ListStatus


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


def current_snapshot() -> Snapshot:
    """The snapshot in force. Raises `SnapshotStale` after 60 seconds without a confirmed check."""
    raise NotImplementedError("S4 builds current_snapshot")


async def startup() -> None:
    """Called once by `app/main.py` at start: the first build, then the checks."""


async def shutdown() -> None:
    """Called once by `app/main.py` when the application stops."""
