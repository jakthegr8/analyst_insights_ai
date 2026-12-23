"""The rate limit of each user and the cost cap of a day.

Rules: docs/specs/08-turns-and-records.md.

shortcut: the counters and the sum are in memory; one instance. Move them to a shared store
before a second instance runs.
"""

import logging
import math
from datetime import date, datetime, timedelta

from app import clock
from app.log import log
from app.settings import settings

_MINUTE = timedelta(minutes=1)

_accepted: dict[str, list[datetime]] = {}  # user key to the times of the accepted turns
_spent: tuple[date | None, float] = (None, 0.0)  # a UTC day and the cost of its turns


def reset() -> None:
    """The state of a start: nothing accepted, nothing spent."""
    global _spent
    _accepted.clear()
    _spent = (None, 0.0)


def spent_today() -> float:
    day, usd = _spent
    return usd if day == clock.now().date() else 0.0


def add_cost(created_at: datetime, usd: float) -> None:
    """Count the cost of a turn on the UTC day on which the turn was created."""
    global _spent
    today = clock.now().date()
    if created_at.date() != today:
        return
    before, cap = spent_today(), settings.cost_cap_usd_per_day
    _spent = (today, before + usd)
    if before < cap <= before + usd:
        log("spend_cap", level=logging.ERROR, cap_usd=cap, spent_usd=round(before + usd, 6))


def take_turn(user_key: str) -> int | None:
    """Count one turn of the user. None when it is accepted, otherwise the seconds to wait."""
    now = clock.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    to_midnight = math.ceil((midnight + timedelta(days=1) - now).total_seconds())
    if spent_today() >= settings.cost_cap_usd_per_day:
        return to_midnight

    times = [t for t in _accepted.get(user_key, []) if t >= midnight or t > now - _MINUTE]
    _accepted[user_key] = times
    if sum(t >= midnight for t in times) >= settings.turns_per_day:
        return to_midnight
    last_minute = [t for t in times if t > now - _MINUTE]
    if len(last_minute) >= settings.turns_per_minute:
        oldest = last_minute[-settings.turns_per_minute]
        return math.ceil((oldest + _MINUTE - now).total_seconds())
    times.append(now)
    return None
