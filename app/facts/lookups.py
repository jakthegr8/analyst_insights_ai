"""Lookups on the lists, the catalogue and the report boxes.

A lookup runs no model and writes no record (decision D-08). Each takes the
policy snapshot and the role of the user, and screens restricted companies and
reports that the role may not read itself. Rules: docs/specs/11-lookups.md;
the facts of path F: docs/specs/06-answering.md.
"""

import contextlib
import json
import re
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, get_args
from weakref import WeakKeyDictionary

from app import clock
from app.facts.companies import title_keys
from app.facts.index import index
from app.facts.values import money, upside
from app.models.answer import Fact, FactSource
from app.models.api import (
    AnalystOption,
    CompanyOption,
    CoverageFacets,
    CoverageList,
    CoverageListRow,
    KeyFact,
    NewerReport,
    RatingCount,
    RatingOption,
    ReportDetail,
    ReportFacets,
    ReportList,
    ReportListItem,
    ReportSummary,
    User,
)
from app.models.base import ResearchArea, Role
from app.models.input import Company, CoverageRow, Rating, UserList
from app.models.loading import CatalogDocument, FirstPages, ReportBox
from app.policy.snapshot import Snapshot, current_lists
from app.ports import ports
from app.settings import settings
from contracts.ports import FileMissing, FileStore

ListOwner = Literal["me", "named_analyst", "firm"]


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


# --- Shared parts ------------------------------------------------------------


def company_of(company_key: str) -> Company | None:
    return index().companies.get(company_key)


def _ticker(company_key: str) -> str:
    return company_key.partition(":")[0]


def company_options(company_keys: Iterable[str]) -> list[CompanyOption]:
    """The companies of the company list, in the order of the keys. An unknown key is left out."""
    return [
        CompanyOption(company_key=key, name=company.name, ticker=company.ticker)
        for key in company_keys
        if (company := company_of(key))
    ]


def _analyst_options(analyst_keys: Iterable[str]) -> list[AnalystOption]:
    """In the order of the keys. A key that the list of analysts does not have is its own name."""
    names = {analyst.analyst_key: analyst.name for analyst in current_lists().analysts}
    return [AnalystOption(analyst_key=key, name=names.get(key, key)) for key in analyst_keys]


def _by_name(options: list[AnalystOption]) -> list[AnalystOption]:
    return sorted(options, key=lambda option: (option.name.casefold(), option.analyst_key))


def _scale() -> list[Rating]:
    return sorted(current_lists().ratings, key=lambda rating: rating.order)


def rating_name(code: str) -> str:
    return next((rating.name for rating in _scale() if rating.code == code), code)


def estimate_label(value: float, unit: str, currency: str | None) -> str:
    """An estimate as shown: `$2.45` for an amount per share, `$1,240 million` in millions."""
    if unit == "per_share":
        return money(value, currency)
    number = f"{value:,.0f}" if value == int(value) else f"{value:,.1f}"
    sign = "$" if currency == "USD" else f"{currency} " if currency else ""
    return f"{sign}{number} million"


def score_label(value: float) -> str:
    """A model score as shown: `0.62`, `-0.20`."""
    return f"{value:.2f}"


def change_label(value: float) -> str:
    """A change of a model score as shown, with its sign: `+0.05`, `-0.08`."""
    return f"{value:+.2f}"


def _is_readable(snapshot: Snapshot, role: Role, row: CatalogDocument) -> bool:
    return snapshot.is_live(row.document_id, row.version) and snapshot.may_read(
        role, row.research_area, row.doc_kind
    )


def names_restricted(
    restricted: frozenset[str], company_keys: Iterable[str], tickers: Iterable[str]
) -> bool:
    """Whether a report or a passage with these keys and tickers names a restricted company.

    By the ticker as well: a report that was loaded before its company was in the company list
    has the ticker and no company key. Two companies that share a ticker are closed together.
    """
    closed = {_ticker(key).lower() for key in restricted}
    return not (
        restricted.isdisjoint(company_keys)
        and closed.isdisjoint(ticker.lower() for ticker in tickers)
    )


def names_one_of(row: CatalogDocument, company_keys: frozenset[str]) -> bool:
    """The rule that closes a report, for the lists, for `readable_report` and for the history.

    By the title as well: a name that entered the company list after the load is in no key.
    """
    return names_restricted(
        company_keys, [*row.named_company_keys, *row.company_keys], row.tickers
    ) or not company_keys.isdisjoint(title_keys(row.title))


def listed_reports(snapshot: Snapshot, role: Role) -> list[CatalogDocument]:
    """Every report that `listReports` can list: newest first, then by identifier."""
    restricted = snapshot.restricted_keys()
    return [
        row
        for row in index().newest
        if _is_readable(snapshot, role, row) and not names_one_of(row, restricted)
    ]


def newest_report(snapshot: Snapshot, role: Role, company_key: str) -> CatalogDocument | None:
    """The first report of `listed_reports` on the company."""
    restricted = snapshot.restricted_keys()
    return next(
        (
            row
            for row in index().newest
            if company_key in row.company_keys
            and _is_readable(snapshot, role, row)
            and not names_one_of(row, restricted)
        ),
        None,
    )


def boxes_on(
    snapshot: Snapshot, role: Role, company_key: str
) -> list[tuple[CatalogDocument, ReportBox]]:
    """The first-page boxes on one company, of the live reports that the role may read, newest
    first. None for a restricted company.

    A box is a fact on its own company: it counts also when its report names another, restricted
    company and is not listed for that reason.
    """
    if snapshot.is_restricted(company_key):
        return []
    return [
        (row, box)
        for row, box in index().boxes_on.get(company_key, ())
        if _is_readable(snapshot, role, row)
    ]


def authors_with_ratings() -> set[str]:
    """The authors of the reports whose first page gives a rating of the scale of the firm."""
    boxes = index().boxes
    return {
        author
        for row in index().newest
        if (box := boxes.get((row.document_id, row.version))) and box.box.rating_code
        for author in row.author_ids
    }


# --- Coverage facts (path F) ---------------------------------------------------


def reads_equity(snapshot: Snapshot, role: Role) -> bool:
    """The coverage list is equity research. The report types of the row do not matter here."""
    row = snapshot.entitlement(role)
    return row is not None and "equity" in row.research_areas


def _upside(row: CoverageRow) -> float | None:
    if not row.price or row.price_target is None:
        return None
    return float(upside(Decimal(str(row.price_target)), Decimal(str(row.price))))


def _current_rows(rows: Iterable[CoverageRow]) -> dict[str, CoverageRow]:
    """One row for each company: the newest, when it is on the list of more than one analyst."""
    current: dict[str, CoverageRow] = {}
    for row in rows:
        held = current.get(row.company_key)
        if held is None or row.as_of > held.as_of:
            current[row.company_key] = row
    return current


class _Facts(list[Fact]):
    """Numbers the facts of one answer."""

    def add(self, type_: str, value: float | str, label: str, as_of: str, **parts: Any) -> str:
        source: dict[str, Any] = {
            "kind": "coverage_list",
            "document_id": None,
            "page": None,
            "input_fact_ids": [],
        }
        values = {
            "fact_id": f"f{len(self) + 1}",
            "type": type_,
            "company_key": None,
            "value": value,
            "unit": None,
            "currency": None,
            "period": None,
            "as_of": as_of,
            "label": label,
            **parts,
            "source": FactSource.model_validate(source | parts.get("source", {})),
        }
        self.append(Fact.model_validate(values))
        return self[-1].fact_id

    def add_row(self, row: CoverageRow, stated_in: ReportBox | None = None) -> None:
        """What the coverage list, or the box of a report, states on one company, and the upside
        that follows from it."""
        company = company_of(row.company_key)
        currency = row.currency or (company.currency if company else None)
        rating = next((one for one in _scale() if one.code == row.rating_code), None)
        on: dict[str, Any] = {"company_key": row.company_key}
        if stated_in:
            document_id, page = stated_in.document_id, stated_in.page
            on["source"] = {"kind": "report_box", "document_id": document_id, "page": page}
        amount = on | {"unit": "per_share", "currency": currency}
        self.add("rating", row.rating_code, rating_name(row.rating_code), row.as_of, **on)
        inputs = []
        if row.price_target is not None:
            label = money(row.price_target, currency)
            inputs.append(self.add("price_target", row.price_target, label, row.as_of, **amount))
        horizon = row.horizon or (rating.horizon if rating else None)
        if horizon:
            self.add("horizon", horizon, horizon, row.as_of, **on)
        if row.price is not None:
            day = row.price_as_of or row.as_of
            day = datetime.fromisoformat(day).date().isoformat()
            label = money(row.price, currency)
            inputs.append(self.add("price", row.price, label, day, **amount))
            upside = _upside(row)
            if upside is not None:
                source = {"kind": "calculation", "input_fact_ids": inputs}
                parts = on | {"unit": "percent", "source": source}
                self.add("upside", upside, f"{upside:.1f}%", day, **parts)

    def add_box(self, type_: str, report: CatalogDocument, box: ReportBox) -> None:
        """The rating or the target that a report states, with the date of the report."""
        source = {"kind": "report_box", "document_id": box.document_id, "page": box.page}
        on: dict[str, Any] = {"company_key": box.company_key, "source": source}
        code, target = box.box.rating_code, box.box.price_target
        if type_.endswith("rating"):
            if code is not None:
                self.add(type_, code, rating_name(code), report.report_date, **on)
        elif target is not None:
            currency = box.box.currency
            label = money(target, currency)
            on |= {"unit": "per_share", "currency": currency}
            self.add(type_, target, label, report.report_date, **on)


def _coverage_row(snapshot: Snapshot, role: Role, company_key: str) -> CoverageRow | None:
    if not reads_equity(snapshot, role):
        return None
    return _current_rows(current_lists().coverage).get(company_key)


def _newest_stated(
    snapshot: Snapshot, role: Role, company_key: str
) -> tuple[CoverageRow, ReportBox] | None:
    """With no coverage list: what the newest report states whose first page gives a rating of the
    scale of the firm. A box with no such rating is of an outside publisher, and not our view."""
    if current_lists().coverage or not reads_equity(snapshot, role):
        return None
    for report, stated in boxes_on(snapshot, role, company_key):
        box = stated.box
        if box.rating_code is None:
            continue
        row = CoverageRow(
            analyst_key=next(iter(report.author_ids), ""),
            company_key=company_key,
            rating_code=box.rating_code,
            price=box.price,
            price_as_of=box.price_date,
            price_target=box.price_target,
            currency=box.currency,
            horizon=box.horizon,
            industry=report.industry or "",
            as_of=report.report_date,
        )
        return row, stated
    return None


async def current_rating(snapshot: Snapshot, role: Role, company_key: str) -> FactsAnswer:
    """Rating, price target, horizon, and price and upside when the coverage row holds a price.

    And the rating that the current one replaced, from the report boxes.
    """
    return _current(snapshot, role, company_key, "previous_rating")


async def price_target(snapshot: Snapshot, role: Role, company_key: str) -> FactsAnswer:
    """The same facts as `current_rating`, and what the target replaced, from the report boxes."""
    return _current(snapshot, role, company_key, "previous_price_target")


def _current(
    snapshot: Snapshot,
    role: Role,
    company_key: str,
    replaced: Literal["previous_rating", "previous_price_target"],
) -> FactsAnswer:
    row, stated_in = _coverage_row(snapshot, role, company_key), None
    if row is None:
        newest = _newest_stated(snapshot, role, company_key)
        if newest is None:
            return FactsAnswer([])
        row, stated_in = newest
    if snapshot.is_restricted(company_key):
        return FactsAnswer([], [_ticker(company_key)])
    facts = _Facts()
    facts.add_row(row, stated_in)
    stated: float | str | None
    now: float | str | None
    for report, box in boxes_on(snapshot, role, company_key):
        if replaced == "previous_rating":
            stated, now = box.box.rating_code, row.rating_code
        else:
            stated, now = box.box.price_target, row.price_target
        if stated is not None and stated != now:
            facts.add_box(replaced, report, box)
            break
    return FactsAnswer(facts)


async def rating_history(snapshot: Snapshot, role: Role, company_key: str) -> FactsAnswer:
    """Each rating and target that a loaded report states, with the report date, oldest first."""
    if not reads_equity(snapshot, role):
        return FactsAnswer([])
    if snapshot.is_restricted(company_key):
        return FactsAnswer([], [_ticker(company_key)])
    facts = _Facts()
    for report, box in reversed(boxes_on(snapshot, role, company_key)):
        facts.add_box("rating", report, box)
        facts.add_box("price_target", report, box)
    return FactsAnswer(facts)


_ESTIMATES_SHOWN = 8


async def estimate(
    snapshot: Snapshot,
    role: Role,
    company_key: str,
    *,
    metric: str | None = None,
    year: str | None = None,
) -> FactsAnswer:
    """The rows of the estimates list on one company, in the order of the file: at most 8.

    Of one metric when `metric` is given, with the case ignored, and of the periods of one year
    when `year` is given. A row is a fact `estimate`. A fact `previous_estimate` follows it when
    the row holds another value before: with the date of that value, else with that of the row.
    """
    if not reads_equity(snapshot, role):
        return FactsAnswer([])
    if snapshot.is_restricted(company_key):
        return FactsAnswer([], [_ticker(company_key)])
    lists = current_lists()
    company = company_of(company_key)
    # Those that the user can open: the answer links to the report.
    readable = {row.document_id for row in listed_reports(snapshot, role)}
    rows = [
        row
        for row in lists.estimates
        if row.company_key == company_key
        and (not metric or row.metric.casefold() == metric.strip().casefold())
        and (not year or row.period.endswith(year))
    ]
    facts = _Facts()
    for row in rows[:_ESTIMATES_SHOWN]:
        currency = row.currency or (company.currency if company else None)
        report = row.source_document_id if row.source_document_id in readable else None
        parts: dict[str, Any] = {
            "company_key": company_key,
            "metric": row.metric,
            "period": row.period,
            "unit": row.unit,
            "currency": currency,
            "source": {"kind": "estimates_list", "document_id": report},
        }
        label = estimate_label(row.value, row.unit, currency)
        facts.add("estimate", row.value, label, row.as_of, **parts)
        before = row.previous_value
        if before is not None and before != row.value:
            label = estimate_label(before, row.unit, currency)
            facts.add("previous_estimate", before, label, row.previous_as_of or row.as_of, **parts)
    return FactsAnswer(facts)


async def model_score(snapshot: Snapshot, role: Role, company_key: str) -> FactsAnswer:
    """The score of the model scores list on one company, the score of each factor in the order
    of the row, and the change over one month and over three months, for each that the row has.

    No fact for a company with no row.
    """
    if not reads_equity(snapshot, role):
        return FactsAnswer([])
    if snapshot.is_restricted(company_key):
        return FactsAnswer([], [_ticker(company_key)])
    facts = _Facts()
    row = next(
        (one for one in current_lists().model_scores if one.company_key == company_key), None
    )
    if row is not None:
        on: dict[str, Any] = {"company_key": company_key, "source": {"kind": "model_scores"}}
        facts.add("model_score", row.score, score_label(row.score), row.as_of, **on)
        for factor in row.factors:
            label = score_label(factor.score)
            facts.add("model_factor", factor.score, label, row.as_of, metric=factor.name, **on)
        for months, change in (("1 month", row.change_1m), ("3 months", row.change_3m)):
            if change is not None:
                label = change_label(change)
                facts.add("model_change", change, label, row.as_of, period=months, **on)
    return FactsAnswer(facts)


def definitions(question: str) -> list[Fact]:
    """The entries of the glossary that the question names, in the order of the file: the term
    in `value` and the definition as stored in `label`.

    By a term or an alias, as whole words and with the case ignored. A term inside a longer term
    that also matched does not count: "price target" in "upside to the price target".
    """
    glossary = current_lists().glossary
    found = []  # the place of each match, and the number of its entry
    for number, entry in enumerate(glossary):
        for form in (entry.term, *entry.aliases):
            words = r"\s+".join(map(re.escape, form.split()))
            if words:  # an empty alias would match every question
                for match in re.finditer(rf"(?<!\w){words}(?!\w)", question, re.IGNORECASE):
                    found.append((match.start(), match.end(), number))
    named = {
        number
        for start, end, number in found
        if not any(a <= start and end <= b and b - a > end - start for a, b, _ in found)
    }
    facts = _Facts()
    for number in sorted(named):
        entry = glossary[number]
        source = {"kind": "glossary"}
        facts.add("definition", entry.term, entry.definition, entry.as_of, source=source)
    return facts


async def coverage_rows(
    snapshot: Snapshot,
    role: Role,
    user: User,
    *,
    sector: str | None = None,
    rating: str | None = None,
    analyst: str | None = None,
    mine: bool = False,
    groups: Collection[str] = (),
    ratings: Collection[str] = (),
) -> CoverageList:
    """The coverage list as `getCoverage` returns it.

    `groups` and `ratings` are the filters of a question: see `_in_groups`, and rating codes.
    """
    lists = current_lists()
    as_of = max((row.as_of for row in lists.coverage), default="")
    if not reads_equity(snapshot, role):
        nothing = CoverageFacets(sectors=[], ratings=[], analysts=[])
        return CoverageList(
            as_of=as_of,
            model_scores_as_of=None,
            rows=[],
            rating_mix=[],
            restricted_count=0,
            facets=nothing,
        )

    restricted = snapshot.restricted_keys()
    # A filter must not give away the rating or the analyst of a restricted company.
    shows_restricted = (
        rating is None
        and not ratings
        and analyst is None
        and not (mine and follows_coverage(user))
    )
    kept = await my_company_keys(snapshot, role, user) if mine else []
    listed = listed_reports(snapshot, role)
    analyst_names = {one.analyst_key: one.name for one in lists.analysts}
    scores = {one.company_key: one for one in lists.model_scores}
    scored_on: set[str] = set()
    last_on: dict[str, CatalogDocument] = {}
    for report in listed:
        for key in report.company_keys:
            last_on.setdefault(key, report)

    rows: list[CoverageListRow] = []
    names_restricted = set()
    for row in lists.coverage:
        key = row.company_key
        company = company_of(key)
        row_sector = company.sector if company else None
        if sector is not None and row_sector != sector:
            continue
        if not _in_groups(row, groups):
            continue
        if mine and follows_coverage(user) and row.analyst_key != user.analyst_key:
            continue
        if mine and key not in kept:
            continue
        shown: dict[str, Any] = dict.fromkeys(CoverageListRow.model_fields)
        shown |= {
            "company_key": key,
            "company_name": company.name if company else _ticker(key),
            "ticker": _ticker(key),
            "sector": row_sector,
            "restricted": key in restricted,
        }
        if key in restricted:
            # One row, also when the company is on the list of more than one analyst.
            if shows_restricted and key not in names_restricted:
                names_restricted.add(key)
                rows.append(CoverageListRow.model_validate(shown))
            continue
        if rating is not None and row.rating_code != rating:
            continue
        if ratings and row.rating_code not in ratings:
            continue
        if analyst is not None and row.analyst_key != analyst:
            continue
        targets = (box.box.price_target for _, box in boxes_on(snapshot, role, key))
        last = last_on.get(key)
        shown |= {
            "rating_code": row.rating_code,
            "rating_name": rating_name(row.rating_code),
            "price_target": row.price_target,
            "previous_price_target": next(
                (one for one in targets if one is not None and one != row.price_target), None
            ),
            "currency": row.currency or (company.currency if company else None),
            "last_report_at": last.published_at if last else None,
            "last_report_id": last.document_id if last else None,
            "analyst_key": row.analyst_key,
            "analyst_name": analyst_names.get(row.analyst_key),
        }
        if scored := scores.get(key):
            shown["model_score"] = scored.score
            scored_on.add(scored.as_of)
        rows.append(CoverageListRow.model_validate(shown))
    rows.sort(key=lambda row: (row.company_name.casefold(), row.ticker, row.analyst_key or ""))

    offered = [row for row in lists.coverage if row.company_key not in restricted]
    companies = [company for row in offered if (company := company_of(row.company_key))]
    codes = {row.rating_code for row in offered}
    counts = Counter(row.rating_code for row in rows if row.rating_code is not None)
    return CoverageList(
        as_of=as_of,
        model_scores_as_of=max(scored_on, default=None),
        rows=rows,
        rating_mix=[
            RatingCount(rating_code=one.code, rating_name=one.name, count=counts[one.code])
            for one in _scale()
        ],
        restricted_count=len(names_restricted),
        facets=CoverageFacets(
            sectors=_a_to_z(company.sector for company in companies),
            ratings=[
                RatingOption(rating_code=one.code, rating_name=one.name)
                for one in _scale()
                if one.code in codes
            ],
            analysts=_by_name(_analyst_options({row.analyst_key for row in offered})),
        ),
    )


def _groups(names: Iterable[str | None]) -> set[str]:
    """The names of sectors and industries. The company list has "Not classified" for none."""
    return {name for name in names if name and name.casefold() != "not classified"}


def coverage_groups(snapshot: Snapshot) -> list[str]:
    """The sectors and the industries of the coverage list, without its restricted companies."""
    restricted = snapshot.restricted_keys()
    rows = [row for row in current_lists().coverage if row.company_key not in restricted]
    companies = [company for row in rows if (company := company_of(row.company_key))]
    return _a_to_z(_groups([*(one.sector for one in companies), *(row.industry for row in rows)]))


def _in_groups(row: CoverageRow, groups: Collection[str]) -> bool:
    """Whether the sector or the industry of the row is one of the groups. Always without one."""
    company = company_of(row.company_key)
    return not groups or row.industry in groups or (company and company.sector) in groups


async def _rows_of(
    snapshot: Snapshot,
    role: Role,
    user: User,
    list_owner: ListOwner,
    analyst_key: str | None,
    groups: Collection[str],
) -> list[CoverageRow]:
    """One row for each company of the list of the user, of a named analyst or of the firm."""
    if not reads_equity(snapshot, role):
        return []
    rows: Iterable[CoverageRow] = current_lists().coverage
    if list_owner == "me" and not follows_coverage(user):
        keys = await my_company_keys(snapshot, role, user)
        rows = [row for row in rows if row.company_key in keys]
    elif list_owner != "firm":
        owner = user.analyst_key if list_owner == "me" else analyst_key
        rows = [row for row in rows if row.analyst_key == owner]
    return [row for row in _current_rows(rows).values() if _in_groups(row, groups)]


async def count_by_rating(
    snapshot: Snapshot,
    role: Role,
    user: User,
    *,
    list_owner: ListOwner,
    analyst_key: str | None = None,
    groups: Collection[str] = (),
) -> FactsAnswer:
    """One fact `count` per rating of the scale, also for 0, and one fact `total_rated`.

    No fact when the list has no row.
    """
    rows = await _rows_of(snapshot, role, user, list_owner, analyst_key, groups)
    if not rows:
        return FactsAnswer([])
    restricted = snapshot.restricted_keys()
    counts = Counter(row.rating_code for row in rows if row.company_key not in restricted)
    as_of = max(row.as_of for row in rows)
    facts = _Facts()
    for rating in _scale():
        count = counts[rating.code]
        facts.add("count", count, str(count), as_of, unit="count", rating_code=rating.code)
    total = sum(counts[rating.code] for rating in _scale() if rating.rated)
    facts.add("total_rated", total, str(total), as_of, unit="count")
    return FactsAnswer(
        facts, sorted(_ticker(row.company_key) for row in rows if row.company_key in restricted)
    )


async def highest_upside(
    snapshot: Snapshot,
    role: Role,
    user: User,
    *,
    list_owner: ListOwner,
    analyst_key: str | None = None,
    groups: Collection[str] = (),
    ratings: Collection[str] = (),
    count: int | None = 1,
    lowest: bool = False,
    over_target: bool = False,
) -> FactsAnswer:
    """The rows of the list with the highest upsides, or the lowest, in this order. Never a
    restricted company.

    `count`: how many rows, None for all. `over_target`: only rows with a price above the target.
    The answer must not name a restricted company, so `left_out` stays empty.
    """
    restricted = snapshot.restricted_keys()
    upsides = [
        (upside, row)
        for row in await _rows_of(snapshot, role, user, list_owner, analyst_key, groups)
        if row.company_key not in restricted
        and (not ratings or row.rating_code in ratings)
        and (upside := _upside(row)) is not None
        # The prices, not the upside: that is rounded, and a price just above gives 0.0%.
        and (not over_target or (row.price or 0) > (row.price_target or 0))
    ]
    facts = _Facts()
    for _, row in sorted(upsides, key=lambda pair: pair[0], reverse=not lowest)[:count]:
        facts.add_row(row)
    return FactsAnswer(facts)


# --- Reports -------------------------------------------------------------------


def _a_to_z(values: Iterable[str | None]) -> list[str]:
    """Each value once."""
    return sorted({value for value in values if value}, key=lambda value: (value.casefold(), value))


def _same(wanted: str | None, value: str | None) -> bool:
    return wanted is None or (value is not None and wanted.casefold() == value.casefold())


def _plain(text: str) -> str:
    """A title or a file name as the name filter compares it: `Q3_Results.pdf` is `q3 results`."""
    words = re.split(r"[\s_\-]+", text.casefold().removesuffix(".pdf"))
    return " ".join(word for word in words if word)


_NOT_READ = FirstPages(prompt_version="none")


def _stated(row: CatalogDocument) -> FirstPages:
    """What the first pages of the report state. Nothing for a report that no model read."""
    return row.first_pages or _NOT_READ


def _authors(rows: Sequence[CatalogDocument]) -> list[AnalystOption]:
    """The analysts of the reports, each once: those of the list, then the other printed names."""
    options = _analyst_options(dict.fromkeys(key for row in rows for key in row.author_ids))
    listed = {option.name.casefold() for option in options}
    names = dict.fromkeys(name for row in rows for name in _stated(row).analysts)
    others = [name for name in names if name.casefold() not in listed]
    return options + [AnalystOption(analyst_key=name, name=name) for name in others]


def _industries() -> dict[str, str]:
    """Company key to the industry that the coverage list gives it."""
    return {key: row.industry for key, row in _current_rows(current_lists().coverage).items()}


def _industry(row: CatalogDocument, industries: dict[str, str]) -> str | None:
    """That of the publishing record, else that of the coverage list for the first company."""
    return row.industry or next((industries.get(key) for key in row.company_keys[:1]), None)


def report_groups(rows: Iterable[CatalogDocument]) -> dict[str, set[str]]:
    """For each report the sectors and the industries that its own row and the lists give for it
    and for its companies. An empty set: nothing says what it is on."""
    industries = _industries()
    groups = {}
    for row in rows:
        names = [row.sector, row.industry]
        for key in row.company_keys:
            names.append(industries.get(key))
            if company := company_of(key):
                names.append(company.sector)
        groups[row.document_id] = _groups(names)
    return groups


def sector_names(snapshot: Snapshot, role: Role) -> list[str]:
    """The sectors and the industries that a question on the reports can name: those of the
    coverage list, for a role that reads equity, and those of the reports that the role can list.
    So none that only restricted companies have."""
    names = {*coverage_groups(snapshot)} if reads_equity(snapshot, role) else set()
    return _a_to_z(names.union(*report_groups(listed_reports(snapshot, role)).values()))


async def report_list(
    snapshot: Snapshot,
    role: Role,
    *,
    document_ids: Collection[str] | None = None,
    company: str | None = None,
    research_area: ResearchArea | None = None,
    doc_kind: str | None = None,
    report_reason: str | None = None,
    sector: str | None = None,
    industry: str | None = None,
    subject: str | None = None,
    frequency: str | None = None,
    series: str | None = None,
    region: str | None = None,
    analyst: str | None = None,
    name: str | None = None,
    published_from: date | None = None,
    published_to: date | None = None,
    page: int = 1,
    page_size: int = 25,
) -> ReportList:
    """The live reports that the role may read and that pass every filter, newest first."""
    industries = _industries()
    wanted_name = _plain(name) if name else ""

    def passes(row: CatalogDocument) -> bool:
        # The list is read several times in a turn, mostly with one filter or none: a filter
        # that the request does not hold costs no work for a row.
        if published_from or published_to:
            day = clock.from_text(row.published_at).date()
            if (published_from and day < published_from) or (published_to and day > published_to):
                return False
        return (
            (document_ids is None or row.document_id in document_ids)
            and (company is None or company in row.company_keys)
            and (research_area is None or research_area == row.research_area)
            and _same(doc_kind, row.doc_kind)
            and (report_reason is None or _same(report_reason, row.report_reason))
            and _same(sector, row.sector)
            and (industry is None or _same(industry, _industry(row, industries)))
            and _same(subject, _stated(row).subject)
            and _same(frequency, _stated(row).frequency)
            and _same(series, _stated(row).series)
            and _same(region, row.region)
            and (analyst is None or analyst in (*row.author_ids, *_stated(row).analysts))
            and (
                not wanted_name
                or wanted_name in _plain(row.title)
                or wanted_name in _plain(_stated(row).headline or "")
                or wanted_name in _plain(row.document_id)
            )
        )

    found = [row for row in listed_reports(snapshot, role) if passes(row)]
    items = []
    for row in found[(page - 1) * page_size : page * page_size]:
        companies = company_options(row.company_keys)
        names, tickers = [one.name for one in companies], [one.ticker for one in companies]
        said = _stated(row)
        if not companies:  # the company list does not have it: as the first pages print it
            names = [one for one in (said.company_name or said.ticker,) if one]
            tickers = [one for one in (said.ticker,) if one]
        items.append(
            ReportListItem(
                document_id=row.document_id,
                title=row.title,
                doc_kind=row.doc_kind,
                published_at=row.published_at,
                company_names=names,
                tickers=tickers,
                sector=row.sector,
                region=row.region,
                report_reason=row.report_reason,
                industry=_industry(row, industries),
                subject=said.subject,
                frequency=said.frequency,
                series=said.series,
                page_count=row.page_count,
                has_summary=row.summary_passage_id is not None,
            )
        )
    return ReportList(total=len(found), page=page, page_size=page_size, items=items)


async def report_facets(snapshot: Snapshot, role: Role) -> ReportFacets:
    """The filter values of the reports that `report_list` can list."""
    rows = listed_reports(snapshot, role)
    areas = {row.research_area for row in rows}
    industries = _industries()
    return ReportFacets(
        research_areas=[area for area in sorted(get_args(ResearchArea)) if area in areas],
        doc_kinds=_a_to_z(row.doc_kind for row in rows),
        report_reasons=_a_to_z(row.report_reason for row in rows),
        sectors=_a_to_z(row.sector for row in rows),
        industries=_a_to_z(_industry(row, industries) for row in rows),
        subjects=_a_to_z(_stated(row).subject for row in rows),
        frequencies=_a_to_z(_stated(row).frequency for row in rows),
        series=_a_to_z(_stated(row).series for row in rows),
        regions=_a_to_z(row.region for row in rows),
        analysts=_by_name(_authors(rows)),
    )


def readable_report(snapshot: Snapshot, role: Role, document_id: str) -> CatalogDocument:
    """The live version of one report. Raises `ReportNotFound` or `ReportRestricted`.

    A report that the role may not read is not found, also when it is restricted.
    """
    for row in index().reports.get(document_id, ()):
        if _is_readable(snapshot, role, row):
            if names_one_of(row, snapshot.restricted_keys()):
                raise ReportRestricted
            return row
    raise ReportNotFound


async def report_detail(snapshot: Snapshot, role: Role, document_id: str) -> ReportDetail:
    """One report. Raises `ReportNotFound` or `ReportRestricted`."""
    row = readable_report(snapshot, role, document_id)
    summary = await _summary(row)
    companies = company_options(row.company_keys[:1])
    said = _stated(row)
    printed = said.company_name or said.ticker
    if said.company_name and said.ticker:
        printed = f"{said.company_name} ({said.ticker})"
    return ReportDetail(
        document_id=row.document_id,
        version=row.version,
        title=row.title,
        headline=None if _plain(said.headline or "") in _plain(row.title) else said.headline,
        doc_kind=row.doc_kind,
        published_at=row.published_at,
        report_date=row.report_date,
        company=companies[0] if companies else None,
        stated_company=None if companies else printed,
        # A report that names a restricted company is not readable, so none is in this list.
        mentioned_companies=company_options(
            key for key in row.named_company_keys if key not in row.company_keys
        ),
        sector=row.sector,
        region=row.region,
        report_reason=row.report_reason,
        industry=_industry(row, _industries()),
        subject=said.subject,
        frequency=said.frequency,
        series=said.series,
        analysts=_authors([row]),
        page_count=row.page_count,
        has_summary=summary is not None,
        summary=summary,
        key_facts=_key_facts(snapshot, role, row),
        newer_report=_newer_report(snapshot, role, row),
    )


# The stored summaries that `getReport` has read. The passage file of a report version is large
# (1.5 MB for 50 pages), and a summary is a few hundred characters of it. This is not an answer
# cache (NFR-042): it keeps stored text of the report itself, as the store holds it, and no
# model output of a turn. `readable_report` screens every request before a summary is used.
# The key is the document, the version, the summary passage and the load job: the loader writes
# a passage file again only under a new version or in a new run (`_decide` and `_push` of
# app/loading/load.py). The summaries of a file store go with that store, so two stores, and
# two tests, never share one.
_SummaryKey = tuple[str, int, str, str]
_SUMMARIES: WeakKeyDictionary[FileStore, dict[_SummaryKey, ReportSummary]] = WeakKeyDictionary()
_SUMMARIES_KEPT = 256


async def _summary(row: CatalogDocument) -> ReportSummary | None:
    if row.summary_passage_id is None:
        return None
    kept = _SUMMARIES.setdefault(ports().files, {})
    key = (row.document_id, row.version, row.summary_passage_id, row.load_job_id)
    summary = kept.pop(key, None)  # and back in below, as the one used last
    if summary is None:
        summary = await _read_summary(row)
        # A missing file or passage is not kept: the next request reads again.
        if summary is None:
            return None
        if len(kept) >= _SUMMARIES_KEPT:
            del kept[next(iter(kept))]  # the one used longest ago: a dict keeps its order
    kept[key] = summary
    return summary


async def _read_summary(row: CatalogDocument) -> ReportSummary | None:
    with contextlib.suppress(FileMissing):
        path = f"{row.document_id}/v{row.version}.json"
        # Not read as a `PassageFile`: that would check every number of every vector.
        for entry in json.loads(await ports().files.get("passages", path))["passages"]:
            passage = entry["index_doc"]
            if passage["passage_id"] == row.summary_passage_id:
                own = row.has_analyst_summary
                return ReportSummary(
                    source="analyst" if own else "generated",
                    text=passage["answer_text"],
                    page_from=passage["page_from"] if own else None,
                    page_to=passage["page_to"] if own else None,
                )
    return None


def _key_facts(snapshot: Snapshot, role: Role, row: CatalogDocument) -> list[KeyFact]:
    """The values of the box, and for a value that it does not have that of the first pages."""
    box = index().boxes.get((row.document_id, row.version))
    # A box with no company key cannot be screened, and the first pages state the same values.
    if box and (box.company_key is None or snapshot.is_restricted(box.company_key)):
        return []
    said, facts = _stated(row), {}
    old, new = said.previous_price_target, said.price_target
    for name, value in (
        ("rating", said.rating),
        ("previous_rating", said.previous_rating),
        ("price_target", new and money(new, said.currency)),
        ("previous_price_target", old and money(old, said.currency)),
    ):
        if value:
            fact = {"name": name, "value": value, "page": said.facts_page or 1}
            facts[name] = KeyFact.model_validate(fact)
    if box:
        facts |= {fact.name: fact for fact in _box_facts(snapshot, role, row, box)}
    order = get_args(KeyFact.model_fields["name"].annotation)
    return sorted(facts.values(), key=lambda fact: order.index(fact.name))


def _box_facts(
    snapshot: Snapshot, role: Role, row: CatalogDocument, box: ReportBox
) -> Iterator[KeyFact]:
    values, currency = box.box, box.box.currency
    if values.rating_code is not None:
        yield KeyFact(name="rating", value=rating_name(values.rating_code), page=box.page)
    if values.price_target is not None:
        yield KeyFact(
            name="price_target", value=money(values.price_target, currency), page=box.page
        )
    published = clock.from_text(row.published_at)
    before = next(
        (
            earlier
            for report, earlier in boxes_on(snapshot, role, box.company_key or "")
            if clock.from_text(report.published_at) < published
        ),
        None,
    )
    if before is not None and before.box.price_target is not None:
        value = money(before.box.price_target, before.box.currency)
        yield KeyFact(name="previous_price_target", value=value, page=before.page)
    if values.price is not None:
        yield KeyFact(name="price", value=money(values.price, currency), page=box.page)
    if values.horizon is not None:
        yield KeyFact(name="horizon", value=values.horizon, page=box.page)


def _newer_report(snapshot: Snapshot, role: Role, row: CatalogDocument) -> NewerReport | None:
    newest = newest_report(snapshot, role, row.company_keys[0]) if row.company_keys else None
    if newest is None or clock.from_text(newest.published_at) <= clock.from_text(row.published_at):
        return None
    return NewerReport(
        document_id=newest.document_id, title=newest.title, published_at=newest.published_at
    )


# --- Companies and "my names" ----------------------------------------------------


async def company_search(
    snapshot: Snapshot, role: Role, text: str, *, with_reports: bool = False
) -> list[CompanyOption]:
    """The type-ahead: up to 10 companies. The same for every user, but for `with_reports`: only
    the companies for which `report_list` gives this role a report."""
    wanted = text.casefold()
    reported = (
        {key for row in listed_reports(snapshot, role) for key in row.company_keys}
        if with_reports
        else None
    )

    def group(company: Company) -> int | None:
        name = company.name.casefold()
        if company.ticker.casefold().startswith(wanted):
            return 0
        if any(one.casefold().startswith(wanted) for one in (name, *company.aliases)):
            return 1
        return 2 if wanted in name else None

    found = [
        (place, company.ticker, company.company_key)
        for company in current_lists().companies
        if (reported is None or company.company_key in reported)
        and (place := group(company)) is not None
    ]
    return company_options(key for _, _, key in sorted(found)[: settings.typeahead_max_results])


def user_list_path(user: User) -> str:
    """In the area `facts`. The key is that of the session, never one of a request."""
    return f"user_lists/{user.user_key}.json"


# Not an answer cache (NFR-042): keys that a user chose, and each caller screens them at every use.
# shortcut: the lists are in memory and this process is their only writer; one instance. Read the
# file again after a time limit before a second instance serves requests.
_USER_LISTS: WeakKeyDictionary[FileStore, dict[str, tuple[str, ...]]] = WeakKeyDictionary()
_USER_LISTS_KEPT = 1024


def forget_my_company_keys(user: User) -> None:
    """After a save that failed: the store is read again at the next use."""
    _USER_LISTS.setdefault(ports().files, {}).pop(user.user_key, None)


def keep_my_company_keys(user: User, company_keys: Iterable[str]) -> None:
    """Keep the list that the store holds for the user: after a read, or after the write of it."""
    kept = _USER_LISTS.setdefault(ports().files, {})
    if user.user_key not in kept and len(kept) >= _USER_LISTS_KEPT:
        del kept[next(iter(kept))]  # the oldest: a dict keeps the order of its entries
    kept[user.user_key] = tuple(company_keys)


def follows_coverage(user: User) -> bool:
    """The user is linked to an analyst who has a company on the coverage list. Every other user
    keeps the list "my names" themself, also a linked one when no coverage list is loaded."""
    return user.analyst_key is not None and any(
        row.analyst_key == user.analyst_key for row in current_lists().coverage
    )


async def my_company_keys(snapshot: Snapshot, role: Role, user: User) -> list[str]:
    """The "my names" of the user: the linked analyst's companies, or the list the user keeps."""
    if follows_coverage(user):
        rows = current_lists().coverage
        return list(
            dict.fromkeys(row.company_key for row in rows if row.analyst_key == user.analyst_key)
        )
    kept = _USER_LISTS.setdefault(ports().files, {})
    if user.user_key not in kept:
        # shortcut: uses of one user that arrive during this read each read the file as well;
        # share the read if the first seconds after a start ever show many of them.
        try:
            content = await ports().files.get("facts", user_list_path(user))
        except FileMissing:
            # Kept as the empty list: a user with no list costs one read too, not one at each use.
            company_keys: list[str] = []
        else:
            company_keys = UserList.model_validate_json(content).company_keys
        # A list that `putMyList` kept during the read is newer than the file that was read.
        if user.user_key not in kept:
            keep_my_company_keys(user, company_keys)
    return list(kept[user.user_key])
