"""The search on Azure AI Search: one index of passages.

The fields of the index: docs/specs/05-index.md. The rules: docs/specs/15-azure-adapters.md. One
request holds the keyword query and the vector query. The service fuses the two results by
reciprocal rank fusion and ranks the best 50 with its semantic ranker.

The index has one field that the table does not have: `write_id`. The service shows a write a
moment after it took it, and no reply says when. So `upsert` marks each document with the
identifier of its call and waits until the service counts that many documents with the mark.

shortcut: the wait holds for one writer of a passage. Two calls that write the same passage at
the same time take the mark from each other, and the first waits in vain: the loader runs one at
a time. Wait on the keys of the call when that changes.

shortcut: the wait holds for one replica. With more replicas a later read can reach a replica
that has not caught up: read with a session identifier then.

The index has one synonym map: the rules of `synonyms.txt`. The service widens a word of the
keyword query that a rule holds, so the rules change with no new index and no new load.
"""

import json
from asyncio import sleep
from collections.abc import Awaitable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from azure.core.exceptions import AzureError, ResourceNotFoundError
from azure.search.documents.aio import SearchClient
from azure.search.documents.indexes.aio import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    RescoringOptions,
    ScalarQuantizationCompression,
    SearchField,
    SearchIndex,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    SynonymMap,
    VectorSearch,
    VectorSearchProfile,
)
from azure.search.documents.models import IndexingResult, VectorizedQuery

from app import clock
from app.adapters._azure import READ_AGAIN, RETRY_LIMIT_S, Transport, credential, unavailable
from contracts.ports import Clause, PortError, SearchHit, SearchQuery, Unavailable

_SERVICE = "The search service"

_TEXT, _INT, _BOOL, _DATE = "Edm.String", "Edm.Int32", "Edm.Boolean", "Edm.DateTimeOffset"
_TEXTS = "Collection(Edm.String)"
_PYTHON_TYPES: dict[str, type] = {_TEXT: str, _INT: int, _BOOL: bool, _DATE: str}
_ENGLISH = "en.lucene"  # stems, and drops the stop words of English
_EXACT = "standard.lucene"  # lower case and no stemming; the analyser of a field that names none
_KEY = "passage_id"
_WRITE = "write_id"
_DAYS = ("as_of", "report_date")  # a date in a passage, a time in the index
_DATES = ("published_at", *_DAYS)
_PROFILE = "vectors"
_RANKER = "passages"
_SYNONYMS = Path(__file__).with_name("synonyms.txt")
_SYNONYM_FIELDS = ("title", "text")  # `text_exact` and `tickers` stay exact: no map

# The limits of one indexing request are 1,000 documents and 16 MB. The size is counted here
# before the library writes the request, so half of the 16 MB is the limit.
_BATCH_DOCS = 1000
_BATCH_BYTES = 8_000_000
_SEEN_S = 30.0  # how long a write may stay out of sight
_POLL_S = 0.3


def _field(
    name: str,
    kind: str = _TEXT,
    *,
    filtered: bool = False,
    analyser: str | None = None,
    returned: bool = True,
    synonyms: str | None = None,
) -> SearchField:
    """One field. Every switch is written out: the service turns on a switch that is left out."""
    return SearchField(
        name=name,
        type=kind,
        key=name == _KEY,
        searchable=analyser is not None,
        analyzer_name=analyser,
        synonym_map_names=[synonyms] if synonyms else None,
        filterable=filtered,
        retrievable=returned,
        sortable=False,
        facetable=False,
    )


def _fields(synonyms: str | None = None) -> list[SearchField]:
    """The table of docs/specs/05-index.md, in its order, and then the mark of a write.

    With the name of a synonym map, the fields of `_SYNONYM_FIELDS` name it.
    """
    return [
        _field(_KEY, filtered=True),
        _field("document_id", filtered=True),
        _field("version", _INT, filtered=True),
        _field("load_job_id", filtered=True),
        _field("collection", filtered=True),
        _field("content_type", filtered=True),
        _field("company_keys", _TEXTS, filtered=True),
        _field("tickers", _TEXTS, filtered=True, analyser=_EXACT),
        _field("author_ids", _TEXTS, filtered=True),
        *(
            _field(name, filtered=True)
            for name in ("view", "research_area", "sector", "region", "doc_kind", "language")
        ),
        *(_field(name, _DATE, filtered=True) for name in _DATES),
        _field("report_currency"),
        _field("title", analyser=_ENGLISH, synonyms=synonyms),
        _field("text", analyser=_ENGLISH, synonyms=synonyms),
        _field("text_exact", analyser=_EXACT, returned=False),
        _field("answer_text"),
        _field("page_from", _INT),
        _field("page_to", _INT),
        _field("draft", _BOOL, filtered=True),
        _field("number_source", _BOOL, filtered=True),
        SearchField(
            name="vector",
            type="Collection(Edm.Single)",
            searchable=True,
            retrievable=False,
            vector_search_dimensions=1024,
            vector_search_profile_name=_PROFILE,
        ),
        _field(_WRITE, filtered=True, returned=False),
    ]


_FIELDS = _fields()
# Filter field to its type. `write_id` is no field of a passage: no clause may name it.
_FILTER_TYPES = {f.name: f.type for f in _FIELDS if f.filterable and f.name != _WRITE}


def synonym_rules() -> list[str]:
    """The rules of `synonyms.txt`: each line that is not empty and is no comment."""
    lines = (line.strip() for line in _SYNONYMS.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def synonym_map_name(index_name: str) -> str:
    """Each index has its own map, so a test index changes no rule of another index."""
    return f"{index_name}-synonyms"


def _name_synonyms(fields: Sequence[SearchField], synonyms: str) -> bool:
    """Make the fields of an index that exists name the map as the table does.

    It returns True when a field changed. The service takes this change with no new index.
    """
    changed = False
    for field in fields:
        wanted = [synonyms] if field.name in _SYNONYM_FIELDS else []
        if list(field.synonym_map_names or []) != wanted:
            field.synonym_map_names = wanted
            changed = True
    return changed


def index_definition(name: str) -> SearchIndex:
    """The index: the fields, the vector search and the fields that the ranker reads."""
    return SearchIndex(
        name=name,
        fields=_fields(synonym_map_name(name)),
        vector_search=VectorSearch(
            algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
            # One byte for each number in memory. The service keeps the numbers as they came and
            # scores the nearest passages again with them.
            compressions=[
                ScalarQuantizationCompression(
                    compression_name="scalar",
                    rescoring_options=RescoringOptions(
                        enable_rescoring=True, rescore_storage_method="preserveOriginals"
                    ),
                )
            ],
            profiles=[
                VectorSearchProfile(
                    name=_PROFILE, algorithm_configuration_name="hnsw", compression_name="scalar"
                )
            ],
        ),
        semantic_search=SemanticSearch(
            configurations=[
                SemanticConfiguration(
                    name=_RANKER,
                    prioritized_fields=SemanticPrioritizedFields(
                        title_field=SemanticField(field_name="title"),
                        content_fields=[SemanticField(field_name="text")],
                    ),
                )
            ]
        ),
    )


def _shape(field: SearchField) -> tuple[Any, ...]:
    """What makes a field another field: a change of one of these needs a new index."""
    return (
        field.type,
        bool(field.key),
        bool(field.searchable),
        bool(field.filterable),
        bool(field.retrievable),
        # The service may name the standard analyser or leave it out: both are the same field.
        field.analyzer_name or (_EXACT if field.searchable else None),
        field.vector_search_dimensions,
    )


def first_difference(found: Sequence[SearchField]) -> str | None:
    """The first field in which an index differs from the table, or None."""
    have = {field.name: field for field in found}
    for field in _FIELDS:
        if field.name not in have or _shape(have[field.name]) != _shape(field):
            return field.name
    wanted = {field.name for field in _FIELDS}
    return next((name for name in have if name not in wanted), None)


def _moment(value: str) -> str:
    """A date or a time as the service reads it. A date is its first moment in UTC."""
    moment = datetime.fromisoformat(value)
    return clock.to_text(moment if moment.tzinfo else moment.replace(tzinfo=UTC))


def _literal(kind: str, value: Any) -> str:
    """A value as a constant of the filter language."""
    if value is None:
        return "null"
    # The type of the value is that of the field, or the service refuses the whole filter. A
    # date is a text, as docs/specs/05-index.md gives it.
    if type(value) is not _PYTHON_TYPES[kind]:
        raise ValueError(f"A value of the type {type(value).__name__} does not fit the field")
    if kind == _DATE:
        return _moment(str(value))
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"  # the one escape of the language
    return repr(value)


def _one_of(name: str, kind: str, values: Sequence[Any]) -> str:
    """The condition that the field or the variable `name` equals one of the values."""
    # `search.in` takes thousands of values; a chain of `or` ends at about 800. It splits its
    # list at the delimiter, so a value that it could split or trim goes into the chain.
    if kind == _TEXT and all(
        isinstance(value, str) and value and value == value.strip() and "|" not in value
        for value in values
    ):
        return f"search.in({name}, {_literal(_TEXT, '|'.join(values))}, '|')"
    return "(" + " or ".join(f"{name} eq {_literal(kind, value)}" for value in values) + ")"


def _condition(clause: Clause) -> str:
    name, kind = clause.field, _FILTER_TYPES.get(clause.field)
    if kind is None:
        raise ValueError(f"Not a filter field of the index: {name!r}")
    is_list = kind == _TEXTS
    fits = {
        "eq": not is_list,
        "in": not is_list,
        "not_in": not is_list,
        "any_in": is_list,
        "none_in": is_list,
        "gte": kind in (_INT, _DATE),  # the service compares no text and no flag by size
        "lte": kind in (_INT, _DATE),
    }
    if not fits[clause.op]:
        raise ValueError(f"The operator {clause.op!r} does not fit the field {name!r}")
    match clause.op:
        case "eq":
            return f"{name} eq {_literal(kind, clause.value)}"
        case "gte":
            return f"{name} ge {_literal(kind, clause.value)}"
        case "lte":
            return f"{name} le {_literal(kind, clause.value)}"
    if not clause.value:  # an empty list: nothing is in it
        return "false" if clause.op in ("in", "any_in") else "true"
    match clause.op:
        case "in":
            return _one_of(name, kind, clause.value)
        case "not_in":
            return f"not {_one_of(name, kind, clause.value)}"
        case "any_in":
            return f"{name}/any(item: {_one_of('item', _TEXT, clause.value)})"
        case _:  # none_in
            return f"not {name}/any(item: {_one_of('item', _TEXT, clause.value)})"


def filter_text(clauses: Sequence[Clause]) -> str:
    """The filter of the service: one condition for each clause, joined with "and".

    It raises `ValueError` for a clause that the index cannot answer. No clause gives "".
    """
    return " and ".join(_condition(clause) for clause in clauses)


def _document(passage: Mapping[str, Any], write: str) -> dict[str, Any]:
    """A passage as a document of the index: each date as a time, and the mark of its write."""
    dates = {name: _moment(passage[name]) for name in _DATES if passage.get(name)}
    return {**passage, **dates, _WRITE: write}


def _hit(document: Mapping[str, Any]) -> SearchHit:
    """A result of the service as a hit: the passage with its dates in the form of the schema."""
    passage = {key: value for key, value in document.items() if not key.startswith("@search.")}
    for name in _DATES:
        if passage.get(name):
            moment = _moment(passage[name])
            passage[name] = moment[:10] if name in _DAYS else moment
    return SearchHit(
        passage=passage,
        fused_score=document["@search.score"],
        ranker_score=document.get("@search.reranker_score"),
    )


def _batches(documents: Sequence[dict[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    """Split the documents under the two limits of one indexing request."""
    batch: list[dict[str, Any]] = []
    size = 0
    for document in documents:
        weight = len(json.dumps(document))
        if batch and (len(batch) == _BATCH_DOCS or size + weight > _BATCH_BYTES):
            yield batch
            batch, size = [], 0
        batch.append(document)
        size += weight
    if batch:
        yield batch


class AzureSearch:
    def __init__(self, search_url: str, index_name: str) -> None:
        self._name = index_name
        self._synonyms = synonym_map_name(index_name)
        # The library tries for minutes and waits 5 minutes for a reply: too long for a question.
        limits = {
            "retry_total": 3,
            "retry_backoff_factor": 0.5,
            "retry_backoff_max": 8,
            "timeout": RETRY_LIMIT_S,
            "connection_timeout": 10,
            "read_timeout": 30,
        }
        # The transport takes its two timeouts from `limits`, as the one that the library builds.
        self._documents = SearchClient(
            search_url, index_name, credential(), transport=Transport(**limits), **limits
        )
        self._indexes = SearchIndexClient(search_url, credential(), **limits)

    async def ensure_index(self) -> None:
        try:
            found = await self._indexes.get_index(self._name)
        except ResourceNotFoundError:
            found = None
        except AzureError as error:
            raise unavailable(_SERVICE, error) from None
        if found is not None and (name := first_difference(found.fields)):
            raise PortError(
                f"The index {self._name!r} has another field set than docs/specs/05-index.md: "
                f"see the field {name!r}. A change of a field is a new index."
            )
        try:
            # The rules go first: a field cannot name a map that the service does not hold.
            await self._indexes.create_or_update_synonym_map(
                SynonymMap(name=self._synonyms, synonyms=synonym_rules())
            )
            if found is None:
                await self._indexes.create_index(index_definition(self._name))
            elif _name_synonyms(found.fields, self._synonyms):
                await self._indexes.create_or_update_index(found)
        except AzureError as error:
            raise unavailable(_SERVICE, error) from None

    async def upsert(self, passages: Sequence[Mapping[str, Any]]) -> None:
        if not passages:
            return
        write = uuid4().hex
        documents = [_document(passage, write) for passage in passages]
        for batch in _batches(documents):
            await self._write(self._documents.merge_or_upload_documents(batch))
        await self._seen(f"{_WRITE} eq '{write}'", len({document[_KEY] for document in documents}))

    async def delete(self, passage_ids: Sequence[str]) -> None:
        for batch in _batches([{_KEY: key} for key in passage_ids]):
            await self._write(self._documents.delete_documents(batch))
            await self._seen(_one_of(_KEY, _TEXT, [document[_KEY] for document in batch]), 0)

    async def count(self, filter: Sequence[Clause] = ()) -> int:
        return await self._count(filter_text(filter))

    async def query(self, query: SearchQuery) -> list[SearchHit]:
        clauses = list(query.filter)
        if query.content_types:
            clauses.append(Clause("content_type", "in", query.content_types))
        filter = filter_text(clauses)
        text = query.text.strip()
        if not text and query.vector is None:
            return []  # nothing to rank by
        # The ranker reads the text of the question: with no text it does not run.
        ranked = query.use_ranker and bool(text)
        # shortcut: the service ranks its best 50 and takes no other number, so `rank_top` is
        # not sent. Cut the list here when the core asks for less than 50.
        try:
            found = await self._documents.search(
                search_text=text or None,
                search_fields=list(query.text_fields) if text else None,
                vector_queries=None
                if query.vector is None
                else [
                    VectorizedQuery(
                        vector=list(query.vector),
                        k_nearest_neighbors=query.vector_k,
                        fields="vector",
                    )
                ],
                filter=filter or None,
                top=query.top,
                query_type="semantic" if ranked else None,
                semantic_configuration_name=_RANKER if ranked else None,
                # When only the ranker fails, the hits come back in fused order with no score.
                semantic_error_mode="partial" if ranked else None,
                **READ_AGAIN,
            )
            return [_hit(document) async for document in found]
        except AzureError as error:
            raise unavailable(_SERVICE, error) from None

    async def aclose(self) -> None:
        await self._documents.close()
        await self._indexes.close()

    async def _count(self, filter: str) -> int:
        try:
            found = await self._documents.search(
                filter=filter or None, include_total_count=True, top=0, **READ_AGAIN
            )
            return await found.get_count()
        except AzureError as error:
            raise unavailable(_SERVICE, error) from None

    async def _write(self, sent: Awaitable[list[IndexingResult]]) -> None:
        """Wait for the reply to one batch. The service answers for each document."""
        try:
            results = await sent
        except AzureError as error:
            raise unavailable(_SERVICE, error) from None
        refused = [result.status_code for result in results if not result.succeeded]
        if refused:
            raise Unavailable(
                f"{_SERVICE} refused {len(refused)} documents; the first status is {refused[0]}"
            )

    async def _seen(self, filter: str, wanted: int) -> None:
        """Return when a read sees the write: the service counts `wanted` for the filter."""
        # Only `app/clock.py` reads the clock, and a test holds it still. So the limit adds up
        # the waits: the time of the reads comes on top.
        waited = 0.0
        while await self._count(filter) != wanted:
            if waited >= _SEEN_S:
                raise Unavailable(f"{_SERVICE} did not show a write in {_SEEN_S:.0f} seconds")
            await sleep(_POLL_S)
            waited += _POLL_S
