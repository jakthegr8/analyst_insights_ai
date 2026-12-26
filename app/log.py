"""The application log: one line of JSON per event on standard output.

Events and their fields: docs/specs/08-turns-and-records.md. A line holds
identifiers, codes, counts and timings only: never a question, an answer, a
passage, a name that a user typed, a password or a token.

`app/main.py` and each command-line tool call `configure()` once. Every module
writes its own lines with `log()`.
"""

import json
import logging
import sys
import traceback
from pathlib import Path
from typing import Any, TextIO

from app import clock

LOGGER_NAME = "aia"
_ROOT = Path(__file__).resolve().parents[1]


class JsonLine(logging.Formatter):
    """`{"time": ..., "level": ..., "event": ..., <fields>}`."""

    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": clock.to_text(clock.now()),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        return json.dumps(line, default=str)


def configure(stream: TextIO | None = None) -> None:
    """Send the lines of this application to `stream`, as JSON. The server gives standard
    output. A command-line tool gives nothing and gets standard error, so that its standard
    output holds only its result."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler(stream or sys.stderr)
        handler.setFormatter(JsonLine())
        logger.addHandler(handler)


def log(event: str, *, level: int = logging.INFO, **fields: Any) -> None:
    """Write one line. `fields` are the fields that the specification gives the event."""
    logging.getLogger(LOGGER_NAME).log(level, event, extra={"fields": fields})


def _place(filename: str) -> str:
    """A file of a stack with no folder of the machine: `app/...` or the path in its package."""
    for marker in ("/site-packages/", f"{_ROOT}/"):
        if marker in filename:
            return filename.split(marker, 1)[1]
    return Path(filename).name


def log_fault(fault: BaseException, **fields: Any) -> None:
    """The `error` line: the class and the places of the stack, no message and no value."""
    stack = [
        f"{_place(frame.filename)}:{frame.lineno} {frame.name}"
        for frame in traceback.extract_tb(fault.__traceback__)
    ]
    log("error", level=logging.ERROR, **fields, error=type(fault).__name__, stack=stack)
