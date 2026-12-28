"""Follow-ups and starters (docs/specs/07-suggestions.md)."""

import asyncio
import json
from typing import Any

import pytest

from app import prompts, texts
from app.models.answer import Fact, Source, SuggestionCandidate
from app.records import store
from app.settings import settings
from app.suggestions import engine
from app.suggestions.engine import Ranked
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
    named = {"passage_ids": ["p1"], "fact_types": []}  # the short name of the first passage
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


# What code makes by rule for a turn on Sample Rail Co., which is on the list of P01.
TARGET = "What is the price target on Sample Rail Co.?"
RATING = "What is the rating on Sample Rail Co.?"
RISKS = "Which risks do the reports name for Sample Rail Co.?"
BASIS = "What is the price target on Sample Rail Co. based on?"
ON_RAIL = "ZZRL volumes rose."  # a sentence that names the company


def passage(number: int, document_id: str = "RPT000123", **values: Any) -> dict[str, Any]:
    named = {"passage_id": f"{document_id}_v1_{number:04}", "document_id": document_id}
    return {**named, "title": "A title", "answer_text": "Volumes rose.", **values}


def cites(*passages: dict[str, Any]) -> Any:
    """A change of the shown turn: its first sentence cites these passages."""
    empty = dict.fromkeys(
        ("fact_id", "title", "doc_kind", "published_at", "page_from", "page_to", "quote")
        + ("analyst_name", "stated", "current", "newer_report", "label")
    )

    def change(shown: Any) -> None:
        for no, cited in enumerate(passages, start=1):
            named = {"passage_id": cited["passage_id"], "document_id": cited["document_id"]}
            source = {"no": no, "kind": "passage", "version": 1, **named, **empty}
            shown.sources.append(Source.model_validate(source))
        shown.blocks[0].citations = list(range(1, len(passages) + 1))

    return change


def no_suggester(ports: Any) -> None:
    ports.models.unavailable = frozenset({"suggester"})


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
    # The prompt names a passage by a short name, not by its key: the reply is then short.
    assert [(one["passage_id"], one["title"]) for one in prompt["passages"]] == [("p1", "A title")]
    assert [name for _, name, _ in events[-2:]] == ["suggestions", "done"]
    assert events[-2][2]["items"] == events[-1][2]["suggestions"]
    assert 0 < len(events[-2][2]["items"]) <= 3


def test_only_the_cited_passages_go_to_the_suggester(
    web: Any, ports: Any, run_as: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: Only the cited passages go to the suggester. And 3 to 4 candidates come back."""
    schemas = []
    structured = ports.models.structured

    async def noting(role: str, system: str, user: str, schema: Any) -> Any:
        schemas.append(schema["properties"]["candidates"])
        return await structured(role, system, user, schema)

    monkeypatch.setattr(ports.models, "structured", noting)
    text = "Volumes rose. " * 60
    read = [passage(number, title=f"Title {number}", answer_text=text) for number in range(1, 6)]
    run_as(answers(change=cites(read[1], read[3]), passages=read))
    web.ask_and_wait()
    run_as(answers(passages=read))  # no sentence cites a passage: the first 3
    web.ask_and_wait()
    cited, first = (prompt["passages"] for prompt in suggester_calls(ports))
    assert [(one["passage_id"], one["title"]) for one in cited] == [
        ("p1", "Title 2"),
        ("p2", "Title 4"),
    ]
    assert [one["title"] for one in first] == ["Title 1", "Title 2", "Title 3"]
    assert [one["passage_id"] for one in first] == ["p1", "p2", "p3"]
    assert {len(one["answer_text"]) for one in cited + first} == {600}
    assert [(one["minItems"], one["maxItems"]) for one in schemas] == [(3, 4), (3, 4)]


def test_the_prompt_asks_for_the_number_of_candidates_of_the_settings() -> None:
    version, text = prompts.system_prompt("suggester")
    low, high = settings.suggestion_candidates_min, settings.suggestion_candidates_max
    assert version == "3"
    assert f"Return {low} to {high} candidates" in text


def test_the_suggestions_are_off(web: Any, loaded: Any, ports: Any, run_as: Any) -> None:
    """Scenario: The suggestions are off. No call, no rule-made question, an empty list."""
    run_as(answers(ON_RAIL, **WITH_PASSAGE))
    events = web.events(web.ask(suggestions=False).json()["turn_id"])
    assert [name for _, name, _ in events] == ["status", "block", "done"]
    assert events[-1][2]["suggestions"] == []
    assert not {"suggester", "embed"} & {name for name, _ in ports.models.calls}
    (record,) = records(loaded, "turns").values()
    assert record["shown"]["suggestions"] == []
    # The same turn with the field left out gets its suggestions.
    assert len(web.ask_and_wait().suggestions) == 3


def later(web: Any, turn_id: str, user: Any = P01) -> Any:
    return web.post(f"/api/turns/{turn_id}/suggestions", headers=as_user(user))


def test_suggestions_for_an_answer_that_has_ended(
    web: Any, loaded: Any, ports: Any, run_as: Any, reply_with: Any, log_lines: Any
) -> None:
    """Scenario: Suggestions for an answer that has ended."""
    cited = passage(1)
    run_as(answers(ON_RAIL, change=cites(cited), passages=[cited]))
    turn = web.ask_and_wait(suggestions=False)
    before = records(loaded, "turns")
    reply_with(candidate("compare", "Which ports gained freight?"))
    ports.models.calls.clear()
    items = later(web, turn.turn_id).json()["items"]
    assert items[0]["text"] == "Which ports gained freight?"
    assert 2 <= len(items) <= 3
    (prompt,) = suggester_calls(ports)  # the passages come from the sources of the record
    assert [one["passage_id"] for one in prompt["passages"]] == ["p1"]
    assert prompt["answer"] == [ON_RAIL]
    assert records(loaded, "turns") == before
    assert engine.from_click(items[0]["suggestion_id"], items[0]["text"])
    (line,) = [one for one in log_lines if one["event"] == "suggestions"]
    assert line["count"] == len(items)

    # A turn that was shown with suggestions gives those, with no new call.
    shown = web.ask_and_wait("How are the volumes?").suggestions
    ports.models.calls.clear()
    turn_id = next(
        r["turn_id"] for r in records(loaded, "turns").values() if r["shown"]["suggestions"]
    )
    assert later(web, turn_id).json()["items"] == [one.as_json() for one in shown]
    assert not suggester_calls(ports)


def test_later_suggestions_of_a_list_of_reports(web: Any, run_as: Any) -> None:
    run_as(answers(change=listed("RPT000123", "RPT000202")))
    turn = web.ask_and_wait(suggestions=False)
    assert len(later(web, turn.turn_id).json()["items"]) == 2


def test_fewer_than_two_suggestions(web: Any, ports: Any, run_as: Any, monkeypatch: Any) -> None:
    """Scenario: Fewer than two suggestions."""
    monkeypatch.setattr(settings, "suggestions_least", 2)
    ports.models.calls.clear()

    def points(document_id: str) -> str:
        return f'What are the key points of the report "Title of {document_id}"?'

    def small_talk(shown: Any) -> None:
        shown.path = "H"

    run_as(answers(change=lambda shown: shown.blocks.clear()))  # it lists nothing
    first = web.ask_and_wait("Which reports came out today?")
    assert texts_of(first) == [points("RPT000123"), points("RPT000601")]  # the newest two
    assert not {"suggester", "embed"} & {name for name, _ in ports.models.calls}
    # A question of the conversation is not repeated. RPT000301 is restricted.
    again = web.ask_and_wait(points("RPT000123"), conversation_id=first.conversation_id)
    assert texts_of(again) == [points("RPT000601"), points("RPT000202")]
    run_as(answers(change=listed("RPT000202")))  # one of its own comes first
    assert texts_of(web.ask_and_wait("Which ports?")) == [points("RPT000202"), points("RPT000123")]
    run_as(answers("Hello.", change=small_talk))
    assert len(web.ask_and_wait("Hi").suggestions) >= 2


def test_a_question_on_one_report(web: Any, run_as: Any, monkeypatch: Any) -> None:
    """Scenario: A question on one report."""
    monkeypatch.setattr(settings, "suggestions_least", 2)
    run_as(answers(change=lambda shown: shown.blocks.clear()))
    assert web.ask_and_wait(scope={"document_id": "RPT000601"}).suggestions == []


async def _restrict_rail(files: Any) -> None:
    from app.policy import snapshot

    row = {"company_key": "ZZRL:XZZA", "effective_from": "2020-01-01T00:00:00Z"}
    old = [json.loads(line) for line in (await files.get("facts", "restricted.jsonl")).splitlines()]
    await put_rows(files, "restricted.jsonl", [*old, {**old[0], **row, "effective_to": None}])
    await snapshot.refresh()


def test_suggestions_for_a_turn_that_may_not_be_shown_any_more(
    web: Any, loaded: Any, ports: Any, run_as: Any, monkeypatch: Any
) -> None:
    """Scenario: Suggestions for a turn that may not be shown any more."""
    from app.turns import limits

    run_as(answers(ON_RAIL, **WITH_PASSAGE))
    turn_id = web.ask_and_wait(suggestions=False).turn_id
    assert later(web, turn_id, P02).status_code == 404
    assert later(web, "0" * 36).status_code == 404
    with monkeypatch.context() as patch:  # the cost of the day is spent
        patch.setattr(limits, "spent_today", lambda: settings.cost_cap_usd_per_day)
        assert later(web, turn_id).json() == {"items": []}
    web.portal.call(_restrict_rail, loaded)
    assert later(web, turn_id).json() == {"items": []}
    assert not suggester_calls(ports)


def test_a_passage_only_answer(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A passage-only answer. No model wrote it: code makes the questions."""

    def change(shown: Any) -> None:
        shown.blocks.append(block(2, "notice", kind="notice", notice_kind="passage_only"))

    run_as(answers(ON_RAIL, change=change, **WITH_PASSAGE))
    assert texts_of(web.ask_and_wait()) == [TARGET, RATING, RISKS]
    assert not suggester_calls(ports)


def test_a_small_talk_reply(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A small-talk reply. The starters of the screen show under it."""

    def change(shown: Any) -> None:
        shown.path = "H"

    run_as(answers("Hello. Ask me about a report.", change=change))
    turn = web.ask_and_wait()
    assert texts_of(turn) == starters(web) != []
    assert {one.kind for one in turn.suggestions} == {"starter"}
    assert not suggester_calls(ports)
    # They take no model call, so they show with the suggestions off too.
    assert web.ask_and_wait(suggestions=False).suggestions == turn.suggestions
    for one in turn.suggestions:  # a click on one is recorded as on a starter of the screen
        assert engine.from_click(one.suggestion_id, one.text)


def listed(*document_ids: str) -> Any:
    """A change of the shown turn: it lists these reports and has no sentence."""

    def change(shown: Any) -> None:
        shown.blocks.clear()
        for seq, document_id in enumerate(document_ids, start=1):
            hit = {
                "document_id": document_id,
                "title": f"Title of {document_id}",
                "doc_kind": "Company report",
                "published_at": "2025-09-25T11:30:00Z",
                "company_names": [],
                "page_count": 2,
                "page": None,
                "snippet": None,
                "ranker_score": None,
            }
            shown.blocks.append(block(seq, "", kind="report_hit", report_hit=hit))

    return change


def test_a_list_of_reports(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A list of reports. No suggester call: a question for each of the first reports."""
    ports.models.calls.clear()
    run_as(answers(change=listed("RPT000123", "RPT000202", "RPT000601")))
    turn = web.ask_and_wait("Which reports were published this quarter?")
    assert texts_of(turn) == [
        f'What are the key points of the report "Title of {document_id}"?'
        for document_id in ("RPT000123", "RPT000202", "RPT000601")
    ]
    assert {one.kind for one in turn.suggestions} == {"deepen"}
    assert not {"suggester", "embed"} & {name for name, _ in ports.models.calls}
    run_as(answers(change=lambda shown: shown.blocks.clear()))  # nothing is listed
    assert web.ask_and_wait().suggestions == []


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


def test_the_answer_said_that_the_reason_is_not_there(
    web: Any, run_as: Any, reply_with: Any
) -> None:
    """Scenario: No report gives the reason for the rating."""
    why = "What are the main reasons for the current rating of Sample Rail?"
    changed = "How did the rating on Sample Rail change over time?"
    volumes = "Which ports gained freight?"

    def no_reason(shown: Any) -> None:
        text = texts.text("reply.no_reason", company="Sample Rail Co. (ZZRL)")
        block = shown.blocks[0]
        shown.blocks.append(
            block.model_copy(
                update={"seq": block.seq + 50, "kind": "notice", "text": text, "citations": []}
            )
        )

    kinds = (("deepen", why), ("compare", changed), ("quantify", volumes))
    for change, expected in ((None, [why, changed, volumes]), (no_reason, [changed, volumes])):
        run_as(answers(change=change, **WITH_PASSAGE) if change else answers(**WITH_PASSAGE))
        reply_with(*(candidate(kind, text) for kind, text in kinds))
        shown = texts_of(web.ask_and_wait())
        assert [text for _, text in kinds if text in shown] == expected


def test_three_kinds_remain(web: Any, run_as: Any, reply_with: Any) -> None:
    """Scenario: Three kinds remain. One of each kind, the highest score first.

    The first names a company of the list of P01. Of the two that follow, the question shares
    a word with "How large was the order book?", so that one is nearer to it and comes last.
    """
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


def test_a_weak_candidate_is_not_shown(web: Any, run_as: Any, reply_with: Any) -> None:
    """Scenario: A weak candidate is not shown.

    Five of its six words are those of the question: a similarity of 0.83, under the limit of
    a duplicate. It names a fact type only and no company of the list of the user.
    """
    run_as(answers(**WITH_PASSAGE))
    near = candidate("quantify", "Which price target was in force?", passage_ids=[])
    far = candidate("quantify", "How large is the upside?", passage_ids=[])
    reply_with(near | {"fact_types": ["price_target"]}, far | {"fact_types": ["upside"]})
    assert texts_of(web.ask_and_wait("Which price target is in force?")) == [far["text"]]


def test_a_fact_needs_a_role_with_equity(
    web: Any, loaded: Any, run_as: Any, reply_with: Any
) -> None:
    run_as(answers(**WITH_PASSAGE))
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
    """Scenario: The suggester is slow. The rule-made questions are shown, and the late reply
    of the model is not."""
    late = candidate("deepen", "Why did ports gain freight?")

    async def slow(*args: Any, **values: Any) -> StructuredReply:
        await asyncio.sleep(30)
        return StructuredReply({"candidates": [late]}, Usage("fake", "1", 0, 0))

    assert settings.suggestion_wait_s == 3
    monkeypatch.setattr(settings, "suggestion_wait_s", 0.02)
    monkeypatch.setattr(ports.models, "structured", slow)
    run_as(answers(ON_RAIL, **WITH_PASSAGE))
    turn = web.ask_and_wait()
    assert (turn.status, texts_of(turn)) == ("answered", [TARGET, RATING, RISKS])
    (record,) = records(loaded, "turns").values()
    assert [one["text"] for one in record["shown"]["suggestions"]] == [TARGET, RATING, RISKS]
    assert "embed" not in [name for name, _ in ports.models.calls]


def test_the_suggester_is_unavailable(web: Any, ports: Any, run_as: Any, log_lines: Any) -> None:
    """Scenario: The suggester is unavailable."""
    no_suggester(ports)
    run_as(answers(ON_RAIL, **WITH_PASSAGE))
    events = web.events(web.ask().json()["turn_id"])
    assert [name for _, name, _ in events] == ["status", "block", "suggestions", "done"]
    assert events[-1][2]["status"] == "answered"
    assert [one["text"] for one in events[-1][2]["suggestions"]] == [TARGET, RATING, RISKS]
    assert not [line for line in log_lines if line["event"] == "error"]


def test_a_fault_of_the_suggester_is_logged(
    web: Any, run_as: Any, ports: Any, log_lines: Any
) -> None:
    ports.models.canned["suggester"] = [{"match": "", "reply": {"private words": 1}}]
    run_as(answers(**WITH_PASSAGE))
    assert web.ask_and_wait().suggestions == []
    run_as(answers(ON_RAIL, **WITH_PASSAGE))  # code still makes its questions
    assert texts_of(web.ask_and_wait()) == [TARGET, RATING, RISKS]
    errors = [line["error"] for line in log_lines if line["event"] == "error"]
    assert errors == ["ValidationError", "ValidationError"]
    assert "private words" not in str(log_lines)


# --- Candidates that code makes by rule ---------------------------------------------------------


async def test_code_makes_questions_on_the_company_of_the_turn(
    web: Any, loaded: Any, ports: Any, run_as: Any
) -> None:
    """Scenario: Code makes questions on the company of the turn. No model is called for them."""
    key, before, after = "ZZRL:XZZA", "2025-08-01T08:00:00Z", "2025-09-25T08:00:00Z"
    boxes = (box("RPT1", before, key, CODES[1]), box("RPT2", after, key, CODES[0]))
    await load(loaded, report("RPT1", before, key), report("RPT2", after, key), boxes=boxes)
    no_suggester(ports)
    run_as(answers(ON_RAIL))  # no passage: the answer of a lookup
    turn = web.ask_and_wait("How are volumes at ZZRL?")
    assert texts_of(turn) == [
        "What do the latest reports say about Sample Rail Co.?",
        "How did the rating on Sample Rail Co. change over time?",
        TARGET,
    ]
    assert [one.kind for one in turn.suggestions] == ["deepen", "compare", "quantify"]
    assert "embed" not in [name for name, _ in ports.models.calls]
    for one in turn.suggestions:  # a click on one is recorded as on any follow-up
        clicked = engine.from_click(one.suggestion_id, one.text)
        assert clicked and clicked.kind == one.kind


def test_a_second_company_of_the_turn(web: Any, ports: Any, run_as: Any) -> None:
    no_suggester(ports)
    run_as(answers("ZZRL and ZZPL carried more freight.", **WITH_PASSAGE))
    compared = "How does the view on Sample Rail Co. compare with the view on Sample Pipelines Co.?"
    assert texts_of(web.ask_and_wait()) == [compared, TARGET, RISKS]


def test_a_turn_with_no_company_and_no_cited_report(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A turn with no company and no cited report."""
    no_suggester(ports)
    run_as(answers(**WITH_PASSAGE))
    events = web.events(web.ask().json()["turn_id"])
    assert [name for _, name, _ in events] == ["status", "block", "done"]


def test_a_rule_made_question_repeats_a_question(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: A rule-made question repeats a question. Letter case and spaces do not count."""
    no_suggester(ports)
    run_as(answers(ON_RAIL, **WITH_PASSAGE))
    first = web.ask_and_wait("what is the  price target on sample rail co.?")
    assert texts_of(first) == [RATING, RISKS]
    again = web.ask_and_wait("How are volumes?", conversation_id=first.conversation_id)
    assert texts_of(again) == [RATING, RISKS]


def shows_target(shown: Any) -> None:
    """A change of the shown turn: the answer shows the price target of ZZRL as a fact."""
    target: dict[str, Any] = {
        "fact_id": "f1",
        "type": "price_target",
        "company_key": "ZZRL:XZZA",
        "value": 38.0,
        "unit": "per_share",
        "currency": "USD",
        "period": None,
        "as_of": "2025-09-26",
        "label": "$38.00",
        "source": {
            "kind": "coverage_list",
            "document_id": None,
            "page": None,
            "input_fact_ids": [],
        },
    }
    shown.facts.append(Fact.model_validate(target))


def test_the_answer_showed_the_fact(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: The answer showed the fact. Code asks what the target is based on."""
    no_suggester(ports)
    run_as(answers(ON_RAIL, change=shows_target, **WITH_PASSAGE))
    assert texts_of(web.ask_and_wait()) == [BASIS, RATING, RISKS]


def test_the_user_asked_about_the_topic_already(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: The user asked about the topic already. Code embeds no rule-made question."""
    no_suggester(ports)
    run_as(answers(ON_RAIL, **WITH_PASSAGE))
    first = web.ask_and_wait("What are the main RISKS for ZZRL?")
    assert texts_of(first) == [TARGET, RATING]
    # An earlier question of the conversation counts too.
    again = web.ask_and_wait("How are volumes?", conversation_id=first.conversation_id)
    assert texts_of(again) == [TARGET, RATING]
    run_as(answers("ZZRL and ZZPL carried more freight.", **WITH_PASSAGE))
    assert texts_of(web.ask_and_wait("Compare ZZRL with ZZPL")) == [TARGET, RATING, RISKS]
    run_as(answers(ON_RAIL, change=shows_target, **WITH_PASSAGE))
    asked = web.ask_and_wait("What is the target on ZZRL  Based On?")
    assert texts_of(asked) == [RATING, RISKS]


async def test_a_cited_report_with_a_title_of_its_own(
    web: Any, loaded: Any, ports: Any, run_as: Any
) -> None:
    """Scenario: A cited report with a title of its own."""
    no_suggester(ports)
    note = passage(1, "RPT000601", company_keys=[])  # an economics report: it names no company
    run_as(answers(change=cites(note), passages=[note]))
    (asked,) = web.ask_and_wait().suggestions
    assert asked.text == 'What are the key points of the report "Title of RPT000601"?'
    assert asked.kind == "deepen"

    def summary(shown: Any) -> None:
        cites(note)(shown)
        shown.path = "E"

    run_as(answers(change=summary, passages=[note]))  # the turn was the summary of the report
    assert web.ask_and_wait().suggestions == []
    # A second report with the same title: the title names no report.
    twin = report("RPT000602", "2025-09-19T07:00:00Z", area="economics")
    await load(loaded, *REPORTS, twin | {"title": "TITLE OF RPT000601"})
    run_as(answers(change=cites(note), passages=[note]))
    assert web.ask_and_wait().suggestions == []


def test_several_cited_reports(web: Any, ports: Any, run_as: Any) -> None:
    """Scenario: Several cited reports. A late model still leaves a question for each report."""
    no_suggester(ports)
    read = [passage(1, "RPT000601"), passage(1, "RPT000123"), passage(1, "RPT000202")]
    run_as(answers(change=cites(*read), passages=read))
    assert texts_of(web.ask_and_wait("What do the reports say about freight?")) == [
        f'What are the key points of the report "Title of {document_id}"?'
        for document_id in ("RPT000601", "RPT000123", "RPT000202")
    ]


def test_the_one_company_of_the_cited_reports(web: Any, ports: Any, run_as: Any) -> None:
    """Nothing names a company: code takes the one company of the passages that are cited."""
    no_suggester(ports)
    on_rail = passage(1, company_keys=["ZZRL:XZZA"])
    run_as(answers(change=cites(on_rail), passages=[on_rail, passage(2, "RPT000202")]))
    assert texts_of(web.ask_and_wait()) == [
        RISKS,
        'What are the key points of the report "Title of RPT000123"?',
        TARGET,
    ]


# --- The ranking ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("nearest", "passage", "my_name", "expected"),
    [
        (0.0, False, False, 0.5),  # as far from the question as can be
        (0.425, False, False, 0.25),  # half of the way to the limit of a duplicate
        (0.85, False, False, 0.0),  # at the limit
        (0.9, False, False, 0.0),  # never under 0
        (-0.2, False, False, 0.5),  # never over the share of the distance
        (0.85, True, False, 0.25),  # it names a passage of the turn
        (0.85, False, True, 0.25),  # it names a company of "my names"
        (0.0, True, True, 1.0),
    ],
)
def test_the_score_of_a_candidate(
    nearest: float, passage: bool, my_name: bool, expected: float
) -> None:
    assert settings.suggestion_duplicate_similarity == 0.85
    assert engine.score(my_name=my_name, passage=passage, nearest=nearest) == pytest.approx(
        expected
    )


def ranked(text: str, score: float, by_model: bool = True) -> Ranked:
    """A candidate for the ranking. Its kind is the first word of its text."""
    values = {"kind": text.split()[0], "text": text, "passage_ids": [], "fact_types": []}
    return Ranked(SuggestionCandidate.model_validate(values), by_model, score)


@pytest.mark.parametrize(
    ("pool", "expected"),
    [
        pytest.param(
            [ranked("deepen 1", 0.3), ranked("compare 1", 0.9), ranked("quantify 1", 0.6)],
            ["compare 1", "quantify 1", "deepen 1"],
            id="The highest score comes first",
        ),
        pytest.param(
            [ranked("deepen 1", 0.049), ranked("compare 1", 0.05), ranked("quantify 1", 0.0)],
            ["compare 1"],
            id="A weak candidate is not shown: its score is under the floor",
        ),
        pytest.param(
            [
                ranked("deepen rule", 1.0, by_model=False),
                ranked("quantify rule", 1.0, by_model=False),
                ranked("compare 1", 0.2),
                ranked("deepen 1", 0.6),
            ],
            ["deepen 1", "compare 1", "quantify rule"],
            id="A rule-made question fills a free place",
        ),
        pytest.param(
            [ranked("deepen 1", 0.9), ranked("deepen 2", 0.8), ranked("deepen 3", 0.7)]
            + [ranked("compare rule", 0.5, by_model=False), ranked("quantify 1", 0.1)],
            ["deepen 1", "quantify 1", "compare rule"],
            id="One of each kind before a second of a kind",
        ),
        pytest.param(
            [ranked(f"deepen {number}", 1 - number / 10) for number in range(1, 5)],
            ["deepen 1", "deepen 2", "deepen 3"],
            id="Only one kind is left",
        ),
        pytest.param(
            [ranked("challenge 1", 0.5), ranked("quantify 1", 0.5), ranked("deepen 1", 0.5)]
            + [ranked("compare 1", 0.5)],
            ["deepen 1", "compare 1", "quantify 1"],
            id="The same score: deepen, compare, quantify, challenge",
        ),
        pytest.param([], [], id="No candidate"),
    ],
)
def test_the_best_candidates(pool: list[Ranked], expected: list[str]) -> None:
    assert settings.suggestion_score_floor == 0.05 and settings.suggestions_shown == 3
    assert [one.candidate.text for one in engine.best(pool)] == expected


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


UPSIDE = "Which company on my list has the highest upside?"
NEW_REPORT = "Summarise the new report on {}."
# The three templates of the ask screen with the trigger `always`: one for each kind of task.
# They name a company and no day, so a fixed set of reports can answer them on any day.
ASK_RATING = "What are the rating and the price target on {}?"
ASK_RISKS = "Which risks do the reports list for {}?"
ASK_NEWEST = "What are the key points of the newest report on {}?"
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
    assert starters(web, user=P02) == []
    # No company on the list: the question on the highest upside would have no answer.
    assert starters(web, "coverage", user=P02) == []


async def test_a_restricted_company_on_the_list(web: Any, loaded: Any, clock: Any) -> None:
    """Scenario: A restricted company on the list."""
    keys = ["ZZBK:XZZA", "ZZRL:XZZA"]
    path = f"user_lists/{P02.user_key}.json"
    await loaded.put("facts", path, json.dumps({"company_keys": keys}).encode())
    published = "2025-09-25T08:00:00Z"
    await load(loaded, *(report(f"RPT{n}", published, key) for n, key in enumerate(keys)))
    rail = [NEW_REPORT.format("Sample Rail Co."), ASK_RATING.format("ZZRL")]
    assert starters(web, user=P02) == [*rail, ASK_RISKS.format("Sample Rail Co.")]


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
    name = "Sample Rail Co."
    rating, risks = ASK_RATING.format("ZZRL"), ASK_RISKS.format(name)
    assert starters(web) == [NEW_REPORT.format(name), rating, risks]
    clock.advance(days=8)
    await load(loaded, *REPORTS)
    # One for each kind of task, on a company of the user, and none that names a day.
    assert starters(web) == [rating, risks, ASK_NEWEST.format(name)]
    assert starters(web, "coverage") == [UPSIDE]


async def test_a_company_with_no_report(web: Any, loaded: Any) -> None:
    """Scenario: A company with no report. A click would end in "no evidence"."""
    assert ASK_RISKS.format("Sample Rail Co.") in starters(web)
    await load(loaded)  # no report is live
    shown = starters(web)
    # The rating and the price target come from the coverage list, with no report.
    assert shown and all(
        text.startswith("What are the rating and the price target") for text in shown
    )


async def test_a_list_with_no_price_and_target(web: Any, loaded: Any) -> None:
    """Scenario: A list with no price and target. The question on the upside has no answer."""
    assert starters(web, "coverage") == [UPSIDE]
    # A user who keeps no list: no company, so no upside.
    assert starters(web, "coverage", user=P02) == []
    kept = {"company_keys": ["ZZRL:XZZA"]}
    assert web.put("/api/my-list", json=kept, headers=as_user(P02)).status_code == 200
    assert UPSIDE in starters(web, "coverage", user=P02)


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
