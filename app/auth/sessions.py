"""The sessions, in memory (decision D-06), and the limit of sign-in tries per address.

Rules: docs/specs/03-accounts-and-sessions.md. A restart signs everyone out.
"""

import hashlib
import math
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from app import clock
from app.auth import accounts
from app.log import log
from app.models.api import User
from app.settings import settings

EndCause = Literal["sign_out", "time", "lock", "restart"]

_TRIES_WINDOW = timedelta(minutes=1)


@dataclass
class Session:
    token_hash: str
    user: User
    # The hashes that the account may have while this session lasts. Another one: a reset.
    password_hashes: set[str]
    must_change_password: bool
    xsrf_token: str
    started_at: datetime
    last_request_at: datetime

    def ends_at(self) -> datetime:
        return self.started_at + timedelta(seconds=settings.session_max_s)


_sessions: dict[str, Session] = {}
_tries: dict[str, list[datetime]] = {}
# When a sweep last read the accounts file. Only the time is kept, and no row: a kept row is
# older than a session that signs in after it, and would end that session.
_read_at: datetime | None = None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start(user: User, password_hash: str, must_change_password: bool) -> tuple[str, Session]:
    """A new session and its token. Only the hash of the token is kept."""
    global _read_at
    token = secrets.token_urlsafe(32)
    now = clock.now()
    session = Session(
        token_hash=_hash(token),
        user=user,
        password_hashes={password_hash},
        must_change_password=must_change_password,
        xsrf_token=secrets.token_urlsafe(32),
        started_at=now,
        last_request_at=now,
    )
    _sessions[session.token_hash] = session
    # No read has compared this session with the accounts file: a sweep that read while the
    # sign-in ran did not hold it yet. So the next request reads again.
    _read_at = None
    return token, session


def find(token: str) -> Session | None:
    return _sessions.get(_hash(token))


def any_open() -> bool:
    end_timed_out()
    return bool(_sessions)


def end(session: Session, cause: EndCause) -> None:
    if _sessions.pop(session.token_hash, None):
        log("session_end", user_key=session.user.user_key, cause=cause)


def end_others(session: Session) -> None:
    """End every other session of the same user."""
    for other in list(_sessions.values()):
        if other is not session and other.user.user_key == session.user.user_key:
            end(other, "lock")


def end_all() -> None:
    global _read_at
    for session in list(_sessions.values()):
        end(session, "restart")
    _tries.clear()
    _read_at = None


def end_timed_out() -> None:
    """End each session whose time is over. This reads no file."""
    now = clock.now()
    idle = timedelta(seconds=settings.session_idle_s)
    for session in list(_sessions.values()):
        if now >= session.ends_at() or now >= session.last_request_at + idle:
            end(session, "time")


async def sweep(max_age_s: float = 0) -> None:
    """End each session whose time is over or whose account an administrator changed.

    The two time limits need no file, and are applied first. The accounts file is read, and the
    account rules are applied, only when no sweep has read it within the last `max_age_s`
    seconds.
    """
    global _read_at
    end_timed_out()
    now = clock.now()
    # Read also when the clock went back: the age of the last read is then below zero.
    if not _sessions or (
        _read_at is not None and 0 <= (now - _read_at).total_seconds() < max_age_s
    ):
        return
    # shortcut: requests that arrive while one of them reads each start a read of their own;
    # share that read when the watcher is often late.
    # shortcut: the age is of the wall clock, so a clock that is set back by less than the
    # age makes the last read look younger by that step, for a request (the watcher waits on
    # the clock of the event loop); take the age from a monotonic clock if the host's steps.
    by_key = {account.user_key: account for account in await accounts.read()}
    # The moment before the read, and only when the read succeeded: a change that this read
    # missed is not older than this moment, and a read that failed does not count.
    _read_at = now
    for session in list(_sessions.values()):
        account = by_key.get(session.user.user_key)
        if (
            account is None
            or account.status != "active"
            or account.password_hash not in session.password_hashes
            or (account.role, account.side, account.analyst_key)
            != (session.user.role, session.user.side, session.user.analyst_key)
            or session.user.notes not in ("off", account.notes)
        ):
            end(session, "lock")


def take_try(address: str) -> int | None:
    """Count one sign-in try of the address. Above the limit: the seconds to wait."""
    now = clock.now()
    for known, moments in list(_tries.items()):
        _tries[known] = [moment for moment in moments if now < moment + _TRIES_WINDOW]
        if not _tries[known]:
            del _tries[known]
    tries = _tries.setdefault(address, [])
    if len(tries) >= settings.sign_in_tries_per_minute_per_address:
        return max(1, math.ceil((tries[0] + _TRIES_WINDOW - now).total_seconds()))
    tries.append(now)
    return None
