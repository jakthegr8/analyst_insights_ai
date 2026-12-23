"""The fake search: passages in memory. Stub: S1 builds it.

Rules: docs/specs/02-interfaces-and-fakes.md and docs/specs/05-index.md.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from contracts.ports import Clause, SearchHit, SearchQuery

_NOT_BUILT = "S1 builds the fake search"


class FakeSearch:
    def __init__(self, *, ranker_fails: bool = False, available: bool = True) -> None:
        self.ranker_fails = ranker_fails
        self.available = available

    async def ensure_index(self) -> None:
        raise NotImplementedError(_NOT_BUILT)

    async def upsert(self, passages: Sequence[Mapping[str, Any]]) -> None:
        raise NotImplementedError(_NOT_BUILT)

    async def delete(self, passage_ids: Sequence[str]) -> None:
        raise NotImplementedError(_NOT_BUILT)

    async def count(self, filter: Sequence[Clause] = ()) -> int:
        raise NotImplementedError(_NOT_BUILT)

    async def query(self, query: SearchQuery) -> list[SearchHit]:
        raise NotImplementedError(_NOT_BUILT)
