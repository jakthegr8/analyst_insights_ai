"""Turn routes and the event stream. Stub: S6 builds the bodies.

Rules: docs/specs/08-turns-and-records.md.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path
from fastapi.responses import StreamingResponse

from app.api.errors import FORBIDDEN, INVALID, NOT_FOUND, NOT_SIGNED_IN, RATE_LIMITED
from app.auth.guards import require_user
from app.models.answer import Turn
from app.models.api import FeedbackRequest, TurnAccepted, TurnRequest, User

router = APIRouter(prefix="/api/turns", tags=["turns"])

TurnId = Annotated[str, Path(pattern=r"^[0-9a-f\-]{36}$")]

_NOT_BUILT = "S6 builds the turn routes"


@router.post(
    "",
    operation_id="createTurn",
    status_code=202,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **INVALID, **RATE_LIMITED},
)
async def create_turn(body: TurnRequest, user: User = Depends(require_user)) -> TurnAccepted:
    raise NotImplementedError(_NOT_BUILT)


@router.get(
    "/{turn_id}", operation_id="getTurn", responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND}
)
async def get_turn(turn_id: TurnId, user: User = Depends(require_user)) -> Turn:
    raise NotImplementedError(_NOT_BUILT)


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
    raise NotImplementedError(_NOT_BUILT)


@router.post(
    "/{turn_id}/feedback",
    operation_id="sendFeedback",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND, **INVALID},
)
async def send_feedback(
    turn_id: TurnId, body: FeedbackRequest, user: User = Depends(require_user)
) -> None:
    raise NotImplementedError(_NOT_BUILT)


@router.post(
    "/{turn_id}/copy",
    operation_id="recordCopy",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND},
)
async def record_copy(turn_id: TurnId, user: User = Depends(require_user)) -> None:
    raise NotImplementedError(_NOT_BUILT)
