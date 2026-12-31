"""Models of `contracts/schemas/records.schema.json`: the files of the area `records`."""

from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from app.models.answer import Claim, DeclineReason, Plan, RouterOutput, Turn
from app.models.base import DateTime, Model, Role, Sha256, Side, Uuid


class ClauseModel(Model):
    """One filter condition, as `contracts.ports.Clause`."""

    field: str
    op: Literal["eq", "in", "not_in", "any_in", "none_in", "gte", "lte"]
    value: Any


class CheckResult(Model):
    check: Literal[
        "citation",
        "number",
        "stale_number",
        "support",
        "entity",
        "restricted",
        "own_view",
        "status",
        "draft",
        "output",
    ]
    result: Literal["pass", "fail", "label"]
    detail: str | float | None


class ClaimResult(Model):
    claim: Claim
    checks: list[CheckResult]
    released: bool
    block_seq: int | None

    @model_validator(mode="before")
    @classmethod
    def _without_numbers(cls, data: Any) -> Any:
        # Until writer prompt 4 a claim held a list `numbers`, which no code read. A record of
        # that time still loads; the list is dropped.
        claim = data.get("claim") if isinstance(data, dict) else None
        if isinstance(claim, dict) and "numbers" in claim:
            kept = {key: value for key, value in claim.items() if key != "numbers"}
            return {**data, "claim": kept}
        return data


class FromSuggestion(Model):
    suggestion_id: str
    kind: str
    template_id: str | None


class Retrieved(Model):
    passage_id: str
    document_id: str
    version: int
    fused_score: float
    ranker_score: float | None
    sent: bool


class Control(Model):
    snapshot_at: DateTime
    snapshot_age_s: float = Field(ge=0)
    restricted_hits: list[
        Literal["question", "router_output", "filter", "passages", "sentence", "history"]
    ]
    degraded: list[
        Literal[
            "router_unavailable",
            "writer_unavailable",
            "support_unavailable",
            "ranker_unavailable",
            "embedding_unavailable",
            "search_unavailable",
            "passage_only_setting",
            "path_off",
        ]
    ]


class Versions(Model):
    app: str
    prompts: dict[str, Any]
    settings_hash: str
    models: dict[str, Any]
    adapters: dict[str, Any]


class TurnRecord(Model):
    """`records/turns/<yyyy>/<mm>/<dd>/<turn_id>.json`."""

    record_version: Literal[1]
    turn_id: str
    conversation_id: str
    user_key: str
    role: Role
    side: Side
    analyst_key: str | None
    created_at: DateTime
    ended_at: DateTime
    from_suggestion: FromSuggestion | None
    router: RouterOutput | None
    plan: Plan | None
    filters: list[list[ClauseModel]]
    retrieved: list[Retrieved]
    claims: list[ClaimResult]
    shown: Turn
    decline_reason: DeclineReason | None
    control: Control
    versions: Versions
    timings_ms: dict[str, Any]
    tokens: dict[str, Any]
    cost_usd: float = Field(ge=0)
    # Of a turn that read notes: the file with its words, and the hash of it at the end of the turn.
    notes_file: str | None = None
    notes_hash: str | None = None

    @field_validator("timings_ms")
    @classmethod
    def _holds_total(cls, value: dict[str, Any]) -> dict[str, Any]:
        if "total" not in value:
            raise ValueError("timings_ms always holds `total`")
        return value


class IndexedTurn(Model):
    """What the list of conversations needs of one turn record."""

    turn_id: str
    conversation_id: str
    user_key: str
    created_at: DateTime
    question: str | None
    document_id: str | None
    searched: bool = False  # a topic search. An index file from before this field has none marked.
    notes_file: str | None = None


class TurnIndex(Model):
    """`records/index/<yyyy>/<mm>/<dd>.json`: the turn records of one UTC day that is over."""

    record_version: Literal[1]
    turns: list[IndexedTurn]


class HiddenConversation(Model):
    """`records/hidden/<conversation_id>.json`: the user deleted the conversation."""

    record_version: Literal[1]
    conversation_id: str
    user_key: str
    at: DateTime


class Feedback(Model):
    rating: Literal["up", "down", "none"]
    reason: Literal["wrong_fact", "wrong_source", "missing", "not_useful", "other"] | None
    comment: str | None = Field(max_length=1000)


class EventRecord(Model):
    """`records/events/<yyyy>/<mm>/<dd>/<event_id>.json`."""

    record_version: Literal[1]
    event_id: Uuid
    turn_id: str
    user_key: str
    at: DateTime
    kind: Literal["feedback", "copy"]
    feedback: Feedback | None


class AdminEvent(Model):
    """`records/admin/<yyyy>/<mm>/<dd>/<event_id>.json`."""

    record_version: Literal[1]
    event_id: Uuid
    at: DateTime
    by: str = Field(min_length=1, max_length=100)
    action: Literal[
        "account_create",
        "account_lock",
        "account_unlock",
        "account_remove",
        "account_reset",
        "account_set_role",
        "account_set_notes",
        "agent_token_create",
        "agent_token_revoke",
        "turn_read",
    ]
    user_key: str
    turn_id: str | None
    detail: dict[str, Any]


class ListStatus(Model):
    """One list file as a build of the policy snapshot found it."""

    path: str
    etag: str | None
    file_hash: Sha256 | None
    size: int | None = Field(ge=0)
    modified_at: DateTime | None
    rows: int | None = Field(ge=0)
    valid: bool


class PolicyEvent(Model):
    """`records/policy/<yyyy>/<mm>/<dd>/<event_id>.json`."""

    record_version: Literal[1]
    event_id: Uuid
    snapshot_at: DateTime
    lists: list[ListStatus]
