"""Sign-in, session and password routes.

Rules: docs/specs/03-accounts-and-sessions.md.
"""

from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from app import clock
from app.api.errors import FORBIDDEN, INVALID, NOT_SIGNED_IN, RATE_LIMITED
from app.auth import accounts, sessions
from app.auth.guards import (
    SESSION_COOKIE,
    check_xsrf,
    require_user,
    set_xsrf_cookie,
    start_session,
)
from app.errors import ApiError
from app.facts import lookups
from app.log import log
from app.models.api import Error, PasswordChangeRequest, SessionState, SignInRequest, User
from app.models.base import Role
from app.policy.snapshot import SnapshotStale, current_snapshot
from app.ports import ports
from app.settings import settings

router = APIRouter(prefix="/api/session", tags=["session"])


async def _report_count(role: Role) -> int:
    """The live reports that the role may read and that no restriction hides."""
    try:
        return (await lookups.report_list(current_snapshot(), role, page_size=1)).total
    except SnapshotStale:
        return 0  # no report can be read now, and the user can still sign in


async def _state(session: sessions.Session) -> SessionState:
    return SessionState(
        user=session.user,
        must_change_password=session.must_change_password,
        expires_at=clock.to_text(session.ends_at()),
        report_count=await _report_count(session.user.role),
        speech=ports().speech is not None,
    )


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
    check_xsrf(request)
    account = await accounts.by_name(body.sign_in_name)
    known: dict[str, Any] = {"user_key": account.user_key} if account else {}
    wait_s = sessions.take_try(request.client.host if request.client else "")
    if wait_s is not None:
        log("sign_in", result="rate_limited", **known)
        raise ApiError(429, "rate_limited", headers={"Retry-After": str(wait_s)})
    result, account = await accounts.check_password(account, body.password, signs_in=True)
    if result != "ok" or account is None:
        log("sign_in", result=result, **known)
        raise ApiError(401, "sign_in_failed")
    request.state.user_key = account.user_key
    return await _state(
        await start_session(response, account, must_change_password=account.must_change_password)
    )


@router.get("", operation_id="getSession", responses={**NOT_SIGNED_IN})
async def get_session(
    request: Request, response: Response, user: User = Depends(require_user)
) -> SessionState:
    session: sessions.Session = request.state.session
    set_xsrf_cookie(response, session.xsrf_token)
    return await _state(session)


@router.delete(
    "", operation_id="signOut", status_code=204, responses={**NOT_SIGNED_IN, **FORBIDDEN}
)
async def sign_out(
    request: Request, response: Response, user: User = Depends(require_user)
) -> None:
    sessions.end(request.state.session, "sign_out")
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    set_xsrf_cookie(response)  # a new value: the next sign-in needs one


@router.post(
    "/password",
    operation_id="changePassword",
    status_code=204,
    responses={**NOT_SIGNED_IN, **FORBIDDEN, **INVALID},
)
async def change_password(
    body: PasswordChangeRequest, request: Request, user: User = Depends(require_user)
) -> None:
    session: sessions.Session = request.state.session
    if (
        body.new_password == body.current_password
        or len(body.new_password) < settings.password_min_chars
    ):
        raise ApiError(422, "invalid_request")
    account = await accounts.by_key(user.user_key)
    if account is None or accounts.is_locked(account):  # a locked account costs no hashing
        raise ApiError(422, "invalid_request")
    # A wrong current password counts like a failed sign-in, so it cannot be guessed here.
    result, account = await accounts.check_password(account, body.current_password, signs_in=False)
    if result != "ok" or account is None:
        raise ApiError(422, "invalid_request")
    new_hash = await accounts.hash_password(body.new_password)
    # Before the write: a sweep of the same moment must not end this session.
    session.password_hashes |= {account.password_hash, new_hash}
    if not await accounts.set_password(user.user_key, account.password_hash, new_hash):
        raise ApiError(422, "invalid_request")
    session.must_change_password = False
    sessions.end_others(session)
