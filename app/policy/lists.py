"""The list files: where each one is, and the rules that it must pass.

A file is valid as a whole or not at all. The application (`app/policy/snapshot.py`)
and the tool `app.cli.check_lists` use the same code. A failure names a line and
a rule, and never the content of a row. Rules: docs/specs/01-input.md.
"""

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from pydantic import ValidationError

from app.models.base import Model
from app.models.input import (
    Analyst,
    Company,
    CoverageRow,
    EntitlementRow,
    EstimateRow,
    GlossaryTerm,
    ModelScoreRow,
    PublishingRecord,
    Rating,
    RestrictedRow,
    StarterTemplate,
)
from app.models.loading import CatalogDocument, Release, ReportBox, ReportResults
from contracts.ports import Area


@dataclass(frozen=True)
class ListFile:
    area: Area
    path: str
    row: type[Model]
    # The patterns of the schemas let 30 February pass. These fields must be a real date.
    dates: tuple[str, ...] = ()
    unique: str | None = None  # two rows with the same value make the file invalid
    needs_a_row: bool = False  # an empty file is a fault, and not an empty list

    @property
    def name(self) -> str:
        return f"{self.area}/{self.path}"


@dataclass(frozen=True)
class Lists:
    """The rows in force. A list that was never read is empty."""

    companies: tuple[Company, ...] = ()
    analysts: tuple[Analyst, ...] = ()
    coverage: tuple[CoverageRow, ...] = ()
    restricted: tuple[RestrictedRow, ...] = ()
    entitlements: tuple[EntitlementRow, ...] = ()
    ratings: tuple[Rating, ...] = ()
    templates: tuple[StarterTemplate, ...] = ()
    estimates: tuple[EstimateRow, ...] = ()
    model_scores: tuple[ModelScoreRow, ...] = ()
    glossary: tuple[GlossaryTerm, ...] = ()
    publishing: tuple[PublishingRecord, ...] = ()
    catalogue: tuple[CatalogDocument, ...] = ()
    report_boxes: tuple[ReportBox, ...] = ()
    results: tuple[ReportResults, ...] = ()
    releases: tuple[Release, ...] = ()


# By the field of `Lists`. An engineer puts these in place, and a policy event names them.
LIST_FILES: dict[str, ListFile] = {
    "companies": ListFile("facts", "companies.jsonl", Company),
    "analysts": ListFile("facts", "analysts.jsonl", Analyst),
    "coverage": ListFile("facts", "coverage.jsonl", CoverageRow, dates=("as_of", "price_as_of")),
    "restricted": ListFile(
        "facts",
        "restricted.jsonl",
        RestrictedRow,
        dates=("effective_from", "effective_to"),
        needs_a_row=True,
    ),
    "entitlements": ListFile("facts", "entitlements.jsonl", EntitlementRow, unique="role"),
    "ratings": ListFile("facts", "ref/rating_scale.json", Rating),
    "templates": ListFile("facts", "ref/templates.json", StarterTemplate),
    # These three may be missing: the list is then empty, and a question on it gets a decline.
    "estimates": ListFile(
        "facts", "estimates.jsonl", EstimateRow, dates=("as_of", "previous_as_of")
    ),
    "model_scores": ListFile(
        "facts", "model_scores.jsonl", ModelScoreRow, dates=("as_of",), unique="company_key"
    ),
    "glossary": ListFile(
        "facts", "ref/glossary.json", GlossaryTerm, dates=("as_of",), unique="term"
    ),
    "publishing": ListFile(
        "raw", "metadata/publishing.jsonl", PublishingRecord, dates=("published_at",)
    ),
}
# The loader and the release tool write these. They are read in the same way, and no policy event
# names them.
LOADER_FILES: dict[str, ListFile] = {
    "catalogue": ListFile(
        "facts", "catalog/documents.jsonl", CatalogDocument, dates=("published_at", "report_date")
    ),
    "report_boxes": ListFile("facts", "report_box.jsonl", ReportBox, dates=("published_at",)),
    "results": ListFile("facts", "results.jsonl", ReportResults),
    "releases": ListFile("facts", "releases.jsonl", Release, unique="document_id"),
}


@dataclass(frozen=True)
class Failure:
    line: int
    rule: str


@dataclass(frozen=True)
class Row:
    line: int
    value: Any  # the model of the file


def _texts(file: ListFile, text: str) -> Iterator[tuple[int, str]]:
    """Each row as text, with the line where it starts."""
    if file.path.endswith(".jsonl"):
        # Not `splitlines`: a JSON text may hold other line separators as they are.
        for line, row in enumerate(text.split("\n"), 1):
            if row.strip():
                yield line, row
        return
    entries = json.loads(text)
    if not isinstance(entries, list):
        raise json.JSONDecodeError("not_an_array", text, 0)
    at = text.index("[") + 1
    for _ in entries:
        between = re.compile(r"[\s,]*").match(text, at)
        assert between
        start = between.end()
        _, at = json.JSONDecoder().raw_decode(text, start)
        yield text.count("\n", 0, start) + 1, text[start:at]


def _rule(error: ValidationError) -> str:
    """The first failure of a row: the field and the kind of the failure, and no value."""
    first = error.errors(include_url=False, include_context=False, include_input=False)[0]
    if first["type"] == "extra_forbidden":  # the name of an unknown field is content of the row
        return "extra_forbidden"
    field = ".".join(str(part) for part in first["loc"])
    return f"{field}: {first['type']}" if field else first["type"]


def _is_date(value: str) -> bool:
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def read_list(file: ListFile, content: bytes) -> tuple[list[Row], list[Failure]]:
    """The valid rows and the failures. With one failure the file is not valid as a whole."""
    rows: list[Row] = []
    failures: list[Failure] = []
    seen = set()
    try:
        for line, text in _texts(file, content.decode()):
            try:
                value = file.row.model_validate_json(text, strict=True)
            except ValidationError as error:
                failures.append(Failure(line, _rule(error)))
                continue
            for name in file.dates:
                date = getattr(value, name)
                if date is not None and not _is_date(date):
                    failures.append(Failure(line, f"{name}: not_a_date"))
            if file.unique:
                key = getattr(value, file.unique)
                if key in seen:
                    failures.append(Failure(line, f"{file.unique}: more_than_one_row"))
                seen.add(key)
            rows.append(Row(line, value))
    except UnicodeDecodeError as error:
        failures.append(Failure(content.count(b"\n", 0, error.start) + 1, "not_utf_8"))
    except json.JSONDecodeError as error:
        failures.append(Failure(error.lineno, "json_invalid"))
    if file.needs_a_row and not rows and not failures:
        failures.append(Failure(1, "no_row"))
    return rows, failures


def unknown_companies(rows: Iterable[Row], companies: Iterable[Company]) -> list[Failure]:
    """The rows whose company key the company list does not have."""
    known = {company.company_key for company in companies}
    return [
        Failure(row.line, "company_key: not_in_the_company_list")
        for row in rows
        if row.value.company_key not in known
    ]
