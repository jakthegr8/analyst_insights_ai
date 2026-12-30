"""Models of `contracts/schemas/loading.schema.json`: what the loader and the fetch tool write."""

from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints

from app.models.base import CompanyKey, Date, DateTime, DocumentId, Model, ResearchArea, Sha256

ReportType = Literal[
    "Initiating Coverage", "Industry Reports", "Top Picks", "Quarterly Results", "Flash Reports"
]
ReviewId = Annotated[str, StringConstraints(pattern=r"^rv_[0-9a-f]{32}$")]


class Passage(Model):
    """One document of the search index."""

    passage_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{1,64}_v[0-9]+_[0-9]{4}$")
    document_id: DocumentId
    version: int = Field(ge=1)
    load_job_id: str
    collection: Literal["published"]
    content_type: Literal[
        "prose", "table", "chart", "key_points", "doc_summary", "disclosure", "transcript"
    ]
    company_keys: list[CompanyKey]
    research_area: ResearchArea | None
    sector: str | None
    region: str | None
    doc_kind: str
    language: str
    author_ids: list[str]
    tickers: list[Annotated[str, StringConstraints(pattern=r"^[a-z0-9.\-]{1,12}$")]]
    published_at: DateTime
    as_of: Date
    report_date: Date
    report_currency: str | None
    title: str
    text: str = Field(min_length=1)
    text_exact: str = Field(min_length=1)
    answer_text: str
    page_from: int = Field(ge=1)
    page_to: int = Field(ge=1)
    draft: bool
    number_source: bool
    view: Literal["firm", "management", "third_party", "mixed"]
    # Stored in the passage file and in the index. A search result never returns it.
    vector: list[float] | None = Field(
        default=None, min_length=1024, max_length=1024, exclude_if=lambda value: value is None
    )


class StoredPart(Model):
    kind: Literal["legal"]
    page_from: int = Field(ge=1)
    page_to: int = Field(ge=1)
    text: str


class ParserInfo(Model):
    name: str
    version: str


class EmbeddingInfo(Model):
    model: str
    dimensions: Literal[1024]


class PassageEntry(Model):
    seq: int = Field(ge=1)
    section_path: list[str]
    tokens: int = Field(ge=1, le=1024)
    index_doc: Passage


class PassageFile(Model):
    """`passages/<document_id>/v<version>.json`."""

    document_id: str
    version: int = Field(ge=1)
    load_job_id: str
    file_hash: Sha256
    text_hash: Sha256
    page_count: int = Field(ge=1)
    token_count: int = Field(ge=0)
    parser: ParserInfo
    embedding: EmbeddingInfo
    passage_count: int = Field(ge=0)
    passages: list[PassageEntry]
    stored_parts: list[StoredPart]


class BoxReading(Model):
    rating_code: str | None
    price_target: float | None
    currency: str | None
    horizon: str | None
    price: float | None
    price_date: str | None
    ticker: str | None
    exchange: str | None
    sector: str | None


class ReportBox(Model):
    """One row of `facts/report_box.jsonl`."""

    document_id: str
    version: int = Field(ge=1)
    company_key: str | None
    published_at: DateTime
    page: Literal[1]
    box: BoxReading
    pdf_reading: BoxReading
    html_reading: BoxReading | None
    differences: list[str]


class _PageFacts(Model):
    """What the first pages of a report state. Null: they do not state it."""

    # First: a model writes the fields in this order, and the subject decides the rest.
    subject: (
        Literal["Company", "Sector", "Economy and markets", "Fund", "Securities offering"] | None
    ) = None
    headline: str | None = None
    report_date: str | None = None  # a model can write a month alone: the check drops it
    company_name: str | None = None
    ticker: str | None = None
    sector: str | None = None
    analysts: list[str] = []
    rating: str | None = None
    previous_rating: str | None = None
    price_target: float | None = None
    previous_price_target: float | None = None
    currency: str | None = None
    frequency: Literal["Daily", "Weekly", "Monthly", "Quarterly", "Annual"] | None = None
    series: str | None = None


class StatedOnFirstPages(_PageFacts):
    """The reply of the model."""

    # The last four are none of the report types: a small model that has no name for such a report
    # takes a type instead. An industry report is one whose subject is a sector: code sets it.
    report_type: (
        Literal[
            "Initiating Coverage",
            "Quarterly Results",
            "Flash Reports",
            "Top Picks",
            "Company Profile",
            "Short Report",
            "Offering Document",
            "Other",
        ]
        | None
    ) = None


class FirstPages(_PageFacts):
    """The same after the checks of `app/loading/first_pages.py`, as the catalogue row holds it."""

    prompt_version: str = Field(min_length=1)
    report_type: ReportType | None = None
    report_date: Date | None = None
    facts_page: int | None = Field(default=None, ge=1, le=3)


class QuarterValue(Model):
    quarter: int = Field(ge=1, le=4)
    fiscal_year: int = Field(ge=1990, le=2100)
    value: float


ResultUnit = Literal["amount", "per_share", "percent", "number"]


class ResultMeasure(Model):
    """One measure of the quarter, such as revenue, with what the report compares it with."""

    name: str = Field(min_length=1)
    kind: Literal["revenue", "eps", "other"]
    unit: ResultUnit
    unit_label: str | None = None
    lower_is_better: bool = False
    page: int = Field(ge=1)
    actual: float
    estimate: float | None = None
    consensus: float | None = None
    year_ago: float | None = None
    stated_growth: float | None = None
    earlier: list[QuarterValue] = []
    earlier_page: int | None = Field(default=None, ge=1)


class ResultReason(Model):
    text: str = Field(min_length=1)
    driver: Literal[
        "demand", "prices", "costs", "currency", "weather", "credit", "deal", "operations", "other"
    ]
    effect: Literal["helped", "hurt"]
    view: Literal["firm", "management"]
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)


class ResultOneOff(Model):
    text: str = Field(min_length=1)
    eps_effect: float | None = None
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)


class ResultSegment(Model):
    name: str = Field(min_length=1)
    actual: float
    year_ago: float | None = None


class ResultSegments(Model):
    title: str = Field(min_length=1)
    measure: str = Field(min_length=1)
    unit: ResultUnit
    unit_label: str | None = None
    page: int = Field(ge=1)
    rows: list[ResultSegment]


class ResultGuidance(Model):
    name: str = Field(min_length=1)
    period: str = Field(min_length=1)
    unit: ResultUnit
    unit_label: str | None = None
    page: int = Field(ge=1)
    low: float
    high: float
    previous_low: float | None = None
    previous_high: float | None = None
    change: Literal["raised", "lowered", "held", "new"] | None = None
    our_estimate: float | None = None
    estimate_page: int | None = Field(default=None, ge=1)


class ResultEstimateChange(Model):
    name: str = Field(min_length=1)
    period: str = Field(min_length=1)
    unit: ResultUnit
    unit_label: str | None = None
    page: int = Field(ge=1)
    before: float
    now: float


class ResultWatch(Model):
    text: str = Field(min_length=1)
    kind: Literal["event", "management", "risk"]
    page: int = Field(ge=1)
    quote: str = Field(min_length=1)


class ResultRisk(Model):
    text: str = Field(min_length=1)
    page: int = Field(ge=1)


class _Results(Model):
    """What a report states on the results of one quarter."""

    # First: a model writes the fields in this order, and the quarter decides the rest.
    quarter: int | None = Field(default=None, ge=1, le=4)
    fiscal_year: int | None = Field(default=None, ge=1990, le=2100)
    currency: str | None = None
    measures: list[ResultMeasure] = []
    reasons: list[ResultReason] = []
    one_offs: list[ResultOneOff] = []
    segments: ResultSegments | None = None
    guidance: list[ResultGuidance] = []
    estimate_changes: list[ResultEstimateChange] = []
    watch: list[ResultWatch] = []
    general_risks: list[ResultRisk] = []


class StatedResults(_Results):
    """The reply of the model."""


class ReportResults(_Results):
    """One row of `facts/results.jsonl`: the same after the checks of `app/loading/results.py`.

    Without a quarter or a measure it only tells that the report was read."""

    document_id: str
    version: int = Field(ge=1)
    prompt_version: str = Field(min_length=1)


class Filing(Model):
    """A results release that a company filed with the SEC, before it is read."""

    document_id: str = Field(pattern=r"^SEC-[0-9]{10}-[0-9]{2}-[0-9]{6}$")  # its number there
    version: Literal[1]  # a filing never changes: a correction is another filing
    published_at: DateTime
    title: str = Field(min_length=1)
    url: str = Field(pattern=r"^https://www\.sec\.gov/Archives/edgar/data/[^\s]+$")
    company_key: str | None  # None for a company that only the reports name
    company_name: str = Field(min_length=1)
    ticker: str | None


class Release(Filing, _Results):
    """One row of `facts/releases.jsonl`: a filing and what it states."""

    named_company_keys: list[str]
    prompt_version: str = Field(min_length=1)


class CatalogDocument(Model):
    """One row of `facts/catalog/documents.jsonl`."""

    document_id: str
    version: int = Field(ge=1)
    status: Literal["loading", "live", "replaced", "withdrawn", "failed"]
    file_hash: Sha256
    text_hash: str | None
    metadata_hash: Sha256
    loader_version: str = Field(min_length=1)
    format: Literal["pdf"]
    load_job_id: str
    loaded_at: DateTime
    published_at: DateTime
    report_date: Date
    title: str
    doc_kind: str
    collection: Literal["published"]
    company_keys: list[str]
    named_company_keys: list[str]
    tickers: list[str]
    research_area: ResearchArea | None
    sector: str | None
    region: str | None
    # Not required: a row that was written before these two fields existed has neither.
    report_reason: str | None = None
    industry: str | None = None
    first_pages: FirstPages | None = None  # the same: an older row does not have it
    language: str
    author_ids: list[str]
    page_count: int = Field(ge=1)
    has_html: bool
    has_analyst_summary: bool
    summary_passage_id: str | None

    @property
    def is_quarterly(self) -> bool:
        """On the results of a quarter: as a model read the first pages, or else as the
        publishing record names the reason."""
        said = self.first_pages.report_type if self.first_pages else None
        return (said or self.report_reason) in ("Quarterly Results", "Earnings update")


class ReviewItem(Model):
    """`facts/review/<review_id>.json`."""

    review_id: ReviewId
    opened_at: DateTime
    kind: Literal[
        "box_difference",
        "date_difference",
        "duplicate_content",
        "company_not_found",
        "research_area_missing",
        "no_text",
        "summary_rejected",
        "count_mismatch",
        "restricted_in_answer",
        "own_view_in_answer",
    ]
    document_id: str | None
    version: int | None
    turn_id: str | None = None
    detail: dict[str, Any]


class ReviewClosure(Model):
    """`facts/review/closed/<review_id>.json`."""

    review_id: ReviewId
    closed_at: DateTime
    closed_by: str = Field(min_length=1, max_length=100)
    note: str = Field(max_length=500)


class RunStart(Model):
    """`facts/runs/<job_id>.json`."""

    job_id: str = Field(pattern=r"^(load|fetch)_[0-9]{8}_[0-9]{2,4}$")
    started_at: DateTime
    seen_at: DateTime


class LoadOutcome(Model):
    document_id: str
    file_hash: Sha256
    outcome: Literal[
        "loaded",
        "new_version",
        "unchanged",
        "unchanged_text",
        "duplicate_content",
        "failed",
        "withdrawn",
    ]
    version: int | None
    duplicate_of: str | None
    passage_count: int | None
    error: str | None


class FetchedFile(Model):
    name: str
    outcome: Literal["copied", "unchanged", "skipped", "failed"]
    reason: (
        Literal[
            "not_a_report_file",
            "invalid_name",
            "malware_flagged",
            "too_large",
            "duplicate_name",
            "download_failed",
            "size_mismatch",
            "store_failed",
            "invalid_publishing_record",
            "read_failed",
        ]
        | None
    )
    size: int | None = Field(ge=0)


class FetchJob(Model):
    """`records/fetches/<fetch_job_id>.json`, of the SharePoint tool or of the release tool."""

    fetch_job_id: str = Field(pattern=r"^fetch_[0-9]{8}_[0-9]{2,4}$")
    started_at: DateTime
    ended_at: DateTime
    folder: str
    error: Literal["source_unavailable", "already_running"] | None
    counts: dict[str, Any]
    files: list[FetchedFile]


class LoadJob(Model):
    """`records/loads/<load_job_id>.json`."""

    load_job_id: str = Field(pattern=r"^load_[0-9]{8}_[0-9]{2,4}$")
    started_at: DateTime
    ended_at: DateTime
    error: Literal["already_running"] | None
    counts: dict[str, Any]
    outcomes: list[LoadOutcome]
