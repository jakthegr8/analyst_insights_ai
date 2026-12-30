"""The results releases of companies: read once, and stored beside the results of the reports.

A release is no report. It gets no row in the catalogue, no passage and no index entry, so no
answer uses it. Rules: docs/specs/18-releases.md.
"""

import re

from app import prompts
from app.loading import results
from app.loading.lists import read_rows
from app.loading.release_page import read_page
from app.models.loading import Filing, Release
from app.policy.lists import LOADER_FILES
from app.ports import ports
from contracts.ports import ParsedDocument

_RELEASES = LOADER_FILES["releases"]
_LEAST_NUMBERS = 200  # a notice of the day had up to 85, the shortest of 20 releases 416
_START = 3000  # the characters that tell what a document is
_QUARTER = re.compile(r"(?i)\b(?:Q[1-4]|[1-4]Q|(?:first|second|third|fourth)[\s-]quarter|quarter)")
_REPORTS = re.compile(r"(?i)\b(?:results|earnings|net income|net loss|reports|reported)\b")
_OTHER = re.compile(
    r"(?i)management.s discussion|financial statements|supplement(?:al|ary)|annual report|"
    r"certification|transcript|presentation"
)


def is_release(parsed: ParsedDocument) -> bool:
    """Whether a document opens as a company that reports a quarter, and not as the statements,
    the discussion or the tables that companies file with such a release. A notice of the day of
    the results has no statements: `We will report the third quarter on October 29`."""
    text = "\n".join(results.page_texts(parsed).values())
    if len(re.findall(r"\d[\d.,]*", text)) < _LEAST_NUMBERS:
        return False
    seen = ""
    for line in text[:_START].split("\n"):
        if _OTHER.search(line):
            return False
        seen += f"{line}\n"
        if _QUARTER.search(seen) and _REPORTS.search(seen):
            return True
    return False


async def stored() -> dict[str, Release]:
    """The rows by identifier, those of another version of the prompt too."""
    rows = await read_rows(_RELEASES.area, _RELEASES.path, Release, optional=True)
    return {row.document_id: row for row, _ in rows}


def is_read(row: Release | None) -> bool:
    return row is not None and row.prompt_version == prompts.system_prompt(results.PROMPT)[0]


async def read_release(filing: Filing, html: str, named: list[str]) -> Release:
    """The checked results of a release. `Unavailable` of the model goes to the caller."""
    found = await results.read_results(filing, read_page(html))
    said = found.model_dump(exclude={"document_id", "version"})
    return Release(**filing.model_dump(), **said, named_company_keys=named)


async def store(rows: dict[str, Release]) -> None:
    content = "".join(f"{rows[one].model_dump_json()}\n" for one in sorted(rows))
    await ports().files.put(_RELEASES.area, _RELEASES.path, content.encode(), overwrite=True)
