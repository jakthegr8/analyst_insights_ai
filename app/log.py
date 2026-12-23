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
from typing import Any

from app import clock

LOGGER_NAME = "aia"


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


def configure() -> None:
    """Send the lines of this application to standard output, as JSON."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonLine())
        logger.addHandler(handler)


def log(event: str, *, level: int = logging.INFO, **fields: Any) -> None:
    """Write one line. `fields` are the fields that the specification gives the event."""
    logging.getLogger(LOGGER_NAME).log(level, event, extra={"fields": fields})
