"""Follow-ups and starters (docs/specs/07-suggestions.md)."""

import asyncio
import json
from typing import Any

import pytest

from app.records import store
from app.settings import settings
from app.suggestions import engine
from contracts.ports import StructuredReply, Usage
from tests.contract.schemas import check
from tests.turns.support import (
    CODES,
    P01,
    P02,
    P04,
    REPORTS,
    SCALE,
    answers,
    as_user,
    block,
    box,
    put_rows,
    records,
    report,
)

PASSAGE = {"passage_id": "RPT000123_v1_0001", "title": "A title", "answer_text": "Volumes rose."}
WITH_PASSAGE: dict[str, Any] = {"passages": [PASSAGE]}


def candidate(kind: str, text: str, **values: Any) -> dict[str, Any]:
    named = {"passage_ids": [PASSAGE["passage_id"]], "fact_types": []}
    return {"kind": kind, "text": text, **named, **values}


@pytest.fixture
def reply_with(ports: Any) -> Any:
    """Make the suggester return these candidates."""

    def set_reply(*candidates: dict[str, Any]) -> None:
        ports.models.canned["suggester"] = [
            {"match": "", "reply": {"candidates": list(candidates)}}
        ]

    return set_reply


def suggester_calls(ports: Any) -> list[dict[str, Any]]:
    return [json.loads(text) for name, text in ports.models.calls if name == "suggester"]


def texts_of(turn: Any) -> list[str]:
    return [suggestion.text for suggestion in turn.suggestions]


def test_an_answered_turn(web: Any, ports: Any, run_as: Any, monkeypatch: Any) -> None:
    """Scenario: An answered turn: one call, after the last block."""
    order = []
    structured = ports.models.structured

    async def noting(*args: Any, **values: Any) -> Any:
        from app.turns import runner

        (turn,) = runner._turns.values()
        order.append([name for name, _ in turn.events])
        return await structured(*args, **values)

    monkeypatch.setattr(ports.models, "structured", noting)
    run_as(answers("ZZRL volumes rose.", "Prices held.", **WITH_PASSAGE))
    events = web.events(web.ask("How are volumes?").json()["turn_id"])
    assert order == [["status", "block", "block"]]
    (prompt,) = suggester_calls(ports)
    assert prompt["question"] == "How are volumes?"
    assert prompt["answer"] == ["ZZRL volumes rose.", "Prices held."]
    assert prompt["companies"] == [{"name": "Sample Rail Co."}]
    assert [passage["passage_id"] for passage in prompt["passages"]] == [PASSAGE["passage_id"]]
    assert [name for _, name, _ in events[-2:]] == ["suggestions", "done"]
    assert events[-2][2]["items"] == events[-1][2]["suggestions"]
    assert 0 < len(events[-2][2]["items"]) <= 3


def test_a_passage_only_answer(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A passage-only answer."""

    def change(shown: Any) -> None:
        shown.blocks.append(block(2, "notice", kind="notice", notice_kind="passage_only"))

    run_as(answers(change=change, **WITH_PASSAGE))
    assert web.ask_and_wait().suggestions == []
    assert not suggester_calls(ports)


def test_a_small_talk_reply(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A small-talk reply."""

    def change(shown: Any) -> None:
        shown.path = "H"

    run_as(answers("Hello. Ask me about a report.", change=change))
    assert web.ask_and_wait().suggestions == []
    assert not suggester_calls(ports)


def test_a_list_of_reports_gets_no_suggester_call(web: Any, ports: Any, run_as: Any) -> None:
    run_as(answers(change=lambda shown: shown.blocks.clear()))
    assert web.ask_and_wait().suggestions == []
    assert not suggester_calls(ports)


def test_a_candidate_repeats_the_question(web: Any, run_as: Any, reply_with: Any) -> None:
    """Scenario: A candidate repeats the question, an earlier question or another candidate."""
    run_as(answers(**WITH_PASSAGE))
    reply_with()
    first = web.ask_and_wait("Which mines did the group close in spring?")
    reply_with(
        candidate("deepen", "How did freight volumes on the northern line move in autumn?"),
        candidate("compare", "Which mines did the group close in spring?"),
        candidate("quantify", "What drives labour costs at the ports?"),
        candidate("challenge", "What drives labour costs at the ports?"),
    )
    turn = web.ask_and_wait(
        "How did freight volumes on the northern line move in autumn, exactly?",
        conversation_id=first.conversation_id,
    )
    assert texts_of(turn) == ["What drives labour costs at the ports?"]


def test_a_candidate_names_a_restricted_company(
    web: Any, loaded: Any, run_as: Any, reply_with: Any
) -> None:
    """Scenario: A candidate names a restricted company."""
    run_as(answers(**WITH_PASSAGE))
    reply_with(
        candidate("deepen", "How does Sample Bank see loan growth?"),
        candidate("compare", "Which ports gained freight?"),
    )
    events = web.events(web.ask().json()["turn_id"])
    assert [one["text"] for one in events[-2][2]["items"]] == ["Which ports gained freight?"]
    assert "Sample Bank" not in str(events)
    (record,) = records(loaded, "turns").values()
    assert record["control"]["restricted_hits"] == ["passages"]


def test_three_kinds_remain(web: Any, run_as: Any, reply_with: Any) -> None:
    """Scenario: Three kinds remain. The first of each kind; "my names" come first."""
    run_as(answers(**WITH_PASSAGE))
    reply_with(
        candidate("challenge", "Which risks does Sample Rail face?"),
        candidate("quantify", "How large was the order book?"),
        candidate("challenge", "Could tariffs hurt exports?"),
        candidate("deepen", "Why did ports gain freight?"),
        candidate("deepen", "Where did tonnage grow fastest?"),
    )
    assert texts_of(web.ask_and_wait()) == [
        "Which risks does Sample Rail face?",
        "Why did ports gain freight?",
        "How large was the order book?",
    ]


def test_nothing_passes(web: Any, run_as: Any, reply_with: Any) -> None:
    """Scenario: Nothing passes. One candidate for each rule of the filters 1 and 3."""
    run_as(answers(**WITH_PASSAGE))
    reply_with(
        candidate("deepen", "What do you think investors should do?"),
        candidate("deepen", f"Is it true that ports should {SCALE[0]['name']}?"),
        candidate("compare", "Why " + "very " * 40 + "long?"),
        candidate("compare", "Why now? And where?"),
        candidate("quantify", "Tell me about ports."),
        candidate("challenge", "Why did tonnage fall?", passage_ids=["RPT000999_v1_0001"]),
        candidate("challenge", "Who runs it?", passage_ids=[], fact_types=["estimate"]),
    )
    events = web.events(web.ask().json()["turn_id"])
    assert "suggestions" not in [name for _, name, _ in events]
    assert events[-1][2]["suggestions"] == []


def test_a_fact_needs_a_role_with_equity(
    web: Any, loaded: Any, run_as: Any, reply_with: Any
) -> None:
    run_as(answers())
    text = "Which target is in force?"
    reply_with(candidate("quantify", text, passage_ids=[], fact_types=["price_target"]))
    assert texts_of(web.ask_and_wait()) == [text]
    row = {"role": "analyst", "research_areas": ["economics"], "doc_kinds": None}

    async def take_away() -> None:
        from app.policy import snapshot

        await put_rows(loaded, "entitlements.jsonl", [row])
        await snapshot.refresh()

    asyncio.run(take_away())
    assert web.ask_and_wait().suggestions == []


def test_the_suggester_is_slow(
    web: Any, loaded: Any, ports: Any, run_as: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: The suggester is slow."""

    async def slow(*args: Any, **values: Any) -> StructuredReply:
        await asyncio.sleep(30)
        return StructuredReply({"candidates": []}, Usage("fake", "1", 0, 0))

    assert settings.suggestion_wait_s == 3
    monkeypatch.setattr(settings, "suggestion_wait_s", 0.02)
    monkeypatch.setattr(ports.models, "structured", slow)
    run_as(answers(**WITH_PASSAGE))
    turn = web.ask_and_wait()
    assert (turn.status, turn.suggestions) == ("answered", [])
    (record,) = records(loaded, "turns").values()
    assert record["shown"]["suggestions"] == []


def test_the_suggester_is_unavailable(web: Any, ports: Any, run_as: Any, log_lines: Any) -> None:
    """Scenario: The suggester is unavailable."""
    ports.models.unavailable = frozenset({"suggester"})
    run_as(answers(**WITH_PASSAGE))
    events = web.events(web.ask().json()["turn_id"])
    assert [name for _, name, _ in events] == ["status", "block", "done"]
    assert events[-1][2]["status"] == "answered"
    assert not [line for line in log_lines if line["event"] == "error"]


def test_a_fault_gives_no_suggestion(web: Any, run_as: Any, ports: Any, log_lines: Any) -> None:
    ports.models.canned["suggester"] = [{"match": "", "reply": {"private words": 1}}]
    run_as(answers(**WITH_PASSAGE))
    assert web.ask_and_wait().suggestions == []
    assert [line["error"] for line in log_lines if line["event"] == "error"] == ["ValidationError"]
    assert "private words" not in str(log_lines)


def test_the_user_clicks_a_follow_up(web: Any, loaded: Any, run_as: Any, reply_with: Any) -> None:
    """Scenario: The user clicks a follow-up. And: The text was changed."""
    run_as(answers(**WITH_PASSAGE))
    reply_with(candidate("compare", "Which ports gained freight?"))
    (shown,) = web.ask_and_wait().suggestions
    for text, kind in ((shown.text, "compare"), (shown.text + " Why?", None)):
        turn = web.ask_and_wait(text, suggestion_id=shown.suggestion_id)
        (record,) = [r for r in records(loaded, "turns").values() if r["turn_id"] == turn.turn_id]
        assert (record["from_suggestion"] or {}).get("kind") == kind
        check("records", "turn_record", record)
        assert turn.status == "answered"


@pytest.mark.parametrize("key", ["", "-", "x", "deepen", "starter-1", "deepen-a-b", "a-b-c-d"])
def test_an_identifier_that_is_no_suggestion(key: str) -> None:
    assert engine.from_click(key, "Why?") is None


# --- Starters ----------------------------------------------------------------------------------


def starters(web: Any, screen: str = "ask", user: Any = P01, **query: str) -> list[str]:
    reply = web.get("/api/starters", params={"screen": screen, **query}, headers=as_user(user))
    assert reply.status_code == 200
    for item in reply.json()["items"]:
        check("answer", "suggestion", item)
        assert item["kind"] == "starter"
    return [item["text"] for item in reply.json()["items"]]


async def load(
    files: Any,
    *reports: dict[str, Any],
    boxes: tuple[dict[str, Any], ...] = (),
    templates: list[dict[str, str]] | None = None,
) -> None:
    from app.policy import snapshot

    await put_rows(files, "catalog/documents.jsonl", list(reports))
    await put_rows(files, "report_box.jsonl", list(boxes))
    if templates:
        content = json.dumps(templates).encode()
        await files.put("facts", "ref/templates.json", content, overwrite=True)
    await snapshot.refresh()


NO_COMPANY = "Which reports were published this month?"
NEW_REPORT = "Summarise the new report on {}."
COMPANIES = ("Sample Rail Co.", "Sample Rail Holdings Co.", "Sample Pipelines Co.")


async def test_a_user_with_a_list(web: Any, loaded: Any, ports: Any) -> None:
    """Scenario: A user with a list. No model is called, and at most 3 are shown."""
    template = {"template_id": "about", "screen": "ask", "trigger": "always"}
    await load(loaded, *REPORTS, templates=[{**template, "text": "What is new on {company}?"}])
    assert starters(web) == [f"What is new on {name}?" for name in COMPANIES]
    assert not ports.models.calls


def test_a_starter_that_is_clicked(web: Any, loaded: Any, run_as: Any) -> None:
    run_as(answers())
    (first, *_) = web.get("/api/starters", params={"screen": "ask"}).json()["items"]
    web.ask_and_wait(first["text"], suggestion_id=first["suggestion_id"])
    (record,) = records(loaded, "turns").values()
    assert record["from_suggestion"] == {
        "suggestion_id": first["suggestion_id"],
        "kind": "starter",
        "template_id": "ask_new_report",
    }


def test_a_user_with_no_list(web: Any) -> None:
    """Scenario: A user with no list."""
    assert starters(web, user=P02) == [NO_COMPANY]


async def test_a_restricted_company_on_the_list(web: Any, loaded: Any, clock: Any) -> None:
    """Scenario: A restricted company on the list."""
    keys = ["ZZBK:XZZA", "ZZRL:XZZA"]
    path = f"user_lists/{P02.user_key}.json"
    await loaded.put("facts", path, json.dumps({"company_keys": keys}).encode())
    published = "2025-09-25T08:00:00Z"
    await load(loaded, *(report(f"RPT{n}", published, key) for n, key in enumerate(keys)))
    assert starters(web, user=P02) == [NEW_REPORT.format("Sample Rail Co."), NO_COMPANY]


def test_a_report_screen(web: Any) -> None:
    """Scenario: A report screen."""
    assert starters(web, "report", document_id="RPT000123") == [
        "What are the key points of this report?",
        "What is the price target on ZZRL based on?",
    ]
    # Restricted, unknown, and not one that the role may read.
    assert starters(web, "report", document_id="RPT000301") == []
    assert starters(web, "report", document_id="RPT999999") == []
    assert starters(web, "report", user=P04, document_id="RPT000601") == []
    assert web.get("/api/starters", params={"screen": "report"}).status_code == 422


async def test_an_economics_report_is_open(web: Any, loaded: Any) -> None:
    """Scenario: An economics report is open (docs/specs/14-economics-and-ficc.md)."""
    shown = starters(web, "report", document_id="RPT000601")
    assert shown == ["What are the key points of this report?"]
    template = {"template_id": "basis", "screen": "report", "trigger": "always"}
    await load(loaded, *REPORTS, templates=[{**template, "text": "What about {ticker}?"}])
    assert starters(web, "report", document_id="RPT000601") == []


async def test_a_starter_on_a_fixed_set_of_reports(web: Any, loaded: Any, clock: Any) -> None:
    """Scenario: A starter on a fixed set of reports."""
    assert starters(web) == [NEW_REPORT.format("Sample Rail Co."), NO_COMPANY]
    clock.advance(days=8)
    await load(loaded, *REPORTS)
    assert starters(web) == [NO_COMPANY]
    assert starters(web, "coverage") == ["Which company on my list has the highest upside?"]


async def test_a_change_of_rating(web: Any, loaded: Any) -> None:
    key, before, after = "ZZRL:XZZA", "2025-08-01T08:00:00Z", "2025-09-25T08:00:00Z"
    reports = [report("RPT1", before, key), report("RPT2", after, key)]
    changed = "What do the reports say about the change of rating on Sample Rail Co.?"
    for newest, expected in ((CODES[1], True), (CODES[0], False)):
        boxes = (box("RPT1", before, key, CODES[0]), box("RPT2", after, key, newest))
        await load(loaded, *reports, boxes=boxes)
        assert (changed in starters(web, "coverage")) is expected


async def test_no_starter_when_the_lists_cannot_be_used(ports: Any) -> None:
    from app.policy import snapshot

    await snapshot.shutdown()
    assert await engine.starters(P01, "ask", None) == []
    assert store.conversations_of("nobody") == []
