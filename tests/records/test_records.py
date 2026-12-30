"""Records, events and the history (docs/specs/08-turns-and-records.md)."""

import asyncio
from typing import Any

import pytest

from app import texts
from app.answer.pipeline import TurnContext, TurnOutcome
from app.models.answer import Claim, RouterOutput, Source, Turn
from app.models.records import CheckResult, ClaimResult, ClauseModel, EventRecord, Retrieved
from app.records import store
from app.turns import runner
from app.turns.release import Emit
from contracts.ports import FileExists, Usage
from tests.contract.schemas import check, check_api
from tests.turns.support import (
    P01,
    P02,
    REPORTS,
    answers,
    as_user,
    block,
    declines,
    put_rows,
    records,
    report,
)


def router(question: str, *companies: str) -> RouterOutput:
    return RouterOutput.model_validate(
        {
            "type": "report_question",
            "companies": list(companies),
            "unresolved_mentions": [],
            "period": None,
            "metric": None,
            "document_ref": None,
            "scope": "firm_first",
            "time_intent": "current",
            "standalone_question": question,
            "lookup": None,
            "list_owner": None,
            "analyst_ref": None,
        }
    )


def claim(text: str, *, released: bool) -> ClaimResult:
    result: Any = "pass" if released else "fail"
    return ClaimResult(
        claim=Claim(text=text, passage_ids=["RPT000123_v1_0001"], fact_ids=[], view="firm"),
        checks=[CheckResult(check="number", result=result, detail=None)],
        released=released,
        block_seq=1 if released else None,
    )


FULL: dict[str, Any] = {
    "router": router("What about Sample Rail?", "ZZRL:XZZA"),
    "filters": [[ClauseModel(field="draft", op="eq", value=False)]],
    "retrieved": [
        Retrieved(
            passage_id="RPT000123_v1_0001",
            document_id="RPT000123",
            version=1,
            fused_score=0.03,
            ranker_score=2.5,
            sent=True,
        )
    ],
    # The passage that the writer read: the suggester is called for a turn that holds one.
    "passages": [{"passage_id": "RPT000123_v1_0001", "answer_text": "Volumes recovered."}],
}


def test_an_answered_turn(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: An answered turn."""
    claims = [claim("Volumes recovered.", released=True)]
    run_as(
        answers(
            **FULL,
            claims=claims,
            prompts={"writer": "3"},
            models={"writer": "fake 1"},
            timings_ms={"search": 5},
        )
    )
    turn = web.ask_and_wait()
    ((path, record),) = records(loaded, "turns").items()
    assert path == f"turns/2025/09/26/{turn.turn_id}.json"
    check("records", "turn_record", record)
    assert (record["user_key"], record["role"], record["side"], record["analyst_key"]) == (
        P01.user_key,
        P01.role,
        P01.side,
        P01.analyst_key,
    )
    assert record["router"] == FULL["router"].as_json()
    assert record["filters"] == [[{"field": "draft", "op": "eq", "value": False}]]
    assert record["retrieved"][0]["ranker_score"] == 2.5
    assert record["claims"] == [claims[0].as_json()]
    assert record["shown"] == turn.as_json()
    assert record["versions"]["prompts"] == {"writer": "3", "suggester": "7"}
    assert record["timings_ms"] == {"search": 5, "suggestions": 0, "total": 0}


def test_a_removed_sentence(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A removed sentence."""
    run_as(answers(claims=[claim("Margin rose to 41%.", released=False)]))
    web.ask_and_wait()
    (record,) = records(loaded, "turns").values()
    assert record["claims"][0]["claim"]["text"] == "Margin rose to 41%."
    assert record["claims"][0]["checks"][0]["result"] == "fail"
    assert "41%" not in str(record["shown"])


def test_a_turn_record_with_the_old_list_of_numbers() -> None:
    """Scenario: A turn record with the old list of numbers."""
    now = claim("Fuel costs fell 4%.", released=True)
    old = now.as_json()
    old["claim"]["numbers"] = [{"as_written": "4%", "passage_id": "RPT000123_v1_0001"}]
    assert ClaimResult.model_validate(old) == now
    assert "numbers" in old["claim"]  # what was passed in is not changed
    with pytest.raises(ValueError):  # the writer may not give the list: its reply is no record
        Claim.model_validate(old["claim"])
    with pytest.raises(ValueError):  # and no other unknown field is let through
        ClaimResult.model_validate(now.as_json() | {"claim": now.claim.as_json() | {"calc": None}})


def test_a_question_with_a_blocked_number(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A question with a blocked number. The pipeline replaces it; nothing keeps it."""

    async def blocked(context: TurnContext, emit: Emit) -> TurnOutcome:
        context.turn.shown.question = "Is [removed] mine?"
        return await declines("out_of_scope")(context, emit)

    run_as(blocked)
    turn = web.ask_and_wait("Is 1234-5678 mine?")
    assert turn.question == "Is [removed] mine?"
    assert web.get("/api/conversations").json()["items"][0]["title"] == "Is [removed] mine?"
    assert "1234-5678" not in str(loaded._files)


def test_a_run_on_the_fakes(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A run on the fakes."""
    run_as(answers())
    web.ask_and_wait()
    (record,) = records(loaded, "turns").values()
    adapters = record["versions"]["adapters"]
    assert {adapters[name] for name in ("parser", "search", "models")} == {"fake"}
    assert len(record["versions"]["settings_hash"]) == 64


def test_a_turn_on_the_fakes(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A turn on the fakes. And of specification 02: Usage reaches the record."""
    tokens = {"writer": {"input": 120, "output": 30}}
    run_as(answers(models={"writer": "fake 1"}, tokens=tokens, passages=FULL["passages"]))
    web.ask_and_wait()
    (record,) = records(loaded, "turns").values()
    assert record["cost_usd"] == 0
    assert record["tokens"]["writer"] == {"input": 120, "output": 30}
    assert record["tokens"]["suggester"]["input"] > 0  # as the fake suggester reported it
    assert record["versions"]["models"] == {"writer": "fake 1", "suggester": "fake 1"}


def test_cached_input_tokens_reach_the_record(
    web: Any, loaded: Any, run_as: Any, ports: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: Cached input tokens reach the record."""
    tokens = {"writer": {"input": 1_356, "output": 30, "cached": 1_152}}
    run_as(answers(models={"writer": "fake 1"}, tokens=tokens, passages=FULL["passages"]))
    web.ask_and_wait()
    (record,) = records(loaded, "turns").values()
    check("records", "turn_record", record)
    assert record["tokens"]["writer"] == tokens["writer"]
    # The suggester is called for the turn. The fake reports no cached token.
    assert record["tokens"]["suggester"]["cached"] == 0
    # A model service that read a part of the prompt of the suggester from its cache.
    reported = Usage("fake", "1", 1_356, 9, cached_input_tokens=1_152)
    monkeypatch.setattr(ports.models, "_usage", lambda *_: reported)
    web.ask_and_wait(headers=as_user(P02))
    record = next(r for r in records(loaded, "turns").values() if r["user_key"] == P02.user_key)
    assert record["tokens"]["suggester"] == {"input": 1_356, "output": 9, "cached": 1_152}


async def test_a_record_is_never_changed(loaded: Any, web: Any, run_as: Any) -> None:
    """Scenario: A record is never changed. And: A write to a record that exists."""
    run_as(answers())
    web.ask_and_wait()
    ((path, _),) = records(loaded, "turns").items()
    first = await loaded.get("records", path)
    record = await store.read_record(path)
    record.cost_usd = 99
    with pytest.raises(FileExists):
        await store.save_turn_record(record)
    assert await loaded.get("records", path) == first


def feedback(web: Any, turn_id: str, headers: Any = None, **body: Any) -> int:
    reply = web.post(f"/api/turns/{turn_id}/feedback", json=body, headers=headers)
    return int(reply.status_code)


def test_a_thumbs_down_with_a_reason(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A thumbs-down with a reason."""
    run_as(answers())
    turn_id = web.ask_and_wait().turn_id
    before = records(loaded, "turns")
    assert feedback(web, turn_id, rating="down", reason="wrong_source") == 204
    ((path, event),) = records(loaded, "events").items()
    check("records", "event_record", event)
    assert path == f"events/2025/09/26/{event['event_id']}.json"
    assert (event["kind"], event["turn_id"], event["user_key"]) == (
        "feedback",
        turn_id,
        P01.user_key,
    )
    assert event["feedback"] == {"rating": "down", "reason": "wrong_source", "comment": None}
    assert records(loaded, "turns") == before


def test_a_second_feedback_on_the_same_turn(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A second feedback on the same turn. The tool's test covers "the newest"."""
    run_as(answers())
    turn_id = web.ask_and_wait().turn_id
    assert feedback(web, turn_id, rating="up") == feedback(web, turn_id, rating="down") == 204
    assert len(records(loaded, "events")) == 2


async def test_a_rating_shows_again_and_can_be_taken_back(
    web: Any, loaded: Any, run_as: Any, clock: Any
) -> None:
    """Scenario: A rating is taken back."""
    run_as(answers())
    turn = web.ask_and_wait()
    path = f"/api/conversations/{turn.conversation_id}"
    assert web.get(path).json()["ratings"] == {}
    for rating, shown in (
        ("up", {turn.turn_id: "up"}),
        ("down", {turn.turn_id: "down"}),
        ("none", {}),
    ):
        clock.advance(seconds=1)
        assert feedback(web, turn.turn_id, rating=rating) == 204
        assert web.get(path).json()["ratings"] == shown
        await loaded.put("records", "events/2025/09/26/broken.json", b"{}", overwrite=True)
        await runner.startup()
        assert web.get(path).json()["ratings"] == shown


def test_the_turn_keeps_the_company_that_the_user_chose(web: Any, run_as: Any) -> None:
    run_as(answers())
    question = "What is the target on Sample Rail Co.?"
    turn = web.ask_and_wait(question, company_key="ZZRL:XZZA")
    (shown,) = web.get(f"/api/conversations/{turn.conversation_id}").json()["turns"]
    assert shown["company_key"] == "ZZRL:XZZA"


def test_feedback_on_another_users_turn(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: Feedback on another user's turn. A copy has the same rule."""
    run_as(answers())
    turn_id = web.ask_and_wait().turn_id
    assert feedback(web, turn_id, as_user(P02), rating="up") == 404
    assert web.post(f"/api/turns/{turn_id}/copy", headers=as_user(P02)).status_code == 404
    assert not records(loaded, "events")
    assert web.post(f"/api/turns/{turn_id}/copy").status_code == 204
    (event,) = records(loaded, "events").values()
    assert EventRecord.model_validate(event).kind == "copy"


# --- History ------------------------------------------------------------------------------


async def test_after_a_restart(web: Any, run_as: Any, clock: Any) -> None:
    """Scenario: After a restart."""
    run_as(answers())
    first = web.ask_and_wait("First? " + "x" * 100)
    clock.advance(seconds=1)
    web.ask_and_wait("Second?", conversation_id=first.conversation_id)
    clock.advance(seconds=1)
    web.ask_and_wait("Other?")
    listed = web.get("/api/conversations").json()
    opened = web.get(f"/api/conversations/{first.conversation_id}").json()
    for item in listed["items"]:
        check_api("ConversationSummary", item)
    assert [(item["title"][:6], item["turn_count"]) for item in listed["items"]] == [
        ("Other?", 1),
        ("First?", 2),
    ]
    assert len(listed["items"][1]["title"]) == 80
    assert [turn["question"][:6] for turn in opened["turns"]] == ["First?", "Second"]

    await runner.startup()

    assert web.get("/api/conversations").json() == listed
    assert web.get(f"/api/conversations/{first.conversation_id}").json() == opened


async def test_a_record_that_is_not_valid_does_not_stop_the_start(
    loaded: Any, log_lines: Any
) -> None:
    await loaded.put("records", "turns/2025/09/26/broken.json", b"private words")
    await runner.startup()
    assert [line["turn_id"] for line in log_lines if line["event"] == "error"] == ["broken"]
    assert "private" not in str(log_lines)


async def test_a_conversation_of_summaries_has_the_title_of_its_report(
    web: Any, loaded: Any, run_as: Any
) -> None:
    """Scenario: The title of a conversation with no question. The title of a report that the user
    cannot read now does not show."""
    run_as(answers())
    title = web.get("/api/reports/RPT000123").json()["title"]
    web.ask_and_wait(None, action="summary_short", scope={"document_id": "RPT000123"})
    assert web.get("/api/conversations").json()["items"][0]["title"] == f"Summary: {title}"[:80]
    await restrict(loaded, "ZZRL:XZZA")
    assert web.get("/api/conversations").json()["items"][0]["title"] == "Summary: RPT000123"


async def test_a_topic_search_says_so_in_the_list(web: Any, run_as: Any, clock: Any) -> None:
    """Also after a restart, when the list comes from the index file of the day."""
    run_as(answers())
    web.ask_and_wait("rail volumes", action="topic_search", origin="search")
    clock.advance(days=1)
    await runner.startup()
    await store.index_closed_days()
    await runner.startup()
    assert web.get("/api/conversations").json()["items"][0]["title"] == "Search: rail volumes"


def test_the_list_names_the_report_of_a_conversation(web: Any, run_as: Any, clock: Any) -> None:
    """Scenario: The list names the report of a conversation."""

    def ask(question: str | None, report: str | None, **body: Any) -> str:
        clock.advance(seconds=1)
        scope = {"document_id": report} if report else None
        return str(web.ask_and_wait(question, scope=scope, **body).conversation_id)

    run_as(answers())
    ask("On all reports?", None)
    ask(None, "RPT000123", action="summary_short")
    asked = ask("On the report?", "RPT000123")
    ask("And on all reports?", None, conversation_id=asked)
    summary = ask(None, "RPT000601", action="summary_long")
    ask("What does the summary leave out?", "RPT000601", conversation_id=summary)
    items = web.get("/api/conversations").json()["items"]
    assert [item["document_id"] for item in items] == ["RPT000601", "RPT000123", None, None]


def test_a_follow_up_uses_the_conversation(web: Any, run_as: Any, clock: Any) -> None:
    """Scenario: A follow-up uses the conversation."""
    seen: list[list[Turn]] = []

    def keeping(double: Any) -> Any:
        async def run_turn(context: TurnContext, emit: Emit) -> TurnOutcome:
            seen.append(context.history)
            result: TurnOutcome = await double(context, emit)
            return result

        return run_turn

    conversation: dict[str, Any] = {}
    for number in range(5):
        run_as(keeping(declines("restricted") if number == 2 else answers(f"Sentence {number}.")))
        turn = web.ask_and_wait(f"Question {number}?", **conversation)
        conversation = {"conversation_id": turn.conversation_id}
        clock.advance(seconds=1)
    assert seen[0] == []
    assert [turn.question for turn in seen[4]] == ["Question 1?", "Question 2?", "Question 3?"]
    assert [[block.text for block in turn.blocks] for turn in seen[4]] == [
        ["Sentence 1."],
        [],
        ["Sentence 3."],
    ]


def test_the_turns_of_a_conversation_are_read_together(
    web: Any, loaded: Any, run_as: Any, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_as(answers())
    first = web.ask_and_wait("Question 0?")
    for number in (1, 2):
        clock.advance(seconds=1)
        web.ask_and_wait(f"Question {number}?", conversation_id=first.conversation_id)
    get = loaded.get
    open_now, most = 0, 0

    async def counted(area: str, path: str) -> Any:
        nonlocal open_now, most
        open_now += 1
        most = max(most, open_now)
        for _ in range(4 - open_now):  # a read that starts earlier ends later
            await asyncio.sleep(0)
        open_now -= 1
        return await get(area, path)

    monkeypatch.setattr(loaded, "get", counted)
    opened = web.get(f"/api/conversations/{first.conversation_id}").json()
    assert most == 3
    assert [turn["question"] for turn in opened["turns"]] == [f"Question {n}?" for n in range(3)]


def cites(document_id: str, title: str, **fields: Any) -> Any:
    # The two fields with a default stay out.
    empty = dict.fromkeys(set(Source.model_fields) - {"can_open", "whole_report"})

    def change(shown: Turn) -> None:
        values = {"no": 1, "kind": "passage", "document_id": document_id, "title": title}
        shown.sources = [Source.model_validate({**empty, **values, **fields})]

    return change


async def restrict(files: Any, company_key: str) -> None:
    from app.policy import snapshot

    row = {"company_key": company_key, "effective_from": "2025-09-01T00:00:00Z"}
    await put_rows(files, "restricted.jsonl", [{**row, "effective_to": None}])
    await snapshot.refresh()


@pytest.mark.parametrize(
    ("question", "double"),
    [
        ("What about the target?", answers("Sample Rail volumes recovered.")),
        ("What about the target?", answers(router=router("The target?", "ZZRL:XZZA"))),
        ("What about the target?", answers(change=cites("RPT000123", "A steady year"))),
        ("Is ZZRL covered?", answers()),
    ],
)
async def test_an_earlier_answer_on_a_company_restricted_since(
    web: Any, loaded: Any, run_as: Any, question: str, double: Any
) -> None:
    """The API description: each turn is screened again against the list in force now."""
    run_as(double)
    turn = web.ask_and_wait(question)
    other = web.ask_and_wait("And the weather?") if question == "Is ZZRL covered?" else None
    await restrict(loaded, "ZZRL:XZZA")

    (shown,) = web.get(f"/api/conversations/{turn.conversation_id}").json()["turns"]
    check("answer", "turn", shown)
    assert shown["question"] == question
    assert (shown["status"], shown["blocks"], shown["sources"]) == ("declined", [], [])
    assert shown["decline"]["text"] == texts.text("decline.restricted_content")
    assert web.get(f"/api/turns/{turn.turn_id}").json() == shown
    if other:
        assert web.get(f"/api/turns/{other.turn_id}").json() == other.as_json()


NOTE = "RPT000700"
NAMED = {"named_company_keys": ["ZZRL:XZZA"]}  # in one of its passages, or on a page
TICKER = {"tickers": ["zzrl"]}  # loaded before the company was in the company list


async def ask_on_the_note(web: Any, files: Any, run_as: Any, change: Any, **row: Any) -> Turn:
    """A turn on a note with no company of its own. No shown text names the company."""
    from app.policy import snapshot

    note = report(NOTE, "2025-09-20T07:00:00Z") | row
    await put_rows(files, "catalog/documents.jsonl", [*REPORTS, note])
    await snapshot.refresh()
    assert web.get(f"/api/reports/{NOTE}").status_code == 200
    run_as(answers("Freight volumes rose.", change=None if change == "scope" else change))
    scope = {"scope": {"document_id": NOTE}} if change == "scope" else {}
    turn: Turn = web.ask_and_wait("What about the sector?", **scope)
    return turn


@pytest.mark.parametrize("row", [NAMED, TICKER], ids=["named", "ticker"])
@pytest.mark.parametrize("use", ["scope", "listed", "cited"])
async def test_an_earlier_answer_from_a_report_restricted_since(
    web: Any, loaded: Any, run_as: Any, clock: Any, use: str, row: dict[str, Any]
) -> None:
    """Scenario: An earlier answer from a report restricted since."""
    change = {"scope": "scope", "listed": lists(NOTE), "cited": cites(NOTE, "Sector note")}[use]
    turn = await ask_on_the_note(web, loaded, run_as, change, **row)
    paths = f"/api/conversations/{turn.conversation_id}", f"/api/turns/{turn.turn_id}"

    await restrict(loaded, "ZZPL:XZZA")  # another company: the report opens and the turn stays
    assert web.get(f"/api/reports/{NOTE}").status_code == 200
    assert web.get(paths[0]).json()["turns"] == [turn.as_json()]
    assert web.get(paths[1]).json() == turn.as_json()

    await restrict(loaded, "ZZRL:XZZA")
    assert web.get(f"/api/reports/{NOTE}").status_code == 403
    (shown,) = web.get(paths[0]).json()["turns"]
    check("answer", "turn", shown)
    assert (shown["status"], shown["blocks"], shown["sources"]) == ("declined", [], [])
    assert shown["decline"]["text"] == texts.text("decline.restricted_content")
    assert web.get(paths[1]).json() == shown
    assert web.events(turn.turn_id) == [(1, "done", shown)]  # the replayed stream
    # The list gives the question, which the turn keeps, and nothing of the report.
    (item,) = web.get("/api/conversations").json()["items"]
    assert item["title"] == shown["question"] == "What about the sector?"

    seen: list[Turn] = []

    async def follow_up(context: TurnContext, emit: Emit) -> TurnOutcome:
        seen.extend(context.history)
        return await answers()(context, emit)

    run_as(follow_up)
    clock.advance(seconds=1)
    web.ask_and_wait("And now?", conversation_id=turn.conversation_id)
    assert [earlier.as_json() for earlier in seen] == [shown]  # what the router gets


async def test_an_answer_that_cites_a_report_that_was_closed_already(
    web: Any, loaded: Any, run_as: Any
) -> None:
    """Scenario: An answer that cites a report that was closed already."""
    # As the answer gives it when the note named a restricted company at that time.
    closed = cites(NOTE, "Sector note", can_open=False)
    turn = await ask_on_the_note(web, loaded, run_as, closed, **NAMED)
    replay = web.events(turn.turn_id)
    await restrict(loaded, "ZZRL:XZZA")
    assert web.get(f"/api/reports/{NOTE}").status_code == 403
    opened = web.get(f"/api/conversations/{turn.conversation_id}").json()
    assert opened["turns"] == [turn.as_json()]
    assert web.events(turn.turn_id) == replay


async def test_only_the_live_version_of_a_report_closes_an_earlier_answer(
    web: Any, loaded: Any, run_as: Any
) -> None:
    turn = await ask_on_the_note(web, loaded, run_as, cites(NOTE, "Sector note"))
    old = report(NOTE, "2025-09-20T07:00:00Z") | NAMED | {"status": "replaced"}
    new = report(NOTE, "2025-09-20T07:00:00Z") | {"version": 2}
    await put_rows(loaded, "catalog/documents.jsonl", [*REPORTS, old, new])
    await restrict(loaded, "ZZRL:XZZA")
    assert web.get(f"/api/reports/{NOTE}").status_code == 200
    assert web.get(f"/api/turns/{turn.turn_id}").json() == turn.as_json()


async def test_a_person_moves_to_another_role(web: Any, loaded: Any, run_as: Any) -> None:
    """Scenario: A person moves to another role: the history stays, a new scope replies 404."""
    from app.policy import snapshot

    run_as(answers(change=cites("RPT000123", "A steady year")))
    turn = web.ask_and_wait(scope={"document_id": "RPT000123"})
    row = {"role": "analyst", "research_areas": ["economics"], "doc_kinds": None}
    await put_rows(loaded, "entitlements.jsonl", [row])
    await snapshot.refresh()
    opened = web.get(f"/api/conversations/{turn.conversation_id}").json()
    assert opened["turns"] == [turn.as_json()]
    assert web.ask(scope={"document_id": "RPT000123"}).status_code == 404


async def withdraw(files: Any, document_id: str) -> None:
    from app.policy import snapshot
    from tests.turns.support import REPORTS

    rows = [
        {**row, "status": "withdrawn"} if row["document_id"] == document_id else row
        for row in REPORTS
    ]
    await put_rows(files, "catalog/documents.jsonl", rows)
    await snapshot.refresh()


async def test_the_stream_of_an_ended_turn_passes_the_screen_of_the_history(
    web: Any, loaded: Any, run_as: Any
) -> None:
    run_as(answers("ZZRL volumes recovered."))
    turn = web.ask_and_wait()
    replay = web.events(turn.turn_id)
    assert [name for _, name, _ in replay].count("block") == 1
    await restrict(loaded, "ZZPL:XZZA")  # another company: the replay stays as it was
    assert web.events(turn.turn_id) == replay
    await restrict(loaded, "ZZRL:XZZA")
    now = web.get(f"/api/turns/{turn.turn_id}").json()
    assert now["decline"]["reason"] == "restricted"
    for headers in ({}, {"Last-Event-ID": "1"}):
        assert web.events(turn.turn_id, **headers) == [(1, "done", now)]


async def test_a_failed_turn_passes_the_screen_as_well(
    web: Any, loaded: Any, run_as: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fails(record: Any) -> None:
        raise RuntimeError

    monkeypatch.setattr(store, "save_turn_record", fails)
    run_as(answers("ZZRL volumes recovered."))
    turn_id = web.ask().json()["turn_id"]
    for _ in range(2):
        names = [name for _, name, _ in web.events(turn_id)]
        assert "block" in names and names[-1] == "failed"
    await restrict(loaded, "ZZRL:XZZA")
    ((_, name, now),) = web.events(turn_id)
    assert (name, now["blocks"]) == ("done", [])
    assert web.get(f"/api/turns/{turn_id}").json() == now


def lists(document_id: str) -> Any:
    """A turn of path C1: a report as a hit, and no source."""

    def change(shown: Turn) -> None:
        hit = {
            "document_id": document_id,
            "title": "A steady year",
            "doc_kind": "Company report",
            "published_at": "2025-09-25T11:30:00Z",
            "company_names": [],
            "page_count": 3,
            "page": None,
            "snippet": None,
            "ranker_score": None,
        }
        shown.blocks = [block(1, "A steady year", kind="report_hit", report_hit=hit)]

    return change


@pytest.mark.parametrize("change", [cites("RPT000123", "A steady year"), lists("RPT000123")])
async def test_an_earlier_answer_from_a_report_withdrawn_since(
    web: Any, loaded: Any, run_as: Any, change: Any
) -> None:
    from app.policy import snapshot
    from tests.turns.support import REPORTS

    run_as(answers(change=change))
    turn = web.ask_and_wait()
    path = f"/api/conversations/{turn.conversation_id}"
    # A newer version: the report is still live, and the turn stays.
    rows = [{**row, "version": 2} for row in REPORTS]
    await put_rows(loaded, "catalog/documents.jsonl", rows)
    await snapshot.refresh()
    assert web.get(path).json()["turns"] == [turn.as_json()]

    await withdraw(loaded, "RPT000202")  # another report
    assert web.get(path).json()["turns"] == [turn.as_json()]
    await withdraw(loaded, "RPT000123")
    (shown,) = web.get(path).json()["turns"]
    check("answer", "turn", shown)
    assert (shown["status"], shown["blocks"], shown["sources"]) == ("declined", [], [])
    assert shown["decline"] == {
        "reason": "no_evidence",
        "text": texts.text("decline.withdrawn_content"),
        "offer": None,
    }
    assert web.events(turn.turn_id) == [(1, "done", shown)]


def test_feedback_and_copy_share_a_limit(web: Any, loaded: Any, run_as: Any, clock: Any) -> None:
    run_as(answers())
    turn_id = web.ask_and_wait().turn_id
    other = web.ask_and_wait(headers=as_user(P02)).turn_id
    for _ in range(15):
        assert feedback(web, turn_id, rating="up") == 204
        assert web.post(f"/api/turns/{turn_id}/copy").status_code == 204
    clock.advance(seconds=20)
    for reply in (
        web.post(f"/api/turns/{turn_id}/copy"),
        web.post(f"/api/turns/{turn_id}/feedback", json={"rating": "up"}),
    ):
        assert reply.status_code == 429
        assert reply.json()["error"]["code"] == "rate_limited"
        assert reply.headers["retry-after"] == "40"
    assert len(records(loaded, "events")) == 30
    assert feedback(web, other, as_user(P02), rating="up") == 204
    clock.advance(seconds=40)
    assert feedback(web, turn_id, rating="up") == 204


def test_personal_data_in_a_comment(web: Any, loaded: Any, ports: Any, run_as: Any) -> None:
    run_as(answers())
    turn_id = web.ask_and_wait().turn_id
    card = "4111 1111 1111 1111"  # a published test number

    def stored(comment: str) -> Any:
        before = set(records(loaded, "events"))
        assert feedback(web, turn_id, rating="down", comment=comment) == 204
        (path,) = set(records(loaded, "events")) - before
        return records(loaded, "events")[path]["feedback"]["comment"]

    assert stored("Not useful.") == "Not useful."
    assert stored(f"My card {card} is here, and {card}.") == (
        "My card [removed] is here, and [removed]."
    )
    ports.models.unavailable = frozenset({"personal_data"})
    assert stored("Not useful.") == "[removed]"
