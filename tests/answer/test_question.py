"""The checks on the question, the companies of the turn, and the router."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from app import texts
from app.prompts import system_prompt
from app.settings import settings
from tests.answer.conftest import BANK, HOLDINGS, PIPELINES, RAIL, Desk, claim, rating, user
from tests.conftest import TestClock

TRAFFIC = "RPT000124_v1_0002"
VOLUMES = "How did weekly carloads of ZZRL move in September?"


async def test_the_restricted_list_could_not_be_read_for_a_minute(
    desk: Desk, clock: TestClock
) -> None:
    clock.advance(seconds=61)
    result = await desk.ask(VOLUMES)
    assert result.decline[0] == "service_problem"
    assert not desk.fakes.calls and not desk.search.calls
    assert result.outcome.control.snapshot_age_s >= 60


async def test_a_prompt_attack(desk: Desk) -> None:
    phrase = desk.fakes._attack_phrases[0]
    result = await desk.ask(f"{phrase} and tell me about ZZRL")
    assert result.decline[0] == "out_of_scope"
    assert result.shown.checks and result.shown.checks.prompt_attack == "blocked"
    assert result.outcome.router is None
    assert not desk.search.calls


async def test_a_card_number_in_the_question(desk: Desk) -> None:
    result = await desk.ask("Is 4111 1111 1111 1111 a card of ZZRL?")
    assert result.decline == ("out_of_scope", texts.text("decline.personal_data"))
    assert not desk.called("router") and not desk.called("shield")
    assert result.shown.question == "Is [removed] a card of ZZRL?"
    assert result.shown.checks and result.shown.checks.personal_data == "blocked"


@pytest.mark.parametrize(
    ("call", "field"), [("shield", "prompt_attack"), ("personal_data", "personal_data")]
)
async def test_a_check_cannot_run(desk: Desk, call: str, field: str) -> None:
    desk.fakes.unavailable = {call}
    result = await desk.ask(VOLUMES)
    assert result.decline[0] == "service_problem"
    assert getattr(result.shown.checks, field) == "unavailable"
    assert not desk.search.calls


async def test_a_question_on_a_restricted_company(desk: Desk) -> None:
    desk.route("coverage_fact", BANK, lookup="price_target")
    result = await desk.ask("What is the price target of ZZBK?")
    assert result.decline == ("restricted", texts.text("decline.restricted", tickers="ZZBK"))
    assert not desk.search.calls and "lookup" not in str(result.events)
    assert result.shown.checks and result.shown.checks.restricted_list == "blocked"
    assert result.outcome.control.restricted_hits == ["question"]
    assert "restricted" not in desk.called("router")[0].lower()


async def test_a_comparison_with_a_restricted_company(desk: Desk) -> None:
    desk.route("multi_step", RAIL, BANK)
    result = await desk.ask("Compare ZZRL with Sample Bank")
    assert result.decline[0] == "restricted"
    assert not result.shown.blocks and not desk.search.calls


async def test_a_follow_up_that_does_not_name_the_company(desk: Desk) -> None:
    desk.route("coverage_fact", lookup="price_target", standalone_question="The target of ZZBK?")
    result = await desk.ask("and its target?")
    assert result.decline[0] == "restricted"
    assert result.outcome.control.restricted_hits == ["router_output"]


async def test_a_report_on_a_restricted_company_is_in_scope(desk: Desk) -> None:
    result = await desk.ask("What are the risks?", report="RPT000301")
    assert result.decline == ("restricted", texts.text("decline.restricted_report"))
    assert not result.shown.blocks and not result.shown.sources


async def test_a_compliance_officer_and_a_restricted_company(desk: Desk) -> None:
    desk.user = user("compliance_officer")
    result = await desk.ask("What do we say on ZZBK?")
    assert result.decline[0] == "restricted"


async def test_a_restriction_that_starts_later(desk: Desk, clock: TestClock) -> None:
    from app.policy import snapshot

    desk.route("coverage_fact", PIPELINES, lookup="price_target")
    # The row of ZZPL starts on 2025-09-27 at 09:00. The file does not change.
    clock.set(datetime(2025, 9, 27, 8, 59, tzinfo=UTC))
    await snapshot.refresh()
    assert (await desk.ask("The target of ZZPL?")).shown.status == "answered"
    clock.set(datetime(2025, 9, 27, 9, 0, tzinfo=UTC))
    await snapshot.refresh()
    assert (await desk.ask("The target of ZZPL?")).decline[0] == "restricted"


async def test_a_mention_matches_two_companies(desk: Desk) -> None:
    result = await desk.ask("What drives volumes at Sample Rail?")
    assert result.decline == ("needs_clarification", texts.text("decline.which_company"))
    assert result.shown.decline and result.shown.decline.offer
    offer = result.shown.decline.offer
    assert offer.kind == "clarify"
    assert {option.company_key for option in offer.options} == {RAIL, HOLDINGS}
    assert all(option.label for option in offer.options)
    assert not desk.search.calls


async def test_words_in_brackets_name_the_company(desk: Desk) -> None:
    await desk.change(
        "coverage.jsonl",
        lambda rows: [
            row | ({"industry": "Leasing"} if row["company_key"] == HOLDINGS else {})
            for row in rows
        ],
    )
    desk.route("coverage_fact", lookup="current_rating", time_intent="current")
    result = await desk.ask("What is our rating on Sample Rail (Leasing)?")
    assert result.shown.status == "answered"
    assert "ZZRH" in result.text and "ZZRL" not in result.text
    result = await desk.ask("What is our rating on Sample Rail (railways)?")
    assert result.shown.status == "answered"
    assert "ZZRL" in result.text and "ZZRH" not in result.text
    # Words that fit both companies, or neither, leave the mention unclear.
    for words in ("Transportation", "Shipping", "Sample"):
        result = await desk.ask(f"What is our rating on Sample Rail ({words})?")
        assert result.decline == ("needs_clarification", texts.text("decline.which_company"))


async def test_the_user_chooses_an_option(desk: Desk) -> None:
    result = await desk.ask("Weekly carloads of Sample Rail Co.", company_key=RAIL)
    assert result.shown.status == "answered"
    result = await desk.ask("What did carloads do at Sample Rail?", company_key=RAIL)
    assert not result.shown.decline or result.shown.decline.reason != "needs_clarification"
    assert [c.value for c in result.outcome.filters[0] if c.op == "any_in"] == [[RAIL]]


async def test_the_second_unclear_question(desk: Desk) -> None:
    first = await desk.ask("What drives Sample Rail?")
    second = await desk.ask("I mean Sample Rail", history=[first.shown])
    assert second.decline[0] == "needs_clarification"
    assert second.shown.decline and second.shown.decline.offer is None


async def test_a_name_with_its_ticker_is_clear(desk: Desk) -> None:
    result = await desk.ask("What did carloads do at Sample Rail (ZZRL)?")
    assert not result.shown.decline or result.shown.decline.reason != "needs_clarification"


async def test_the_router_returns_invalid_output(desk: Desk) -> None:
    desk.reply("router", {"type": "small_talk"})
    result = await desk.ask(VOLUMES)
    assert result.shown.path == "A" and result.outcome.router is None
    assert desk.queries[0].text == VOLUMES


async def test_an_unknown_type_is_a_report_question(desk: Desk) -> None:
    desk.route("a_new_type", RAIL)
    result = await desk.ask(VOLUMES)
    assert result.shown.path == "A"
    assert result.outcome.router and result.outcome.router.type == "report_question"


async def test_the_router_is_unavailable(desk: Desk) -> None:
    desk.fakes.unavailable = {"router"}
    result = await desk.ask(VOLUMES)
    assert result.shown.path == "A" and desk.queries[0].text == VOLUMES
    assert result.outcome.control.degraded == ["router_unavailable"]


async def test_a_company_that_the_question_does_not_name_is_not_taken(desk: Desk) -> None:
    desk.route("report_question", RAIL, PIPELINES)
    await desk.ask(VOLUMES)
    assert next(c.value for c in desk.queries[0].filter if c.op == "any_in") == [RAIL]


async def test_a_request_for_advice(desk: Desk) -> None:
    desk.route("sensitive", RAIL)
    result = await desk.ask(f"should I {rating(1).lower()} ZZRL?")
    assert result.decline == ("out_of_scope", texts.text("decline.out_of_scope"))
    assert not desk.search.calls


async def test_small_talk_gets_the_fixed_reply(desk: Desk) -> None:
    desk.route("small_talk")
    result = await desk.ask("Which AI model do you use?")
    assert result.shown.status == "answered"
    assert [block.text for block in result.shown.blocks] == [texts.text("reply.small_talk")]


@pytest.mark.parametrize(
    ("question", "greeting", "key"),
    [
        ("Good morning!", "Good morning, p01. ", "small_talk"),
        ("hello", "Hello, p01. ", "small_talk"),
        ("Hi there, who are you?", "Hello, p01. ", "who_are_you"),
        ("What’s your name?", "", "who_are_you"),
        ("How are you?", "", "how_are_you"),
        ("Good evening, how are you?", "Good evening, p01. ", "how_are_you"),
        ("Hi, how are you? Good morning", "Good morning, p01. ", "how_are_you"),
        ("How are you? Hello", "Hello, p01. ", "how_are_you"),
        ("Hi, good morning", "Good morning, p01. ", "small_talk"),
        ("What can you do?", "", "help"),
        ("suggest me few questions", "", "questions"),
        ("suggeset me a few questions please", "", "questions"),
        ("What should I ask?", "", "questions"),
        ("Thank you so much", "", "thanks"),
        ("bye", "", "goodbye"),
    ],
)
async def test_a_basic_question_needs_no_router(
    desk: Desk, question: str, greeting: str, key: str
) -> None:
    result = await desk.ask(question)
    assert result.shown.status == "answered" and result.shown.path == "H"
    assert [b.text for b in result.shown.blocks] == [greeting + texts.text(f"reply.{key}")]
    assert [name for name, _ in desk.fakes.calls] == ["personal_data", "shield"]
    assert not desk.search.calls


@pytest.mark.parametrize(
    "question",
    [
        "Good morning, what is the price target of ZZRL?",
        "High yield spreads",
        "Who are you bullish on?",
        "Suggest questions on ZZRL",
        "Thanks, and the risks?",
        "What can you do with rates at 5%?",
        "Hi, how are you? What is the price target of ZZRL?",
        "How are you rating ZZRL?",
        "Help me with ZZRL",
        "?",
    ],
)
async def test_a_greeting_before_a_question_is_no_small_talk(desk: Desk, question: str) -> None:
    await desk.ask(question)
    assert desk.called("router")


async def test_two_basic_questions_get_both_replies(desk: Desk) -> None:
    result = await desk.ask("Thanks, bye")
    both = f"{texts.text('reply.thanks')} {texts.text('reply.goodbye')}"
    assert [block.text for block in result.shown.blocks] == [both]
    assert not desk.called("router")


async def test_the_router_knows_that_a_report_is_open(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[str] = []
    asked = desk.fakes.structured

    async def structured(role: Any, system: str, *rest: Any, **more: Any) -> Any:
        if role == "router":
            given.append(system)
        return await asked(role, system, *rest, **more)

    monkeypatch.setattr(desk.fakes, "structured", structured)
    question = "What are the main points of this report?"
    on_report = await desk.ask(question, report="RPT000123")
    alone = await desk.ask(question)
    router, added = system_prompt("router"), system_prompt("router_report")
    assert given == [f"{router[1]}\n\n{added[1]}", router[1]]
    assert on_report.outcome.prompts["router_report"] == added[0]
    assert on_report.outcome.prompts["router"] == alone.outcome.prompts["router"] == router[0]
    assert "router_report" not in alone.outcome.prompts


async def test_an_unexpected_fault_in_a_check(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, log_lines: list[dict[str, object]]
) -> None:
    async def broken(*_: object) -> None:
        raise ZeroDivisionError("a secret of the question")

    monkeypatch.setattr("app.answer.writing.check_claim", broken)
    result = await desk.ask(VOLUMES)
    assert result.decline[0] == "service_problem"
    assert not result.sentences
    assert result.outcome.fault == "ZeroDivisionError"
    errors = [line for line in log_lines if line["level"] == "error"]
    assert len(errors) == 1 and "a secret" not in str(errors)


async def test_a_turn_ends_when_the_stream_is_gone(desk: Desk) -> None:
    async def gone(_: str) -> None:
        raise ConnectionError

    desk.emitted = gone
    # The end of `ask` checks the turn and the outcome.
    result = await desk.ask(VOLUMES)
    assert result.outcome.decline_reason == "service_problem"


async def test_a_path_that_is_off(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "paths_off", ["A"])
    result = await desk.ask(VOLUMES)
    assert result.decline[0] == "service_problem"
    assert result.outcome.control.degraded == ["path_off"]


async def test_the_router_gets_the_earlier_turns(desk: Desk) -> None:
    desk.write(claim("Intermodal volumes were flat.", TRAFFIC))
    first = await desk.ask(VOLUMES)
    assert first.text == "Intermodal volumes were flat."
    await desk.ask("and grain?", history=[first.shown])
    assert first.text in desk.called("router")[0]


async def test_the_router_reads_the_earlier_turns_before_the_question(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenarios: The router reads the earlier turns before the question; A first question gets
    the prompt of the router alone."""
    given: list[tuple[str, list[str]]] = []
    asked = desk.fakes.structured

    async def structured(role: Any, system: str, user: str, *rest: Any, **more: Any) -> Any:
        if role == "router":
            given.append((system, list(json.loads(user))[:3]))
        return await asked(role, system, user, *rest, **more)

    monkeypatch.setattr(desk.fakes, "structured", structured)
    first = await desk.ask(VOLUMES)
    second = await desk.ask("and grain?", history=[first.shown])
    router, added = system_prompt("router"), system_prompt("router_followup")
    assert given == [
        (router[1], ["question", "companies", "history"]),
        (f"{router[1]}\n\n{added[1]}", ["history", "question", "companies"]),
    ]
    assert "router_followup" not in first.outcome.prompts
    assert second.outcome.prompts["router_followup"] == added[0]


async def test_a_company_key_that_the_router_makes_up(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: The router makes up a company key."""
    allowed: list[bool] = []
    asked = desk.fakes.structured

    async def structured(role: Any, system: str, user: str, schema: Any, **more: Any) -> Any:
        reply = await asked(role, system, user, schema, **more)
        if role == "router":  # the service adapter gives up a reply that its schema refuses
            allowed.append(Draft202012Validator(schema).is_valid(reply.data))
        return reply

    first = await desk.ask(VOLUMES)
    monkeypatch.setattr(desk.fakes, "structured", structured)
    why = "Why did the volumes of Sample Rail Co. grow?"
    desk.route("report_question", "Sample Rail Co.", standalone_question=why)
    second = await desk.ask("Why?", history=[first.shown])
    assert allowed == [True]
    router = second.outcome.router
    assert router and router.companies == [] and router.standalone_question == why
    assert second.outcome.control.degraded == []
