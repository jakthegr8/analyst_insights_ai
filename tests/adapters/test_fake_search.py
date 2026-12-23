"""The switches and the ranking rule of the fake search."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from app.adapters.fake_search import FakeSearch
from contracts.ports import SearchQuery, Unavailable


def _passage(number: int, text: str, vector: list[float]) -> dict[str, Any]:
    return {
        "passage_id": f"RPT000123_v1_{number:04}",
        "text": text,
        "text_exact": text,
        "title": "",
        "tickers": [],
        "vector": vector,
    }


async def _filled(search: FakeSearch) -> FakeSearch:
    await search.upsert(
        [
            _passage(1, "margin", [0.0, 1.0]),
            _passage(2, "margin outlook", [0.6, 0.8]),
            _passage(3, "grain", [1.0, 0.0]),
        ]
    )
    return search


QUERY = SearchQuery(text="Margin outlook", vector=[1.0, 0.0])


async def test_the_score_is_fused_from_both_lists_and_ranked_by_text() -> None:
    hits = await (await _filled(FakeSearch())).query(QUERY)
    # Keyword order: 2, 1. Vector order: 3, 2, 1.
    assert [hit.passage["passage_id"][-1] for hit in hits] == ["2", "1", "3"]
    assert [hit.ranker_score for hit in hits] == [4.0, 2.0, 0.0]
    assert [hit.fused_score for hit in hits] == pytest.approx(
        [1 / 61 + 1 / 62, 1 / 62 + 1 / 63, 1 / 61]
    )


async def test_the_ranker_is_switched_off_for_a_test() -> None:
    """Scenario: The ranker is switched off for a test."""
    hits = await (await _filled(FakeSearch(ranker_fails=True))).query(QUERY)
    assert len(hits) == 3
    assert [hit.ranker_score for hit in hits] == [None] * 3
    fused = [hit.fused_score for hit in hits]
    assert fused == sorted(fused, reverse=True)


async def test_the_index_is_switched_off_for_a_test() -> None:
    """Scenario: The index is switched off for a test."""
    search = FakeSearch(available=False)
    calls: list[Callable[[], Awaitable[Any]]] = [
        search.ensure_index,
        lambda: search.upsert([]),
        lambda: search.delete([]),
        search.count,
        lambda: search.query(QUERY),
    ]
    for call in calls:
        with pytest.raises(Unavailable):
            await call()


async def test_the_calls_are_kept_for_the_tests_of_the_core() -> None:
    search = FakeSearch()
    assert search.calls == []
    await search.query(QUERY)
    assert search.calls == [("query", QUERY)]
