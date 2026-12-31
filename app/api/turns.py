"""Turn routes and the event stream.

Rules: docs/specs/08-turns-and-records.md.
"""

import json
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path
from fastapi.responses import StreamingResponse

from app import clock, texts
from app.api.errors import FORBIDDEN, INVALID, NOT_FOUND, NOT_SIGNED_IN, RATE_LIMITED
from app.auth.guards import require_user
from app.errors import ApiError
from app.facts import lookups
from app.facts.companies import find_companies
from app.models.answer import Turn
from app.models.api import FeedbackRequest, StarterList, TurnAccepted, TurnRequest, User
from app.models.records import EventRecord, Feedback
from app.notes import store as notes_store
from app.policy.snapshot import current_snapshot
from app.ports import ports
from app.records import history, store
from app.turns import limits, runner
from contracts.ports import Unavailable

router = APIRouter(prefix="/api/turns", tags=["turns"])

_COMMENT_MAX_CHARS = 1000  # `feedback.comment` of records.schema.json

TurnId = Annotated[str, Path(pattern=r"^[0-9a-f\-]{36}$")]


def _is_valid(body: TurnRequest) -> bool:
    """The rules of the schema `TurnRequest` that no single field can hold."""
    has_question = bool(body.question and body.question.strip())
    if body.sources != "reports" and (body.scope or body.action):
        return False  # an open report and a topic search are on reports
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


def _limited(wait_s: int | None) -> None:
    if wait_s is not None:
        raise ApiError(429, "rate_limited", headers={"Retry-After": str(wait_s)})


async def _without_personal_data(comment: str) -> str:
    """The comment with each finding replaced, as the pipeline does it for a question."""
    try:
        found = await ports().models.personal_data(comment)
    except Unavailable:
        return "[removed]"  # nothing has looked at the comment, so no record may hold it
    return texts.without_spans(comment, found.spans)[:_COMMENT_MAX_CHARS]


async def _save_event(turn_id: str, user: User, body: FeedbackRequest | None) -> None:
    """One event record: of the feedback in `body`, otherwise of a copy."""
    if not runner.owns_turn(user.user_key, turn_id):
        raise ApiError(404, "not_found")
    _limited(limits.take_event(user.user_key))
    feedback = None
    if body:
        comment = await _without_personal_data(body.comment) if body.comment else body.comment
        entry, held = store.entry(turn_id), runner.find(turn_id)
        if (entry and entry.notes_file) or (held and held.shown.evidence_from != "reports"):
            comment = None  # it may hold words of a note, and an event record is never erased
        feedback = Feedback(rating=body.rating, reason=body.reason, comment=comment)
    await store.save_event(
        EventRecord(
            record_version=1,
            event_id=str(uuid.uuid4()),
            turn_id=turn_id,
            user_key=user.user_key,
            at=clock.to_text(clock.now()),
            kind="feedback" if body else "copy",
            feedback=feedback,
        )
    )


async def _own_turn(turn_id: str, user: User) -> Turn:
    """The turn as it may be shown now. A turn that has ended passes the screen of the history."""
    if not runner.owns_turn(user.user_key, turn_id):
        raise ApiError(404, "not_found")
    if entry := store.entry(turn_id):
        (turn,) = await history.read_turns([entry])
        return turn
    held = runner.find(turn_id)
    if held is None:
        raise ApiError(404, "not_found")
    return runner.shown_now(held)


@router.post(
    "",
    operation_id="createTurn",
    status_code=202,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **INVALID, **RATE_LIMITED},
)
async def create_turn(body: TurnRequest, user: User = Depends(require_user)) -> TurnAccepted:
    if not _is_valid(body) or (
        body.sources != "reports" and notes_store.owner_of(user) is None
    ):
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
    _limited(limits.take_turn(user.user_key))
    shown = runner.start(user, body).shown
    return TurnAccepted(turn_id=shown.turn_id, conversation_id=shown.conversation_id)


@router.get(
    "/{turn_id}", operation_id="getTurn", responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND}
)
async def get_turn(turn_id: TurnId, user: User = Depends(require_user)) -> Turn:
    return await _own_turn(turn_id, user)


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
    turn = await _own_turn(turn_id, user)
    held = runner.find(turn_id)
    # The events of an ended turn are sent again only while the whole turn may still be shown.
    if held and (held.ended_at is None or turn == held.shown):
        events = runner.stream(held, last_event_id or 0)
        return StreamingResponse(events, media_type="text/event-stream")
    done = runner.as_event(1, "done", json.dumps(turn.as_json(), ensure_ascii=False))
    return StreamingResponse(iter([done]), media_type="text/event-stream")


@router.post(
    "/{turn_id}/suggestions",
    operation_id="suggestLater",
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **RATE_LIMITED},
)
async def suggest_later(turn_id: TurnId, user: User = Depends(require_user)) -> StarterList:
    entry = store.entry(turn_id)
    if entry is None or entry.user_key != user.user_key:
        raise ApiError(404, "not_found")
    _limited(limits.take_event(user.user_key))
    return StarterList(items=await runner.suggest_later(user, entry))


@router.post(
    "/{turn_id}/feedback",
    operation_id="sendFeedback",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **INVALID, **RATE_LIMITED},
)
async def send_feedback(
    turn_id: TurnId, body: FeedbackRequest, user: User = Depends(require_user)
) -> None:
    await _save_event(turn_id, user, body)


@router.post(
    "/{turn_id}/copy",
    operation_id="recordCopy",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **RATE_LIMITED},
)
async def record_copy(turn_id: TurnId, user: User = Depends(require_user)) -> None:
    await _save_event(turn_id, user, None)
