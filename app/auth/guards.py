"""Request guards: the session, the XSRF token and the password-change rule.

Rules: docs/specs/03-accounts-and-sessions.md.
"""

import asyncio
import contextlib
import logging
import secrets

from fastapi import Request, Response, Security
from fastapi.security import APIKeyCookie

from app import clock
from app.auth import sessions
from app.errors import ApiError
from app.log import log
from app.models.api import User
from app.models.input import Account, Analyst
from app.ports import ports
from app.settings import settings
from contracts.ports import FileMissing

SESSION_COOKIE = "aia_session"
XSRF_COOKIE = "XSRF-TOKEN"
XSRF_HEADER = "X-XSRF-TOKEN"

_SESSION_PATH = "/api/session"
_OPEN_WHILE_CHANGE_IS_DUE = (_SESSION_PATH, "/api/session/password")

# The security scheme `sessionCookie` of the API description.
session_cookie = APIKeyCookie(name=SESSION_COOKIE, scheme_name="sessionCookie", auto_error=False)

_watcher: asyncio.Task[None] | None = None


def set_xsrf_cookie(response: Response, value: str | None = None) -> None:
    """Set the cookie that the front end copies into the header. No value: a new one."""
    response.set_cookie(
        XSRF_COOKIE, value or secrets.token_urlsafe(32), path="/", secure=True, samesite="strict"
    )


def check_xsrf(request: Request, stored: str | None = None) -> None:
    """The header must equal the cookie and, for a signed-in user, the token of the session."""
    header = request.headers.get(XSRF_HEADER, "").encode()
    cookie = request.cookies.get(XSRF_COOKIE, "").encode()
    same = secrets.compare_digest(header, cookie)
    if stored is not None:
        same = same and secrets.compare_digest(header, stored.encode())
    if not header or not same:
        raise ApiError(403, "xsrf_failed")


async def require_user(request: Request, session: str | None = Security(session_cookie)) -> User:
    """The signed-in user of the request. A dependency of every guarded route.

    Without a valid session it raises `ApiError(401, "not_signed_in")`. On a
    request that changes something it then checks the XSRF token. While a
    password change is due it raises `ApiError(403, "password_change_required")`
    on every path but the two session paths.

    It puts the user key on `request.state.user_key`: the `request` line of the
    log reads it there. The session routes read `request.state.session`.
    """
    found = None
    if session:
        # Before any read: a session whose time is over ends also when the accounts file
        # cannot be read, and its request gets 401.
        sessions.end_timed_out()
    if session and sessions.find(session):
        # The watcher reads the accounts file on each of its rounds. A request reads it only
        # when the watcher is late by half a round: with the time of that read, the sessions
        # of a changed account still end within 10 seconds.
        await sessions.sweep(1.5 * _round_s())
        found = sessions.find(session)
    if found is None:
        headers = {}
        if request.method == "GET" and request.url.path == _SESSION_PATH:
            reply = Response()
            set_xsrf_cookie(reply)
            headers = {"set-cookie": reply.headers["set-cookie"]}
        raise ApiError(401, "not_signed_in", headers=headers)

    request.state.user_key = found.user.user_key
    request.state.session = found
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_xsrf(request, found.xsrf_token)
    # Only the start of a request counts: an open event stream does not keep a session alive.
    found.last_request_at = clock.now()
    if found.must_change_password and request.url.path not in _OPEN_WHILE_CHANGE_IS_DUE:
        raise ApiError(403, "password_change_required")
    return found.user


async def _display_name(account: Account) -> str:
    """The name of the linked analyst, otherwise the sign-in name."""
    if account.analyst_key:
        # A list that is missing or not valid must not stop a sign-in.
        with contextlib.suppress(FileMissing, ValueError):
            content = await ports().files.get("facts", "analysts.jsonl")
            for line in content.decode().splitlines():
                if line.strip():
                    analyst = Analyst.model_validate_json(line)
                    if analyst.analyst_key == account.analyst_key:
                        return analyst.name
    return account.sign_in_name


async def user_of(account: Account) -> User:
    return User(
        user_key=account.user_key,
        display_name=await _display_name(account),
        role=account.role,
        side=account.side,
        analyst_key=account.analyst_key,
        notes=account.notes if ports().internal else "off",
    )


async def start_session(
    response: Response, account: Account, *, must_change_password: bool
) -> sessions.Session:
    """Sign the account in: a new session and its two cookies on the reply."""
    user = await user_of(account)
    token, session = sessions.start(user, account.password_hash, must_change_password)
    response.set_cookie(
        SESSION_COOKIE, token, path="/", secure=True, httponly=True, samesite="strict"
    )
    set_xsrf_cookie(response, session.xsrf_token)
    log("sign_in", result="ok", user_key=account.user_key)
    return session


def _round_s() -> float:
    """One round of the watcher: half of the check period, and never over 5 seconds.

    The sessions of a changed account end within 10 seconds (docs/specs/03-accounts-and-sessions.md)
    also when the check period of the snapshot is set longer.
    """
    return min(settings.snapshot_check_every_s / 2, 5.0)


async def _watch() -> None:
    """Ends sessions with no request to notice it: within one round."""
    while True:
        await asyncio.sleep(_round_s())
        try:
            await sessions.sweep()
        except Exception as fault:  # the next round tries again; a request then reads as well
            log("error", level=logging.ERROR, error=type(fault).__name__)


async def startup() -> None:
    """Called once by `app/main.py` when the application starts, after the adapters are set."""
    global _watcher
    _watcher = asyncio.create_task(_watch())


async def shutdown() -> None:
    """Called once by `app/main.py` when the application stops."""
    if _watcher:
        _watcher.cancel()
    sessions.end_all()
