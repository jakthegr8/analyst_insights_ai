"""Models of the schemas of `contracts/openapi.yaml`: requests and replies of the HTTP API."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.models.answer import Action, Origin, Scope, Suggestion, Turn
from app.models.base import CompanyKey, Model, ResearchArea, Role, Side

ErrorCode = Literal[
    "sign_in_failed",
    "not_signed_in",
    "password_change_required",
    "xsrf_failed",
    "list_not_editable",
    "not_found",
    "restricted",
    "rate_limited",
    "invalid_request",
    "service_problem",
]


class ErrorDetail(Model):
    code: ErrorCode
    message: str


class Error(Model):
    error: ErrorDetail


class Health(Model):
    status: Literal["ok", "degraded"]


class SignInRequest(Model):
    sign_in_name: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class PasswordChangeRequest(Model):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class User(Model):
    """The signed-in user. `require_user` returns it."""

    user_key: str
    display_name: str
    role: Role
    side: Side
    analyst_key: str | None


class SessionState(Model):
    user: User
    must_change_password: bool
    expires_at: str
    report_count: int = Field(ge=0)
    speech: bool


class SpeechRequest(Model):
    text: str = Field(min_length=1, max_length=5000)


class Transcription(Model):
    text: str


class TurnRequest(Model):
    origin: Origin
    conversation_id: str | None = None
    question: Annotated[str, StringConstraints(min_length=1, max_length=2000)] | None = None
    action: Action | None = None
    scope: Scope | None = None
    company_key: CompanyKey | None = None
    suggestion_id: str | None = None
    suggestions: bool = True  # false: the user turned the follow-up suggestions off


class TurnAccepted(Model):
    turn_id: str
    conversation_id: str


class FeedbackRequest(Model):
    rating: Literal["up", "down"]
    reason: Literal["wrong_fact", "wrong_source", "missing", "not_useful", "other"] | None = None
    comment: Annotated[str, StringConstraints(max_length=1000)] | None = None


class ConversationSummary(Model):
    conversation_id: str
    title: str
    started_at: str
    turn_count: int = Field(ge=1)
    document_id: str | None  # the report of the latest question that covered one report


class ConversationList(Model):
    items: list[ConversationSummary]


class Conversation(Model):
    conversation_id: str
    turns: list[Turn]


class StarterList(Model):
    items: list[Suggestion] = Field(max_length=3)


class CompanyOption(Model):
    company_key: str
    name: str
    ticker: str


class CompanyOptionList(Model):
    items: list[CompanyOption] = Field(max_length=10)


class ReportListItem(Model):
    document_id: str
    title: str
    doc_kind: str
    published_at: str
    company_names: list[str]
    tickers: list[str]
    sector: str | None
    region: str | None
    report_reason: str | None
    industry: str | None
    subject: str | None
    frequency: str | None
    series: str | None
    page_count: int = Field(ge=1)
    has_summary: bool


class ReportList(Model):
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    items: list[ReportListItem]


class AnalystOption(Model):
    analyst_key: str
    name: str


class ReportFacets(Model):
    research_areas: list[ResearchArea]
    doc_kinds: list[str]
    report_reasons: list[str]
    sectors: list[str]
    industries: list[str]
    subjects: list[str]
    frequencies: list[str]
    series: list[str]
    regions: list[str]
    analysts: list[AnalystOption]


class KeyFact(Model):
    name: Literal[
        "rating", "previous_rating", "price_target", "previous_price_target", "price", "horizon"
    ]
    value: str
    page: int = Field(ge=1)


class ReportSummary(Model):
    source: Literal["analyst", "generated"]
    text: str
    page_from: int | None
    page_to: int | None


class NewerReport(Model):
    document_id: str
    title: str
    published_at: str


class ReportDetail(Model):
    document_id: str
    version: int = Field(ge=1)
    title: str
    headline: str | None
    doc_kind: str
    published_at: str
    report_date: str
    company: CompanyOption | None
    stated_company: str | None
    mentioned_companies: list[CompanyOption]
    sector: str | None
    region: str | None
    report_reason: str | None
    industry: str | None
    subject: str | None
    frequency: str | None
    series: str | None
    analysts: list[AnalystOption]
    page_count: int = Field(ge=1)
    has_summary: bool
    summary: ReportSummary | None
    key_facts: list[KeyFact]
    newer_report: NewerReport | None


class CoverageListRow(Model):
    """The schema `CoverageRow` of the API. `app.models.input.CoverageRow` is the file row."""

    company_key: str
    company_name: str
    ticker: str
    sector: str | None
    restricted: bool
    rating_code: str | None
    rating_name: str | None
    price_target: float | None
    previous_price_target: float | None
    currency: str | None
    last_report_at: str | None
    last_report_id: str | None
    analyst_key: str | None
    analyst_name: str | None
    model_score: float | None


class RatingOption(Model):
    rating_code: str
    rating_name: str


class RatingCount(RatingOption):
    count: int = Field(ge=0)


class CoverageFacets(Model):
    sectors: list[str]
    ratings: list[RatingOption]
    analysts: list[AnalystOption]


class CoverageList(Model):
    as_of: str
    model_scores_as_of: str | None
    rows: list[CoverageListRow]
    rating_mix: list[RatingCount]
    restricted_count: int = Field(ge=0)
    facets: CoverageFacets


class MyList(Model):
    editable: bool
    companies: list[CompanyOption]


class MyListRequest(Model):
    company_keys: list[str] = Field(max_length=200)


class BriefItem(Model):
    kind: Literal["new_report", "rating_change", "target_change", "estimate_change", "score_change"]
    company_key: str
    company_name: str
    ticker: str
    text: str
    as_of: str
    document_id: str | None
    question: str | None


class Brief(Model):
    has_names: bool
    items: list[BriefItem] = Field(max_length=8)
    restricted: list[str]
