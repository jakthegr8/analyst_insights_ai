"""Fixtures that every test set shares. S0 owns this file.

A session adds fixtures of its own in `tests/<its folder>/conftest.py`.
"""

import logging
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import clock as app_clock
from app.adapters.fake_files import MemoryFileStore
from app.adapters.fake_models import FakeModels
from app.adapters.fake_parser import FakeParser
from app.adapters.fake_search import FakeSearch
from app.log import LOGGER_NAME
from app.ports import Ports, set_ports
from app.settings import settings
from contracts.ports import FileStore

ROOT = Path(__file__).resolve().parents[1]

# The tests run on the adapters that the code names, whatever the shell exports: with the
# `AIA_ADAPTERS` of a shell that runs a load, a test would write to the live services.
settings.adapters = dict(type(settings).model_fields["adapters"].default)

# The fixed clock of the tests. The fixtures are built around it: the newest
# sample report is of this morning, and one restricted row starts a day later.
FIXED_NOW = datetime(2025, 9, 26, 9, 0, 0, tzinfo=UTC)


class TestClock:
    """The clock of a test. It moves only when the test moves it."""

    __test__ = False  # not a test class

    def __init__(self) -> None:
        self.moment = FIXED_NOW

    def __call__(self) -> datetime:
        return self.moment

    def set(self, moment: datetime) -> None:
        self.moment = moment.astimezone(UTC)

    def advance(self, **period: float) -> None:
        """`clock.advance(hours=8)`: the arguments of `timedelta`."""
        self.moment += timedelta(**period)


@pytest.fixture(autouse=True)
def clock() -> Iterator[TestClock]:
    """Every test runs on the fixed clock. No test waits for time to pass."""
    test_clock = TestClock()
    app_clock.replace(test_clock)
    yield test_clock
    app_clock.replace(None)


@pytest.fixture
def fixtures_dir() -> Path:
    return ROOT / "fixtures"


@pytest.fixture
def ports(fixtures_dir: Path) -> Iterator[Ports]:
    """The fakes, set as the adapters in use. The file store starts empty."""
    fakes = Ports(
        files=MemoryFileStore(),
        parser=FakeParser(fixtures_dir / "parsed"),
        search=FakeSearch(),
        models=FakeModels(fixtures_dir / "models"),
        adapters={"files": "fake", "parser": "fake", "search": "fake", "models": "fake"},
    )
    set_ports(fakes)
    yield fakes
    set_ports(None)


@pytest.fixture
async def fixture_store(ports: Ports, fixtures_dir: Path) -> FileStore:
    """The in-memory file store with every file of `fixtures/store/`."""
    for file in sorted((fixtures_dir / "store").rglob("*")):
        if file.is_file():
            area, *rest = file.relative_to(fixtures_dir / "store").parts
            await ports.files.put(area, "/".join(rest), file.read_bytes())  # type: ignore[arg-type]
    return ports.files


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """The application on the fakes, started and stopped around the test."""
    from app.main import create_app

    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "fake"})
    with TestClient(create_app(), raise_server_exceptions=False) as test_client:
        yield test_client
    set_ports(None)


class _Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(
            {
                "level": record.levelname.lower(),
                "event": record.getMessage(),
                **getattr(record, "fields", {}),
            }
        )


@pytest.fixture
def log_lines() -> Iterator[list[dict[str, Any]]]:
    """The lines that the application logs during the test: the event and its fields."""
    handler = _Lines()
    logger = logging.getLogger(LOGGER_NAME)
    level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    yield handler.lines
    logger.removeHandler(handler)
    logger.setLevel(level)
