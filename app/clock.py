"""The only reader of the system clock (decision D-16).

Every other module of `app/` calls `now()`. A contract test fails the build when
another module reads the system clock. Tests put a clock of their own in place
with `replace()`; the fixture `clock` of `tests/conftest.py` does that.
"""

from collections.abc import Callable
from datetime import UTC, datetime


def _system() -> datetime:
    return datetime.now(UTC)


_source: Callable[[], datetime] = _system


def now() -> datetime:
    """The current time, in UTC."""
    return _source()


def replace(source: Callable[[], datetime] | None) -> None:
    """For tests: read the time from `source`. `None` puts the system clock back."""
    global _source
    _source = source or _system


def to_text(moment: datetime) -> str:
    """The form of every time in a file and in the API: ISO 8601, UTC, ends in Z."""
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def from_text(text: str) -> datetime:
    """Read a time that `to_text` wrote."""
    return datetime.fromisoformat(text).astimezone(UTC)
