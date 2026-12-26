"""The rows in force, by their keys: a lookup does not read a whole list for one row.

The rows are not screened, as those of `current_lists`. The caller screens each one.
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app import clock
from app.models.input import Company
from app.models.loading import CatalogDocument, ReportBox
from app.policy.lists import Lists
from app.policy.snapshot import current_lists

_Version = tuple[str, int]  # the identifier and the version of a report


@dataclass(frozen=True)
class Index:
    companies: Mapping[str, Company]
    newest: Sequence[CatalogDocument]  # every row of the catalogue, as `newest_first` orders them
    reports: Mapping[str, Sequence[CatalogDocument]]  # by identifier, in the catalogue order
    boxes: Mapping[_Version, ReportBox]
    # By company: its first-page boxes, each with its report, newest first.
    boxes_on: Mapping[str, Sequence[tuple[CatalogDocument, ReportBox]]]


_built: tuple[Lists, Index] | None = None


def newest_first(rows: Sequence[CatalogDocument]) -> list[CatalogDocument]:
    ordered = sorted(rows, key=lambda row: row.document_id)
    return sorted(ordered, key=lambda row: clock.from_text(row.published_at), reverse=True)


def index() -> Index:
    """Built again when a list that it holds was read again."""
    global _built
    lists = current_lists()
    if _built is not None:
        before, held = _built
        if (
            before.companies is lists.companies
            and before.catalogue is lists.catalogue
            and before.report_boxes is lists.report_boxes
        ):
            return held
    held = _build(lists)
    _built = (lists, held)
    return held


def _build(lists: Lists) -> Index:
    companies: dict[str, Company] = {}
    for company in lists.companies:
        companies.setdefault(company.company_key, company)

    reports: dict[str, list[CatalogDocument]] = defaultdict(list)
    for row in lists.catalogue:
        reports[row.document_id].append(row)

    boxes: dict[_Version, ReportBox] = {}
    of_version: dict[_Version, dict[str, ReportBox]] = defaultdict(dict)
    for box in lists.report_boxes:
        version = (box.document_id, box.version)
        boxes.setdefault(version, box)
        if box.company_key is not None:
            of_version[version][box.company_key] = box

    newest = newest_first(lists.catalogue)
    boxes_on: dict[str, list[tuple[CatalogDocument, ReportBox]]] = defaultdict(list)
    for row in newest:
        for key, box in of_version.get((row.document_id, row.version), {}).items():
            boxes_on[key].append((row, box))
    return Index(companies, newest, dict(reports), boxes, dict(boxes_on))
