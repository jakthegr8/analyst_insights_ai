"""Turn routes, the stream and the release of a block (docs/specs/08-turns-and-records.md)."""

import ast
import asyncio
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest

from app import texts
from app.answer.pipeline import TurnContext, TurnOutcome
from app.models.api import TurnRequest
from app.policy import snapshot
from app.records import history, store
from app.settings import settings
from app.turns import runner
from app.turns.release import Emit, release_block
from contracts.ports import Unavailable
from tests.contract.schemas import check, check_api
from tests.turns.support import P01, P02, P04, answers, as_user, block, declines, outcome, records


def test_a_question(web: Any, run_as: Any) -> None:
    """Scenario: A question. The reply comes while the turn still runs."""
    gate = threading.Event()

    async def waits(context: TurnContext, emit: Emit) -> TurnOutcome:
        while not gate.is_set():
            await asyncio.sleep(0.001)
        return await answers()(context, emit)

    run_as(waits)
    reply = web.ask("x" * 2000)
    assert reply.status_code == 202
    check_api("TurnAccepted", reply.json())
    turn_id = reply.json()["turn_id"]
    assert web.get(f"/api/turns/{turn_id}").json()["status"] == "running"
    gate.set()
    events = web.events(turn_id)
    for _, name, data in events:
        check_api("StreamEvent", {"event": name, "data": data})
    assert [number for number, _, _ in events] == list(range(1, len(events) + 1))
    assert web.get(f"/api/turns/{turn_id}").json() == events[-1][2]


SUMMARY = {"question": None, "action": "summary_short"}


@pytest.mark.parametrize(
    "body",
    [
        {"question": None},
        {"question": "x" * 2001},
        {"question": "  "},
        SUMMARY,
        {"question": "Why?", "action": "summary_long", "scope": {"document_id": "RPT000123"}},
        {"question": None, "action": "topic_search"},
        {**SUMMARY, "scope": {"document_id": "RPT000123"}, "company_key": "ZZRL:XZZA"},
        {"question": "Why?", "company_key": "ZZRL:XZZB"},
    ],
)
def test_an_invalid_request(web: Any, loaded: Any, body: dict[str, Any]) -> None:
    """Scenario: An invalid request."""
    reply = web.ask(**body)
    assert reply.status_code == 422
    assert reply.json()["error"]["code"] == "invalid_request"
    assert not runner._turns and not records(loaded, "turns")


def test_each_valid_form_of_a_request(web: Any, run_as: Any) -> None:
    run_as(answers())
    scope = {"document_id": "RPT000123"}
    web.ask_and_wait("Why?", company_key="ZZRL:XZZA")
    web.ask_and_wait("Freight", action="topic_search", origin="search")
    web.ask_and_wait(None, action="summary_long", scope=scope, origin="report")


def test_a_conversation_of_another_user(web: Any, run_as: Any) -> None:
    """Scenario: A conversation of another user."""
    run_as(answers())
    own = web.ask_and_wait().conversation_id
    for conversation_id in (own, "0b6f1c1e-2f0a-4c57-9d58-1f6f3f0c2a11", "no-such"):
        reply = web.ask(conversation_id=conversation_id, headers=as_user(P02))
        assert reply.status_code == 404
    assert web.ask(conversation_id=own).status_code == 202


def test_another_users_turn(web: Any, run_as: Any) -> None:
    """Scenario: Another user's turn (docs/specs/03-accounts-and-sessions.md)."""
    run_as(answers())
    turn = web.ask_and_wait()
    unknown = "0b6f1c1e-2f0a-4c57-9d58-1f6f3f0c2a11"
    for form, own in (
        ("/api/turns/{}", turn.turn_id),
        ("/api/turns/{}/events", turn.turn_id),
        ("/api/conversations/{}", turn.conversation_id),
    ):
        assert web.get(form.format(own)).status_code == 200
        replies = [web.get(form.format(key), headers=as_user(P02)) for key in (own, unknown)]
        assert [reply.status_code for reply in replies] == [404, 404]
        assert replies[0].json() == replies[1].json()
    assert web.get("/api/conversations", headers=as_user(P02)).json() == {"items": []}


def test_another_users_turn_while_it_runs(web: Any, run_as: Any) -> None:
    gate = threading.Event()

    async def waits(context: TurnContext, emit: Emit) -> TurnOutcome:
        while not gate.is_set():
            await asyncio.sleep(0.001)
        return await answers()(context, emit)

    run_as(waits)
    accepted = web.ask().json()
    try:
        for path in ("", "/events"):
            reply = web.get(f"/api/turns/{accepted['turn_id']}{path}", headers=as_user(P02))
            assert reply.status_code == 404
        body = {"conversation_id": accepted["conversation_id"], "headers": as_user(P02)}
        assert web.ask(**body).status_code == 404
    finally:
        gate.set()


@pytest.mark.parametrize("earlier", [0, 1])
def test_a_conversation_is_opened_while_a_turn_runs(web: Any, run_as: Any, earlier: int) -> None:
    """Scenario: A conversation is opened while a turn runs: its first turn, or a later one."""
    gate = threading.Event()
    answered = threading.Event()

    async def waits(context: TurnContext, emit: Emit) -> TurnOutcome:
        result = await answers()(context, emit)
        answered.set()  # the answer is complete, and the suggestions and the record are not
        while not gate.is_set():
            await asyncio.sleep(0.001)
        return result

    run_as(answers())
    recorded = [web.ask_and_wait() for _ in range(earlier)]
    run_as(waits)
    accepted = web.ask(conversation_id=recorded[0].conversation_id if recorded else None).json()
    path = f"/api/conversations/{accepted['conversation_id']}"
    try:
        assert answered.wait(5)
        reply = web.get(path)
        assert reply.status_code == 200
        turns = reply.json()["turns"]
        assert [turn["turn_id"] for turn in turns] == [
            *(turn.turn_id for turn in recorded),
            accepted["turn_id"],
        ]
        assert [turn["status"] for turn in turns] == ["answered"] * earlier + ["running"]
        assert turns[-1]["record_saved_at"] is None
        # The stream gives the content of a running turn. The conversation does not.
        assert turns[-1]["blocks"] == turns[-1]["sources"] == []
        turn = web.get(f"/api/turns/{accepted['turn_id']}").json()
        empty: dict[str, Any] = {"blocks": [], "sources": [], "facts": [], "suggestions": []}
        assert turn["blocks"]
        assert turns[-1] == turn | empty | {"source_line": None, "checks": None}
        assert web.get(path, headers=as_user(P02)).status_code == 404
    finally:
        gate.set()
    ended = web.events(accepted["turn_id"])[-1][2]
    turns = web.get(path).json()["turns"]
    assert turns[-1] == ended and len(turns) == earlier + 1  # recorded, and there once


def test_the_turns_of_a_conversation_while_an_earlier_one_runs(
    web: Any, run_as: Any, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the order they were asked, and `running` until the record is written."""
    gate, saving = threading.Event(), threading.Event()
    save = store.save_turn_record
    held: list[str] = []

    async def slow(record: Any) -> Any:
        held.append(record.turn_id)
        if len(held) == 1:
            saving.set()
            while not gate.is_set():
                await asyncio.sleep(0.001)
        return await save(record)

    monkeypatch.setattr(store, "save_turn_record", slow)
    run_as(answers())
    first = web.ask().json()
    try:
        assert saving.wait(5)
        clock.advance(seconds=5)
        second = web.ask_and_wait(conversation_id=first["conversation_id"])
        turns = web.get(f"/api/conversations/{first['conversation_id']}").json()["turns"]
        assert [turn["turn_id"] for turn in turns] == [first["turn_id"], second.turn_id]
        assert [turn["status"] for turn in turns] == ["running", "answered"]
        assert turns[0]["record_saved_at"] is None
    finally:
        gate.set()
    web.events(first["turn_id"])


def test_a_turn_that_ends_while_its_conversation_is_read(
    web: Any, run_as: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It is given as it was before the read: only its record knows all companies to screen."""
    gate = threading.Event()

    async def waits(context: TurnContext, emit: Emit) -> TurnOutcome:
        while not gate.is_set():
            await asyncio.sleep(0.001)
        return await answers()(context, emit)

    run_as(answers())
    recorded = web.ask_and_wait()
    run_as(waits)
    turn_id = web.ask(conversation_id=recorded.conversation_id).json()["turn_id"]
    read = history.read_turns

    async def ends_meanwhile(entries: Any) -> Any:
        gate.set()
        while not store.entry(turn_id):
            await asyncio.sleep(0.001)
        return await read(entries)

    monkeypatch.setattr(history, "read_turns", ends_meanwhile)
    turns = web.get(f"/api/conversations/{recorded.conversation_id}").json()["turns"]
    assert [turn["status"] for turn in turns] == ["answered", "running"]
    assert turns[-1]["blocks"] == []


def test_a_failed_turn_stays_in_its_conversation_for_10_minutes(
    web: Any, run_as: Any, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fails(record: Any) -> None:
        raise RuntimeError

    monkeypatch.setattr(store, "save_turn_record", fails)
    run_as(answers())
    accepted = web.ask().json()
    web.events(accepted["turn_id"])
    path = f"/api/conversations/{accepted['conversation_id']}"
    assert [turn["status"] for turn in web.get(path).json()["turns"]] == ["failed"]
    assert web.get(path, headers=as_user(P02)).status_code == 404
    clock.advance(seconds=601)
    assert web.get(path).status_code == 404


def test_a_scope_that_names_no_live_report(web: Any, loaded: Any) -> None:
    """Scenario: A scope that names no live report: unknown, or not one that the role may read."""
    for document_id, user in (("RPT999999", P01), ("RPT000601", P04)):
        reply = web.ask(scope={"document_id": document_id}, headers=as_user(user))
        assert reply.status_code == 404
        assert reply.json()["error"]["code"] == "not_found"
    assert not runner._turns and not records(loaded, "turns")


def test_a_scope_on_a_report_of_a_restricted_company(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A scope on a report of a restricted company: the turn is created and declines."""
    text = texts.text("decline.restricted_report")

    async def restricted(context: TurnContext, emit: Emit) -> TurnOutcome:
        found = await declines("restricted", text)(context, emit)
        found.control.restricted_hits.append("question")
        return found

    run_as(restricted)
    turn = web.ask_and_wait(scope={"document_id": "RPT000301"}, origin="report")
    assert turn.decline and turn.decline.text == text
    (record,) = records(loaded, "turns").values()
    assert record["control"]["restricted_hits"] == ["question"]


def test_a_declined_turn(web: Any, loaded: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A declined turn. The same name is in specifications 07 and 08."""
    run_as(declines("no_evidence"))
    events = web.events(web.ask().json()["turn_id"])
    assert [name for _, name, _ in events] == ["status", "decline", "done"]
    (record,) = records(loaded, "turns").values()
    assert record["decline_reason"] == "no_evidence"
    assert "suggester" not in [name for name, _ in ports.models.calls]


def test_the_last_event(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: The last event. The stream closes, and `done` is the shown part of the record."""
    run_as(answers())
    events = web.events(web.ask().json()["turn_id"])  # the call returns: the stream was closed
    assert events[-1][1] == "done"
    (record,) = records(loaded, "turns").values()
    assert events[-1][2] == record["shown"]
    assert record["shown"]["record_saved_at"]


async def test_a_quiet_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A quiet stream."""
    monkeypatch.setattr(settings, "stream_quiet_comment_s", 0)
    shown: Any = None  # the stream does not read it
    turn = runner.RunningTurn("u", "c", shown)
    stream = runner.stream(turn, 0)
    assert (await anext(stream)).startswith(": ")
    await turn.emit("status", {"step": "checks"})
    assert "event: status" in await anext(stream)


@pytest.fixture
def front_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A build of the front end is there, so the application compresses its files."""
    folder = tmp_path / "front-end"
    folder.mkdir()
    (folder / "index.html").write_text("<!doctype html>")
    monkeypatch.setattr(settings, "web_dist", folder)


def test_the_stream_of_a_turn_is_not_compressed(front_end: None, web: Any, run_as: Any) -> None:
    """Scenario: The stream of a turn and the file of a report are not compressed. Here the
    stream; the file is in tests/facts/test_routes.py. The test client accepts gzip in each request.
    """
    run_as(answers(*(f"Sentence {number}." for number in range(8))))
    turn_id = web.ask_and_wait().turn_id
    stream = web.get(f"/api/turns/{turn_id}/events")
    assert "gzip" in stream.request.headers["accept-encoding"]
    assert stream.headers["content-type"].startswith("text/event-stream")
    assert len(stream.content) > 1000  # a JSON reply of this size is compressed
    assert "content-encoding" not in stream.headers
    # The same turn as JSON is compressed, and it is the turn of the last event of the stream.
    turn = web.get(f"/api/turns/{turn_id}")
    assert turn.headers["content-encoding"] == "gzip"
    assert turn.json() == web.events(turn_id)[-1][2]
    # The page of the same application is there: the build was found.
    assert web.get("/").status_code == 200


def test_the_browser_reconnects(web: Any, run_as: Any) -> None:
    """Scenario: The browser reconnects."""
    run_as(answers(*(f"Sentence {number}." for number in range(8))))
    turn_id = web.ask().json()["turn_id"]
    everything = web.events(turn_id)
    assert web.events(turn_id, **{"Last-Event-ID": "7"}) == everything[7:]
    assert everything[7][0] == 8


async def test_the_tab_is_closed(loaded: Any, run_as: Any) -> None:
    """Scenario: The tab is closed. The reader goes away, and the turn still ends in a record."""
    gate = asyncio.Event()

    async def waits(context: TurnContext, emit: Emit) -> TurnOutcome:
        await emit("status", {"step": "checks"})
        await gate.wait()
        return await answers()(context, emit)

    run_as(waits)
    turn = runner.start(P01, TurnRequest(origin="ask", question="Why?"))

    async def read() -> None:
        async for _ in runner.stream(turn, 0):
            pass

    reader = asyncio.create_task(read())
    await asyncio.sleep(0)
    reader.cancel()
    gate.set()
    await runner.wait_for_all()
    assert turn.shown.status == "answered"
    assert len(records(loaded, "turns")) == 1


def test_a_stream_is_opened_late(web: Any, run_as: Any, clock: Any) -> None:
    """Scenario: A stream is opened late."""
    run_as(answers())
    turn = web.ask_and_wait()
    clock.advance(minutes=9)
    # The application checks its lists each 5 seconds; the test clock jumped.
    asyncio.run(refresh())
    assert len(web.events(turn.turn_id)) > 1
    clock.advance(minutes=1, seconds=1)
    asyncio.run(refresh())
    assert web.events(turn.turn_id) == [(1, "done", turn.as_json())]
    assert turn.turn_id not in runner._turns


async def refresh() -> None:
    from app.policy import snapshot

    await snapshot.refresh()


def test_a_block_that_was_not_added(web: Any, run_as: Any) -> None:
    """Scenario: A block that was not added."""

    class Full(list[Any]):
        def append(self, item: Any) -> None:
            raise RuntimeError("private words")

    async def cannot_add(context: TurnContext, emit: Emit) -> TurnOutcome:
        context.turn.shown.blocks = Full()
        await release_block(context.turn, block(1, "Volumes recovered."))
        return outcome()

    run_as(cannot_add)
    events = web.events(web.ask().json()["turn_id"])
    assert [name for _, name, _ in events] == ["decline", "done"]
    assert events[-1][2]["decline"]["reason"] == "service_problem"


def test_only_release_block_sends_a_block() -> None:
    root = Path(__file__).resolve().parents[2]
    senders = [
        file.relative_to(root).as_posix()
        for file in sorted((root / "app").rglob("*.py"))
        for node in ast.walk(ast.parse(file.read_text()))
        if isinstance(node, ast.Call)
        and getattr(node.func, "attr", getattr(node.func, "id", "")) == "emit"
        and node.args
        and getattr(node.args[0], "value", "") == "block"
    ]
    assert senders == ["app/turns/release.py"]


def test_the_record_cannot_be_written(
    web: Any, loaded: Any, run_as: Any, monkeypatch: pytest.MonkeyPatch, log_lines: Any
) -> None:
    """Scenario: The record cannot be written."""
    tries = []

    async def fails(*args: Any, **values: Any) -> None:
        tries.append(args)
        raise Unavailable("private words")

    run_as(answers())
    monkeypatch.setattr(loaded, "put", fails)
    turn_id = web.ask().json()["turn_id"]
    events = web.events(turn_id)
    assert len(tries) == 3
    assert events[-1][1] == "failed"
    assert events[-1][2]["error"]["code"] == "service_problem"
    assert "done" not in [name for _, name, _ in events]
    (line,) = [line for line in log_lines if line["event"] == "error"]
    assert line["level"] == "error" and line["turn_id"] == turn_id
    assert "private words" not in str(log_lines)


async def test_a_write_that_arrived_although_it_failed_counts(
    loaded: Any, run_as: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    put = loaded.put

    async def arrives_and_fails(*args: Any, **values: Any) -> None:
        await put(*args, **values)
        raise Unavailable("late")

    run_as(answers())
    monkeypatch.setattr(loaded, "put", arrives_and_fails)
    turn = runner.start(P01, TurnRequest(origin="ask", question="Why?"))
    await runner.wait_for_all()
    assert turn.events[-1][0] == "done"
    assert store.entry(turn.shown.turn_id)


def test_a_question_is_asked(web: Any, loaded: Any, run_as: Any, log_lines: Any) -> None:
    """Scenario: A question is asked."""
    run_as(answers("Zebra crossings recovered."))
    reply = web.ask("Where is the giraffe?")
    web.events(reply.json()["turn_id"])
    (line,) = [line for line in log_lines if line["event"] == "turn"]
    assert line == {
        "level": "info",
        "event": "turn",
        "turn_id": reply.json()["turn_id"],
        "user_key": P01.user_key,
        "path": "A",
        "result": "answered",
        "duration_ms": 0,
    }
    posts = [one for one in log_lines if one["event"] == "request" and one["method"] == "POST"]
    assert len(posts) == 1
    assert not any(word in str(log_lines) for word in ("giraffe", "Zebra", "crossings"))
    assert any(path.endswith(f"/{line['turn_id']}.json") for path in records(loaded, "turns"))


def test_no_route_deletes_a_turn(web: Any) -> None:
    """Scenario: No route deletes a turn."""
    for path, operations in web.app.openapi()["paths"].items():
        if "turns" in path:
            assert "delete" not in operations, path


def test_a_user_deletes_an_own_conversation(web: Any, loaded: Any, run_as: Any) -> None:
    """Also: A deleted conversation after a restart."""
    run_as(answers())
    gone, stays = web.ask_and_wait(), web.ask_and_wait()
    path = f"/api/conversations/{gone.conversation_id}"
    before = records(loaded, "turns")
    assert web.delete(path).status_code == 204

    def is_gone() -> None:
        (item,) = web.get("/api/conversations").json()["items"]
        assert item["conversation_id"] == stays.conversation_id
        for reply in (
            web.get(path),
            web.delete(path),
            web.get(f"/api/turns/{gone.turn_id}"),
            web.get(f"/api/turns/{gone.turn_id}/events"),
            web.post(f"/api/turns/{gone.turn_id}/copy"),
            web.ask(conversation_id=gone.conversation_id),
        ):
            assert reply.status_code == 404, reply.request.url

    is_gone()
    assert records(loaded, "turns") == before
    ((name, mark),) = records(loaded, "hidden").items()
    assert name == f"hidden/{gone.conversation_id}.json"
    assert (mark["conversation_id"], mark["user_key"]) == (gone.conversation_id, P01.user_key)
    check("records", "hidden_conversation", mark)

    web.portal.call(runner.startup)
    is_gone()


def test_a_conversation_is_deleted_while_its_first_turn_runs(
    web: Any, loaded: Any, run_as: Any
) -> None:
    gate = asyncio.Event()

    async def waits(context: TurnContext, emit: Emit) -> TurnOutcome:
        await gate.wait()
        return await answers()(context, emit)

    run_as(waits)
    accepted = web.ask().json()
    assert web.delete(f"/api/conversations/{accepted['conversation_id']}").status_code == 204
    web.portal.call(gate.set)
    web.portal.call(runner.wait_for_all)
    assert len(records(loaded, "turns")) == 1  # the record is written all the same
    assert web.get("/api/conversations").json() == {"items": []}


def test_the_conversation_of_another_user_is_not_deleted(
    web: Any, loaded: Any, run_as: Any
) -> None:
    run_as(answers())
    turn = web.ask_and_wait()
    path = f"/api/conversations/{turn.conversation_id}"
    assert web.delete(path, headers=as_user(P02)).status_code == 404
    assert web.delete(f"/api/conversations/{uuid.uuid4()}").status_code == 404
    assert not records(loaded, "hidden")
    assert web.get(path).status_code == 200


def test_the_done_turn_is_valid(web: Any, run_as: Any) -> None:
    run_as(answers())
    check("answer", "turn", web.ask_and_wait().as_json())


def test_a_turn_ends_when_the_application_stops(loaded: Any, ports: Any, run_as: Any) -> None:
    """Every turn writes a record, also one that runs while the application stops."""

    async def slow(context: TurnContext, emit: Emit) -> TurnOutcome:
        await asyncio.sleep(0.05)
        return await answers()(context, emit)

    async def stop() -> None:
        runner.start(P01, TurnRequest(origin="ask", question="Why?"))
        await runner.wait_for_all()

    run_as(slow)
    asyncio.run(stop())
    assert len(records(loaded, "turns")) == 1


def test_a_sign_in_fails(web: Any, log_lines: Any) -> None:
    """Scenario: A sign-in fails (the application log)."""
    reply = web.post(
        "/api/session",
        json={"sign_in_name": "giraffe", "password": "zebra crossing"},
        headers={"Cookie": "XSRF-TOKEN=x", "X-XSRF-TOKEN": "x"},
    )
    assert reply.status_code == 401
    (line,) = [line for line in log_lines if line["event"] == "sign_in"]
    assert line == {"level": "info", "event": "sign_in", "result": "sign_in_failed"}
    assert not any(word in str(log_lines) for word in ("giraffe", "zebra"))


def test_a_search_for_a_company(web: Any, log_lines: Any) -> None:
    """Scenario: A search for a company (the application log)."""
    reply = web.get("/api/companies", params={"q": "Sample Rail"})
    assert reply.json()["items"]  # the text found companies
    (line,) = [line for line in log_lines if line["event"] == "request"]
    assert line == {
        "level": "info",
        "event": "request",
        "request_id": reply.headers["x-request-id"],
        "method": "GET",
        "route": "/api/companies",
        "status": 200,
        "duration_ms": 0,
        "user_key": P01.user_key,
    }
    assert "rail" not in str(log_lines).lower()


def test_a_decline_on_a_stale_snapshot_reaches_the_screen(
    web: Any, run_as: Any, clock: Any
) -> None:
    """The turn has often ended before its stream is opened. An answer needs the lists."""
    run_as(answers())
    answered = web.ask_and_wait()
    clock.advance(seconds=61)
    run_as(declines("service_problem"))
    turn_id = web.ask().json()["turn_id"]
    for _ in range(2):
        names = [name for _, name, _ in web.events(turn_id)]
        assert names == ["status", "decline", "done"]
    assert web.get(f"/api/turns/{turn_id}").status_code == 200
    for path in ("", "/events"):
        reply = web.get(f"/api/turns/{answered.turn_id}{path}")
        assert reply.status_code == 500
        assert reply.json()["error"]["code"] == "service_problem"


# --- The question before the personal-data check has finished --------------------------------

CARD = "4111 1111 1111 1111"  # a published test number
ASKED = f"Is {CARD} a card of ZZRL?"


@pytest.mark.parametrize("end", ["stale", "fault", "unavailable", "fault_before"])
async def test_the_turn_ends_before_the_personal_data_check(
    web: Any,
    loaded: Any,
    ports: Any,
    clock: Any,
    log_lines: Any,
    monkeypatch: pytest.MonkeyPatch,
    end: str,
) -> None:
    """Scenario: The turn ends before the personal-data check has finished."""

    async def broken(*_: Any) -> Any:
        raise RuntimeError(ASKED)

    with monkeypatch.context() as patch:
        if end == "stale":
            clock.advance(seconds=settings.snapshot_stale_after_s + 1)
        elif end == "fault":
            patch.setattr(ports.models, "personal_data", broken)
        elif end == "unavailable":
            ports.models.unavailable = frozenset({"personal_data"})
        else:  # a fault of the runner itself, before `run_turn`
            patch.setattr(runner, "_add_history", broken)
        accepted = web.ask(ASKED).json()
        events = web.events(accepted["turn_id"])
    ports.models.unavailable = frozenset()
    turn = web.get(f"/api/turns/{accepted['turn_id']}").json()
    assert turn["question"] == "[removed]"
    if end == "fault_before":
        assert events[-1][1] == "failed" and not records(loaded, "turns")
    else:
        assert events[-1] == (len(events), "done", turn)
        assert turn["decline"]["reason"] == "service_problem"
        (record,) = records(loaded, "turns").values()
        assert record["shown"] == turn
        (item,) = web.get("/api/conversations").json()["items"]
        assert item["title"] == "[removed]"
        # The next turn of the conversation: its router gets the earlier question.
        await snapshot.refresh()
        clock.advance(seconds=1)
        web.ask_and_wait("And its target?", conversation_id=accepted["conversation_id"])
        (prompt,) = [text for role, text in ports.models.calls if role == "router"]
        assert "[removed]" in prompt and CARD not in prompt
    for place in (events, records(loaded, "turns"), log_lines):
        assert CARD not in str(place)


async def test_a_turn_that_is_cancelled_in_the_personal_data_check(
    loaded: Any, ports: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    checking = asyncio.Event()

    async def waits(text: str) -> Any:
        assert text == ASKED  # the check itself reads the question as typed
        checking.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(ports.models, "personal_data", waits)
    await snapshot.startup()
    try:
        turn = runner.start(P01, TurnRequest.model_validate({"origin": "ask", "question": ASKED}))
        (task,) = runner._tasks
        await checking.wait()
        assert turn.shown.question == "[removed]"  # also a read of the running turn
        task.cancel()
        await asyncio.wait([task])
        assert task.cancelled()
        assert CARD not in str(turn) and not records(loaded, "turns")
    finally:
        runner.reset()
        await snapshot.shutdown()


@pytest.mark.parametrize(
    ("question", "kept"),
    [("Is ZZRL covered?", "Is ZZRL covered?"), (ASKED, "Is [removed] a card of ZZRL?")],
)
def test_the_question_after_the_personal_data_check(
    web: Any, loaded: Any, question: str, kept: str
) -> None:
    turn = web.ask_and_wait(question)
    (record,) = records(loaded, "turns").values()
    assert turn.question == record["shown"]["question"] == kept


def test_a_summary_has_no_question(web: Any) -> None:
    scope = {"document_id": "RPT000123"}
    assert web.ask_and_wait(None, action="summary_short", scope=scope).question is None
