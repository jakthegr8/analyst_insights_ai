"""The brief on "my names". Rules: docs/specs/11-lookups.md."""

from collections.abc import Iterator
from contextlib import suppress
from datetime import date

from app.facts import lookups
from app.facts.companies import find_companies
from app.models.api import Brief, BriefItem, User
from app.models.base import Role
from app.models.input import Company
from app.models.loading import BoxReading, CatalogDocument
from app.policy.snapshot import Snapshot, current_lists

_SHOWN = 8


def _day(text: str) -> str:
    """`2025-09-26` as `26 Sep 2025`, as `day` of app/answer/templates.py writes it.

    Written again here: app/answer imports app/facts, and not the other way.
    """
    moment = date.fromisoformat(text)
    return f"{moment.day} {moment:%b} {moment.year}"


def _rating(box: BoxReading) -> str | None:
    return None if box.rating_code is None else lookups._rating_name(box.rating_code)


def _target(box: BoxReading) -> str | None:
    return None if box.price_target is None else lookups._money(box.price_target, box.currency)


def _names_restricted(snapshot: Snapshot, text: str) -> bool:
    """As a starter question is screened: by the strong mentions of the matching rule."""
    return any(
        snapshot.is_restricted(key)
        for mention in find_companies(text)
        if mention.strength == "strong"
        for key in mention.company_keys
    )


def _openable(snapshot: Snapshot, role: Role, document_id: str | None) -> str | None:
    """The report when `getReport` gives it to the user, else None: the screen links to it."""
    if document_id is not None:
        with suppress(lookups.ReportNotFound, lookups.ReportRestricted):
            return lookups.readable_report(snapshot, role, document_id).document_id
    return None


def _items(
    snapshot: Snapshot, role: Role, company: Company, listed: list[CatalogDocument]
) -> Iterator[BriefItem]:
    """The items on one company, in the order of the table."""
    key, name = company.company_key, company.name

    def item(kind: str, text: str, as_of: str, document_id: str | None, question: str) -> BriefItem:
        return BriefItem.model_validate(
            {
                "kind": kind,
                "company_key": key,
                "company_name": name,
                "ticker": company.ticker,
                "text": f"{name}: {text}",
                "as_of": as_of,
                "document_id": document_id,
                "question": question,
            }
        )

    report = next((row for row in listed if key in row.company_keys), None)
    if report is not None:
        yield item(
            "new_report",
            f'new report "{report.title}", of {_day(report.report_date)}.',
            report.report_date,
            report.document_id,
            # A name such as "Sample Rail Co." ends the sentence with its own full stop.
            f"Summarise the new report on {name.removesuffix('.')}.",
        )

    boxes = lookups._boxes(snapshot, role, key)  # newest first
    for kind, words, label in (
        ("rating_change", "rating", _rating),
        ("target_change", "price target", _target),
    ):
        if not boxes:
            break
        report, new = boxes[0][0], label(boxes[0][1].box)
        # The box before it that states a value. By the labels: never "from $38.00 to $38.00".
        old = next((text for _, box in boxes[1:] if (text := label(box.box)) is not None), None)
        if new is not None and old is not None and new != old:
            yield item(
                kind,
                f"the {words} changed from {old} to {new}, "
                f"as the report of {_day(report.report_date)} states.",
                report.report_date,
                _openable(snapshot, role, report.document_id),
                f"Why did the {words} on {name} change?",
            )

    for row in current_lists().estimates:
        if row.company_key != key or row.previous_value is None:
            continue
        if row.previous_value == row.value:
            continue
        currency = row.currency or company.currency
        old = lookups.estimate_label(row.previous_value, row.unit, currency)
        new = lookups.estimate_label(row.value, row.unit, currency)
        yield item(
            "estimate_change",
            f"the {row.metric} estimate for {row.period} changed from {old} to {new}, "
            f"as of {_day(row.as_of)}.",
            row.as_of,
            _openable(snapshot, role, row.source_document_id),
            f"What is the {row.metric} estimate for {name} for {row.period}?",
        )

    for score in current_lists().model_scores:
        if score.company_key == key and score.change_1m:
            way = "up" if score.change_1m > 0 else "down"
            change = lookups.change_label(score.change_1m)[1:]  # without its sign
            yield item(
                "score_change",
                f"the model score is {lookups.score_label(score.score)}, {way} {change} "
                f"over one month, as of {_day(score.as_of)}.",
                score.as_of,
                None,
                f"What is the model score of {name}?",
            )


async def brief(snapshot: Snapshot, user: User) -> Brief:
    """The newest change on each company of `getMyList`: at most 8 items, the newest first."""
    keys = await lookups.my_company_keys(snapshot, user.role, user)
    companies = [company for key in keys if (company := lookups._company(key))]
    items: list[BriefItem] = []
    restricted: list[str] = []
    if lookups._reads_equity(snapshot, user.role):
        listed = lookups._listed(snapshot, user.role)
        for company in companies:
            if snapshot.is_restricted(company.company_key):
                restricted.append(company.ticker)
                continue
            items += [
                one
                for one in _items(snapshot, user.role, company, listed)
                if not _names_restricted(snapshot, one.text)
            ]
    # Two sorts that keep the order of equal items: the date, then the name, then the table.
    items.sort(key=lambda one: (one.company_name.casefold(), one.company_key))
    items.sort(key=lambda one: one.as_of, reverse=True)
    return Brief(has_names=bool(companies), items=items[:_SHOWN], restricted=restricted)
