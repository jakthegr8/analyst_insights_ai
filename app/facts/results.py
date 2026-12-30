"""The results screens: every company of a quarter, and one report. No model runs.

The loader stored what the reports state (`app/loading/results.py`). Code calculates every
difference here. Rules: docs/specs/17-results.md.
"""

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app import clock
from app.facts import lookups
from app.facts.companies import title_keys
from app.facts.index import index
from app.facts.values import money
from app.models.api import (
    ResultChangeKind,
    ResultsChange,
    ResultsComparison,
    ResultsConflict,
    ResultsDetail,
    ResultsDriver,
    ResultsFigure,
    ResultsGuidance,
    ResultsHistory,
    ResultsOneOff,
    ResultsPoint,
    ResultsQuarter,
    ResultsReason,
    ResultsReport,
    ResultsRow,
    ResultsSeason,
    ResultsSegmentRow,
    ResultsSegments,
    ResultsSource,
    ResultsWatch,
    User,
)
from app.models.base import Role
from app.models.loading import (
    CatalogDocument,
    Release,
    ReportResults,
    ResultGuidance,
    ResultMeasure,
    ResultUnit,
)
from app.policy.snapshot import Snapshot, current_lists

_SEASON = timedelta(days=90)  # the reports that decide which quarter opens first
_COST = re.compile(
    r"(?i)\b(?:costs?|aisc|expenses?|expenditures?|capex|capital (?:spend|invest)|tax)"
)
_POINTS = 5  # the quarters of a chart

# What states the results. A release is both: the filing, and what it states.
_Document = CatalogDocument | Release
_Results = ReportResults | Release
_Found = tuple[_Document, _Results]


def _exact(value: float) -> Decimal:
    return Decimal(str(value)).normalize()


def _places(values: Iterable[float | None]) -> int:
    """The decimals of the value that has most: the values of one row are written alike."""
    exponents = (_exact(v).as_tuple().exponent for v in values if v is not None)
    return max((-e for e in exponents if isinstance(e, int)), default=0)


def _text(value: float | Decimal, unit: ResultUnit, currency: str | None, places: int) -> str:
    """The value as shown. The scale of an amount, such as `$M`, is in the name of the row."""
    size = abs(Decimal(str(value)))
    sign = "-" if value < 0 else ""
    if unit == "per_share":
        places = max(places, 2)
        code = money(0, currency).removesuffix("0.00")
        return f"{sign}{code}{size:,.{places}f}"
    return f"{sign}{size:,.{max(places, 0)}f}{'%' if unit == 'percent' else ''}"


def _name(name: str, unit_label: str | None) -> str:
    return f"{name}, {unit_label}" if unit_label and unit_label not in name else name


def _rounded(value: Decimal, places: int = 1) -> Decimal:
    return value.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP)


def _percent(value: float, base: float) -> Decimal | None:
    """None when a base of 0 or a loss makes a percentage say nothing."""
    if base <= 0 or value < 0:
        return None
    return _rounded((_exact(value) / _exact(base) - 1) * 100)


def _compared(
    value: float,
    base: float | None,
    unit: ResultUnit,
    currency: str | None,
    places: int,
    lower_is_better: bool,
    *,
    as_money: bool = False,
) -> ResultsComparison | None:
    if base is None:
        return None
    gap = _exact(value) - _exact(base)
    percent = None if unit == "percent" or as_money else _percent(value, base)
    if percent is not None:
        difference = f"{abs(percent)}%"
    elif unit == "percent":
        size = f"{abs(gap):,.{places}f}"
        difference = f"{size} {'point' if size == '1' else 'points'}"
    else:
        difference = _text(abs(gap), unit, currency, places)
    direction: Literal["above", "below", "level"] = (
        "level" if gap == 0 else "above" if gap > 0 else "below"
    )
    return ResultsComparison(
        text=_text(base, unit, currency, places),
        difference=difference,
        direction=direction,
        good=None if gap == 0 else (gap > 0) != lower_is_better,
    )


def _figure(one: ResultMeasure, currency: str | None, source: int | None) -> ResultsFigure:
    places = _places((one.actual, one.estimate, one.consensus, one.year_ago))

    def against(base: float | None, *, as_money: bool = False) -> ResultsComparison | None:
        return _compared(
            one.actual, base, one.unit, currency, places, one.lower_is_better, as_money=as_money
        )

    cents = one.unit == "per_share"  # a beat of an EPS is said in money
    return ResultsFigure(
        name=_name(one.name, one.unit_label),
        actual=_text(one.actual, one.unit, currency, places),
        source=source,
        estimate=against(one.estimate, as_money=cents),
        consensus=against(one.consensus, as_money=cents),
        year_ago=against(one.year_ago),
    )


def _conflict(one: ResultMeasure) -> tuple[str, str] | None:
    """The growth that the text states and that of the figures, when rounding cannot explain
    the gap."""
    if one.stated_growth is None or one.year_ago is None or one.unit == "percent":
        return None
    calculated = _percent(one.actual, one.year_ago)
    if calculated is None:
        return None
    stated = _exact(one.stated_growth)
    # An EPS of 0.9 beside 0.85 is 0.90. An amount of $0.7 billion beside $1.24 billion is rounded.
    pair = [one.actual, one.year_ago]
    alike = one.unit == "per_share"
    half_now, half_base = (
        Decimal("0.5").scaleb(-_places(pair if alike else [value])) for value in pair
    )
    now, base = _exact(one.actual), _exact(one.year_ago)
    if base <= half_base:
        return None
    low = ((now - half_now) / (base + half_base) - 1) * 100
    high = ((now + half_now) / (base - half_base) - 1) * 100
    slack = Decimal("0.5").scaleb(-_places([one.stated_growth]))
    if low - slack <= stated <= high + slack:
        return None
    return f"{stated:f}%", f"{calculated}%"


def _label(year: int, quarter: int) -> str:
    return f"Q{quarter} {year}"


def _value(found: _Results) -> str:
    return f"{found.fiscal_year}-Q{found.quarter}"


def _found(snapshot: Snapshot, role: Role) -> tuple[list[_Found], int]:
    """The results of each report that the user may open, newest first, then those of each release.
    And the number of the quarterly reports without."""
    held = {(row.document_id, row.version): row for row in current_lists().results if row.measures}
    found, without = list[_Found](), 0
    for report in lookups.listed_reports(snapshot, role):
        if (results := held.get((report.document_id, report.version))) is not None:
            found.append((report, results))
        elif report.is_quarterly:
            without += 1
    if lookups.reads_equity(snapshot, role):
        restricted = snapshot.restricted_keys()
        found += [
            (row, row)
            for row in sorted(current_lists().releases, key=lambda one: one.published_at)[::-1]
            if row.measures and not _names_restricted(row, restricted)
        ]
    return found, without


def _names_restricted(row: Release, restricted: frozenset[str]) -> bool:
    """The rule of a report: the company, a company that the text names, or the ticker."""
    keys = [*([row.company_key] if row.company_key else []), *row.named_company_keys]
    tickers = [row.ticker] if row.ticker else []
    return lookups.names_restricted(
        restricted, [*keys, *title_keys(f"{row.company_name}\n{row.title}")], tickers
    )


def _company(report: _Document) -> tuple[str | None, str, str | None]:
    """The key, the name and the ticker. A company outside the company list has no key."""
    key = report.company_key if isinstance(report, Release) else next(iter(report.company_keys), "")
    if options := lookups.company_options([key or ""]):
        return options[0].company_key, options[0].name, options[0].ticker
    if isinstance(report, Release):
        return None, report.company_name, report.ticker
    said = report.first_pages
    if said and (name := said.company_name or said.ticker):
        return None, name, said.ticker
    return None, report.title, None


def _changed(before: float | None, now: float) -> ResultChangeKind | None:
    if before is None:
        return None
    return "held" if before == now else "raised" if now > before else "lowered"


def _guided(one: ResultGuidance) -> ResultChangeKind | None:
    """What the two ranges show, or else what the report says."""
    if one.previous_low is None or one.previous_high is None:
        return one.change
    return _changed(one.previous_low + one.previous_high, one.low + one.high)


def _guidance_of(
    found: _Results,
) -> Literal["raised", "lowered", "mixed", "held", "given"] | None:
    # Lower costs are no cut of guidance, and higher costs are no raise.
    kinds = {
        "given" if _COST.search(one.name) and _guided(one) != "held" else _guided(one)
        for one in found.guidance
    }
    if {"raised", "lowered"} <= kinds:
        return "mixed"
    if "raised" in kinds:
        return "raised"
    if "lowered" in kinds:
        return "lowered"
    if "held" in kinds:
        return "held"
    return "given" if kinds else None


class _Stated:
    """The rating and the price target of a report, each before and now, with their places."""

    def __init__(self, snapshot: Snapshot, role: Role, report: CatalogDocument) -> None:
        box = index().boxes.get((report.document_id, report.version))
        if box and (box.company_key is None or snapshot.is_restricted(box.company_key)):
            box = None
        said = report.first_pages
        page = (said.facts_page if said else None) or 1
        here = (report, box.page if box else page)
        self.rating = self.rating_before = self.target_text = self.before_text = None
        self.target = self.before = None
        self.currency = (box.box.currency if box else None) or (said.currency if said else None)
        self.place = here
        self.place_before: tuple[CatalogDocument, int] | None = None
        if box and box.box.rating_code:
            self.rating = lookups.rating_name(box.box.rating_code)
        elif said:
            self.rating = said.rating
        self.target = (box.box.price_target if box else None) or (
            said.price_target if said else None
        )
        if said and (said.previous_rating or said.previous_price_target):
            self.rating_before, self.before = said.previous_rating, said.previous_price_target
            self.place_before = (report, page)
        elif box:
            published = clock.from_text(report.published_at)
            for row, earlier in lookups.boxes_on(snapshot, role, box.company_key or ""):
                if clock.from_text(row.published_at) < published:
                    code, same = earlier.box.rating_code, earlier.box.currency == self.currency
                    self.rating_before = lookups.rating_name(code) if code else None
                    self.before = earlier.box.price_target if same else None
                    self.place_before = (row, earlier.page)
                    break
        if self.target is not None:
            self.target_text = money(self.target, self.currency)
        if self.before is not None:
            self.before_text = money(self.before, self.currency)
        self.target_change = _changed(self.before, self.target) if self.target else None


async def season(
    snapshot: Snapshot, role: Role, user: User, *, quarter: str | None, mine: bool
) -> ResultsSeason:
    """The companies with a report on the quarter. With `mine`, each of "my names"."""
    found, not_read = _found(snapshot, role)
    quarters = sorted({(r.fiscal_year or 0, r.quarter or 0) for _, r in found}, reverse=True)
    if quarter is None and found:
        # A company whose year ends early is a quarter or two ahead of all others, so the first
        # quarter shown is the one that most of the newest reports are on.
        newest = max(clock.from_text(report.published_at) for report, _ in found)
        recent = Counter(
            _value(results)
            for report, results in found
            if newest - clock.from_text(report.published_at) <= _SEASON
        )
        quarter = max(recent, key=lambda value: (recent[value], value))
    keys = await lookups.my_company_keys(snapshot, role, user) if mine else []
    rows: dict[str, ResultsRow] = {}
    for report, results in found:
        key, name, ticker = _company(report)
        if _value(results) != quarter or (mine and key not in keys):
            continue
        # Newest first and reports first: a release counts where no report is on the quarter.
        rows.setdefault(key or name, _row(snapshot, role, report, results, (key, name, ticker)))
    restricted = snapshot.restricted_keys()
    open_keys = [key for key in keys if key not in restricted]
    if lookups.reads_equity(snapshot, role):
        for option in lookups.company_options(open_keys):
            company = lookups.company_of(option.company_key)
            rows.setdefault(
                option.company_key,
                ResultsRow(
                    company_key=option.company_key,
                    company_name=option.name,
                    ticker=option.ticker,
                    sector=company.sector if company else None,
                    document_id=None,
                    published_at=None,
                    release=False,
                    eps=None,
                    eps_gap_percent=None,
                    revenue=None,
                    guidance=None,
                    price_target=None,
                    previous_price_target=None,
                    target_change=None,
                    reasons=[],
                    disagrees=False,
                ),
            )
    return ResultsSeason(
        quarters=[ResultsQuarter(value=f"{y}-Q{q}", label=_label(y, q)) for y, q in quarters],
        quarter=quarter,
        rows=sorted(rows.values(), key=lambda row: row.company_name.casefold()),
        not_read=not_read,
        restricted=[
            option.ticker
            for option in lookups.company_options(key for key in keys if key in restricted)
        ],
    )


def _row(
    snapshot: Snapshot,
    role: Role,
    report: _Document,
    results: _Results,
    company: tuple[str | None, str, str | None],
) -> ResultsRow:
    of_kind = {one.kind: one for one in results.measures if one.kind != "other"}
    eps, revenue = of_kind.get("eps"), of_kind.get("revenue")
    gap = None
    if eps and eps.estimate:
        gap = float(
            _rounded((_exact(eps.actual) / _exact(eps.estimate) - 1) * 100)
            * (1 if eps.estimate > 0 else -1)
        )
    if isinstance(report, Release):  # it has no rating and no price target
        listed = lookups.company_of(company[0] or "")
        stated, sector = None, listed.sector if listed else None
    else:
        stated, sector = _Stated(snapshot, role, report), report.sector
    return ResultsRow(
        company_key=company[0],
        company_name=company[1],
        ticker=company[2],
        sector=sector,
        document_id=report.document_id,
        published_at=report.published_at,
        release=stated is None,
        eps=_figure(eps, results.currency, None) if eps else None,
        eps_gap_percent=gap,
        revenue=_figure(revenue, results.currency, None) if revenue else None,
        guidance=_guidance_of(results),
        price_target=stated.target_text if stated else None,
        previous_price_target=stated.before_text if stated else None,
        target_change=stated.target_change if stated else None,
        reasons=[
            ResultsDriver(driver=one.driver, effect=one.effect, text=one.text)
            for one in results.reasons
        ],
        disagrees=any(_conflict(one) for one in results.measures),
    )


class _Sources:
    """The numbered places of one screen, in the order of their first use."""

    def __init__(self) -> None:
        self.items: list[ResultsSource] = []

    def no(self, report: _Document, page: int, quote: str | None = None) -> int:
        for item in self.items:
            if (item.document_id, item.page, item.quote) == (report.document_id, page, quote):
                return item.no
        self.items.append(
            ResultsSource(
                no=len(self.items) + 1,
                document_id=report.document_id,
                title=report.title,
                published_at=report.published_at,
                page=page,
                quote=quote,
                url=report.url if isinstance(report, Release) else None,
            )
        )
        return len(self.items)


def detail(snapshot: Snapshot, role: Role, document_id: str) -> ResultsDetail:
    """The results of one report or release. Raises `ReportNotFound` or `ReportRestricted`."""
    report: _Document
    release = next((r for r in current_lists().releases if r.document_id == document_id), None)
    if release is None:
        report = lookups.readable_report(snapshot, role, document_id)
    elif not lookups.reads_equity(snapshot, role):
        raise lookups.ReportNotFound
    elif _names_restricted(release, snapshot.restricted_keys()):
        raise lookups.ReportRestricted
    else:
        report = release
    found, _ = _found(snapshot, role)
    results = next((r for row, r in found if row.document_id == document_id), None)
    if results is None:
        raise lookups.ReportNotFound
    sources = _Sources()
    key, name, ticker = _company(report)
    currency = results.currency
    reasons = [
        ResultsReason(
            text=one.text,
            effect=one.effect,
            management=one.view == "management",
            source=sources.no(report, one.page, one.quote),
        )
        for one in results.reasons
    ]
    stated = None if isinstance(report, Release) else _Stated(snapshot, role, report)
    changes = _changes(stated, results, report, sources)
    figures = [_figure(one, currency, sources.no(report, one.page)) for one in results.measures]
    return ResultsDetail(
        document_id=report.document_id,
        title=report.title,
        published_at=report.published_at,
        url=release.url if release else None,
        release_id=None
        if release
        else next(
            (
                row.document_id
                for row, stated_there in found
                if isinstance(row, Release)
                and _company(row)[:2] == (key, name)
                and _value(stated_there) == _value(results)
            ),
            None,
        ),
        company_name=name,
        ticker=ticker,
        quarter=_value(results),
        quarter_label=_label(results.fiscal_year or 0, results.quarter or 0),
        reports=_reports(found, (key, name), document_id),
        summary=_summary(figures),
        figures=figures,
        reasons=reasons,
        changes=changes,
        one_offs=[
            ResultsOneOff(
                text=one.text,
                without=_without(results, one.eps_effect),
                source=sources.no(report, one.page, one.quote),
            )
            for one in results.one_offs
        ],
        conflicts=[
            ResultsConflict(
                text=f"{one.name}: the text gives a change of {gap[0]} on the year, and the "
                f"figures give {gap[1]}.",
                source=sources.no(report, one.page),
            )
            for one in results.measures
            if (gap := _conflict(one))
        ],
        segments=_segments(results, report, sources),
        watch=[
            ResultsWatch(
                text=one.text, kind=one.kind, source=sources.no(report, one.page, one.quote)
            )
            for one in results.watch
        ],
        general_risks=[one.text for one in results.general_risks],
        guidance=_against_guidance(results, report, sources),
        history=_history(results, report, sources),
        sources=sources.items,
    )


def _reports(
    found: Sequence[_Found], company: tuple[str | None, str], shown: str
) -> list[ResultsReport]:
    """One report or release for each quarter of the company, the newest quarter first. The one
    that is shown stands for its quarter."""
    kept: dict[tuple[int, int], ResultsReport] = {}
    for report, results in found:
        if _company(report)[:2] == company:
            at = (results.fiscal_year or 0, results.quarter or 0)
            one = ResultsReport(document_id=report.document_id, label=_label(*at))
            if report.document_id == shown:
                kept[at] = one
            kept.setdefault(at, one)
    return [kept[at] for at in sorted(kept, reverse=True)]


def _summary(figures: Sequence[ResultsFigure]) -> str:
    """The first three figures against our estimate, or against last year when there is none."""
    for title, field in (("our estimate", "estimate"), ("last year", "year_ago")):
        parts = []
        for one in figures:
            against: ResultsComparison | None = getattr(one, field)
            if against:
                name = one.name.split(",")[0]
                level = against.direction == "level"
                gap = "level" if level else f"{against.difference} {against.direction}"
                parts.append(f"{name} {gap}")
        if parts:
            return f"Against {title}: {', '.join(parts[:3])}."
    return ""


def _without(results: _Results, effect: float | None) -> str | None:
    eps = next((one for one in results.measures if one.kind == "eps"), None)
    if eps is None or not effect:
        return None
    left = float(_exact(eps.actual) - _exact(effect))
    places = _places((eps.actual, eps.estimate, effect))
    text = f"Without it, {eps.name} was {_text(left, eps.unit, results.currency, places)}"
    against = _compared(
        left, eps.estimate, eps.unit, results.currency, places, False, as_money=True
    )
    if against is None:
        return f"{text}."
    if against.direction == "level":
        return f"{text}, level with our estimate."
    return f"{text}: {against.difference} {against.direction} our estimate."


def _changes(
    stated: _Stated | None, results: _Results, report: _Document, sources: _Sources
) -> list[ResultsChange]:
    changes = []
    if stated and stated.rating:
        before = stated.rating_before
        same = before is not None and before.casefold() == stated.rating.casefold()
        changes.append(
            (
                "Rating",
                before,
                stated.rating,
                None if before is None else "held" if same else "changed",
            )
        )
    if stated and stated.target_text:
        changes.append(
            ("Price target", stated.before_text, stated.target_text, stated.target_change)
        )
    rows = [
        ResultsChange(
            name=name,
            before=before,
            now=now,
            change=change,
            sources=sorted(
                {
                    sources.no(*stated.place),
                    *([sources.no(*stated.place_before)] if before and stated.place_before else []),
                }
            ),
        )
        for name, before, now, change in changes
        if stated
    ]
    for one in results.estimate_changes:
        places = _places((one.before, one.now))
        rows.append(
            ResultsChange(
                name=f"Our estimate: {_name(one.name, one.unit_label)}, {one.period}",
                before=_text(one.before, one.unit, results.currency, places),
                now=_text(one.now, one.unit, results.currency, places),
                change=_changed(one.before, one.now),
                sources=[sources.no(report, one.page)],
            )
        )
    for guide in results.guidance:
        rows.append(
            ResultsChange(
                name=f"Guidance: {_name(guide.name, guide.unit_label)}, {guide.period}",
                before=_range(guide, results.currency, before=True),
                now=_range(guide, results.currency) or "",
                change=_guided(guide),
                sources=[sources.no(report, guide.page)],
            )
        )
    return rows


def _range(one: ResultGuidance, currency: str | None, *, before: bool = False) -> str | None:
    low, high = (one.previous_low, one.previous_high) if before else (one.low, one.high)
    if low is None or high is None:
        return None
    places = _places((one.low, one.high, one.previous_low, one.previous_high))
    first, last = (_text(value, one.unit, currency, places) for value in (low, high))
    return first if low == high else f"{first} to {last}"


def _segments(results: _Results, report: _Document, sources: _Sources) -> ResultsSegments | None:
    said = results.segments
    if said is None:
        return None
    places = _places(v for one in said.rows for v in (one.actual, one.year_ago))
    now = sum((_exact(one.actual) for one in said.rows), Decimal(0))
    before = [_exact(one.year_ago) for one in said.rows if one.year_ago is not None]
    growth = now - sum(before, Decimal(0))
    # The part of the growth is only right when the rows are the whole company.
    whole = any(
        one.unit == said.unit and abs(now - _exact(one.actual)) <= abs(_exact(one.actual)) / 100
        for one in results.measures
    )
    shares = whole and said.unit != "percent" and len(before) == len(said.rows) and growth > 0

    def share(actual: float, year_ago: float | None) -> str | None:
        if not shares or year_ago is None:
            return None
        return f"{_rounded((_exact(actual) - _exact(year_ago)) / growth * 100, 0)}%"

    return ResultsSegments(
        title=said.title,
        measure=_name(said.measure, said.unit_label),
        rows=[
            ResultsSegmentRow(
                name=one.name,
                actual=_text(one.actual, said.unit, results.currency, places),
                year_ago=_compared(
                    one.actual, one.year_ago, said.unit, results.currency, places, False
                ),
                share=share(one.actual, one.year_ago),
            )
            for one in said.rows
        ],
        source=sources.no(report, said.page),
    )


def _against_guidance(
    results: _Results, report: _Document, sources: _Sources
) -> list[ResultsGuidance]:
    rows = []
    for one in results.guidance:
        if one.our_estimate is None or one.estimate_page is None:
            continue
        places = _places((one.low, one.high, one.our_estimate))
        end = one.high if one.our_estimate > one.high else one.low
        point = one.low == one.high
        if one.low <= one.our_estimate <= one.high:
            position = "Level with guidance" if point else "Within the range"
        else:
            gap = _compared(one.our_estimate, end, one.unit, results.currency, places, False)
            assert gap is not None
            place = "" if point else (" the range")
            position = f"{gap.difference} {gap.direction}{place}"
        rows.append(
            ResultsGuidance(
                name=f"{_name(one.name, one.unit_label)}, {one.period}",
                estimate=_text(one.our_estimate, one.unit, results.currency, places),
                guidance=_range(one, results.currency) or "",
                position=position,
                sources=sorted(
                    {sources.no(report, one.page), sources.no(report, one.estimate_page)}
                ),
            )
        )
    return rows


def _history(results: _Results, report: _Document, sources: _Sources) -> list[ResultsHistory]:
    """The actual figures by quarter, of the first four measures with three quarters or more."""
    rows: list[ResultsHistory] = []
    year, quarter = results.fiscal_year or 0, results.quarter or 0
    for one in results.measures:
        values = {(past.fiscal_year, past.quarter): past.value for past in one.earlier}
        if one.year_ago is not None:
            values.setdefault((year - 1, quarter), one.year_ago)
        values[year, quarter] = one.actual
        # Two quarters with a gap between them would look like neighbours on the chart.
        run: list[tuple[int, int]] = []
        at = (year, quarter)
        while at in values and len(run) < _POINTS:
            run.append(at)
            at = (at[0], at[1] - 1) if at[1] > 1 else (at[0] - 1, 4)
        if len(run) < 3 or len(rows) == 4:
            continue
        run.reverse()
        places = _places(values[at] for at in run)
        rows.append(
            ResultsHistory(
                name=_name(one.name, one.unit_label),
                points=[
                    ResultsPoint(
                        quarter=_label(*at),
                        value=values[at],
                        text=_text(values[at], one.unit, results.currency, places),
                    )
                    for at in run
                ],
                source=sources.no(report, one.earlier_page or one.page),
            )
        )
    return rows
