"""What every search adapter does (docs/specs/02-interfaces-and-fakes.md, 05-index.md)."""

from collections.abc import Callable
from typing import Any

import pytest

from contracts.ports import Clause, Models, Search, SearchQuery

Build = Callable[..., Any]


async def _found(search: Search, *clauses: Clause, text: str = "carloads") -> set[int]:
    """The sequence numbers of the passages that a query with these clauses finds."""
    hits = await search.query(SearchQuery(text=text, vector=None, filter=clauses))
    assert await search.count(clauses) == len(hits)
    return {int(hit.passage["passage_id"][-4:]) for hit in hits}


async def test_a_filter_excludes_a_company(search: Search, models: Models, passage: Build) -> None:
    """Scenario: A filter excludes a company, whatever its score."""
    text = "Loans and carloads grew."
    await search.ensure_index()
    await search.upsert(
        [
            await passage(1, text, company_keys=["ZZBK:XZZA"]),
            await passage(2, text, company_keys=["ZZRL:XZZA", "ZZBK:XZZA"]),
            await passage(3, "Other words on carloads.", company_keys=["ZZRL:XZZA"]),
            await passage(4, "Carloads again.", company_keys=[]),
        ]
    )
    (vector,) = await models.embed([text])
    clause = Clause("company_keys", "none_in", ["ZZBK:XZZA"])
    hits = await search.query(SearchQuery(text=text, vector=vector, filter=[clause]))
    assert {hit.passage["passage_id"][-4:] for hit in hits} == {"0003", "0004"}


async def test_every_filter_operator_is_exact(search: Search, passage: Build) -> None:
    await search.ensure_index()
    await search.upsert(
        [
            await passage(1, "carloads", sector="Energy", published_at="2024-09-25T23:59:59Z"),
            await passage(2, "carloads", sector="Banks", published_at="2024-09-26T00:00:00Z"),
            await passage(3, "carloads", sector=None, company_keys=[], draft=True),
        ]
    )
    assert await _found(search) == {1, 2, 3}
    assert await _found(search, Clause("sector", "eq", "Energy")) == {1}
    assert await _found(search, Clause("draft", "eq", False)) == {1, 2}
    assert await _found(search, Clause("sector", "in", ["Energy", "Banks"])) == {1, 2}
    assert await _found(search, Clause("sector", "in", [])) == set()
    assert await _found(search, Clause("sector", "not_in", ["Energy"])) == {2, 3}
    assert await _found(search, Clause("company_keys", "any_in", ["ZZRL:XZZA", "x"])) == {1, 2}
    assert await _found(search, Clause("company_keys", "none_in", ["ZZRL:XZZA"])) == {3}
    # A date is its first moment, and both ends are included.
    assert await _found(search, Clause("published_at", "gte", "2024-09-26")) == {2, 3}
    assert await _found(search, Clause("published_at", "lte", "2024-09-26T00:00:00Z")) == {1, 2}
    # Every clause must hold.
    both = (Clause("sector", "eq", "Energy"), Clause("draft", "eq", True))
    assert await _found(search, *both) == set()


async def test_a_filter_value_with_a_quote_a_backslash_and_a_bracket(
    search: Search, passage: Build
) -> None:
    """Scenario: A value with a quote (docs/specs/05-index.md)."""
    value = 'O\'Sample \\ [x] ("y")'
    await search.ensure_index()
    await search.upsert(
        [await passage(1, "carloads", sector=value), await passage(2, "carloads", sector="x")]
    )
    assert await _found(search, Clause("sector", "eq", value)) == {1}
    assert await _found(search, Clause("sector", "in", [value])) == {1}
    assert await _found(search, Clause("sector", "not_in", [value])) == {2}


async def test_the_count_is_exact(search: Search, passage: Build) -> None:
    """Scenario: The count is exact."""
    await search.ensure_index()
    await search.upsert(
        [await passage(n, f"passage {n}") for n in range(1, 12)]
        + [await passage(n, f"passage {n}", version=2) for n in range(1, 4)]
        + [await passage(1, "passage", document_id="RPT000124")]
    )
    clauses = [Clause("document_id", "eq", "RPT000123"), Clause("version", "eq", 1)]
    assert await search.count(clauses) == 11
    assert await search.count() == 15


async def test_upsert_replaces_and_delete_ignores_an_unknown_identifier(
    search: Search, passage: Build
) -> None:
    await search.ensure_index()
    await search.ensure_index()  # an index that exists is not an error
    await search.upsert([await passage(1, "carloads"), await passage(2, "carloads")])
    await search.upsert([await passage(1, "margins")])
    assert await search.count() == 2
    assert await _found(search, Clause("passage_id", "eq", "RPT000123_v1_0001"), text="margins")
    await search.delete(["RPT000123_v1_0001", "RPT000123_v1_0099"])
    assert await _found(search) == {2}


async def test_a_hit_holds_the_passage_without_its_vector(
    search: Search, models: Models, passage: Build
) -> None:
    stored = await passage(1, "Carloads rose in the second quarter.")
    await search.ensure_index()
    await search.upsert([stored, await passage(2, "The mine needs a water permit.")])
    (vector,) = await models.embed(["carloads quarter"])
    hits = await search.query(SearchQuery(text="carloads quarter", vector=vector))
    del stored["vector"], stored["text_exact"]  # docs/specs/05-index.md: neither is returned
    assert dict(hits[0].passage) == stored
    assert hits[0].ranker_score is not None
    assert all(0 <= (hit.ranker_score or 0) <= 4 for hit in hits)
    assert hits[0].fused_score > 0


async def test_keyword_alone_vector_alone_and_the_limits(
    search: Search, models: Models, passage: Build
) -> None:
    await search.ensure_index()
    await search.upsert(
        [await passage(n, "carloads rose", content_type="prose") for n in range(1, 5)]
        + [await passage(5, "carloads fell", content_type="table")]
    )
    (vector,) = await models.embed(["carloads fell"])
    keyword = await search.query(SearchQuery(text="fell", vector=None))
    assert [hit.passage["passage_id"][-4:] for hit in keyword] == ["0005"]
    nearest = await search.query(SearchQuery(text="", vector=vector, vector_k=1))
    assert [hit.passage["passage_id"][-4:] for hit in nearest] == ["0005"]
    assert len(await search.query(SearchQuery(text="carloads", vector=vector, top=2))) == 2
    tables = SearchQuery(text="carloads", vector=vector, content_types=["table"])
    assert [hit.passage["content_type"] for hit in await search.query(tables)] == ["table"]
    plain = await search.query(SearchQuery(text="carloads", vector=vector, use_ranker=False))
    assert len(plain) == 5 and all(hit.ranker_score is None for hit in plain)


async def test_a_ticker_is_found_in_its_field(search: Search, passage: Build) -> None:
    await search.ensure_index()
    await search.upsert([await passage(1, "No code here.", tickers=["zzrl"])])
    assert await _found(search, text="ZZRL") == {1}


async def test_a_field_that_is_not_a_filter_is_an_error(search: Search, passage: Build) -> None:
    await search.ensure_index()
    await search.upsert([await passage(1, "carloads")])
    with pytest.raises(ValueError):
        await search.count([Clause("answer_text", "eq", "carloads")])
