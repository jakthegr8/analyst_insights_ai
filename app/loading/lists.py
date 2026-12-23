"""The list files that a load reads, each valid as a whole or not used at all."""

from dataclasses import dataclass

from pydantic import TypeAdapter, ValidationError

from app.models.base import Model
from app.models.input import Analyst, Company, PublishingRecord, Rating
from app.ports import ports
from contracts.ports import Area, FileMissing


class CannotLoad(Exception):
    """The run cannot start its work. The message names a file and a rule, and no content."""


@dataclass(frozen=True)
class Lists:
    companies: list[Company]
    analysts: list[Analyst]
    ratings: list[Rating]
    # The record of a report, with its row as it stands in the file: the hash is over the row.
    publishing: dict[str, tuple[PublishingRecord, bytes]]


def _rule(fault: ValidationError) -> str:
    first = fault.errors(include_input=False, include_context=False)[0]
    return f"{'.'.join(map(str, first['loc']))}: {first['type']}"


async def read_rows[M: Model](
    area: Area, path: str, model: type[M], *, optional: bool = False
) -> list[tuple[M, bytes]]:
    """Every row of a JSON Lines file, with its bytes."""
    try:
        content = await ports().files.get(area, path)
    except FileMissing:
        if optional:
            return []
        raise CannotLoad(f"{area}/{path} does not exist.") from None
    rows = []
    for number, line in enumerate(content.splitlines(), start=1):
        if line.strip():
            try:
                rows.append((model.model_validate_json(line), line.strip()))
            except ValidationError as fault:
                raise CannotLoad(f"{area}/{path}, line {number}: {_rule(fault)}") from None
    return rows


async def read_lists() -> Lists:
    path = "ref/rating_scale.json"
    try:
        ratings = TypeAdapter(list[Rating]).validate_json(await ports().files.get("facts", path))
    except FileMissing:
        raise CannotLoad(f"facts/{path} does not exist.") from None
    except ValidationError as fault:
        raise CannotLoad(f"facts/{path}: {_rule(fault)}") from None

    path = "metadata/publishing.jsonl"
    publishing: dict[str, tuple[PublishingRecord, bytes]] = {}
    for record, line in await read_rows("raw", path, PublishingRecord, optional=True):
        if record.document_id in publishing:
            raise CannotLoad(f"raw/{path}: two rows have one document_id.")
        publishing[record.document_id] = (record, line)

    return Lists(
        companies=[row for row, _ in await read_rows("facts", "companies.jsonl", Company)],
        analysts=[row for row, _ in await read_rows("facts", "analysts.jsonl", Analyst)],
        ratings=ratings,
        publishing=publishing,
    )
