"""Shared by the tests of session S6: a store with reports, users, doubles of `run_turn`."""

import asyncio
import json
from collections.abc import Awaitable, Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

import app.main
from app import clock
from app.answer import pipeline
from app.answer.pipeline import TurnContext, TurnOutcome
from app.auth.guards import require_user
from app.models.answer import Block, Decline, DeclineReason, Turn
from app.models.api import User
from app.models.loading import CatalogDocument, ReportBox
from app.models.records import Control
from app.ports import Ports, set_ports
from app.turns.release import Emit, release_block

RunTurn = Callable[[TurnContext, Emit], Awaitable[TurnOutcome]]

STORE = Path(__file__).resolve().parents[2] / "fixtures" / "store"
SCALE: list[dict[str, Any]] = json.loads((STORE / "facts/ref/rating_scale.json").read_text())
CODES = [rating["code"] for rating in SCALE]

# P01 has the coverage of an analyst, P02 keeps a list, P04 may read equity research only.
P01 = User(
    user_key="u_sample0p01", display_name="Analyst A", role="analyst", side="sell",
    analyst_key="an_01",
)  # fmt: skip
P02 = User(
    user_key="u_sample0p02", display_name="p02", role="analyst", side="buy", analyst_key=None
)
P04 = User(user_key="u_sample0p04", display_name="p04", role="sales", side="none", analyst_key=None)
USERS = {user.user_key: user for user in (P01, P02, P04)}


def report(document_id: str, published_at: str, *keys: str, area: str = "equity") -> dict[str, Any]:
    """A row of the catalogue."""
    return CatalogDocument.model_validate(
        {
            "document_id": document_id,
            "version": 1,
            "status": "live",
            "file_hash": "0" * 64,
            "text_hash": None,
            "metadata_hash": "0" * 64,
            "loader_version": "1",
            "format": "pdf",
            "load_job_id": "load_20250926_01",
            "loaded_at": published_at,
            "published_at": published_at,
            "report_date": published_at[:10],
            "title": f"Title of {document_id}",
            "doc_kind": "Company report" if keys else "Economics note",
            "collection": "published",
            "company_keys": list(keys),
            "named_company_keys": list(keys),
            "tickers": [key.partition(":")[0] for key in keys],
            "research_area": area,
            "sector": None,
            "region": None,
            "language": "en",
            "author_ids": ["an_01"],
            "page_count": 3,
            "has_html": False,
            "has_analyst_summary": False,
            "summary_passage_id": None,
        }
    ).as_json()


def box(document_id: str, published_at: str, key: str, rating_code: str) -> dict[str, Any]:
    """A row of the report boxes."""
    names = ("price_target", "currency", "horizon", "price", "price_date", "exchange", "sector")
    reading = {**dict.fromkeys(names), "rating_code": rating_code, "ticker": key.partition(":")[0]}
    return ReportBox.model_validate(
        {
            "document_id": document_id,
            "version": 1,
            "company_key": key,
            "published_at": published_at,
            "page": 1,
            "box": reading,
            "pdf_reading": reading,
            "html_reading": None,
            "differences": [],
        }
    ).as_json()


REPORTS = [
    report("RPT000123", "2025-09-25T11:30:00Z", "ZZRL:XZZA"),
    report("RPT000202", "2025-08-14T09:30:00Z", "ZZPL:XZZA"),
    report("RPT000301", "2025-07-22T08:00:00Z", "ZZBK:XZZA"),
    report("RPT000601", "2025-09-18T07:00:00Z", area="economics"),
]


async def put_rows(files: Any, path: str, rows: list[dict[str, Any]]) -> None:
    content = "".join(json.dumps(row) + "\n" for row in rows)
    await files.put("facts", path, content.encode(), overwrite=True)


@pytest.fixture
def loaded(ports: Ports) -> Any:
    """The file store with the lists of the fixtures and a catalogue of four reports.

    `fixture_store` is an async fixture, and a test of a route is not async.
    """

    async def fill() -> None:
        for file in sorted((STORE / "facts").rglob("*.json*")):
            path = file.relative_to(STORE / "facts").as_posix()
            await ports.files.put("facts", path, file.read_bytes())
        await put_rows(ports.files, "catalog/documents.jsonl", REPORTS)

    asyncio.run(fill())
    return ports.files


@pytest.fixture
def web(loaded: Any, ports: Ports, monkeypatch: pytest.MonkeyPatch) -> Iterator["Web"]:
    """The running application. The header `X-Test-User` says who is signed in."""
    monkeypatch.setattr(app.main, "build_ports", lambda: ports)
    monkeypatch.setattr(app.main, "configure", lambda *_: None)

    def signed_in(request: Request) -> User:
        user = USERS[request.headers.get("X-Test-User", P01.user_key)]
        request.state.user_key = user.user_key
        return user

    application: FastAPI = app.main.create_app()
    application.dependency_overrides[require_user] = signed_in
    with Web(application, raise_server_exceptions=False) as client:
        yield client
    set_ports(ports)


class Web(TestClient):
    def ask(self, question: str | None = "What does the report say?", **body: Any) -> Any:
        headers = body.pop("headers", {})
        fields = {"origin": "ask", "question": question, **body}
        return self.post("/api/turns", json=fields, headers=headers)

    def events(self, turn_id: str, **headers: str) -> list[tuple[int, str, Any]]:
        """The whole stream: it ends when the turn has ended."""
        reply = self.get(f"/api/turns/{turn_id}/events", headers=headers)
        assert reply.status_code == 200
        assert reply.headers["content-type"].startswith("text/event-stream")
        return parse(reply.text)

    def ask_and_wait(self, question: str | None = "What does the report say?", **body: Any) -> Turn:
        reply = self.ask(question, **body)
        assert reply.status_code == 202, reply.text
        events = self.events(reply.json()["turn_id"], **body.get("headers", {}))
        assert events[-1][1] == "done"
        return Turn.model_validate(events[-1][2])


def as_user(user: User) -> dict[str, str]:
    return {"X-Test-User": user.user_key}


def parse(text: str) -> list[tuple[int, str, Any]]:
    """Each event as its id, its name and its data."""
    found = []
    for part in text.split("\n\n"):
        if part and not part.startswith(":"):
            fields = dict(line.split(": ", 1) for line in part.split("\n"))
            found.append((int(fields["id"]), fields["event"], json.loads(fields["data"])))
    return found


# --- Doubles of `run_turn` ------------------------------------------------------------------


def block(seq: int, text: str, **values: Any) -> Block:
    fields: dict[str, Any] = {
        "citations": [],
        "view": None,
        "labels": [],
        "notice_kind": None,
        "report_hit": None,
    }
    return Block.model_validate({"seq": seq, "kind": "sentence", "text": text, **fields, **values})


def outcome(reason: DeclineReason | None = None, **values: Any) -> TurnOutcome:
    now = clock.to_text(clock.now())
    control = Control(snapshot_at=now, snapshot_age_s=0, restricted_hits=[], degraded=[])
    return TurnOutcome(**{"decline_reason": reason, "control": control, **values})


def answers(
    *sentences: str, change: Callable[[Turn], None] | None = None, **values: Any
) -> RunTurn:
    """An answered turn on path A. `values` are fields of its outcome."""

    async def run_turn(context: TurnContext, emit: Emit) -> TurnOutcome:
        shown = context.turn.shown
        shown.path = "A"
        await emit("status", {"step": "checks"})
        for seq, text in enumerate(sentences or ("Volumes recovered.",), start=1):
            await release_block(context.turn, block(seq, text))
        shown.status = "answered"
        if change:
            change(shown)
        return outcome(**values)

    return run_turn


def declines(reason: DeclineReason, text: str = "No answer.") -> RunTurn:
    async def run_turn(context: TurnContext, emit: Emit) -> TurnOutcome:
        decline = Decline(reason=reason, text=text, offer=None)
        context.turn.shown.status = "declined"
        context.turn.shown.decline = decline
        await emit("status", {"step": "checks"})
        await emit("decline", decline.as_json())
        return outcome(reason)

    return run_turn


@pytest.fixture
def run_as(monkeypatch: pytest.MonkeyPatch) -> Callable[[RunTurn], None]:
    """Put a double in the place of `run_turn`. Its personal-data check finds nothing."""

    def put(double: RunTurn) -> None:
        async def run_turn(context: TurnContext, emit: Emit) -> TurnOutcome:
            context.turn.shown.question = context.request.question
            return await double(context, emit)

        monkeypatch.setattr(pipeline, "run_turn", run_turn)

    return put


@pytest.fixture(autouse=True)
def suggester_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.suggestions import engine

    monkeypatch.setattr(engine, "system_prompt", lambda name: ("7", f"The prompt {name}"))


def records(files: Any, kind: str) -> dict[str, Mapping[str, Any]]:
    """Path to content of every record of one kind: turns, events, admin."""
    return {
        path: json.loads(data)
        for (area, path), (data, _) in files._files.items()
        if area == "records" and path.startswith(f"{kind}/")
    }
