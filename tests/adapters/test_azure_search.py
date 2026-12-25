"""The search on Azure AI Search: the filter, the index, a request and a reply (specification 15).

No test here calls the service. The set of tests/ports/test_search.py runs on the live one.
"""

import datetime
import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from azure.core.credentials import AccessToken
from azure.core.exceptions import (
    ClientAuthenticationError,
    HttpResponseError,
    ResourceNotFoundError,
    ServiceRequestError,
    ServiceResponseTimeoutError,
)
from azure.search.documents.indexes.models import SearchIndex, SynonymMap
from azure.search.documents.models import IndexingResult

from app.adapters import azure_search
from app.adapters._azure import Transport
from app.adapters.azure_search import (
    AzureSearch,
    _batches,
    filter_text,
    first_difference,
    index_definition,
    synonym_rules,
)
from contracts.ports import Clause, PortError, SearchQuery, Unavailable

ROOT = Path(__file__).resolve().parents[2]
VECTOR = [0.0] * 1023 + [1.0]
# A read is sent once more when the service ended its connection (specification 15).
AGAIN = {"retry_on_methods": ("POST",), "retry_read": 0, "retry_connect": 1}


def _passage(sequence: int, **fields: Any) -> dict[str, Any]:
    return {
        "passage_id": f"RPT000123_v1_{sequence:04}",
        "document_id": "RPT000123",
        "version": 1,
        "company_keys": ["ZZRL:XZZA"],
        "sector": None,
        "published_at": "2025-09-25T11:30:00Z",
        "as_of": "2025-09-25",
        "report_date": "2025-09-24",
        "title": "Sample Rail Co.: a sample title",
        "text": "Carloads rose.",
        "text_exact": "Carloads rose.",
        "vector": VECTOR,
        **fields,
    }


class Found:
    """A result list of the library: the documents, and the count of the reply."""

    def __init__(self, documents: list[dict[str, Any]], count: int) -> None:
        self._documents, self._count = documents, count

    async def __aiter__(self) -> AsyncIterator[dict[str, Any]]:
        for document in self._documents:
            yield document

    async def get_count(self) -> int:
        return self._count


class Stand:
    """Stands in for the two clients of the library. It keeps each call with its argument."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.documents: list[dict[str, Any]] = []  # what a search returns
        self.counts: list[int] = []  # the counts of the next reads; after them 0
        self.error: Exception | None = None  # what every call raises
        self.index: SearchIndex | None = None  # the index of the service
        self.refused = 0  # the status of each document of a write; 0 takes it

    def _called(self, name: str, argument: Any) -> None:
        self.calls.append((name, argument))
        if self.error:
            raise self.error

    async def search(self, **options: Any) -> Found:
        self._called("search", options)
        return Found(self.documents, self.counts.pop(0) if self.counts else 0)

    async def _write(self, name: str, documents: list[dict[str, Any]]) -> list[IndexingResult]:
        self._called(name, documents)
        reply = {"status": not self.refused, "statusCode": self.refused or 200}
        return [IndexingResult({"key": d["passage_id"], **reply}) for d in documents]

    async def merge_or_upload_documents(self, documents: list[dict[str, Any]]) -> Any:
        return await self._write("merge_or_upload", documents)

    async def delete_documents(self, documents: list[dict[str, Any]]) -> Any:
        return await self._write("delete", documents)

    async def get_index(self, name: str) -> SearchIndex:
        self._called("get_index", name)
        if self.index is None:
            raise ResourceNotFoundError("no such index")
        return self.index

    async def create_index(self, index: SearchIndex) -> None:
        self._called("create_index", index)

    async def create_or_update_index(self, index: SearchIndex) -> None:
        self._called("update_index", index)

    async def create_or_update_synonym_map(self, synonyms: SynonymMap) -> None:
        self._called("put_synonyms", synonyms)

    async def close(self) -> None:
        self._called("close", None)


@pytest.fixture
def stand() -> Stand:
    return Stand()


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The waits that the adapter asked for. No test waits for time to pass."""
    asked: list[float] = []

    async def no_sleep(seconds: float) -> None:
        asked.append(seconds)

    monkeypatch.setattr(azure_search, "sleep", no_sleep)
    return asked


@pytest.fixture
def search(stand: Stand, waits: list[float]) -> AzureSearch:
    built = AzureSearch("https://search.example", "passages")
    built._documents = built._indexes = stand  # type: ignore[assignment]
    return built


# --- The filter -----------------------------------------------------------


def test_each_operator_becomes_one_condition() -> None:
    """Scenario: Every operator."""
    clauses = [
        Clause("sector", "eq", "Energy"),
        Clause("doc_kind", "in", ["Company report", "Sector note"]),
        Clause("content_type", "not_in", ["disclosure"]),
        Clause("company_keys", "any_in", ["ZZRL:XZZA", "ZZBK:XZZA"]),
        Clause("tickers", "none_in", ["zzbk"]),
        Clause("published_at", "gte", "2024-09-26"),
        Clause("version", "lte", 3),
    ]
    assert filter_text(clauses) == (
        "sector eq 'Energy'"
        " and search.in(doc_kind, 'Company report|Sector note', '|')"
        " and not search.in(content_type, 'disclosure', '|')"
        " and company_keys/any(item: search.in(item, 'ZZRL:XZZA|ZZBK:XZZA', '|'))"
        " and not tickers/any(item: search.in(item, 'zzbk', '|'))"
        " and published_at ge 2024-09-26T00:00:00Z"
        " and version le 3"
    )
    assert filter_text([]) == ""


def test_a_value_matches_exactly_itself() -> None:
    """Scenario: A filter value with a quote."""
    value = 'O\'Sample (A\\B) [x] "y"'
    quoted = "'O''Sample (A\\B) [x] \"y\"'"  # only the quote is doubled
    assert filter_text([Clause("sector", "eq", value)]) == f"sector eq {quoted}"
    assert filter_text([Clause("sector", "in", [value])]) == f"search.in(sector, {quoted}, '|')"
    # A value that the list function would split or trim is compared one by one.
    assert filter_text([Clause("sector", "not_in", ["a|b", " c", ""])]) == (
        "not (sector eq 'a|b' or sector eq ' c' or sector eq '')"
    )
    assert filter_text([Clause("company_keys", "any_in", ["a|b"])]) == (
        "company_keys/any(item: (item eq 'a|b'))"
    )


async def test_a_value_with_a_quote(search: AzureSearch, stand: Stand) -> None:
    """Scenario: A value with a quote (docs/specs/05-index.md): what the service gets.

    The value is that of the conformance set, tests/ports/test_search.py.
    """
    value = 'O\'Sample \\ [x] ("y")'
    quoted = "'O''Sample \\ [x] (\"y\")'"  # the rule of the service: a quote is doubled
    await search.count([Clause("sector", "eq", value)])
    await search.query(
        SearchQuery(text="carloads", vector=None, filter=[Clause("sector", "in", [value])])
    )
    assert [sent["filter"] for _, sent in stand.calls] == [
        f"sector eq {quoted}",
        f"search.in(sector, {quoted}, '|')",
    ]


def test_a_value_is_written_by_the_type_of_its_field() -> None:
    def one(field: str, op: Any, value: Any) -> str:
        return filter_text([Clause(field, op, value)])

    assert one("draft", "eq", False) == "draft eq false"
    assert one("sector", "eq", None) == "sector eq null"
    assert one("sector", "in", [None, "Energy"]) == "(sector eq null or sector eq 'Energy')"
    assert one("version", "in", [1, 2]) == "(version eq 1 or version eq 2)"
    # A date is its first moment in UTC, and a time is said in UTC.
    assert one("as_of", "eq", "2025-09-25") == "as_of eq 2025-09-25T00:00:00Z"
    assert one("published_at", "lte", "2024-09-26T02:00:00+02:00") == (
        "published_at le 2024-09-26T00:00:00Z"
    )
    assert one("report_date", "in", ["2025-09-25"]) == "(report_date eq 2025-09-25T00:00:00Z)"


def test_an_empty_list_matches_nothing_or_everything() -> None:
    """As the fake: nothing is in an empty list."""
    assert filter_text([Clause("sector", "in", [])]) == "false"
    assert filter_text([Clause("company_keys", "any_in", [])]) == "false"
    assert filter_text([Clause("sector", "not_in", [])]) == "true"
    assert filter_text([Clause("company_keys", "none_in", [])]) == "true"


@pytest.mark.parametrize(
    "clause",
    [
        Clause("answer_text", "eq", "carloads"),  # returned only
        Clause("vector", "eq", 1),
        Clause("write_id", "eq", "x"),  # no field of a passage
        Clause("no_such_field", "eq", "x"),
        Clause("company_keys", "eq", "ZZRL:XZZA"),  # a list field takes any_in and none_in
        Clause("sector", "any_in", ["Energy"]),
        Clause("sector", "gte", "Energy"),  # the service compares no text by size
        Clause("version", "eq", "3"),  # a text for a number
        Clause("sector", "eq", 3),
        Clause("published_at", "gte", datetime.date(2025, 9, 25)),  # a date is a text
        Clause("published_at", "gte", "last week"),
    ],
)
async def test_a_clause_that_the_index_cannot_answer(
    clause: Clause, search: AzureSearch, stand: Stand
) -> None:
    """Scenario: Every operator: `ValueError` before any call."""
    with pytest.raises(ValueError):
        await search.count([clause])
    with pytest.raises(ValueError):
        await search.query(SearchQuery(text="carloads", vector=None, filter=[clause]))
    assert stand.calls == []


# --- The index ------------------------------------------------------------


def _table() -> dict[str, tuple[str, str, str, str]]:
    """The field table of docs/specs/05-index.md: field to type, searched, filtered, returned."""
    rows = {}
    for line in (ROOT / "docs/specs/05-index.md").read_text().splitlines():
        cells = [cell.strip() for cell in line.split("|")[1:-1]]
        if len(cells) == 6 and cells[0].startswith("`"):
            names = re.findall(r"`(\w+)`", cells[0])
            kinds = cells[1].split(", ")  # `document_id`, `version`: "Text, integer"
            for name, kind in zip(names, kinds * len(names), strict=False):
                rows[name] = (kind.lower(), cells[2], cells[3], cells[4])
    return rows


def test_the_index_follows_the_field_table() -> None:
    types = {
        "text": "Edm.String",
        "integer": "Edm.Int32",
        "boolean": "Edm.Boolean",
        "date and time": "Edm.DateTimeOffset",
        "text lists": "Collection(Edm.String)",
        "1,024 numbers": "Collection(Edm.Single)",
    }
    analysers = {
        "Yes, with language analysis": "en.lucene",  # stems
        "Yes, with no stemming": "standard.lucene",
        "`tickers` only": "standard.lucene",
    }
    index = index_definition("passages")
    fields = {field.name: field for field in index.fields}
    table = _table()
    assert len(table) == 28
    for name, (kind, searched, filtered, returned) in table.items():
        field = fields[name]
        assert field.type == types[kind], name
        assert bool(field.key) == (filtered == "Key"), name
        assert bool(field.filterable) == bool(filtered), name
        assert bool(field.retrievable) == bool(returned), name
        is_searched = searched.startswith(("Yes", "Vector")) or f"`{name}` only" == searched
        assert bool(field.searchable) == is_searched, name
        if is_searched and searched in analysers:
            assert field.analyzer_name == analysers[searched], name
        assert not field.sortable and not field.facetable, name
    # One field more than the table: the mark of a write, which no result returns.
    assert [name for name in fields if name not in table] == ["write_id"]
    assert fields["write_id"].filterable and not fields["write_id"].retrievable
    # Every field of a passage has its field in the index.
    schema = json.loads((ROOT / "contracts/schemas/loading.schema.json").read_text())
    assert set(table) == set(schema["$defs"]["passage"]["properties"])


def test_the_vectors_and_the_ranker_of_the_index() -> None:
    index = index_definition("passages").as_dict()
    vector = next(field for field in index["fields"] if field["name"] == "vector")
    assert vector["dimensions"] == 1024
    (profile,) = index["vectorSearch"]["profiles"]
    assert vector["vectorSearchProfile"] == profile["name"]
    (compression,) = index["vectorSearch"]["compressions"]
    assert profile["compression"] == compression["name"]
    assert compression["kind"] == "scalarQuantization"
    assert compression["rescoringOptions"] == {
        "enableRescoring": True,
        "rescoreStorageMethod": "preserveOriginals",
    }
    (ranker,) = index["semantic"]["configurations"]
    assert ranker["prioritizedFields"] == {
        "titleField": {"fieldName": "title"},
        "prioritizedContentFields": [{"fieldName": "text"}],
    }


def _as_the_service_returns_it() -> dict[str, Any]:
    index: dict[str, Any] = json.loads(json.dumps(index_definition("passages").as_dict()))
    return index


def test_the_first_field_that_differs_is_named() -> None:
    same = _as_the_service_returns_it()
    assert first_difference(SearchIndex(same).fields) is None
    # The service may leave out the name of the standard analyser.
    for field in same["fields"]:
        if field.get("analyzer") == "standard.lucene":
            del field["analyzer"]
    assert first_difference(SearchIndex(same).fields) is None

    def changed(name: str, **switches: Any) -> list[Any]:
        index = _as_the_service_returns_it()
        for field in index["fields"]:
            if field["name"] == name:
                field.update(switches)
        return SearchIndex(index).fields

    assert first_difference(changed("version", type="Edm.String")) == "version"
    assert first_difference(changed("sector", filterable=False)) == "sector"
    assert first_difference(changed("text", analyzer="standard.lucene")) == "text"
    assert first_difference(changed("text_exact", retrievable=True)) == "text_exact"
    assert first_difference(changed("vector", dimensions=1536)) == "vector"
    index = _as_the_service_returns_it()
    lacks = [field for field in index["fields"] if field["name"] != "view"]
    assert first_difference(SearchIndex({**index, "fields": lacks}).fields) == "view"
    more = [*index["fields"], {"name": "added", "type": "Edm.String"}]
    assert first_difference(SearchIndex({**index, "fields": more}).fields) == "added"


def _maps(index: SearchIndex) -> dict[str, list[str]]:
    """Field name to the synonym maps that it names, for the fields that name one."""
    named = {field.name: list(field.synonym_map_names or []) for field in index.fields}
    return {name: maps for name, maps in named.items() if maps}


async def test_ensure_index_creates_a_missing_index(search: AzureSearch, stand: Stand) -> None:
    await search.ensure_index()
    (asked, rules, created) = stand.calls
    assert asked == ("get_index", "passages")
    # The map stands before the index that names it.
    assert rules[0] == "put_synonyms" and rules[1].name == "passages-synonyms"
    assert rules[1].synonyms == synonym_rules()
    assert created[0] == "create_index" and created[1].name == "passages"
    # The fields with stemming name the map. `text_exact` and `tickers` stay exact.
    assert _maps(created[1]) == {"title": ["passages-synonyms"], "text": ["passages-synonyms"]}


async def test_an_index_from_before_the_synonym_map(search: AzureSearch, stand: Stand) -> None:
    """Scenario: An index from before the synonym map."""
    index = _as_the_service_returns_it()
    for field in index["fields"]:
        field.pop("synonymMaps", None)
    stand.index = SearchIndex(index)
    await search.ensure_index()
    (asked, rules, updated) = stand.calls  # and no write of a passage
    assert (asked[0], rules[0], updated[0]) == ("get_index", "put_synonyms", "update_index")
    assert _maps(updated[1]) == {"title": ["passages-synonyms"], "text": ["passages-synonyms"]}
    # The index goes back as the service gave it: nothing else changes.
    sent = json.loads(json.dumps(updated[1].as_dict()))
    assert sent == _as_the_service_returns_it()


async def test_the_rules_of_the_synonym_map_changed(search: AzureSearch, stand: Stand) -> None:
    """Scenario: The rules of the synonym map changed."""
    stand.index = SearchIndex(_as_the_service_returns_it())
    await search.ensure_index()
    (asked, rules) = stand.calls  # the rules go to the map, and the index is not written
    assert asked == ("get_index", "passages")
    assert rules[0] == "put_synonyms" and rules[1].synonyms == synonym_rules()


def test_each_rule_of_the_synonym_file_is_safe() -> None:
    """A term has no sign that an analyser could split or that the rule format reads."""
    rules = synonym_rules()
    assert 0 < len(rules) <= 5000  # the lowest limit of a service tier
    seen: set[str] = set()
    for rule in rules:
        terms = [term.strip() for term in rule.split(",")]
        assert 2 <= len(terms) <= 20, rule
        for term in terms:
            assert re.fullmatch(r"[A-Za-z0-9]+( [A-Za-z0-9]+)*", term), rule
            assert term.lower() not in seen, f"{term!r} stands in two rules"
            seen.add(term.lower())


async def test_ensure_index_on_an_index_that_exists(search: AzureSearch, stand: Stand) -> None:
    """Scenario: The field set changed (docs/specs/05-index.md)."""
    stand.index = SearchIndex(_as_the_service_returns_it())
    await search.ensure_index()
    assert [name for name, _ in stand.calls] == ["get_index", "put_synonyms"]
    index = _as_the_service_returns_it()
    index["fields"] = [field for field in index["fields"] if field["name"] != "region"]
    stand.index = SearchIndex(index)
    with pytest.raises(PortError, match="'region'") as raised:
        await search.ensure_index()
    assert not isinstance(raised.value, Unavailable)


# --- A query --------------------------------------------------------------


async def test_a_query_is_one_hybrid_request_with_the_ranker(
    search: AzureSearch, stand: Stand
) -> None:
    query = SearchQuery(
        text=" carloads quarter ",
        vector=VECTOR,
        filter=[Clause("collection", "in", ["published"])],
        text_fields=("text", "tickers"),
        content_types=["table"],
        vector_k=7,
        top=3,
    )
    assert await search.query(query) == []
    ((name, sent),) = stand.calls
    (vector,) = sent.pop("vector_queries")
    assert name == "search" and sent == {
        "search_text": "carloads quarter",
        "search_fields": ["text", "tickers"],
        "filter": "search.in(collection, 'published', '|') "
        "and search.in(content_type, 'table', '|')",
        "top": 3,
        "query_type": "semantic",
        "semantic_configuration_name": "passages",
        "semantic_error_mode": "partial",
        **AGAIN,
    }
    assert vector.as_dict() == {"kind": "vector", "vector": VECTOR, "k": 7, "fields": "vector"}


async def test_keyword_alone_and_vector_alone(search: AzureSearch, stand: Stand) -> None:
    """Scenario: Keyword alone and vector alone."""
    await search.query(SearchQuery(text="carloads", vector=None))
    await search.query(SearchQuery(text="", vector=VECTOR))
    await search.query(SearchQuery(text="carloads", vector=VECTOR, use_ranker=False))
    keyword, nearest, plain = (sent for _, sent in stand.calls)
    assert keyword["search_text"] == "carloads" and keyword["vector_queries"] is None
    assert keyword["query_type"] == "semantic" and keyword["filter"] is None
    # No text: only the vector is sent, and the ranker is not asked.
    assert nearest["search_text"] is None and nearest["search_fields"] is None
    assert len(nearest["vector_queries"]) == 1
    for sent in (nearest, plain):
        assert sent["query_type"] is None and sent["semantic_configuration_name"] is None
    # Neither text nor vector: no hit and no request, as the fake.
    assert await search.query(SearchQuery(text=" ", vector=None)) == []
    assert len(stand.calls) == 3


async def test_a_result_becomes_a_hit(search: AzureSearch, stand: Stand) -> None:
    """A hit holds the passage without `vector` and `text_exact`: the index returns neither."""
    stored = _passage(1, published_at="2025-09-25T11:30:00.5Z")
    del stored["vector"], stored["text_exact"]
    stand.documents = [
        {
            **stored,
            "published_at": "2025-09-25T11:30:00.5Z",
            "as_of": "2025-09-25T00:00:00Z",  # a date is a time in the index
            "report_date": "2025-09-24T00:00:00Z",
            "@search.score": 0.0325,
            "@search.reranker_score": 2.75,
            "@search.rerankerScore": 2.75,
            "@search.captions": None,
            "@search.highlights": None,
        },
        {**stored, "published_at": "2025-09-25T11:30:00Z", "@search.score": 0.0161},
    ]
    first, second = await search.query(SearchQuery(text="carloads", vector=VECTOR))
    assert dict(first.passage) == {**stored, "published_at": "2025-09-25T11:30:00.500000Z"}
    assert (first.fused_score, first.ranker_score) == (0.0325, 2.75)
    assert second.passage["published_at"] == "2025-09-25T11:30:00Z"
    assert second.passage["sector"] is None


async def test_the_ranker_fails(search: AzureSearch, stand: Stand) -> None:
    """Scenario: The ranker fails: the hits in the order of the service, with no ranker score."""
    stand.documents = [
        {"passage_id": "RPT000123_v1_0002", "@search.score": 0.03, "@search.reranker_score": None},
        {"passage_id": "RPT000123_v1_0001", "@search.score": 0.02, "@search.reranker_score": None},
    ]
    hits = await search.query(SearchQuery(text="carloads", vector=VECTOR))
    assert [hit.passage["passage_id"][-1] for hit in hits] == ["2", "1"]
    assert [hit.ranker_score for hit in hits] == [None, None]
    assert [hit.fused_score for hit in hits] == [0.03, 0.02]


async def test_count_asks_for_the_number_and_no_document(search: AzureSearch, stand: Stand) -> None:
    stand.counts = [40]
    assert await search.count([Clause("document_id", "eq", "RPT000123")]) == 40
    assert stand.calls == [
        (
            "search",
            {"filter": "document_id eq 'RPT000123'", "include_total_count": True, "top": 0} | AGAIN,
        )
    ]


# --- A write --------------------------------------------------------------


async def test_upsert_returns_when_a_read_sees_the_passages(
    search: AzureSearch, stand: Stand, waits: list[float]
) -> None:
    """Scenario: Count after upsert."""
    stand.counts = [0, 1, 2]
    # The same passage twice is one document: the later one stays.
    await search.upsert([_passage(1), _passage(2), _passage(2, text="Carloads fell.")])
    (_, documents), *reads = stand.calls
    assert [document["text"] for document in documents][1:] == ["Carloads rose.", "Carloads fell."]
    first = documents[0]
    write = first.pop("write_id")
    assert first == {
        **_passage(1),
        "as_of": "2025-09-25T00:00:00Z",
        "report_date": "2025-09-24T00:00:00Z",
    }
    assert len(write) == 32 and {document["write_id"] for document in documents[1:]} == {write}
    # Three reads of the documents with the mark of this call: 0, 1, and then both.
    assert [sent["filter"] for _, sent in reads] == [f"write_id eq '{write}'"] * 3
    assert waits == [0.3, 0.3]
    await search.upsert([])
    assert len(stand.calls) == 4


async def test_a_write_that_the_service_does_not_show(
    search: AzureSearch, stand: Stand, waits: list[float]
) -> None:
    """Scenario: The service does not show the change."""
    with pytest.raises(Unavailable, match="30 seconds"):
        await search.upsert([_passage(1)])
    assert 30 <= sum(waits) < 31
    stand.counts = [1] * 200  # a deleted passage that stays in sight
    with pytest.raises(Unavailable, match="30 seconds"):
        await search.delete(["RPT000123_v1_0001"])


async def test_delete_waits_until_no_read_sees_the_passages(
    search: AzureSearch, stand: Stand, waits: list[float]
) -> None:
    stand.counts = [1, 0]
    await search.delete(["RPT000123_v1_0001", "RPT000123_v1_0099"])
    assert stand.calls[0] == (
        "delete",
        [{"passage_id": "RPT000123_v1_0001"}, {"passage_id": "RPT000123_v1_0099"}],
    )
    ids = "search.in(passage_id, 'RPT000123_v1_0001|RPT000123_v1_0099', '|')"
    assert [sent["filter"] for _, sent in stand.calls[1:]] == [ids, ids]
    assert waits == [0.3]
    await search.delete([])
    assert len(stand.calls) == 3


def test_a_batch_stays_under_the_limits_of_the_service() -> None:
    small = [{"passage_id": str(number)} for number in range(2001)]
    assert [len(batch) for batch in _batches(small)] == [1000, 1000, 1]
    assert [d for batch in _batches(small) for d in batch] == small
    # 16 MB is the limit of a request: three documents of 3 MB go in two requests.
    large = [{"passage_id": str(number), "text": "x" * 3_000_000} for number in range(3)]
    assert [len(batch) for batch in _batches(large)] == [2, 1]
    # A document over the limit goes alone: the service answers for it.
    assert [len(batch) for batch in _batches([{"text": "x" * 9_000_000}] * 2)] == [1, 1]
    assert list(_batches([])) == []


async def test_upsert_sends_one_request_for_each_batch(search: AzureSearch, stand: Stand) -> None:
    stand.counts = [1001]
    await search.upsert([{"passage_id": f"RPT000123_v1_{number:04}"} for number in range(1001)])
    assert [(name, len(sent)) for name, sent in stand.calls[:2]] == [
        ("merge_or_upload", 1000),
        ("merge_or_upload", 1),
    ]


# --- A fault --------------------------------------------------------------


async def test_a_fault_of_the_service_is_unavailable(search: AzureSearch, stand: Stand) -> None:
    """Scenario: A service fault."""
    stand.error = HttpResponseError("https://search.example/secret-path answered 503")
    calls = [
        search.ensure_index(),
        search.upsert([_passage(1)]),
        search.delete(["RPT000123_v1_0001"]),
        search.count(),
        search.query(SearchQuery(text="carloads", vector=None)),
    ]
    for call in calls:
        with pytest.raises(Unavailable) as raised:
            await call
        assert str(raised.value) == "The search service did not answer: HttpResponseError"


async def test_a_laptop_with_no_azure_sign_in(search: AzureSearch, stand: Stand) -> None:
    """Scenario: A laptop with no Azure sign-in."""
    stand.error = ClientAuthenticationError("tenant 1234 said no: token abc")
    with pytest.raises(Unavailable, match="sign-in") as raised:
        await search.count()
    assert "1234" not in str(raised.value) and "abc" not in str(raised.value)


async def test_a_document_that_the_service_refuses(search: AzureSearch, stand: Stand) -> None:
    stand.refused = 503
    with pytest.raises(Unavailable, match="refused 2 documents; the first status is 503"):
        await search.upsert([_passage(1), _passage(2)])
    assert len(stand.calls) == 1  # no wait for a write that did not arrive


async def test_aclose_closes_both_clients(search: AzureSearch, stand: Stand) -> None:
    await search.aclose()
    assert stand.calls == [("close", None), ("close", None)]


async def test_an_idle_connection_to_the_search_stays_open_for_60_seconds() -> None:
    """Scenario: An idle connection."""
    search = AzureSearch("https://search.example", "passages")
    transport = search._documents._client._pipeline._transport
    assert isinstance(transport, Transport)
    # The two timeouts of the adapter reach the transport, as they reach one of the library.
    config = transport.connection_config
    assert (config.timeout, config.read_timeout) == (10, 30)
    await transport.open()  # the session is made at the first call
    session = transport.session
    assert session is not None and session.connector is not None
    connector = session.connector
    assert connector._keepalive_timeout == 60
    await search.aclose()
    assert connector.closed and transport.session is None


class _SignIn:
    """A sign-in that needs no service."""

    async def get_token(self, *scopes: str, **options: Any) -> AccessToken:
        return AccessToken("sample-token", 2**40)


class _Answer:
    """What the HTTP library gives for a reply of 200, as far as the search library reads it."""

    status_code, reason, content_type = 200, "OK", "application/json"
    headers = {"Content-Type": content_type}

    def json(self) -> Any:
        return {"@odata.count": 4, "value": []}

    def text(self, encoding: str | None = None) -> str:
        return json.dumps(self.json())


async def test_a_connection_that_the_service_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A connection that the service ended."""
    # The client of the library with its own retry policy, and no stand: the three keys of a read
    # are worth nothing when the library does not hand them to that policy.
    monkeypatch.setattr(azure_search, "credential", _SignIn)
    search = AzureSearch("https://search.example", "passages")
    faults: list[Exception] = []
    sent: list[str] = []

    async def send(request: Any, **options: Any) -> _Answer:
        sent.append(request.method)
        assert not set(AGAIN) & set(options)  # the policy took them: no part of the request
        if faults:
            raise faults.pop(0)
        return _Answer()

    monkeypatch.setattr(search._documents._client._pipeline._transport, "send", send)
    # A query and a count go out once more.
    faults[:] = [ServiceRequestError("ended")]
    assert await search.query(SearchQuery(text="carloads", vector=None)) == []
    assert len(sent) == 2
    faults[:] = [ServiceRequestError("ended")]
    assert await search.count() == 4
    assert len(sent) == 4
    # No reply in time: a question waits for its timeout once.
    faults[:] = [ServiceResponseTimeoutError("late")]
    with pytest.raises(Unavailable):
        await search.query(SearchQuery(text="carloads", vector=None))
    assert len(sent) == 5
    # A write does not go out again: the first one may have arrived.
    faults[:] = [ServiceRequestError("ended")]
    with pytest.raises(Unavailable):
        await search.upsert([_passage(1)])
    assert len(sent) == 6
    await search.aclose()
