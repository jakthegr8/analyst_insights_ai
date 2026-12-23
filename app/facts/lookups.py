"""Lookups on the lists, the catalogue and the report boxes. Stub: S4 builds them.

A lookup runs no model and writes no record (decision D-08). Each takes the
policy snapshot and the role of the user, and screens restricted companies and
reports that the role may not read itself. Rules: docs/specs/11-lookups.md;
the facts of path F: docs/specs/06-answering.md.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from app.models.answer import Fact
from app.models.api import (
    CompanyOption,
    CoverageList,
    ReportDetail,
    ReportFacets,
    ReportList,
    User,
)
from app.models.base import ResearchArea, Role
from app.policy.snapshot import Snapshot

ListOwner = Literal["me", "named_analyst", "firm"]

_NOT_BUILT = "S4 builds the lookups"


class ReportNotFound(Exception):
    """Unknown, withdrawn, not live, or not a report that the role may read. A route replies 404."""


class ReportRestricted(Exception):
    """The report names a restricted company. A route replies 403 `restricted`."""


@dataclass(frozen=True)
class FactsAnswer:
    """The typed values of one coverage lookup. Each fact holds its date and its source."""

    facts: list[Fact]
    # Tickers of restricted companies that a count or a screen left out.
    left_out: list[str] = field(default_factory=list)


async def current_rating(snapshot: Snapshot, role: Role, company_key: str) -> FactsAnswer:
    """Rating, price target, horizon, and price and upside when the coverage row holds a price."""
    raise NotImplementedError(_NOT_BUILT)


async def price_target(snapshot: Snapshot, role: Role, company_key: str) -> FactsAnswer:
    """The same facts as `current_rating`, and what the target replaced, from the report boxes."""
    raise NotImplementedError(_NOT_BUILT)


async def rating_history(snapshot: Snapshot, role: Role, company_key: str) -> FactsAnswer:
    """Each rating and target that a loaded report states, with the report date."""
    raise NotImplementedError(_NOT_BUILT)


async def coverage_rows(
    snapshot: Snapshot,
    role: Role,
    user: User,
    *,
    sector: str | None = None,
    rating: str | None = None,
    analyst: str | None = None,
    mine: bool = False,
) -> CoverageList:
    """The coverage list as `getCoverage` returns it."""
    raise NotImplementedError(_NOT_BUILT)


async def count_by_rating(
    snapshot: Snapshot,
    role: Role,
    user: User,
    *,
    list_owner: ListOwner,
    analyst_key: str | None = None,
) -> FactsAnswer:
    """One fact `count` per rating of the list, and one fact `total_rated`."""
    raise NotImplementedError(_NOT_BUILT)


async def highest_upside(
    snapshot: Snapshot,
    role: Role,
    user: User,
    *,
    list_owner: ListOwner,
    analyst_key: str | None = None,
) -> FactsAnswer:
    """The row of the list with the highest upside. Never a restricted company."""
    raise NotImplementedError(_NOT_BUILT)


async def report_list(
    snapshot: Snapshot,
    role: Role,
    *,
    company: str | None = None,
    research_area: ResearchArea | None = None,
    doc_kind: str | None = None,
    sector: str | None = None,
    region: str | None = None,
    analyst: str | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
    page: int = 1,
    page_size: int = 25,
) -> ReportList:
    """The live reports that the role may read and that pass every filter, newest first."""
    raise NotImplementedError(_NOT_BUILT)


async def report_facets(snapshot: Snapshot, role: Role) -> ReportFacets:
    """The filter values of the reports that `report_list` can list."""
    raise NotImplementedError(_NOT_BUILT)


async def report_detail(snapshot: Snapshot, role: Role, document_id: str) -> ReportDetail:
    """One report. Raises `ReportNotFound` or `ReportRestricted`."""
    raise NotImplementedError(_NOT_BUILT)


async def company_search(snapshot: Snapshot, role: Role, text: str) -> list[CompanyOption]:
    """The type-ahead: up to 10 companies. The same for every user."""
    raise NotImplementedError(_NOT_BUILT)


async def my_company_keys(snapshot: Snapshot, role: Role, user: User) -> list[str]:
    """The "my names" of the user: the linked analyst's companies, or the list the user keeps."""
    raise NotImplementedError(_NOT_BUILT)
