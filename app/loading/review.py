"""Review items: one file per item, and one closing file per closed item.

Rules: docs/specs/04-loading.md, "A review item is one file" and "A review item is closed with a
tool".
"""

import secrets
from typing import Any

from pydantic import ValidationError

from app import clock
from app.models.loading import ReviewClosure, ReviewItem
from app.ports import ports
from contracts.ports import FileExists


class ReviewError(Exception):
    """The command cannot be done. The message holds no content of an item."""


async def write_item(
    kind: str, document_id: str | None, version: int | None, detail: dict[str, Any]
) -> ReviewItem:
    """Open an item. `detail` holds field names and identifiers, never a value of a report."""
    item = ReviewItem.model_validate(
        {
            "review_id": f"rv_{secrets.token_hex(16)}",
            "opened_at": clock.to_text(clock.now()),
            "kind": kind,
            "document_id": document_id,
            "version": version,
            "detail": detail,
        }
    )
    await ports().files.put(
        "facts", f"review/{item.review_id}.json", item.model_dump_json().encode()
    )
    return item


async def open_items() -> list[ReviewItem]:
    """Every item with no closing file, oldest first."""
    files = ports().files
    paths = [info.path for info in await files.list("facts", "review/")]
    closed = {path.rpartition("/")[2] for path in paths if path.startswith("review/closed/")}
    items = [
        ReviewItem.model_validate_json(await files.get("facts", path))
        for path in paths
        if not path.startswith("review/closed/") and path.removeprefix("review/") not in closed
    ]
    return sorted(items, key=lambda item: (clock.from_text(item.opened_at), item.review_id))


async def close_item(review_id: str, closed_by: str, note: str) -> None:
    try:
        closure = ReviewClosure(
            review_id=review_id,
            closed_at=clock.to_text(clock.now()),
            closed_by=closed_by,
            note=note,
        )
    except ValidationError as fault:
        fields = ", ".join(str(error["loc"][0]) for error in fault.errors())
        raise ReviewError(f"Not valid: {fields}.") from None
    files = ports().files
    if await files.stat("facts", f"review/{review_id}.json") is None:
        raise ReviewError("No review item has this identifier.")
    try:
        await files.put(
            "facts", f"review/closed/{review_id}.json", closure.model_dump_json().encode()
        )
    except FileExists:
        raise ReviewError("The item is closed already.") from None
