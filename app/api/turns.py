"""Turn routes and the event stream.

Rules: docs/specs/08-turns-and-records.md.
"""

import json
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Path
from fastapi.responses import StreamingResponse

from app import clock
from app.api.errors import (
    FORBIDDEN,
    INVALID,
    NOT_FOUND,
    NOT_SIGNED_IN,
    RATE_LIMITED,
    ApiError,
)
from app.auth.guards import require_user
from app.facts import lookups
from app.facts.companies import find_companies
from app.models.answer import Turn
from app.models.api import FeedbackRequest, TurnAccepted, TurnRequest, User
from app.models.records import EventRecord, Feedback
from app.policy.snapshot import current_snapshot
from app.records import history, store
from app.turns import limits, runner

router = APIRouter(prefix="/api/turns", tags=["turns"])

TurnId = Annotated[str, Path(pattern=r"^[0-9a-f\-]{36}$")]


def _is_valid(body: TurnRequest) -> bool:
    """The rules of the schema `TurnRequest` that no single field can hold."""
    has_question = bool(body.question and body.question.strip())
    if body.question is not None and not has_question:
        return False
    if body.action == "topic_search":
        shape = has_question
    elif body.action:
        shape = not has_question and body.scope is not None
    else:
        shape = has_question
    if not shape or body.company_key is None:
        return shape
    # The matching rule finds a company key that the company list has, and no other.
    known = {key for mention in find_companies(body.company_key) for key in mention.company_keys}
    return has_question and body.company_key in known


async def _save(
    kind: Literal["feedback", "copy"], turn_id: str, user: User, feedback: Feedback | None
) -> None:
    if not runner.owns_turn(user.user_key, turn_id):
        raise ApiError(404, "not_found")
    await store.save_event(
        EventRecord(
            record_version=1,
            event_id=str(uuid.uuid4()),
            turn_id=turn_id,
            user_key=user.user_key,
            at=clock.to_text(clock.now()),
            kind=kind,
            feedback=feedback,
        )
    )


async def _recorded(turn_id: str, user: User) -> Turn:
    entry = store.entry(turn_id)
    if entry is None or entry.user_key != user.user_key:
        raise ApiError(404, "not_found")
    (turn,) = await history.read_turns([entry])
    return turn


@router.post(
    "",
    operation_id="createTurn",
    status_code=202,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **INVALID, **RATE_LIMITED},
)
async def create_turn(body: TurnRequest, user: User = Depends(require_user)) -> TurnAccepted:
    if not _is_valid(body):
        raise ApiError(422, "invalid_request")
    if body.conversation_id is not None and not runner.owns_conversation(
        user.user_key, body.conversation_id
    ):
        raise ApiError(404, "not_found")
    if body.scope:
        try:
            lookups.readable_report(current_snapshot(), user.role, body.scope.document_id)
        except lookups.ReportNotFound:
            raise ApiError(404, "not_found") from None
        except lookups.ReportRestricted:
            pass  # the turn declines, and its record holds the hit
    wait_s = limits.take_turn(user.user_key)
    if wait_s is not None:
        raise ApiError(429, "rate_limited", headers={"Retry-After": str(wait_s)})
    shown = runner.start(user, body).shown
    return TurnAccepted(turn_id=shown.turn_id, conversation_id=shown.conversation_id)


@router.get(
    "/{turn_id}", operation_id="getTurn", responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND}
)
async def get_turn(turn_id: TurnId, user: User = Depends(require_user)) -> Turn:
    running = runner.find(turn_id)
    if running and running.user_key == user.user_key and store.entry(turn_id) is None:
        return running.shown  # it runs, or it failed and has no record
    return await _recorded(turn_id, user)


@router.get(
    "/{turn_id}/events",
    operation_id="streamTurn",
    response_class=StreamingResponse,
    responses={
        200: {"description": "The event stream.", "content": {"text/event-stream": {}}},
        **NOT_SIGNED_IN,
        **FORBIDDEN,
        **NOT_FOUND,
    },
)
async def stream_turn(
    turn_id: TurnId,
    last_event_id: Annotated[int | None, Header(alias="Last-Event-ID", ge=0)] = None,
    user: User = Depends(require_user),
) -> StreamingResponse:
    running = runner.find(turn_id)
    if running and running.user_key == user.user_key:
        events = runner.stream(running, last_event_id or 0)
    else:
        turn = await _recorded(turn_id, user)
        done = runner.as_event(1, "done", json.dumps(turn.as_json(), ensure_ascii=False))
        return StreamingResponse(iter([done]), media_type="text/event-stream")
    return StreamingResponse(events, media_type="text/event-stream")


@router.post(
    "/{turn_id}/feedback",
    operation_id="sendFeedback",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **INVALID},
)
async def send_feedback(
    turn_id: TurnId, body: FeedbackRequest, user: User = Depends(require_user)
) -> None:
    feedback = Feedback(rating=body.rating, reason=body.reason, comment=body.comment)
    await _save("feedback", turn_id, user, feedback)


@router.post(
    "/{turn_id}/copy",
    operation_id="recordCopy",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND},
)
async def record_copy(turn_id: TurnId, user: User = Depends(require_user)) -> None:
    await _save("copy", turn_id, user, None)
