"""Fixtures of session S4: the lists and the loaded reports in memory, and the routes on them."""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator
from functools import partial
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main
from app.auth.guards import require_user
from app.models.api import User
from app.policy import snapshot
from app.ports import Ports
from contracts.ports import FileStore
from tests.facts.catalogue import STORE, put_loaded

ANALYST = User(
    user_key="u_sample0p01",
    display_name="Analyst A",
    role="analyst",
    side="sell",
    analyst_key="an_01",
)
KEEPER = ANALYST.model_copy(update={"user_key": "u_sample0p02", "analyst_key": None})


@pytest.fixture
async def files(fixture_store: FileStore) -> AsyncIterator[FileStore]:
    """The store after a load of the sample reports, with the snapshot built on it."""
    await put_loaded(fixture_store)
    await snapshot.startup()
    yield fixture_store
    await snapshot.shutdown()


class Site:
    """The routes of a running application, and the user who is signed in."""

    def __init__(self, client: TestClient, files: FileStore) -> None:
        self.client = client
        self.files = files
        self.user = ANALYST

    def get(self, path: str, **query: Any) -> Any:
        return self.client.get(path, params=query)

    def run(self, call: Callable[..., Any], *arguments: Any, **named: Any) -> Any:
        """Await a call in the loop of the application, then check the list files."""
        assert self.client.portal
        result = self.client.portal.call(partial(call, *arguments, **named))
        self.client.portal.call(snapshot.refresh)
        return result


@pytest.fixture
def site(ports: Ports, monkeypatch: pytest.MonkeyPatch) -> Iterator[Site]:
    async def fill() -> None:
        for file in STORE.rglob("*"):
            if file.is_file():
                area, *rest = file.relative_to(STORE).parts
                await ports.files.put(area, "/".join(rest), file.read_bytes())  # type: ignore[arg-type]
        await put_loaded(ports.files)

    asyncio.run(fill())
    monkeypatch.setattr(app.main, "build_ports", lambda: ports)
    # The handler of `configure` would keep the output of one test.
    monkeypatch.setattr(app.main, "configure", lambda *_: None)
    application: FastAPI = app.main.create_app()
    with TestClient(application, raise_server_exceptions=False) as client:
        held = Site(client, ports.files)
        application.dependency_overrides[require_user] = lambda: held.user
        yield held
