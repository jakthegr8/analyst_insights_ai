"""The application with the notes on: P01 keeps notes of its own, P02 as well, P04 reads samples."""

import asyncio
import json
from collections.abc import Callable, Coroutine, Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI, Request

import app.main
from app.adapters.fake_search import FakeSearch
from app.adapters.fake_speech import FakeSpeech
from app.auth import sessions
from app.auth.guards import require_user
from app.models.api import User
from app.models.notes import ModelDetail
from app.notes import drafts, reading, samples
from app.ports import Ports, set_ports
from app.settings import settings
from contracts.ports import StreamItem
from tests.turns.support import P01, P02, P04, Web, loaded

__all__ = ["loaded"]

OWN = P01.model_copy(update={"notes": "own"})
OTHER = P02.model_copy(update={"notes": "own"})
SHARED = P04.model_copy(update={"notes": "samples"})
OFF = User(
    user_key="u_sample0p03", display_name="p03", role="analyst", side="sell", analyst_key=None
)
USERS = {user.user_key: user for user in (OWN, OTHER, SHARED, OFF)}


class NotesWeb(Web):
    """`call` runs a coroutine on the loop of the application."""

    def call[T](self, make: Callable[[], Coroutine[Any, Any, T]]) -> T:
        assert self.portal
        found: T = self.portal.call(make)
        return found

    def settle(self) -> None:
        """Until every note is read and every draft is written."""
        self.call(reading.wait)
        self.call(drafts.wait)

    def add(self, text: str | None = None, **values: Any) -> dict[str, Any]:
        """A saved note that is read."""
        headers, file = values.pop("headers", {}), values.pop("file", None)
        form = {"title": "A note", "kind": "meeting", "event_date": "2025-09-20", **values}
        if text is not None:
            form["text"] = text
        files = {"file": ("a", file)} if file else None
        reply = self.post("/api/notes", data=form, files=files, headers=headers)
        assert reply.status_code == 201, reply.text
        self.settle()
        found: dict[str, Any] = self.get(
            f"/api/notes/{reply.json()['note_id']}", headers=headers
        ).json()
        return found

    def model(self, **values: Any) -> dict[str, Any]:
        body = {
            "name": "A mine", "company_key": "ZZRL:XZZA", "currency": "USD", "metal": "Copper",
            "unit": "lb", "first_year": 2027, "years": 2, **values,
        }  # fmt: skip
        reply = self.post("/api/models", json=body)
        assert reply.status_code == 201, reply.text
        found: dict[str, Any] = reply.json()["model"]
        return found

    def type_in(self, model: dict[str, Any], **values: Any) -> dict[str, Any]:
        """Type values into a model."""
        inputs = [{"name": name, "values": held} for name, held in values.items()]
        path = f"/api/models/{model['model_id']}"
        reply = self.put(path, json={"version": model["version"], "inputs": inputs})
        assert reply.status_code == 200, reply.text
        found = reply.json()
        ModelDetail.model_validate(found)
        assert isinstance(found, dict)
        return found


def writes(ports: Ports, *replies: list[tuple[str, int | tuple[int, ...]]]) -> None:
    """The writer gives these sentences, each with the place of its passages in the prompt."""
    left = list(replies)
    models: Any = ports.models

    async def stream(role: Any, system: str, user: str, schema: Any) -> Any:
        passages = json.loads(user)["passages"]
        models.systems = [*getattr(models, "systems", []), system]
        for text, places in left.pop(0):
            held = (places,) if isinstance(places, int) else places
            keys = [passages[place]["passage_id"] for place in held]
            yield StreamItem(
                data={"text": text, "passage_ids": keys, "fact_ids": [], "view": "firm"}
            )
        yield StreamItem(data=None, usage=models._usage("", "", ""))

    models.stream_items = stream


# The example of the specification: 1,157.02 for the mine, 1,057.02 and 105.70 a share.
EXAMPLE = {
    "output": [0, 100], "price": [50], "unit_cost": [20], "capital_spending": [1000, 0],
    "tax_rate": [25], "discount_rate": [10], "net_debt": [100], "shares": [10],
}  # fmt: skip


@pytest.fixture
def note_ports(ports: Ports) -> Ports:
    """The fakes with an index for the notes and a voice."""
    held = replace(ports, internal=FakeSearch(), speech=FakeSpeech())
    set_ports(held)
    return held


@pytest.fixture
def web(
    loaded: Any, note_ports: Ports, monkeypatch: pytest.MonkeyPatch
) -> Iterator[NotesWeb]:
    monkeypatch.setattr(app.main, "build_ports", lambda: note_ports)
    monkeypatch.setattr(app.main, "configure", lambda *_: None)
    monkeypatch.setattr(settings, "notes_recording", True)

    def signed_in(request: Request) -> User:
        user = USERS[request.headers.get("X-Test-User", OWN.user_key)]
        request.state.user_key = user.user_key
        return user

    application: FastAPI = app.main.create_app()
    application.dependency_overrides[require_user] = signed_in
    # The guard of a large body looks at the session itself, and these tests have none.
    monkeypatch.setattr(sessions, "find", lambda _: True)
    with NotesWeb(application, raise_server_exceptions=False) as client:
        client.cookies.set("aia_session", "a")
        client.settle()
        yield client
    asyncio.run(asyncio.sleep(0))


@pytest.fixture
def handout() -> bytes:
    return (samples._FILES / "handout.pdf").read_bytes()
