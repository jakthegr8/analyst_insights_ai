"""Sign-in, session and password routes. Stub: S2 builds the bodies.

Rules: docs/specs/03-accounts-and-sessions.md.
"""

from fastapi import APIRouter, Depends, Request, Response

from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN, RATE_LIMITED
from app.auth.guards import require_user
from app.models.api import Error, PasswordChangeRequest, SessionState, SignInRequest, User

router = APIRouter(prefix="/api/session", tags=["session"])

_NOT_BUILT = "S2 builds the session routes"


@router.post(
    "",
    operation_id="signIn",
    responses={
        401: {"model": Error, "description": "Sign-in failed. Code `sign_in_failed`."},
        **FORBIDDEN,
        **INVALID,
        **RATE_LIMITED,
    },
)
async def sign_in(body: SignInRequest, request: Request, response: Response) -> SessionState:
    raise NotImplementedError(_NOT_BUILT)


@router.get("", operation_id="getSession", responses={**NOT_SIGNED_IN})
async def get_session(
    request: Request, response: Response, user: User = Depends(require_user)
) -> SessionState:
    raise NotImplementedError(_NOT_BUILT)


@router.delete(
    "", operation_id="signOut", status_code=204, responses={**NOT_SIGNED_IN, **FORBIDDEN}
)
async def sign_out(
    request: Request, response: Response, user: User = Depends(require_user)
) -> None:
    raise NotImplementedError(_NOT_BUILT)


@router.post(
    "/password",
    operation_id="changePassword",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID},
)
async def change_password(
    body: PasswordChangeRequest, request: Request, user: User = Depends(require_user)
) -> None:
    raise NotImplementedError(_NOT_BUILT)
