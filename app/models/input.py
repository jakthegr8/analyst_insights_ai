"""Models of `contracts/schemas/input.schema.json`: the files an engineer supplies."""

from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.models.base import (
    CompanyKey,
    Date,
    DateTime,
    DocumentId,
    Model,
    ResearchArea,
    Role,
    Sha256,
    Side,
)


class Company(Model):
    company_key: CompanyKey
    ticker: str = Field(min_length=1, max_length=12)
    exchange: str = Field(min_length=2, max_length=8)
    name: str = Field(min_length=1, max_length=200)
    aliases: list[Annotated[str, StringConstraints(min_length=1)]]
    sector: str
    region: str
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class Analyst(Model):
    analyst_key: str = Field(pattern=r"^[A-Za-z0-9_\-]{1,40}$")
    name: str = Field(min_length=1, max_length=200)


class CoverageRow(Model):
    analyst_key: str
    company_key: CompanyKey
    rating_code: str
    price: float | None = Field(ge=0)
    price_as_of: str | None = None
    price_target: float | None = Field(ge=0)
    currency: str | None = None
    horizon: str | None = None
    industry: str
    as_of: Date


class RestrictedRow(Model):
    company_key: CompanyKey
    effective_from: DateTime
    effective_to: DateTime | None


class EntitlementRow(Model):
    role: Role
    research_areas: list[ResearchArea] = Field(min_length=1)
    doc_kinds: list[str] | None = Field(min_length=1)


class Rating(Model):
    code: str = Field(pattern=r"^[A-Z0-9_]{1,12}$")
    name: str
    aliases: list[str] = []
    meaning: str
    has_price_target: bool
    rated: bool
    horizon: str | None
    order: int = Field(ge=1)


class Account(Model):
    user_key: str = Field(pattern=r"^u_[a-z0-9]{8,32}$")
    sign_in_name: str = Field(pattern=r"^[a-z0-9._\-]{3,64}$")
    password_hash: str = Field(pattern=r"^\$argon2id\$")
    role: Role
    side: Side
    analyst_key: str | None
    status: Literal["active", "locked", "removed"]
    must_change_password: bool
    failed_sign_ins: int = Field(ge=0)
    locked_until: str | None
    creator_id: str
    created_at: DateTime
    last_sign_in_at: str | None
    notes: Literal["samples", "own"] = "samples"


class AccountsFile(Model):
    """`facts/identity/accounts.json`."""

    accounts: list[Account]


class AgentToken(Model):
    user_key: str = Field(pattern=r"^u_[a-z0-9]{8,32}$")
    token_hash: Sha256
    expires_at: DateTime


class AgentTokensFile(Model):
    """`facts/identity/agent_tokens.json`."""

    tokens: list[AgentToken]


class PublishingRecord(Model):
    document_id: DocumentId
    published_at: DateTime
    doc_kind: str
    research_area: ResearchArea
    sector: str | None
    ticker: str | None
    exchange: str | None = None
    lead_analyst_key: str
    title: str | None = None
    region: str | None = None
    language: str | None = None
    report_reason: str | None = None
    industry: str | None = None
    withdrawn: bool = False


class StarterTemplate(Model):
    template_id: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    screen: Literal["ask", "report", "coverage"]
    trigger: Literal[
        "always",
        "new_report_last_7_days",
        "rating_change_last_7_days",
        "company_has_report",
        "my_list_has_upside",
    ]
    text: str = Field(max_length=200)


class UserList(Model):
    """`facts/user_lists/<user_key>.json`."""

    company_keys: list[str]


class EstimateRow(Model):
    company_key: CompanyKey
    metric: str = Field(min_length=1, max_length=40)
    period: str = Field(pattern=r"^(FY|Q[1-4] )[0-9]{4}$")
    value: float
    unit: Literal["per_share", "millions"]
    currency: str | None = None
    previous_value: float | None
    previous_as_of: str | None = None
    as_of: Date
    source_document_id: str | None = None


class ModelFactor(Model):
    name: str = Field(min_length=1, max_length=40)
    score: float = Field(ge=-1, le=1)


class ModelScoreRow(Model):
    company_key: CompanyKey
    score: float = Field(ge=-1, le=1)
    change_1m: float | None
    change_3m: float | None
    factors: list[ModelFactor] = Field(max_length=10)
    as_of: Date


class GlossaryTerm(Model):
    term: str = Field(min_length=1, max_length=60)
    aliases: list[str] = []
    definition: str = Field(min_length=1, max_length=600)
    as_of: Date
