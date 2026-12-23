"""The answer pipeline. Stub: S5 builds it (docs/specs/06-answering.md).

`run_turn` runs one turn to its end. It sets the parts of `context.turn.shown`
that it decides (status, path, source line, sources, facts, decline, checks),
releases every block through `release_block`, and calls `emit` for every other
event of the stream. The suggestions, the record and the event `done` follow
in `app/turns/`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from app import clock, texts
from app.models.answer import Decline, DeclineReason, Plan, RouterOutput, Turn
from app.models.api import TurnRequest, User
from app.models.records import ClaimResult, ClauseModel, Control, FromSuggestion, Retrieved
from app.turns.release import Emit, LiveTurn


@dataclass
class TurnContext:
    """What a turn starts with."""

    turn: LiveTurn  # `shown` has the status `running`
    user: User
    request: TurnRequest
    # The earlier turns of the conversation as shown, oldest first: the last 3 at most.
    history: list[Turn] = field(default_factory=list)
    from_suggestion: FromSuggestion | None = None


@dataclass
class TurnOutcome:
    """The data of the turn record that only the pipeline knows."""

    decline_reason: DeclineReason | None
    control: Control
    router: RouterOutput | None = None
    plan: Plan | None = None
    filters: list[list[ClauseModel]] = field(default_factory=list)
    retrieved: list[Retrieved] = field(default_factory=list)
    claims: list[ClaimResult] = field(default_factory=list)
    # The passages that went to the writer, as the search returned them: for the suggester.
    passages: list[Mapping[str, Any]] = field(default_factory=list)
    prompts: dict[str, str] = field(default_factory=dict)  # prompt name to prompt version
    models: dict[str, str] = field(default_factory=dict)  # role to model name and version
    timings_ms: dict[str, float] = field(default_factory=dict)  # step name to milliseconds
    tokens: dict[str, dict[str, int]] = field(default_factory=dict)  # role to input and output
    fault: str | None = None  # the class of an unexpected fault, and no message of it


async def run_turn(context: TurnContext, emit: Emit) -> TurnOutcome:
    """Run one turn to its end. Never raises: a fault ends the turn with "Service problem"."""
    # Not built: the turn ends as a fault ends it. S5 replaces this body.
    decline = Decline(
        reason="service_problem", text=texts.text("decline.service_problem"), offer=None
    )
    shown = context.turn.shown
    shown.status = "declined"
    shown.decline = decline
    await emit("decline", decline.as_json())
    return TurnOutcome(
        decline_reason="service_problem",
        control=Control(
            snapshot_at=clock.to_text(clock.now()),
            snapshot_age_s=0,
            restricted_hits=[],
            degraded=[],
        ),
        fault="NotImplementedError",
    )
