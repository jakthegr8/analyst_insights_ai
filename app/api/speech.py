"""The voice that reads an answer, and the recogniser that writes a spoken question.

Neither the text nor the sound is stored or logged. Rules: docs/specs/09-web-ui.md, "A question
can be spoken, and an answer read aloud".
"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Response

from app import clock
from app.api.errors import FORBIDDEN, INVALID, NOT_FOUND, NOT_SIGNED_IN, RATE_LIMITED, UNAVAILABLE
from app.auth.guards import require_user
from app.errors import ApiError
from app.models.api import SpeechRequest, Transcription, User
from app.policy.snapshot import current_lists
from app.ports import ports
from app.settings import settings
from app.turns import limits
from contracts.ports import Speech, Unavailable

router = APIRouter(prefix="/api/speech", tags=["support"])

SOUND_PATH = "/api/speech/transcription"  # `app/main.py` lets a larger body in here
_REPLIES = {
    **NOT_SIGNED_IN,
    **FORBIDDEN,
    **NOT_FOUND,
    **INVALID,
    **RATE_LIMITED,
    **UNAVAILABLE,
}


def _service(user: User = Depends(require_user)) -> Speech:
    speech = ports().speech
    if speech is None:
        raise ApiError(404, "not_found")
    wait_s = limits.take_speech(user.user_key)
    if wait_s is not None:
        raise ApiError(429, "rate_limited", headers={"Retry-After": str(wait_s)})
    return speech


# shortcut: the cost of speech is in no record, so a restart forgets what the day spent on it.
# Write a record of it when speech is a real part of the daily cost.
def _add_cost(usd: float) -> None:
    limits.add_cost(clock.now(), usd)


@router.post(
    "",
    operation_id="readAloud",
    response_class=Response,
    responses={
        200: {
            "description": "The spoken text.",
            "content": {"audio/mpeg": {"schema": {"type": "string", "format": "binary"}}},
        },
        **_REPLIES,
    },
)
async def read_aloud(body: SpeechRequest, speech: Speech = Depends(_service)) -> Response:
    try:
        sound = await speech.say(body.text)
    except Unavailable:
        raise ApiError(503, "service_problem") from None
    _add_cost(len(body.text) * settings.speech_usd_per_million_chars / 1_000_000)
    return Response(sound, media_type="audio/mpeg")


def _names() -> list[str]:
    """The tickers and the names that a question can hold."""
    return [
        name for company in current_lists().companies for name in (company.ticker, company.name)
    ]


@router.post("/transcription", operation_id="transcribe", responses=_REPLIES)
async def transcribe(
    audio: Annotated[bytes, Body(media_type="audio/*", min_length=1)],
    speech: Speech = Depends(_service),
) -> Transcription:
    try:
        heard = await speech.hear(audio, _names())
    except Unavailable:
        raise ApiError(503, "service_problem") from None
    _add_cost(heard.seconds * settings.transcription_usd_per_hour / 3600)
    return Transcription(text=heard.text)
