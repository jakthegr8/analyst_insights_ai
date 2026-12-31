"""Models of `contracts/schemas/notes.schema.json`: private notes, NAV models and drafts."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.models.answer import Turn
from app.models.api import CompanyOption
from app.models.base import Date, DateTime, Model
from app.models.loading import Passage

NoteId = Annotated[str, StringConstraints(pattern=r"^N[0-9a-f]{32}$")]
ModelId = Annotated[str, StringConstraints(pattern=r"^M[0-9a-f]{32}$")]
DraftId = Annotated[str, StringConstraints(pattern=r"^D[0-9a-f]{32}$")]
NoteSource = Literal["typed", "pdf", "recording"]
NoteKind = Literal["meeting", "call", "document", "other"]
NoteStatus = Literal["reading", "ready", "failed"]
NoteReason = Literal["no_text", "too_long", "not_readable"]
Title = Annotated[str, StringConstraints(min_length=1, max_length=200)]
People = Annotated[str, StringConstraints(max_length=200)]
SpeakerName = Annotated[str, StringConstraints(max_length=100)]


class Part(Model):
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    speaker: int = Field(ge=1)
    text: str


class Note(Model):
    """`notes/<user_key>/notes/<note_id>.json`."""

    note_id: NoteId
    version: int = Field(ge=1)
    source: NoteSource
    title: Title
    kind: NoteKind
    event_date: Date
    company: CompanyOption | None
    people: People
    text: str | None
    parts: list[Part] | None
    speakers: list[SpeakerName] = Field(max_length=36)
    media_type: str | None
    file_hash: str | None
    page_count: int | None = Field(ge=1)
    seconds: float | None = Field(ge=0)
    status: NoteStatus
    reason: NoteReason | None
    left_out: int = Field(ge=0)
    created_at: DateTime
    changed_at: DateTime
    deleted_at: DateTime | None


class NotePassage(Passage):
    """One document of the index `internal`: the fields of a passage of a report."""

    passage_id: str = Field(pattern=r"^N[0-9a-f]{32}_v[0-9]+_[0-9]{4}$")
    document_id: NoteId
    collection: Literal["internal"]  # type: ignore[assignment]
    author_ids: list[str] = Field(min_length=1, max_length=1)  # the owner


class NotePassages(Model):
    """`notes/<user_key>/passages/<note_id>.json`."""

    note_id: NoteId
    version: int = Field(ge=1)
    passages: list[NotePassage]


# --- The NAV model ----------------------------------------------------------------

InputName = Literal[
    "output",
    "price",
    "unit_cost",
    "capital_spending",
    "tax_rate",
    "discount_rate",
    "net_debt",
    "shares",
]
Currency = Literal["USD", "CAD", "AUD", "GBP", "EUR"]
Unit = Literal["lb", "oz", "t", "kg"]
Values = Annotated[list[float | None], Field(min_length=1, max_length=40)]


class NoteQuote(Model):
    note_id: NoteId
    title: str
    event_date: Date
    place: str
    quote: str


class Proposal(Model):
    values: Values
    source: NoteQuote


class RefusedValue(Model):
    name: InputName
    reason: Literal["unit", "currency"]
    source: NoteQuote


class ModelInput(Model):
    name: InputName
    values: Values
    state: Literal["blank", "proposed", "approved", "typed"]
    source: NoteQuote | None
    proposals: list[Proposal]


class NavModel(Model):
    """`notes/<user_key>/models/<model_id>.json`."""

    model_id: ModelId
    version: int = Field(ge=1)
    name: Title
    company: CompanyOption
    currency: Currency
    metal: str = Field(min_length=1, max_length=40)
    unit: Unit
    first_year: int = Field(ge=2000, le=2100)
    years: int = Field(ge=1, le=40)
    inputs: list[ModelInput] = Field(min_length=8, max_length=8)
    refused: list[RefusedValue]
    created_at: DateTime
    changed_at: DateTime


class NavResult(Model):
    revenue: list[float]
    operating_cost: list[float]
    capital_spending: list[float]
    before_tax: list[float]
    tax: list[float]
    cash_flow: list[float]
    nav_mine: float
    net_debt: float
    nav_company: float
    shares: float
    nav_per_share: float
    price_changes: list[float]
    rates: list[float]
    sensitivity: list[list[float | None]]


# --- The draft ----------------------------------------------------------------------

SectionKey = Literal[
    "summary",
    "rating_and_target",
    "company",
    "industry",
    "management",
    "mine",
    "financial_position",
    "valuation",
    "risks",
    "missing",
    "sources",
]


class DraftSentence(Model):
    text: str
    citations: list[Annotated[int, Field(ge=1)]]


class DraftSection(Model):
    key: SectionKey
    state: Literal["written", "no_source", "blank"]
    sentences: list[DraftSentence]


class DraftSource(Model):
    no: int = Field(ge=1)
    note_id: NoteId
    title: str
    event_date: Date
    places: list[str]


class Draft(Model):
    """`notes/<user_key>/drafts/<draft_id>.json`."""

    draft_id: DraftId
    created_at: DateTime
    status: Literal["writing", "ready", "failed"]
    model: NavModel
    result: NavResult
    sections: list[DraftSection]
    sources: list[DraftSource]


class NoteTurn(Model):
    """`notes/<user_key>/turns/<turn_id>.json`."""

    turn: Turn
    note_ids: list[NoteId]


# --- Requests and replies of the API ---------------------------------------------------


class NoteSummary(Model):
    note_id: str
    version: int = Field(ge=1)
    source: NoteSource
    title: str
    kind: NoteKind
    event_date: str
    company: CompanyOption | None
    people: str
    page_count: int | None
    seconds: float | None
    status: NoteStatus
    reason: NoteReason | None
    left_out: int = Field(ge=0)
    restricted: bool
    erased_on: str | None


class NoteItem(NoteSummary):
    excerpt: str


class NoteLimits(Model):
    typed_chars: int
    typed_a_day: int
    typed_today: int
    pdf_pages: int
    pdf_mb: int
    pdf_a_day: int
    pdf_today: int
    recording_minutes: int
    recording_mb: int
    recordings_a_day: int
    recordings_today: int


class NoteList(Model):
    items: list[NoteItem]
    deleted: list[NoteSummary]
    total: int = Field(ge=0)
    limits: NoteLimits


class NoteUse(Model):
    kind: Literal["model", "draft"]
    id: str
    name: str
    created_at: str


class NoteDetail(NoteSummary):
    text: str | None
    parts: list[Part] | None
    speakers: list[str]
    changed_at: str
    used_by: list[NoteUse]


class NoteChange(Model):
    version: int = Field(ge=1)
    title: Title
    kind: NoteKind
    event_date: Date
    company_key: str | None
    people: People
    text: str | None = None
    part_texts: list[Annotated[str, StringConstraints(max_length=20_000)]] | None = None
    speakers: Annotated[list[SpeakerName], Field(max_length=36)] | None = None


class ModelSummary(Model):
    model_id: str
    name: str
    company: CompanyOption
    currency: str
    changed_at: str
    waiting: int = Field(ge=0)
    nav_per_share: float | None
    restricted: bool


class ModelList(Model):
    items: list[ModelSummary]


class ModelRequest(Model):
    name: Title
    company_key: str
    currency: Currency
    metal: str = Field(min_length=1, max_length=40)
    unit: Unit
    first_year: int = Field(ge=2000, le=2100)
    years: int = Field(ge=1, le=40)


class InputChange(Model):
    name: InputName
    values: Values | None = None
    proposal: Annotated[int, Field(ge=0)] | None = None


class ModelChange(Model):
    version: int = Field(ge=1)
    name: Title | None = None
    inputs: list[InputChange] = Field(default=[], max_length=8)


class ModelDetail(Model):
    model: NavModel
    waiting: list[InputName]
    result: NavResult | None


class DraftRequest(Model):
    model_id: ModelId


class DraftSummary(Model):
    draft_id: str
    model_id: str
    model_name: str
    company: CompanyOption
    created_at: str
    status: Literal["writing", "ready", "failed"]
    model_changed: bool
    restricted: bool


class DraftList(Model):
    items: list[DraftSummary]


class DraftDetail(Model):
    draft: Draft
    model_changed: bool
