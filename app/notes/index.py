"""The index `internal`: the one place that builds a query on the passages of notes."""

from collections.abc import Awaitable, Sequence
from typing import Any

from app.policy.snapshot import current_snapshot
from app.ports import ports
from app.settings import settings
from contracts.ports import Clause, Search, SearchHit, SearchQuery


def internal() -> Search:
    search = ports().internal
    if search is None:  # no route and no turn comes here then
        raise RuntimeError("The notes are off")
    return search


def query(
    owner: str, text: str, vector: Sequence[float] | None, *, company_key: str | None = None
) -> tuple[Awaitable[list[SearchHit]], list[Clause]]:
    """One hybrid query on the notes of one owner, and its filter.

    The filter always holds the owner and the restricted companies of this moment.
    """
    clauses = [
        Clause("collection", "eq", "internal"),
        Clause("author_ids", "any_in", [owner]),
        Clause("number_source", "eq", True),  # a picture holds no words of the note
    ]
    if restricted := current_snapshot().restricted_keys():
        clauses.append(Clause("company_keys", "none_in", sorted(restricted)))
        tickers = {key.partition(":")[0].lower() for key in restricted}
        clauses.append(Clause("tickers", "none_in", sorted(tickers)))
    if company_key:
        clauses.append(Clause("company_keys", "any_in", [company_key]))
    asked = SearchQuery(
        text=text,
        vector=vector,
        filter=clauses,
        vector_k=settings.vector_k,
        rank_top=settings.rank_top,
        top=settings.rank_top,
    )
    return internal().query(asked), clauses


async def replace(old: Sequence[str], new: Sequence[dict[str, Any]]) -> None:
    """Take the old passages out, then put the new ones in."""
    if old:
        await internal().delete(old)
    if new:
        await internal().upsert(new)
