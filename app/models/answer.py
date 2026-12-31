"""Models of `contracts/schemas/answer.schema.json`: model replies, and a turn as shown."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from app import texts
from app.models.base import CompanyKey, Date, DateTime, DocumentId, Model, Uuid

View = Literal["firm", "management", "third_party"]
Lookup = Literal[
    "current_rating",
    "rating_history",
    "price_target",
    "coverage_list",
    "count_by_rating",
    "highest_upside",
    "estimate",
    "model_score",
]
DeclineReason = Literal[
    "no_evidence", "restricted", "out_of_scope", "needs_clarification", "service_problem"
]
Origin = Literal["ask", "report", "search", "coverage"]
Action = Literal["summary_short", "summary_long", "topic_search"]
PathName = Literal["A", "B", "C1", "C2", "D", "E", "F", "G", "H", "I", "J"]
EvidenceFrom = Literal["reports", "notes", "both"]
SuggestionKind = Literal["deepen", "compare", "quantify", "challenge"]


# --- What the models return ------------------------------------------------


class Period(Model):
    from_: str | None = Field(alias="from")
    to: str | None
    label: str


class RouterOutput(Model):
    type: Literal[
        "report_question",
        "multi_step",
        "find_by_attributes",
        "find_by_topic",
        "summary_stored",
        "summary_custom",
        "coverage_fact",
        "definition",
        "disclosure",
        "rating_scale",
        "small_talk",
        "sensitive",
    ]
    companies: list[CompanyKey] = Field(max_length=10)
    unresolved_mentions: list[str]
    period: Period | None
    metric: str | None
    document_ref: str | None
    scope: Literal["firm_first", "external_first"]
    time_intent: Literal["current", "history"]
    standalone_question: str = Field(min_length=1, max_length=2000)
    lookup: Lookup | None
    list_owner: Literal["me", "named_analyst", "firm"] | None
    analyst_ref: str | None
    sectors: list[str] = []
    ratings: list[str] = []


class PlanStep(Model):
    step_id: str = Field(pattern=r"^s[1-4]$")
    kind: Literal["search", "lookup"]
    question: str | None
    companies: list[str]
    lookup: Lookup | None
    depends_on: list[str]


class Plan(Model):
    steps: list[PlanStep] = Field(min_length=1, max_length=4)


class FactSource(Model):
    kind: Literal[
        "coverage_list",
        "report_box",
        "catalogue",
        "calculation",
        "estimates_list",
        "model_scores",
        "glossary",
    ]
    document_id: str | None
    page: int | None
    input_fact_ids: list[str]


class Fact(Model):
    fact_id: str = Field(pattern=r"^f[0-9]{1,3}$")
    type: Literal[
        "rating",
        "previous_rating",
        "price_target",
        "previous_price_target",
        "price",
        "upside",
        "horizon",
        "count",
        "total_rated",
        "report_count",
        "estimate",
        "previous_estimate",
        "model_score",
        "model_factor",
        "model_change",
        "definition",
    ]
    rating_code: str | None = None
    metric: str | None = None
    company_key: str | None
    value: float | str
    unit: Literal["per_share", "millions", "percent", "count"] | None
    currency: str | None
    period: str | None
    as_of: Date
    label: str
    source: FactSource


class Claim(Model):
    text: str = Field(min_length=1, max_length=600)
    passage_ids: list[str]
    fact_ids: list[str]
    view: View | None


class SuggestionCandidate(Model):
    text: str = Field(min_length=1, max_length=200)
    kind: SuggestionKind
    passage_ids: list[str]
    fact_types: list[str]


# --- A turn as shown ---------------------------------------------------------


class Suggestion(Model):
    suggestion_id: str
    text: str
    kind: SuggestionKind | Literal["starter"]


class StatedValues(Model):
    """A rating and a price target with their date: as a report stated them, or as in force."""

    rating_name: str | None
    price_target: float | None
    currency: str | None
    as_of: str


class NewerReportRef(Model):
    document_id: str
    published_at: str


class Source(Model):
    no: int = Field(ge=1)
    kind: Literal["passage", "fact", "note"]
    passage_id: str | None
    fact_id: str | None
    document_id: str | None
    version: int | None
    title: str | None
    doc_kind: str | None
    published_at: str | None
    page_from: int | None
    page_to: int | None
    quote: str | None = Field(max_length=400)
    analyst_name: str | None
    stated: StatedValues | None
    current: StatedValues | None
    newer_report: NewerReportRef | None
    label: str | None
    can_open: bool = True  # False: the report names a restricted company and does not open
    whole_report: bool = False  # True: a stored summary that a model wrote, no words of the file
    note_id: str | None = None
    place: str | None = None  # of a note: `Page 14`, `Paragraph 2` or a time
    seconds: float | None = None  # of a recording: where the sound of the passage starts
    note_state: Literal["changed", "deleted"] | None = None  # since the answer was given


class Snippet(Model):
    pre: str
    hit: str
    post: str


class ReportHit(Model):
    document_id: str
    title: str
    doc_kind: str
    published_at: str
    company_names: list[str]
    page_count: int
    page: int | None
    snippet: Snippet | None
    ranker_score: float | None = Field(ge=0, le=4)


class Block(Model):
    seq: int = Field(ge=1)
    kind: Literal["sentence", "passage", "report_hit", "notice"]
    text: str
    citations: list[Annotated[int, Field(ge=1)]]
    view: View | None
    labels: list[
        Literal["stale_number", "older_evidence", "calculated", "partial", "mixed_attribution"]
    ]
    notice_kind: (
        Literal[
            "sentence_removed",
            "older_evidence",
            "partial_summary",
            "passage_only",
            "answer_stopped",
        ]
        | None
    )
    report_hit: ReportHit | None


class OfferOption(Model):
    label: str
    company_key: CompanyKey


class Offer(Model):
    kind: Literal["ask_all_reports", "ask_reports", "clarify"]
    options: list[OfferOption] = Field(max_length=10)


class Decline(Model):
    reason: DeclineReason
    text: str
    offer: Offer | None


class EvidenceGate(Model):
    passed: bool
    top_score: float | None
    kept: int = Field(ge=0)
    dropped: int = Field(ge=0)


class SentenceCounts(Model):
    released: int = Field(ge=0)
    removed: int = Field(ge=0)


class Checks(Model):
    prompt_attack: Literal["passed", "blocked", "unavailable"]
    personal_data: Literal["passed", "blocked", "unavailable"]
    restricted_list: Literal["clear", "blocked"]
    evidence_gate: EvidenceGate | None
    sentences: SentenceCounts


class Scope(Model):
    document_id: DocumentId


class Turn(Model):
    turn_id: Uuid
    conversation_id: Uuid
    created_at: DateTime
    origin: Origin
    question: Annotated[str, StringConstraints(max_length=2000)] | None
    action: Action | None
    scope: Scope | None
    status: Literal["running", "answered", "declined", "failed"]
    path: PathName | None
    label: str
    source_line: str | None
    blocks: list[Block]
    sources: list[Source]
    facts: list[Fact]
    decline: Decline | None
    checks: Checks | None
    suggestions: list[Suggestion] = Field(max_length=3)
    record_saved_at: str | None
    company_key: CompanyKey | None = None  # the company that the user chose in a clarification
    evidence_from: EvidenceFrom = "reports"

    @field_validator("label")
    @classmethod
    def _label_is_the_fixed_text(cls, value: str) -> str:
        if value != texts.TEXTS["label"]:
            raise ValueError("label must be the fixed text `label` of app/texts.py")
        return value
