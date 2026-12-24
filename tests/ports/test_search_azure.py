"""What only the search on Azure AI Search does (docs/specs/15-azure-adapters.md).

Collected only when `AIA_LIVE_AZURE` is `1`: the fake search has no synonym map.
"""

from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest

from contracts.ports import Search, SearchQuery
from tests.ports import azure_live

Build = Callable[..., Any]


@pytest.fixture
async def search(tmp_path: Path) -> AsyncIterator[Search]:
    adapter = azure_live.search(tmp_path)
    yield adapter
    await azure_live.remove(adapter)


@pytest.mark.parametrize("use_ranker", [True, False])
async def test_an_abbreviation_in_the_question(
    search: Search, passage: Build, use_ranker: bool
) -> None:
    """Scenario: An abbreviation in the question."""
    await search.ensure_index()
    await search.upsert(
        [
            await passage(1, "Free cash flow rose in the quarter."),
            await passage(2, "Carloads rose in the quarter."),
        ]
    )
    asked = SearchQuery(text="FCF", vector=None, use_ranker=use_ranker)
    assert [hit.passage["passage_id"][-4:] for hit in await search.query(asked)] == ["0001"]
    # The long form of another rule is in no passage.
    other = SearchQuery(text="EPS", vector=None, use_ranker=use_ranker)
    assert await search.query(other) == []
