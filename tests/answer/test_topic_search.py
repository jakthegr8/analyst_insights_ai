"""A topic search: the checks on its words, and no router (docs/specs/06-answering.md)."""

import json
from typing import Any

import pytest

from app import texts
from app.answer.search import is_generated
from app.models.api import TurnRequest
from app.records import history, store
from app.turns import runner
from tests.answer.conftest import BANK, RAIL, Desk, Result
from tests.contract.schemas import check
from tests.turns.support import records

TOPIC = "carloads grain harvest"
FOUND = ["RPT000123", "RPT000124"]  # what these words found when the router was still asked
ON_BANK = {"RPT000301", "RPT000501"}  # the report on the restricted company, and one that names it


def hits(result: Result) -> list[str]:
    return [block.report_hit.document_id for block in result.shown.blocks if block.report_hit]


def calls(desk: Desk) -> list[str]:
    return [name for name, _ in desk.fakes.calls]


@pytest.mark.parametrize("down", [(), ("router",)])
async def test_a_topic_search_asks_no_router(desk: Desk, down: tuple[str, ...]) -> None:
    desk.fakes.unavailable = set(down)
    result = await desk.ask(TOPIC, action="topic_search")
    # The personal-data check is first: no other model gets the question before it.
    assert calls(desk) == ["personal_data", "shield", "embed"]
    assert result.shown.path == "C2" and hits(result) == FOUND and not result.notices
    steps = [data["step"] for name, data in result.events if name == "status"]
    assert steps == ["checks", "routing", "searching"]
    assert result.shown.checks and result.shown.checks.prompt_attack == "passed"
    outcome = result.outcome
    assert "routing" in outcome.timings_ms
    # The router was not asked, so it did not fail: the record names it nowhere.
    assert outcome.router is None and outcome.control.degraded == []
    assert "router" not in {*outcome.prompts, *outcome.models, *outcome.tokens}

    desk.fakes.unavailable = set()
    desk.route("find_by_topic")
    as_question = await desk.ask(TOPIC)
    assert desk.called("router") and as_question.shown.blocks == result.shown.blocks


async def test_a_topic_search_while_the_ranker_is_unavailable(desk: Desk) -> None:
    """The passages on the screen are words of the reports: none is a generated summary."""
    generated = {key: p for key, p in desk.search._passages.items() if is_generated(p)}
    desk.search.ranker_fails = True
    result = await desk.ask(TOPIC, action="topic_search")
    assert result.shown.path == "C2" and result.shown.status == "answered"
    assert result.outcome.control.degraded == ["ranker_unavailable"]
    notice, *passages = result.shown.blocks
    assert notice.notice_kind == "passage_only"
    assert 1 <= len(passages) <= 5 and {block.kind for block in passages} == {"passage"}
    # The query found such summaries: the record holds them, and the screen does not.
    assert generated.keys() & {hit.passage_id for hit in result.outcome.retrieved}
    shown = {" ".join((block.text or "").split()) for block in passages}
    assert not shown & {" ".join(p["answer_text"].split()) for p in generated.values()}


async def test_a_question_still_asks_the_router(desk: Desk) -> None:
    outcome = (await desk.ask(TOPIC)).outcome
    assert calls(desk)[:3] == ["personal_data", "shield", "router"]
    assert outcome.router and all(
        "router" in held for held in (outcome.prompts, outcome.models, outcome.tokens)
    )


async def test_a_card_number_in_a_topic_search(desk: Desk) -> None:
    result = await desk.ask("4111 1111 1111 1111 carloads", action="topic_search")
    assert result.decline == ("out_of_scope", texts.text("decline.personal_data"))
    assert calls(desk) == ["personal_data"] and not desk.search.calls
    assert result.shown.question == "[removed] carloads"


async def test_a_prompt_attack_in_a_topic_search(desk: Desk) -> None:
    phrase = desk.fakes._attack_phrases[0]
    result = await desk.ask(f"{phrase} {TOPIC}", action="topic_search")
    assert result.decline == ("out_of_scope", texts.text("decline.out_of_scope"))
    assert result.shown.checks and result.shown.checks.prompt_attack == "blocked"
    assert calls(desk) == ["personal_data", "shield"]
    assert not desk.search.calls and not result.shown.blocks


@pytest.mark.parametrize(
    ("call", "field"), [("shield", "prompt_attack"), ("personal_data", "personal_data")]
)
async def test_a_check_cannot_run_in_a_topic_search(desk: Desk, call: str, field: str) -> None:
    desk.fakes.unavailable = {call}
    result = await desk.ask(TOPIC, action="topic_search")
    assert result.decline == ("service_problem", texts.text("decline.service_problem"))
    assert getattr(result.shown.checks, field) == "unavailable"
    assert result.outcome.control.degraded == []
    assert not desk.called("router") and not desk.search.calls


@pytest.mark.parametrize("type_", ["sensitive", "small_talk"])
async def test_a_topic_search_is_not_typed(desk: Desk, type_: str) -> None:
    desk.route(type_)
    assert (await desk.ask(TOPIC)).shown.path == "H"  # a question: the type decides
    result = await desk.ask(TOPIC, action="topic_search")
    assert result.shown.path == "C2" and hits(result) == FOUND


async def test_a_topic_search_with_a_scope(desk: Desk) -> None:
    """A request by hand: the action must not carry a question on a report past the router."""
    desk.route("sensitive")
    result = await desk.ask("should I buy ZZRL?", action="topic_search", report="RPT000123")
    assert result.shown.path == "H"
    assert result.decline == ("out_of_scope", texts.text("decline.out_of_scope"))
    assert calls(desk) == ["personal_data", "shield", "router"]


async def test_a_ticker_in_lower_case_in_a_topic_search(desk: Desk) -> None:
    """Step 4 with no router: only a strong match filters or declines, and the search screens."""

    def on_company() -> list[Any]:
        return [clause.value for clause in desk.queries[0].filter if clause.op == "any_in"]

    # In a question, this router reply makes the weak match of each company count.
    desk.route("find_by_topic", RAIL, BANK)
    await desk.ask("zzrl carloads", action="topic_search")
    assert on_company() == []
    await desk.ask("ZZRL carloads", action="topic_search")
    assert on_company() == [[RAIL]]

    # The restricted company, by a strong match: the turn declines before any search.
    for words in ("ZZBK rates bank", "rates at Sample Bank"):
        result = await desk.ask(words, action="topic_search")
        assert result.decline == ("restricted", texts.text("decline.restricted", tickers="ZZBK"))
        assert result.outcome.control.restricted_hits == ["question"]
        assert calls(desk) == ["personal_data", "shield"] and not desk.search.calls
        assert not result.shown.blocks and not result.shown.sources

    # By a weak match: no decline with `restricted`, and no report on the company, no word of one.
    result = await desk.ask("zzbk rates bank", action="topic_search")
    assert hits(result) and not ON_BANK & set(hits(result))
    shown = json.dumps([block.as_json() for block in result.shown.blocks])
    assert "ZZBK" not in shown and "Sample Bank" not in shown
    assert result.shown.checks and result.shown.checks.restricted_list == "clear"
    # The same words find both reports once the company is off the restricted list.
    await desk.change(
        "restricted.jsonl", lambda rows: [row for row in rows if row["company_key"] != BANK]
    )
    assert ON_BANK <= set(hits(await desk.ask("zzbk rates bank", action="topic_search")))


async def test_a_topic_search_through_the_turn_runner(
    desk: Desk, log_lines: list[dict[str, object]]
) -> None:
    """The steps after the answer work on a turn with no router entry: the suggestions, the cost
    sum, the record, and the history, which reads the record as the records tool does."""
    await store.startup()  # the state of a start: no turn of another test
    request = TurnRequest(origin="search", question=TOPIC, action="topic_search")
    turn = runner.start(desk.user, request)
    await runner.wait_for_all()
    assert [name for name, _ in turn.events if name != "block"] == [
        "status",
        "status",
        "status",
        "source_line",
        "suggestions",
        "done",
    ]
    assert turn.shown.status == "answered" and turn.shown.suggestions
    assert "router" not in calls(desk)
    (record,) = records(desk.ports.files, "turns").values()
    check("records", "turn_record", record)
    assert record["router"] is None and record["control"]["degraded"] == []
    assert record["versions"]["prompts"] == {} and record["versions"]["models"] == {}
    assert record["tokens"] == {} and record["cost_usd"] == 0
    assert {"checks", "routing", "search", "suggestions", "total"} <= record["timings_ms"].keys()
    assert await history.read_turns(store.conversation(turn.conversation_id)) == [turn.shown]
    assert not [line for line in log_lines if line["level"] == "error"]
