"""The five interfaces of the common core: files, parser, search, models and speech.

The common core (loading, answering, suggestions, records, accounts, API) calls
only these interfaces. It never imports an adapter. One adapter per interface
exists for each build path: a fake for tests, a local one and an Azure one.
`app/main.py` is the only module that chooses adapters.

Rules that hold for every adapter:

- Every method is a coroutine. An adapter that wraps a blocking client runs it
  in a worker thread.
- An adapter raises `Unavailable` when its service cannot answer. It raises
  nothing else for a service fault. The core maps `Unavailable` to the degraded
  modes of docs/specs/06-answering.md.
- An adapter holds no business rule. Filters, thresholds, prompts, checks and
  the restricted list live in the core.
- This file uses the standard library only.

The data shapes named here are in contracts/schemas/*.schema.json.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

# --------------------------------------------------------------------------
# Errors
# --------------------------------------------------------------------------


class PortError(Exception):
    """Base class of every error an adapter may raise."""


class Unavailable(PortError):
    """The service behind the interface did not answer, or answered with a fault."""


class FileMissing(PortError):
    """`FileStore.get` was called for a path that does not exist."""


class FileExists(PortError):
    """`FileStore.put` was called with `overwrite=False` for a path that exists."""


class FileChanged(PortError):
    """`FileStore.put` was called with an `if_match` that the file no longer has."""


# --------------------------------------------------------------------------
# 1. Files
# --------------------------------------------------------------------------

Area = Literal["raw", "passages", "facts", "records", "notes"]
"""The five storage areas.

raw       source files as received: PDF, saved web page, publishing metadata
passages  one passage file per document version; under `parsed/`, the parser result of each file
facts     list files, reference data and loader outputs
records   one file per turn and one per later event; written once
notes     private notes, models and drafts of the users; the only area with a delete
"""


@dataclass(frozen=True)
class FileInfo:
    area: Area
    path: str  # forward slashes, no leading slash, no ".." part
    size: int  # bytes
    etag: str  # changes whenever the content changes
    modified_at: str  # ISO 8601, UTC, ends in "Z"


@runtime_checkable
class FileStore(Protocol):
    """Byte storage. Only the area `notes` has a delete: a note is erased 30 days after its owner
    deleted it. The core never deletes a file of another area."""

    async def get(self, area: Area, path: str) -> bytes:
        """Return the content. Raise `FileMissing` if the path does not exist."""
        ...

    async def put(
        self,
        area: Area,
        path: str,
        data: bytes,
        *,
        overwrite: bool = False,
        if_match: str | None = None,
    ) -> FileInfo:
        """Store the content.

        With `overwrite=False` the call must fail with `FileExists` when the
        path exists, and the check and the write must be one atomic step.
        Every write to the area `records` uses `overwrite=False`.

        With `overwrite=True` and `if_match`, the call must fail with `FileChanged` when
        the path does not exist or has another `etag`. This too is one atomic step, also
        between two processes.
        """
        ...

    async def stat(self, area: Area, path: str) -> FileInfo | None:
        """Return the file's information, or None if the path does not exist."""
        ...

    async def list(self, area: Area, prefix: str = "") -> list[FileInfo]:
        """Return every file whose path starts with `prefix`, sorted by path."""
        ...

    async def delete(self, area: Literal["notes"], path: str) -> None:
        """Erase the file. A path that does not exist is not an error.

        Raise `ValueError` for every area but `notes`.
        """
        ...


# --------------------------------------------------------------------------
# 2. Parser
# --------------------------------------------------------------------------

ElementKind = Literal[
    "title",
    "heading",
    "paragraph",
    "table",
    "figure",
    "footnote",
    "page_header",
    "page_footer",
]


@dataclass(frozen=True)
class ParsedElement:
    kind: ElementKind
    page: int  # 1-based
    order: int  # reading order in the whole document, from 0, no gaps
    text: str = ""  # the words; for a figure the caption; for a table ""
    level: int | None = None  # heading level, 1 to 6
    rows: tuple[tuple[str, ...], ...] | None = None  # table cells, row by row
    header_rows: int = 0  # how many leading rows of `rows` are header rows
    image: bytes | None = None  # PNG or JPEG crop of a figure, when the parser gives one


@dataclass(frozen=True)
class ParsedDocument:
    page_count: int
    elements: tuple[ParsedElement, ...]
    parser_name: str
    parser_version: str


@runtime_checkable
class Parser(Protocol):
    """Turns one sanitised PDF into elements in reading order.

    The parser does not split, tag or describe. It keeps a table whole, also
    when the table runs over a page break.
    """

    async def parse(self, pdf: bytes) -> ParsedDocument: ...


# --------------------------------------------------------------------------
# 3. Search
# --------------------------------------------------------------------------

ClauseOp = Literal["eq", "in", "not_in", "any_in", "none_in", "gte", "lte"]
"""Filter operators.

eq, in, not_in     on a single-value field
any_in, none_in    on a list field such as `company_keys`
gte, lte           on a date or a number
"""


@dataclass(frozen=True)
class Clause:
    """One filter condition. A filter is a sequence of clauses, all of which must hold."""

    field: str  # a filterable field of the passage schema
    op: ClauseOp
    value: Any  # a scalar for eq, gte, lte; a sequence for the other operators


@dataclass(frozen=True)
class SearchQuery:
    text: str  # keyword query; "" runs the vector query alone
    vector: Sequence[float] | None  # the question vector; None runs keyword alone
    filter: Sequence[Clause] = ()
    text_fields: Sequence[str] = ("text", "text_exact", "title", "tickers")
    content_types: Sequence[str] = ()  # shortcut for a clause on `content_type`; () = no limit
    vector_k: int = 50  # nearest neighbours taken from the vector query
    rank_top: int = 50  # fused results passed to the ranker
    top: int = 20  # results returned
    use_ranker: bool = True


@dataclass(frozen=True)
class SearchHit:
    passage: Mapping[str, Any]  # the passage schema without `vector` and `text_exact`
    fused_score: float  # reciprocal rank fusion score of the keyword and vector results
    ranker_score: float | None  # 0.0 to 4.0; None when the ranker did not run or failed


@runtime_checkable
class Search(Protocol):
    """One index of passages with keyword search, vector search, fusion and a ranker.

    The adapter fuses the keyword and the vector results by reciprocal rank
    fusion and passes the best `rank_top` to its ranker. The ranker score is on
    a scale of 0 to 4. An adapter whose ranker uses another scale maps it to
    0 to 4, and the gate values in the settings are set again for that adapter.
    If only the ranker fails, `query` returns hits in fused order with
    `ranker_score=None`. If the index cannot answer, it raises `Unavailable`.
    """

    async def ensure_index(self) -> None:
        """Create the index with the passage schema if it does not exist."""
        ...

    async def upsert(self, passages: Sequence[Mapping[str, Any]]) -> None:
        """Insert or replace passages by `passage_id`. Each holds its `vector`."""
        ...

    async def delete(self, passage_ids: Sequence[str]) -> None:
        """Remove passages. An unknown identifier is not an error."""
        ...

    async def count(self, filter: Sequence[Clause] = ()) -> int:
        """Return the exact number of passages that match the filter."""
        ...

    async def query(self, query: SearchQuery) -> list[SearchHit]: ...


# --------------------------------------------------------------------------
# 4. Models
# --------------------------------------------------------------------------

Role = Literal["router", "planner", "writer", "suggester", "describer", "summariser"]
"""The job a model call does. The adapter maps each role to one model deployment."""


@dataclass(frozen=True)
class Usage:
    model: str  # the model name the adapter used
    model_version: str
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0  # the part of `input_tokens` that came from the prompt cache


@dataclass(frozen=True)
class StructuredReply:
    data: Mapping[str, Any]  # valid against the schema that was passed in
    usage: Usage


@dataclass(frozen=True)
class StreamItem:
    """One item of a streamed list. The last item has `data=None` and holds the usage."""

    data: Mapping[str, Any] | None
    usage: Usage | None = None


@dataclass(frozen=True)
class ShieldResult:
    attack_in_question: bool
    attack_in_documents: tuple[bool, ...]  # one flag per document passed in


@dataclass(frozen=True)
class PersonalDataSpan:
    """One finding, with its place in the text that was passed in."""

    start: int  # index of the first character
    end: int  # index after the last character
    category: str  # government_id, bank_account, card_number or other


@dataclass(frozen=True)
class PersonalDataResult:
    spans: tuple[PersonalDataSpan, ...]
    """Every finding, in text order, without overlap. Empty when nothing was found.

    The core replaces each span with `[removed]` before the text reaches a
    model or a record.
    """


@runtime_checkable
class Models(Protocol):
    """Every model the core calls. Prompts are written by the core, not by the adapter."""

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Return one vector of 1,024 numbers per text, in the same order."""
        ...

    async def count_tokens(self, text: str) -> int:
        """Return the size of the text in tokens of the embedding model."""
        ...

    async def structured(
        self,
        role: Role,
        system: str,
        user: str,
        schema: Mapping[str, Any],
        *,
        images: Sequence[bytes] = (),
    ) -> StructuredReply:
        """Make one call and return an object that is valid against `schema`.

        The adapter enforces the schema. If the model's reply is not valid, the
        adapter raises `Unavailable`; it does not repair the reply.
        """
        ...

    def stream_items(
        self, role: Role, system: str, user: str, item_schema: Mapping[str, Any]
    ) -> AsyncIterator[StreamItem]:
        """Stream a list of objects, one complete object at a time.

        The writer uses this: each item is one claim. The adapter gives an item
        only when the whole object has arrived and is valid against
        `item_schema`. The stream goes to the application, never to the browser.
        """
        ...

    async def support(self, claim: str, passages: Sequence[str]) -> float:
        """Return how far the passages support the claim, from 0.0 to 1.0."""
        ...

    async def shield(self, question: str, documents: Sequence[str] = ()) -> ShieldResult:
        """Look for a prompt attack in the question and in the documents."""
        ...

    async def personal_data(self, text: str) -> PersonalDataResult:
        """Look for personal data in the text and say where each finding is."""
        ...


# --------------------------------------------------------------------------
# 5. Speech
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Heard:
    text: str  # "" when the sound holds no speech
    seconds: float  # the length of the sound: the service bills by it


@dataclass(frozen=True)
class SpokenPart:
    """What one speaker said without a break."""

    start: float  # seconds from the start of the sound
    end: float
    speaker: int  # from 1
    text: str


@dataclass(frozen=True)
class Transcript:
    parts: tuple[SpokenPart, ...]  # in the order of the time; empty when nobody speaks
    seconds: float


@runtime_checkable
class Speech(Protocol):
    """A voice that reads a text, and a recogniser that writes a spoken one.

    An application can run without it: the browser then does both.
    """

    async def say(self, text: str) -> bytes:
        """Return the spoken text as MP3."""
        ...

    async def hear(self, audio: bytes, phrases: Sequence[str] = ()) -> Heard:
        """Write down a short recording: WAV, or WebM, MP4 or Ogg as browsers record it.

        `phrases` are names that the recogniser is to expect.
        """
        ...

    async def transcribe(self, audio: bytes, phrases: Sequence[str] = ()) -> Transcript:
        """Write down a recording of up to one hour, with the time and the speaker of each part."""
        ...
