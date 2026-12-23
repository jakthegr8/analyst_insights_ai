"""The fake search: passages in memory.

Rules: docs/specs/02-interfaces-and-fakes.md and docs/specs/05-index.md.

`calls` holds each call with its argument, in order, for the tests that say which query ran or
that none ran. `ranker_fails` and `available` may be changed between two calls.
"""

import math
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from app.adapters.fake_models import words
from contracts.ports import Clause, SearchHit, SearchQuery, Unavailable

# The column "Filtered" of docs/specs/05-index.md.
_FILTER_FIELDS = frozenset(
    "passage_id document_id version load_job_id collection content_type company_keys tickers "
    "author_ids view research_area sector region doc_kind language published_at as_of report_date "
    "draft number_source".split()
)
_RRF_K = 60  # the usual constant of reciprocal rank fusion


def _comparable(value: Any) -> Any:
    """A text in a `gte` or `lte` clause is a date or a time. A date is its first moment in UTC."""
    if isinstance(value, str):
        moment = datetime.fromisoformat(value)
        return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return value


def _holds(passage: Mapping[str, Any], clause: Clause) -> bool:
    if clause.field not in _FILTER_FIELDS:
        raise ValueError(f"Not a filter field of the index: {clause.field!r}")
    stored, value = passage[clause.field], clause.value
    match clause.op:
        case "eq":
            return bool(stored == value)
        case "in":
            return stored in value
        case "not_in":
            return stored not in value
        case "any_in":
            return any(item in value for item in stored)
        case "none_in":
            return not any(item in value for item in stored)
        case "gte":
            return stored is not None and bool(_comparable(stored) >= _comparable(value))
        case "lte":
            return stored is not None and bool(_comparable(stored) <= _comparable(value))


def _share(terms: set[str], passage: Mapping[str, Any], fields: Sequence[str]) -> float:
    """The share of the query terms that the fields hold."""
    held: set[str] = set()
    for field in fields:
        value = passage[field]
        held.update(words(value if isinstance(value, str) else " ".join(value)))
    return len(terms & held) / len(terms) if terms else 0.0


def _cosine(one: Sequence[float], other: Sequence[float]) -> float:
    size = math.hypot(*one) * math.hypot(*other)
    return math.sumprod(one, other) / size if size else 0.0


def _best_first(scores: Mapping[str, float]) -> list[str]:
    """Identifiers by score. The identifier decides between equal scores, so the order is fixed."""
    return sorted(scores, key=lambda key: (-scores[key], key))


class FakeSearch:
    def __init__(self, *, ranker_fails: bool = False, available: bool = True) -> None:
        self.ranker_fails = ranker_fails
        self.available = available
        # shortcut: the list grows until a restart; cap it if the fake ever runs for long.
        self.calls: list[tuple[str, Any]] = []
        self._passages: dict[str, dict[str, Any]] = {}

    def _called(self, name: str, argument: Any = None) -> None:
        self.calls.append((name, argument))
        if not self.available:
            raise Unavailable("The fake search is switched off")

    def _matching(self, filter: Sequence[Clause]) -> dict[str, dict[str, Any]]:
        return {
            key: passage
            for key, passage in self._passages.items()
            if all(_holds(passage, clause) for clause in filter)
        }

    async def ensure_index(self) -> None:
        self._called("ensure_index")

    async def upsert(self, passages: Sequence[Mapping[str, Any]]) -> None:
        self._called("upsert", passages)
        self._passages.update({passage["passage_id"]: dict(passage) for passage in passages})

    async def delete(self, passage_ids: Sequence[str]) -> None:
        self._called("delete", passage_ids)
        for key in passage_ids:
            self._passages.pop(key, None)

    async def count(self, filter: Sequence[Clause] = ()) -> int:
        self._called("count", filter)
        return len(self._matching(filter))

    async def query(self, query: SearchQuery) -> list[SearchHit]:
        self._called("query", query)
        clauses = list(query.filter)
        if query.content_types:
            clauses.append(Clause("content_type", "in", query.content_types))
        passages = self._matching(clauses)

        terms = set(words(query.text))
        keyword = {key: _share(terms, p, query.text_fields) for key, p in passages.items()}
        lists = [_best_first({key: score for key, score in keyword.items() if score > 0})]
        if query.vector is not None:
            nearest = {key: _cosine(query.vector, p["vector"]) for key, p in passages.items()}
            lists.append(_best_first(nearest)[: query.vector_k])

        fused: dict[str, float] = {}
        for ranked in lists:
            for rank, key in enumerate(ranked, start=1):
                fused[key] = fused.get(key, 0.0) + 1 / (_RRF_K + rank)
        order = _best_first(fused)

        ranker: dict[str, float] = {}
        if query.use_ranker and not self.ranker_fails and terms:
            order = order[: query.rank_top]
            ranker = {key: 4 * _share(terms, passages[key], ("text",)) for key in order}
            order.sort(key=lambda key: -ranker[key])  # equal scores stay in fused order

        return [
            SearchHit(
                passage={
                    k: v for k, v in passages[key].items() if k not in ("vector", "text_exact")
                },
                fused_score=fused[key],
                ranker_score=ranker.get(key),
            )
            for key in order[: query.top]
        ]
