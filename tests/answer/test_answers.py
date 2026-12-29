"""The search answers: the gate, the writer, the sentence checks and the sources."""

import asyncio
import json
from typing import Any

import pytest

from app import texts
from app.answer import search
from app.answer.reader import Reader
from app.facts.values import day
from app.policy import snapshot
from app.prompts import system_prompt
from app.records import history
from app.settings import settings
from contracts.ports import Unavailable
from tests.answer.conftest import BANK, PIPELINES, RAIL, Desk, claim, rating, user
from tests.conftest import TestClock

QUESTION = "How did weekly carloads of ZZRL move in September?"
MARGIN = "How far did the operating margin rise at ZZRL?"
# The one report that answers it is over 12 months old.
THROUGHPUT = "Throughput rose 2.1 1.84 liquids 2023 rest ZZPL"
VOLUMES, TARGET = "RPT000123_v1_0003", "RPT000123_v1_0006"
MANAGEMENT, MIXED = "RPT000125_v1_0003", "RPT000125_v1_0004"
TRAFFIC = "RPT000124_v1_0002"
FLAT = claim("Intermodal volumes were flat.", TRAFFIC)
SEARCHING = ("status", {"step": "searching"})


def clause(query: Any, field: str) -> Any:
    return next((c.value for c in query.filter if c.field == field), None)


def on_each_query(desk: Desk, monkeypatch: pytest.MonkeyPatch, then: Any) -> None:
    """The fake search calls `then` with each query, before it gives the hits back."""
    find = desk.search.query

    async def query(asked: Any) -> Any:
        hits = await find(asked)
        await then(asked)
        return hits

    monkeypatch.setattr(desk.search, "query", query)


async def on_report(desk: Desk, *claims: dict[str, Any], report: str = "RPT000123") -> Any:
    """The claims, written on one report: every passage of it was sent."""
    desk.write(*claims)
    return await desk.ask("What does it say?", report=report)


# --- The gate --------------------------------------------------------------------


async def test_an_answer_on_the_fakes_passes_the_real_checks(desk: Desk) -> None:
    desk.fakes.canned["writer"] = []
    result = await desk.ask("Weekly carloads of Sample Rail Co. (ZZRL) rose")
    assert result.shown.status == "answered" and result.sentences
    evidence = " ".join(" ".join(p["answer_text"].split()) for p in result.outcome.passages)
    for sentence in result.sentences:
        assert sentence.text in evidence and sentence.citations
    passed = {c.check for c in result.outcome.claims[0].checks if c.result == "pass"}
    assert {"citation", "number", "support"} <= passed


async def test_a_report_that_was_withdrawn_a_moment_ago(desk: Desk) -> None:
    def withdraw(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            row | {"status": "withdrawn"} if row["document_id"] == "RPT000124" else row
            for row in rows
        ]

    await desk.change("catalog/documents.jsonl", withdraw)
    result = await desk.ask(QUESTION)
    found = {hit.document_id for hit in result.outcome.retrieved}
    assert "RPT000124" in found
    # The prompt names no report and no key: the turn holds the passages that the writer got.
    assert desk.called("writer") and result.outcome.passages
    assert "RPT000124" not in {passage["document_id"] for passage in result.outcome.passages}


async def test_the_same_paragraph_in_two_reports(desk: Desk) -> None:
    passage = desk.search._passages[TRAFFIC]
    again = "RPT000125_v1_0099"  # in another report, with its lines broken at other places
    text = passage["answer_text"].replace(". ", ".\n")
    await desk.search.upsert(
        [passage | {"passage_id": again, "document_id": "RPT000125", "answer_text": text}]
    )
    result = await desk.ask(QUESTION)
    hits = [hit.passage_id for hit in result.outcome.retrieved]
    assert hits.index(TRAFFIC) < hits.index(again)  # both are hits
    (prompt,) = desk.called("writer")
    received = [passage["passage_id"] for passage in result.outcome.passages]
    assert len(json.loads(prompt)["passages"]) == len(received)  # under short names
    assert TRAFFIC in received and again not in received


async def test_weak_evidence(desk: Desk) -> None:
    # The fake ranker gives 4 times the share of the words that a passage holds.
    result = await desk.ask("carloads xa xb xc xd")
    assert result.decline[0] == "no_evidence" and not desk.called("writer")
    gate = result.shown.checks and result.shown.checks.evidence_gate
    assert gate and not gate.passed and gate.kept == 0
    assert gate.top_score == pytest.approx(0.8) and gate.dropped == len(result.outcome.retrieved)


async def test_a_question_on_the_current_view(desk: Desk) -> None:
    desk.route("report_question", PIPELINES, time_intent="current")
    desk.write(claim("Crude oil made up 70% of the volume.", "RPT000201_v1_0002"))
    result = await desk.ask(THROUGHPUT)
    first, second = desk.queries
    assert clause(first, "published_at") == "2024-09-26T09:00:00Z"
    assert clause(second, "published_at") is None
    # One embedding of the question serves both queries.
    assert len(desk.called("embed")) == 1 and first.vector == second.vector
    assert first.vector is not None
    recorded = [[c.field for c in clauses] for clauses in result.outcome.filters]
    assert [fields.count("published_at") for fields in recorded] == [1, 0]
    assert result.events.count(SEARCHING) == 2
    assert result.notices == ["older_evidence"] and result.shown.blocks[0].kind == "notice"
    assert result.sentences[0].labels == ["older_evidence"]


async def test_a_name_that_no_list_has_on_the_current_view(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last 12 months pass the gate with a report that is not on what the question names."""
    desk.route("report_question", time_intent="current")
    desk.write(claim("Crude oil made up 70% of the volume.", "RPT000201_v1_0002"))
    older = await desk.ask("How many barrels a day is the Throughput?")
    dates = [passage["published_at"] for passage in older.outcome.passages]
    assert older.notices == ["older_evidence"] and max(dates) < search._window_start()
    # The last 12 months count when their best passage holds the name, and for no name at all.
    desk.write(FLAT)
    # "Treasury" is a capital word too, and it names no company.
    risks = "What are the main risks"
    for question in (f"{risks} to the Harvest?", f"{risks}?", f"{risks} to the US Treasury?"):
        recent = await desk.ask(question)
        dates = [passage["published_at"] for passage in recent.outcome.passages]
        assert dates and min(dates) >= search._window_start()

    # Also when no older report passes the gate.
    async def no_older(asked: Any) -> Any:
        return await find(asked) if clause(asked, "published_at") else []

    find = desk.search.query
    monkeypatch.setattr(desk.search, "query", no_older)
    recent = await desk.ask("How many barrels a day is the Throughput?")
    dates = [passage["published_at"] for passage in recent.outcome.passages]
    assert dates and min(dates) >= search._window_start()


CARRIED = "How much crude oil do the ZZPL pipelines carry?"
CRUDE = claim("Crude oil made up 70% of the volume.", "RPT000201_v1_0002")


def answer_in_the_older_report(desk: Desk) -> None:
    """The writer finds the answer in the older report, and none in the newer one."""
    desk.fakes.canned["writer"] = [
        {"match": "Crude oil made up 70%", "reply": [CRUDE]},
        {"match": "", "reply": []},
    ]


@pytest.mark.parametrize("type_", ["report_question", "multi_step"])
async def test_the_answer_is_in_an_older_report_only(desk: Desk, type_: str) -> None:
    """Scenario: The last 12 months pass the gate and hold no answer. Also after a plan."""
    desk.route(type_, PIPELINES, time_intent="current")
    step = {"step_id": "s1", "kind": "search", "question": CARRIED, "companies": [PIPELINES]}
    desk.reply("planner", {"steps": [step | {"lookup": None, "depends_on": []}]})
    answer_in_the_older_report(desk)
    result = await desk.ask(CARRIED)
    assert result.text == CRUDE["text"] and result.cited == {"RPT000201"}
    assert result.notices == ["older_evidence"] and result.shown.blocks[0].kind == "notice"
    assert result.sentences[0].labels == ["older_evidence"]
    # The passages of the last 12 months went to the writer first, and never again.
    sent = [json.loads(prompt)["passages"] for prompt in desk.called("writer")]
    recent, older = [{passage["report_date"] for passage in passages} for passages in sent]
    assert min(recent) == "2025-08-14" and older == {"2024-06-12"}
    recorded = [[c.field for c in clauses] for clauses in result.outcome.filters]
    assert [fields.count("published_at") for fields in recorded] == [1, 0]
    # The line on the source is given again, before the first block: it counts other reports.
    names = [name for name, _ in result.events if name in ("source_line", "block")]
    assert names[:3] == ["source_line", "source_line", "block"]


async def test_no_second_look_at_older_reports(desk: Desk) -> None:
    # No older report is on the company.
    desk.route("report_question", RAIL, time_intent="current")
    desk.write()
    result = await desk.ask(QUESTION)
    assert result.decline[0] == "no_evidence" and len(desk.called("writer")) == 1
    assert result.shown.source_line
    # The question is not on the current view, so the writer had the older reports as well.
    desk.route("report_question", PIPELINES)
    desk.write()
    result = await desk.ask(CARRIED)
    assert result.decline[0] == "no_evidence" and len(desk.called("writer")) == 1
    # The writer gave an answer, and the checks removed it: that is no reason to look further.
    desk.route("report_question", PIPELINES, time_intent="current")
    desk.write(claim("The new pipeline carried 999 thousand barrels.", "RPT000202_v1_0002"))
    result = await desk.ask(CARRIED)
    assert result.decline == ("no_evidence", texts.text("decline.nothing_passed"))
    assert len(desk.called("writer")) == 1


async def test_the_last_12_months_hold_the_evidence(desk: Desk) -> None:
    desk.route("report_question", RAIL, time_intent="current")
    desk.write(FLAT)
    result = await desk.ask(QUESTION)
    assert result.text == FLAT["text"] and result.notices == []
    # The query without the window left with the other one, and the turn holds nothing of it.
    window, other = desk.queries
    assert clause(other, "published_at") is None
    (recorded,) = result.outcome.filters
    assert "published_at" in [c.field for c in recorded]
    hits = [hit.passage["passage_id"] for hit in await desk.search.query(window)]
    assert [hit.passage_id for hit in result.outcome.retrieved] == hits
    gate = result.shown.checks and result.shown.checks.evidence_gate
    assert gate and gate.kept + gate.dropped == len(hits)
    assert result.events.count(SEARCHING) == 1


async def test_an_evidence_search_leaves_out_charts_and_generated_summaries(desk: Desk) -> None:
    desk.route("report_question", RAIL)
    desk.write(FLAT)
    await desk.ask(QUESTION)
    (sent,) = desk.queries
    assert clause(sent, "number_source") is True
    assert all(hit.passage["number_source"] for hit in await desk.search.query(sent))


async def test_a_question_on_a_chart_searches_the_charts_too(desk: Desk) -> None:
    desk.route("report_question", RAIL)
    desk.write(FLAT)
    await desk.ask(QUESTION.replace("weekly carloads", "the chart of weekly carloads"))
    (sent,) = desk.queries
    assert clause(sent, "number_source") is None
    kinds = {hit.passage["content_type"] for hit in await desk.search.query(sent)}
    assert "chart" in kinds


async def test_a_fault_of_the_query_without_the_window(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(asked: Any) -> None:
        if clause(asked, "published_at") is None:
            raise Unavailable("The index gives no reply")

    on_each_query(desk, monkeypatch, fail)
    desk.write(FLAT)
    # The last 12 months answer, so the other query does not count, and neither does its fault.
    desk.route("report_question", RAIL, time_intent="current")
    result = await desk.ask(QUESTION)
    assert result.text == FLAT["text"] and len(desk.queries) == 2
    assert result.outcome.control.degraded == [] and len(result.outcome.filters) == 1
    # They hold no evidence, so the other query counts, and its fault ends the turn.
    desk.route("report_question", PIPELINES, time_intent="current")
    result = await desk.ask(THROUGHPUT)
    assert result.decline[0] == "service_problem"
    assert result.outcome.control.degraded == ["search_unavailable"]
    assert len(result.outcome.filters) == 2 and result.events.count(SEARCHING) == 2


@pytest.mark.parametrize("fault", ["index", "ranker"])
async def test_a_fault_of_the_query_on_the_last_12_months(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    find = desk.search.query

    async def query(asked: Any) -> Any:
        window = clause(asked, "published_at") is not None
        if window and fault == "index":
            raise Unavailable("The index gives no reply")
        desk.search.ranker_fails = window and fault == "ranker"
        try:
            return await find(asked)
        finally:
            desk.search.ranker_fails = False

    monkeypatch.setattr(desk.search, "query", query)
    # The query without the window holds good evidence, and it does not stand in for the other.
    desk.route("report_question", PIPELINES, time_intent="current")
    result = await desk.ask(THROUGHPUT)
    assert len(result.outcome.filters) == 1 and "older_evidence" not in result.notices
    if fault == "index":
        assert result.decline[0] == "service_problem"
        assert result.outcome.control.degraded == ["search_unavailable"]
    else:
        assert result.notices == ["passage_only"] and not desk.called("writer")
        assert result.outcome.control.degraded == ["ranker_unavailable"]


def score_the_window_only(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The ranker scores the hits of the query on the last 12 months, and of no other query."""
    find = desk.search.query

    async def query(asked: Any) -> Any:
        desk.search.ranker_fails = clause(asked, "published_at") is None
        try:
            return await find(asked)
        finally:
            desk.search.ranker_fails = False

    monkeypatch.setattr(desk.search, "query", query)


@pytest.mark.parametrize("last_12_months", ["no report", "weak evidence"])
async def test_a_question_on_the_current_view_while_the_ranker_is_unavailable(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, last_12_months: str
) -> None:
    if last_12_months == "no report":
        # The window starts now, so it holds no report, and the ranker scores no query.
        monkeypatch.setattr(settings, "current_view_months", 0)
        desk.search.ranker_fails = True
    else:
        # The gate fails on the last 12 months, and the hits of the other query get no score.
        score_the_window_only(desk, monkeypatch)
    desk.route("report_question", PIPELINES, time_intent="current")
    result = await desk.ask(THROUGHPUT)
    # The passages are hits of the query without the window, so they get the notice of an answer
    # from it. The two notices come in the order of a turn whose writer is down.
    assert len(result.outcome.filters) == 2 and not desk.called("writer")
    only, older, *passages = result.shown.blocks
    assert [only.notice_kind, older.notice_kind] == ["passage_only", "older_evidence"]
    assert 1 <= len(passages) <= 5 and {block.kind for block in passages} == {"passage"}
    # The gate of the window read the newer hits, so none of them stands under this notice.
    start, dates = search._window_start(), [s.published_at for s in result.shown.sources]
    assert dates and all(date and date < start for date in dates)
    assert all(block.labels == ["older_evidence"] for block in passages)
    assert result.shown.status == "answered"
    assert result.outcome.control.degraded == ["ranker_unavailable"]
    # The last line of the scenario, a ranker that scores no hit of the window, is the case
    # "ranker" of test_a_fault_of_the_query_on_the_last_12_months.


async def test_a_question_on_the_current_view_while_the_ranker_is_unavailable_and_no_hit_is_older(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    score_the_window_only(desk, monkeypatch)
    # Every report on this company is of the last 12 months, and the gate fails on them.
    desk.route("report_question", RAIL, time_intent="current")
    result = await desk.ask("ZZRL carloads xa xb xc xd")
    assert result.decline[0] == "no_evidence" and result.notices == []
    assert len(result.outcome.filters) == 2 and not desk.called("writer")
    assert result.outcome.control.degraded == ["ranker_unavailable"]


# Of its words, the report of June 2024 holds 7 in 11, and each passage of the report of August
# 2025 holds 5: the last 12 months fail the gate, and their hits pass the drop mark of the other.
OLD_AND_NEW = "Throughput rose liquids 2023 rest steady ZZPL new west pipeline opens"
CRUDE = claim("Crude oil made up 70% of the volume.", "RPT000201_v1_0002")


@pytest.mark.parametrize("fault", ["writer", "support", "setting"])
async def test_a_question_on_the_current_view_while_the_writer_is_down(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    if fault == "setting":
        monkeypatch.setattr(settings, "passage_only", True)
    else:
        desk.fakes.unavailable = {fault}
    desk.write(CRUDE)
    desk.route("report_question", PIPELINES, time_intent="current")
    result = await desk.ask(OLD_AND_NEW)
    start = search._window_start()
    scores = {hit.passage_id: hit.ranker_score or 0.0 for hit in result.outcome.retrieved}
    # The search found hits of the last 12 months over the drop mark, and gave none of them on:
    # the gate of the window had read them, and the notice says that the sources are older.
    given = {p["passage_id"] for p in result.outcome.passages}
    assert any(
        settings.gate_drop <= scores[key] < settings.gate_pass for key in scores.keys() - given
    )
    assert all(p["published_at"] < start for p in result.outcome.passages)
    only, older, *passages = result.shown.blocks
    assert [only.notice_kind, older.notice_kind] == ["passage_only", "older_evidence"]
    assert passages and {block.kind for block in passages} == {"passage"}
    dates = [source.published_at for source in result.shown.sources]
    assert dates and all(date and date < start for date in dates)
    assert all(block.labels == ["older_evidence"] for block in passages)


def plan(*steps: tuple[str, str]) -> dict[str, Any]:
    """A plan of search steps: each one a question and its company."""
    return {
        "steps": [
            {
                "step_id": f"s{number}",
                "kind": "search",
                "question": question,
                "companies": [company],
                "lookup": None,
                "depends_on": [],
            }
            for number, (question, company) in enumerate(steps, start=1)
        ]
    }


OLDER_STEP, WINDOW_STEP = (THROUGHPUT, PIPELINES), (QUESTION, RAIL)


@pytest.mark.parametrize("steps", [(OLDER_STEP, WINDOW_STEP), (WINDOW_STEP, OLDER_STEP)])
@pytest.mark.parametrize("writer", ["there", "down"])
async def test_a_plan_finds_evidence_in_the_last_12_months_and_in_older_reports(
    desk: Desk, steps: Any, writer: str
) -> None:
    desk.route("multi_step", PIPELINES, RAIL, time_intent="current")
    desk.reply("planner", plan(*steps))
    desk.write(FLAT, CRUDE)
    if writer == "down":
        desk.fakes.unavailable = {"writer"}
    result = await desk.ask("How did the carloads of ZZRL and the throughput of ZZPL move?")
    # The older step sent 2 queries, the other one found its evidence in the window.
    assert len(result.outcome.filters) == 3
    # "The sources below are older" is not true for this answer: the label says it for each one.
    blocks = result.sentences or [b for b in result.shown.blocks if b.kind == "passage"]
    assert result.notices == ([] if writer == "there" else ["passage_only"])
    start = search._window_start()
    dates = {source.no: source.published_at or "" for source in result.shown.sources}
    labelled = [block.labels == ["older_evidence"] for block in blocks]
    assert labelled == [all(dates[n] < start for n in block.citations) for block in blocks]
    # The 5 passages are the first of the plan: with the window step first, none of them is older.
    assert False in labelled and (True in labelled) == (writer == "there" or steps[0] == OLDER_STEP)


@pytest.mark.parametrize("unscored", ["window", "older"])
async def test_a_plan_whose_last_step_gets_no_ranker_score(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, unscored: str
) -> None:
    steps = (OLDER_STEP, WINDOW_STEP) if unscored == "window" else (WINDOW_STEP, OLDER_STEP)
    find = desk.search.query

    async def query(asked: Any) -> Any:
        last = asked.text == steps[1][0]
        if unscored == "older":  # its window holds no report, so the hits come from the other
            last = last and clause(asked, "published_at") is None
        desk.search.ranker_fails = last
        try:
            return await find(asked)
        finally:
            desk.search.ranker_fails = False

    monkeypatch.setattr(desk.search, "query", query)
    desk.route("multi_step", PIPELINES, RAIL, time_intent="current")
    desk.reply("planner", plan(*steps))
    result = await desk.ask("How did the carloads of ZZRL and the throughput of ZZPL move?")
    # The passages of the last step alone are shown, so the notice follows that step alone.
    assert not desk.called("writer")
    start, dates = search._window_start(), [s.published_at or "" for s in result.shown.sources]
    if unscored == "window":
        assert result.notices == ["passage_only"]
        assert dates and all(date >= start for date in dates)
    else:
        assert result.notices == ["passage_only", "older_evidence"]
        assert dates and all(date < start for date in dates)


async def test_no_query_outlives_its_search(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    every, both = False, asyncio.Event()

    async def no_reply(asked: Any) -> None:
        if every and len(desk.queries) == 2:
            both.set()
        if every or clause(asked, "published_at") is None:
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:  # a client takes some passes of the loop to stop
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                raise

    on_each_query(desk, monkeypatch, no_reply)
    desk.route("report_question", RAIL, time_intent="current")
    desk.write(FLAT)
    tasks = asyncio.all_tasks()
    async with asyncio.timeout(5):  # a search that waits for a query with no reply ends here
        # The last 12 months answer, and the query without the window still waits for its reply.
        result = await desk.ask(QUESTION)
        assert result.text == FLAT["text"] and asyncio.all_tasks() == tasks
        # The turn is cancelled while both queries wait.
        every = True
        turn = asyncio.create_task(desk.ask(QUESTION))
        await both.wait()
        turn.cancel()
        await asyncio.gather(turn, return_exceptions=True)
        assert turn.cancelled() and asyncio.all_tasks() == tasks


async def test_two_queries_at_the_same_time_are_timed_once(
    desk: Desk, clock: TestClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def slow(_: Any) -> None:
        clock.advance(milliseconds=300)
        await asyncio.sleep(0)  # the other query leaves before this one comes back

    embed = desk.fakes.embed

    async def slow_embed(asked: Any) -> Any:
        clock.advance(milliseconds=100)
        return await embed(asked)

    on_each_query(desk, monkeypatch, slow)
    monkeypatch.setattr(desk.fakes, "embed", slow_embed)
    desk.route("report_question", PIPELINES, time_intent="current")
    result = await desk.ask(THROUGHPUT)
    # The clock moved by 100 ms for the embedding, and by 600 ms while the two queries were on
    # their way.
    assert len(result.outcome.filters) == 2
    assert result.outcome.timings_ms["search"] == pytest.approx(700)


async def test_first_words(desk: Desk) -> None:
    result = await desk.ask(QUESTION)
    reports = len({p["document_id"] for p in result.outcome.passages})
    assert result.names.index("source_line") < result.names.index("block")
    line = result.shown.source_line
    assert line and "Sample Rail Co. (ZZRL)" in line and f"{reports} report" in line


async def test_the_clauses_of_a_query(desk: Desk) -> None:
    desk.user = user("sales")
    await desk.ask(QUESTION)
    (query,) = desk.queries
    assert clause(query, "collection") == ["published"]
    assert clause(query, "research_area") == ["equity"]
    assert clause(query, "content_type") == ["disclosure"]
    assert [c.value for c in query.filter if c.op == "none_in"] == [[BANK], ["zzbk"]]


@pytest.mark.parametrize("screen", ["filter", "hits"])
async def test_a_passage_with_the_ticker_of_a_restricted_company_and_no_key(
    desk: Desk, screen: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    question = "weekly carloads harvest started two weeks early intermodal"
    desk.fakes.canned["writer"] = []
    assert "RPT000124" in (await desk.ask(question)).cited

    # As a report is that was loaded before its company was in the company list.
    unknown = {"company_keys": [], "tickers": ["zzbk"]}
    for passage in desk.search._passages.values():
        if passage["document_id"] == "RPT000124":
            passage.update(unknown)
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [
            row | unknown | {"named_company_keys": []} if row["document_id"] == "RPT000124" else row
            for row in rows
        ],
    )
    # Each of the two screens holds when the other one is not there.
    if screen == "filter":
        monkeypatch.setattr(Reader, "passage_is_restricted", lambda *_: False)
    else:
        built = search._clauses
        monkeypatch.setattr(
            search,
            "_clauses",
            lambda *a, **k: [c for c in built(*a, **k) if c.field != "tickers"],
        )
    result = await desk.ask(question)
    found = {hit.document_id for hit in result.outcome.retrieved}
    assert ("RPT000124" in found) == (screen == "hits")
    assert result.sentences and "RPT000124" not in result.cited
    assert not any(passage["document_id"] == "RPT000124" for passage in result.outcome.passages)


async def test_a_role_with_no_row_gets_no_query(desk: Desk) -> None:
    desk.user = user("editorial")
    result = await desk.ask(QUESTION)
    assert result.decline[0] == "no_evidence" and not desk.search.calls


# --- The sentence checks -------------------------------------------------------------


async def test_a_number_that_is_not_in_the_source(desk: Desk) -> None:
    result = await on_report(desk, claim("The operating margin rose to 41%.", VOLUMES))
    assert result.failed() == ["number"]
    assert result.notices == ["sentence_removed"]
    assert "41%" not in str(result.events)
    assert result.shown.checks.sentences.removed == 1


FELL = claim("Fuel costs fell 4%.", VOLUMES)
MADE_UP = claim("The fall is due to 41% lower prices.", VOLUMES)
NO_CAUSE = texts.text("reply.no_cause_in_report")


@pytest.mark.parametrize(
    ("question", "claims", "said"),
    [
        ("Why did fuel costs fall?", [FELL], True),
        ("What caused the fall of fuel costs?", [FELL], True),
        ("Why did fuel costs fall?", [claim("Fuel costs fell due to demand.", VOLUMES)], False),
        ("What are the fuel costs?", [FELL], False),
        ("Why is the rating Neutral?", [FELL], False),
    ],
)
async def test_a_cause_that_no_sentence_gives(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    question: str,
    claims: list[Any],
    said: bool,
) -> None:
    monkeypatch.setattr(settings, "support_pass", 0.0)  # the number check removes `MADE_UP`
    desk.route(standalone_question=question)
    desk.write(*claims)
    result = await desk.ask(question, report="RPT000123")
    assert result.sentences
    assert (result.shown.blocks[-1].text == NO_CAUSE) is said


@pytest.mark.parametrize(
    ("score", "text"),
    [(0.0, "no_cause"), (0.3, "cause_removed"), (0.6, "cause_removed")],
)
@pytest.mark.parametrize("in_report", [True, False])
async def test_a_removed_cause_that_the_report_may_state(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, score: float, text: str, in_report: bool
) -> None:
    async def support(sentence: str, passages: list[str]) -> float:
        return score if "due to" in sentence else 1.0

    monkeypatch.setattr(desk.fakes, "support", support)
    question = "Why did fuel costs of Sample Rail Co. (ZZRL) fall?"
    desk.route(companies=[RAIL], standalone_question=question)
    desk.write(claim("Costs fell due to lower fuel prices.", VOLUMES), FELL)
    result = await desk.ask(question, report="RPT000123" if in_report else None)
    assert [block.text for block in result.sentences] == [FELL["text"]]
    suffix = "_in_report" if in_report else ""
    assert result.shown.blocks[-1].text == texts.text(f"reply.{text}{suffix}")


async def test_a_cause_that_fails_another_check_is_in_doubt(desk: Desk) -> None:
    desk.route(standalone_question="Why did fuel costs fall?")
    desk.write(FELL, MADE_UP)
    result = await desk.ask("Why did fuel costs fall?", report="RPT000123")
    assert result.shown.blocks[-1].text == texts.text("reply.cause_removed_in_report")


@pytest.mark.parametrize("removed", [1, 2])
@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ("Why did fuel costs fall?", "no_cause_passed"),
        ("What are the fuel costs?", "nothing_passed"),
        ("Why is the rating Neutral?", "nothing_passed"),
    ],
)
async def test_a_cause_when_every_sentence_is_removed(
    desk: Desk, question: str, reason: str, removed: int
) -> None:
    desk.route(standalone_question=question)
    desk.write(*[MADE_UP] * removed)
    result = await desk.ask(question, report="RPT000123")
    assert result.decline == ("no_evidence", texts.text(f"decline.{reason}"))


async def test_a_cause_that_no_report_gives(desk: Desk) -> None:
    question = "Why did weekly carloads of Sample Rail Co. (ZZRL) rise?"
    desk.route(companies=[RAIL], standalone_question=question)
    desk.write(FELL)
    result = await desk.ask(question)
    assert result.sentences and result.shown.blocks[-1].text == texts.text("reply.no_cause")


async def test_a_canned_reply_makes_a_check_fail(desk: Desk) -> None:
    result = await desk.ask(MARGIN)
    assert result.outcome.claims and "number" in result.failed()
    assert result.decline == ("no_evidence", texts.text("decline.nothing_passed"))
    assert result.notices == ["sentence_removed"]


async def test_two_sentences_fail(desk: Desk) -> None:
    wrong = claim("The margin rose to 41%.", VOLUMES)
    good = claim("Fuel costs fell 4%.", VOLUMES)
    result = await on_report(desk, good, wrong, wrong, good)
    assert [b.kind for b in result.shown.blocks] == ["sentence", "notice", "notice"]
    assert result.notices == ["sentence_removed", "answer_stopped"]
    assert result.shown.status == "answered"
    assert len(result.outcome.claims) == 3 and len(desk.called("writer")) == 1


async def test_a_sentence_names_a_restricted_company(desk: Desk) -> None:
    names = claim("Rates matter for Sample Bank Co. too.", VOLUMES)
    result = await on_report(desk, names)
    assert result.decline == ("restricted", texts.text("decline.restricted_content"))
    assert not result.shown.blocks and not result.shown.sources
    assert result.outcome.control.restricted_hits == ["sentence"]

    result = await on_report(desk, claim("Fuel costs fell 4%.", VOLUMES), names)
    assert [b.notice_kind for b in result.shown.blocks] == [None, "answer_stopped"]
    assert result.shown.status == "answered"
    assert "Sample Bank" not in json.dumps(result.shown.as_json())
    items = await desk.ports.files.list("facts", "review/")
    kinds = [json.loads(await desk.ports.files.get("facts", i.path))["kind"] for i in items]
    assert kinds.count("restricted_in_answer") == 2


async def test_a_sentence_gives_the_assistants_own_view(desk: Desk) -> None:
    """Scenario: A sentence gives the assistant's own view."""
    fine = claim("Fuel costs fell 4%.", VOLUMES)
    for words in ("We recommend the shares.", f"ZZRL is a {rating(1).lower()}."):
        result = await on_report(desk, fine, claim(words, VOLUMES), fine)
        assert result.notices == ["answer_stopped"]
        assert "own_view" in result.failed(2) and len(result.sentences) == 1


async def test_no_sentence_is_released(desk: Desk) -> None:
    result = await on_report(desk, claim("We recommend the shares.", VOLUMES))
    assert result.decline == ("no_evidence", texts.text("decline.nothing_passed"))
    assert result.notices == ["answer_stopped"]
    assert result.shown.facts == []


async def test_a_quote_of_a_source_names_a_restricted_company(desk: Desk) -> None:
    # A passage that the load did not tag with the company that it names.
    passage = desk.search._passages[TRAFFIC]
    passage["answer_text"] = "Sample Bank Co. lends to it. " + passage["answer_text"]
    desk.write(FLAT)
    result = await desk.ask(QUESTION)
    assert not result.sentences and not result.shown.sources
    assert "Sample Bank" not in str(result.shown)
    assert "passages" in result.outcome.control.restricted_hits


async def test_a_quote(desk: Desk) -> None:
    good = claim("Carloads had “the first rise in five quarters”.", VOLUMES)
    wrong = claim("Carloads had “the first rise in six quarters”.", VOLUMES)
    result = await on_report(desk, good, wrong)
    assert len(result.sentences) == 1 and result.failed(2) == ["citation"]


async def test_a_title_in_quotation_marks(desk: Desk) -> None:
    """The title of the cited report is no false quote, and that of another report is one."""
    titles = {
        row["document_id"]: row["title"]
        for line in (await desk.ports.files.get("facts", "catalog/documents.jsonl")).splitlines()
        for row in [json.loads(line)]
    }
    good = claim(f"“{titles['RPT000123']}” says that fuel costs fell 4%.", VOLUMES)
    wrong = claim(f"“{titles['RPT000201']}” says that fuel costs fell 4%.", VOLUMES)
    result = await on_report(desk, good, wrong)
    assert len(result.sentences) == 1 and "citation" in result.failed(2)


async def test_managements_comment(desk: Desk) -> None:
    """Scenario: Management's comment."""
    text = "Management said that the network can carry 10% more carloads with no new track."
    for view, released in (("firm", 0), ("management", 1)):
        result = await on_report(desk, claim(text, MANAGEMENT, view=view), report="RPT000125")
        assert len(result.sentences) == released
    assert result.sentences[0].view == "management"


async def test_the_report_itself_is_no_third_party(desk: Desk) -> None:
    """Scenario: The report itself speaks. A comment of the management stays what it is."""
    result = await on_report(desk, claim("Fuel costs fell 4%.", VOLUMES, view="third_party"))
    assert result.sentences[0].view == "firm"
    text = "Management said that the network can carry 10% more carloads with no new track."
    result = await on_report(desk, claim(text, MANAGEMENT, view="third_party"), report="RPT000125")
    assert not result.sentences


async def test_a_passage_with_more_than_one_speaker(desk: Desk) -> None:
    text = "The CFO said that the dividend will grow in line with earnings."
    result = await on_report(desk, claim(text, MIXED, view="management"), report="RPT000125")
    assert result.sentences[0].labels == ["mixed_attribution"]


async def test_sources_that_disagree(desk: Desk) -> None:
    desk.write(
        claim("The target is $36.00 from $34.00.", TARGET),
        claim("The target is $38.00 from $36.00.", "RPT000124_v1_0005"),
    )
    result = await desk.ask("raise our target to apply EBITDA estimate ZZRL")
    first, second = result.sentences
    assert first.citations != second.citations
    assert result.cited == {"RPT000123", "RPT000124"}
    rule = " ".join(system_prompt("writer")[1].split())
    assert "give both, each with its own citation, and say that they differ" in rule


async def test_a_company_that_no_source_names(desk: Desk) -> None:
    result = await on_report(desk, claim("Volumes at ZZRH rose.", VOLUMES))
    assert "entity" in result.failed()


async def test_a_sentence_that_its_passage_does_not_support(desk: Desk) -> None:
    result = await on_report(desk, claim("New wagons arrive every summer.", VOLUMES))
    assert result.failed() == ["support"]


async def test_markup_and_links_are_removed(desk: Desk) -> None:
    text = "- **Fuel costs** fell [4%](https://example.invalid/x)."
    result = await on_report(desk, claim(text, VOLUMES))
    assert result.text == "Fuel costs fell 4%."


async def test_a_grant_ends_during_a_turn(desk: Desk) -> None:
    async def take_away(name: str) -> None:
        if name == "source_line":
            desk.emitted = None
            await desk.change(
                "entitlements.jsonl",
                lambda rows: [row | {"research_areas": ["economics"]} for row in rows],
            )

    desk.emitted = take_away
    desk.write(FLAT)
    result = await desk.ask(QUESTION)
    assert result.decline[0] == "no_evidence" and "status" in result.failed()


def restrict_at(
    desk: Desk, event: str, count: int = 1, *, key: str = RAIL, then: Exception | None = None
) -> None:
    """The company becomes restricted right after the event `event` was sent `count` times."""
    seen = 0

    async def restrict(name: str) -> None:
        nonlocal seen
        seen += name == event
        if seen == count:
            desk.emitted = None
            row = {"company_key": key, "effective_from": "2025-09-01T00:00:00Z"}
            await desk.change(
                "restricted.jsonl", lambda rows: [*rows, row | {"effective_to": None}]
            )
            if then:
                raise then

    desk.emitted = restrict


async def test_a_company_becomes_restricted_during_a_turn(desk: Desk) -> None:
    restrict_at(desk, "source_line")
    desk.write(FLAT)
    result = await desk.ask(QUESTION)
    assert result.decline == ("restricted", texts.text("decline.restricted_content"))
    assert not result.shown.blocks and not result.shown.sources


async def test_the_facts_of_a_company_that_became_restricted_leave_the_turn(desk: Desk) -> None:
    fuel = claim("Fuel costs fell 4%.", VOLUMES)
    target = claim("The price target is [[fact:f2]].", fact_ids=["f2"])
    assert (await on_report(desk, fuel, target)).shown.facts
    restrict_at(desk, "block", 2)
    result = await on_report(desk, fuel, target, fuel)
    assert len(result.sentences) == 2 and result.notices == ["answer_stopped"]
    assert result.shown.facts == []
    assert len(result.shown.sources) == 2  # the released sentences cite them


async def test_a_source_that_only_a_removed_fact_used_leaves_the_turn(desk: Desk) -> None:
    restrict_at(desk, "source", then=ConnectionError())
    result = await on_report(desk, claim("The price target is [[fact:f2]].", fact_ids=["f2"]))
    assert "source" in result.names
    assert result.shown.facts == [] and result.shown.sources == []


async def test_a_list_that_names_a_company_restricted_later_stays_hidden(desk: Desk) -> None:
    desk.route("coverage_fact", lookup="highest_upside", list_owner="firm")
    restrict_at(desk, "block")
    result = await desk.ask("Which company has the highest upside?")
    assert "ZZRL" in result.text
    assert not history.screen(result.shown, result.outcome.router).blocks


# --- Facts in a sentence ----------------------------------------------------------------


def slot(desk: Desk, result: Any, type_: str) -> str:
    return next(f"[[fact:{f.fact_id}]]" for f in result.shown.facts if f.type == type_)


async def test_a_value_from_a_lookup(desk: Desk) -> None:
    result = await on_report(desk, claim("The price target is [[fact:f2]].", fact_ids=["f2"]))
    assert result.shown.facts[1].type == "price_target"
    assert result.text == "The price target is $36.00."
    assert result.shown.sources[0].kind == "fact"
    result = await on_report(desk, claim("It is [[fact:f99]].", fact_ids=["f2"]))
    assert "citation" in result.failed()


async def test_the_writer_writes_the_value_of_a_cited_fact(desk: Desk) -> None:
    result = await on_report(desk, claim("The price target is US$36.", fact_ids=["f2"]))
    assert result.failed() == [] and result.text == "The price target is $36.00."
    assert result.shown.sources[0].kind == "fact"
    # Another value, and the value of a fact that the claim does not cite, are checked as numbers.
    result = await on_report(desk, claim("The price target is $37.00.", fact_ids=["f2"]))
    assert result.failed() == ["number"]
    result = await on_report(desk, claim("The price target is $36.00.", fact_ids=["f1"]))
    assert result.failed() == ["number"]

    probe = await on_report(desk, claim("The rating is [[fact:f1]].", fact_ids=["f1"]))
    name = probe.shown.facts[0].label
    assert probe.shown.facts[0].type == "rating" and name in probe.text
    result = await on_report(desk, claim(f'The rating is "{name}".', fact_ids=["f1"]))
    assert result.failed() == [] and result.text == f'The rating is "{name}".'
    result = await on_report(desk, claim(f"The rating is {name}.", fact_ids=["f2"]))
    assert result.failed() == ["number"]  # a rating is a value too, and no cited fact has it


async def test_a_calculation(desk: Desk) -> None:
    probe = await on_report(desk, claim("Fuel costs fell 4%.", VOLUMES))
    upside = next(f for f in probe.shown.facts if f.type == "upside")
    assert upside.value == 20.0 and upside.source.kind == "calculation"
    result = await on_report(
        desk, claim(f"The upside is {slot(desk, probe, 'upside')}.", fact_ids=[upside.fact_id])
    )
    assert "calculated" in result.sentences[0].labels
    assert "20.0%" in result.text and "$30.00" in result.text and "24 Sep 2025" in result.text
    # The sentence rests on the price target and the price as well: it cites all three.
    facts = {fact.fact_id: fact.type for fact in result.shown.facts}
    sources = [result.shown.sources[no - 1] for no in result.sentences[0].citations]
    cited = {facts[str(source.fact_id)] for source in sources}
    assert cited == {"upside", "price_target", "price"}
    # The value written out becomes the slot, so that the price and its date are shown. The
    # target is a fact of the sentence too: the calculation rests on it.
    written = await on_report(desk, claim("The upside is 20.0%.", fact_ids=[upside.fact_id]))
    assert written.text == result.text
    written = await on_report(
        desk, claim("The $36 target implies an upside of 20.0%.", fact_ids=[upside.fact_id])
    )
    assert written.failed() == [] and written.text.startswith("The $36.00 target implies")


async def test_the_writer_returns_no_claim(desk: Desk) -> None:
    desk.write()
    result = await desk.ask(QUESTION)
    assert result.decline == ("no_evidence", texts.text("decline.no_evidence"))
    result = await desk.ask("What are the risks?", report="RPT000123")
    assert result.shown.decline.offer.kind == "ask_all_reports"  # type: ignore[union-attr]


async def test_a_claim_that_names_no_evidence(desk: Desk) -> None:
    nothing = claim("The report holds no information on the dividend.")
    result = await on_report(desk, nothing)
    assert result.decline == ("no_evidence", texts.text("decline.no_evidence_report"))
    assert result.failed() == ["citation"]  # the record holds the claim
    assert result.notices == [] and result.shown.checks.sentences.removed == 0
    # Beside a sentence with evidence it is left out, and no notice takes its place.
    result = await on_report(desk, claim("Fuel costs fell 4%.", VOLUMES), nothing)
    assert result.text == "Fuel costs fell 4%." and result.notices == []
    # A claim that names evidence which was not sent is a sentence that the checks removed.
    result = await on_report(desk, claim("Fuel costs fell 4%.", "RPT000999_v1_0001"))
    assert result.notices == ["sentence_removed"]
    assert result.decline == ("no_evidence", texts.text("decline.nothing_passed"))


async def test_the_support_check_reads_the_title_and_the_date_of_the_report(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []
    real = desk.fakes.support

    async def support(sentence: str, passages: list[str]) -> float:
        seen.extend(passages)
        return float(await real(sentence, passages))

    monkeypatch.setattr(desk.fakes, "support", support)
    result = await on_report(desk, claim("Fuel costs fell 4%.", VOLUMES))
    cited = next(p for p in result.outcome.passages if p["passage_id"] == VOLUMES)
    line, text = seen[0].split("\n", 1)
    assert cited["title"] in line and day(cited["report_date"]) in line
    assert "report currency USD" in line and text == cited["answer_text"]
    assert "on Sample Rail Co. (ZZRL)" in line  # a table often does not name its company


async def test_the_words_around_a_fact_are_checked(desk: Desk) -> None:
    """A claim that cites facts only goes to the support model as a claim with a passage does."""
    invented = "because the firm expects a takeover bid and fraud charges against management"
    result = await on_report(
        desk, claim(f"The price target is [[fact:f2]] {invented}.", fact_ids=["f2"])
    )
    assert result.failed() == ["support"] and result.sentences == []
    assert result.decline == ("no_evidence", texts.text("decline.nothing_passed"))
    assert desk.called("support") == [f"The price target is $36.00 {invented}."]
    # The view stays null for a claim that cites facts only: no call for a claim that is lost.
    result = await on_report(
        desk, claim("The price target is [[fact:f2]].", fact_ids=["f2"], view="firm")
    )
    assert result.failed() == ["support"] and desk.called("support") == []


async def test_a_sentence_that_states_all_that_the_facts_card_gives(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The company, the unit, the currency and the report are on the card: the check has them."""
    seen: list[list[str]] = []
    real = desk.fakes.support

    async def support(sentence: str, passages: list[str]) -> float:
        seen.append(passages)
        return float(await real(sentence, passages))

    monkeypatch.setattr(desk.fakes, "support", support)
    text = (
        "The price target of Sample Rail Co. is [[fact:f2]] per share in the report of 25 Sep 2025."
    )
    result = await on_report(desk, claim(text, fact_ids=["f2"]))
    assert result.failed() == [] and "$36.00 per share" in result.text
    ((line,),) = seen
    title = result.shown.sources[0].title
    assert line == (
        "The price target of Sample Rail Co. (ZZRL) is $36.00 per share in USD, as stated in the "
        f'report "{title}" of 25 Sep 2025, as of 25 Sep 2025.'
    )


async def test_a_fact_of_a_report_whose_title_names_a_restricted_company(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The support model gets the date of the report, and not its title."""
    seen: list[str] = []

    async def support(sentence: str, passages: list[str]) -> float:
        seen.extend(passages)
        return 1.0

    def renamed(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        title = {"title": "Sample Rail Co. and Sample Bank Co.: a deal"}
        return [row | title if row["document_id"] == "RPT000123" else row for row in rows]

    monkeypatch.setattr(desk.fakes, "support", support)
    await desk.change("catalog/documents.jsonl", renamed)
    # The report itself is closed. Its box is still a fact on its own company.
    desk.route("multi_step", RAIL)
    lookup: dict[str, Any] = {
        "kind": "lookup",
        "question": None,
        "lookup": "rating_history",
        "depends_on": [],
    }
    desk.reply("planner", {"steps": [{"step_id": "s1", "companies": [RAIL], **lookup}]})
    desk.write(claim("The price target was [[fact:f4]].", fact_ids=["f4"]))
    await desk.ask("How did the target on ZZRL change, and why?")
    ((line),) = seen
    assert "Sample Bank" not in line and "as stated in the report of 25 Sep 2025" in line


async def test_the_support_check_is_down_for_a_sentence_on_a_fact(desk: Desk) -> None:
    desk.fakes.unavailable = {"support"}
    desk.write(claim("The price target is [[fact:f2]].", fact_ids=["f2"]))
    result = await desk.ask(QUESTION, report="RPT000123")
    assert result.sentences == [] and result.notices == ["passage_only"]
    assert any(block.kind == "passage" for block in result.shown.blocks)
    assert result.outcome.control.degraded == ["support_unavailable"]


# --- Sources ---------------------------------------------------------------------------


async def test_an_older_report(desk: Desk) -> None:
    result = await on_report(desk, claim("Fuel costs fell 4%.", VOLUMES))
    (source,) = result.shown.sources
    assert source.newer_report and source.newer_report.document_id == "RPT000124"
    assert source.analyst_name == "Analyst A" and source.quote and len(source.quote) <= 400
    assert source.stated and source.stated.price_target == 36.0 and source.current is None


async def test_a_stale_target(desk: Desk) -> None:
    result = await on_report(
        desk,
        claim("We raise our target to $36.00 from $34.00.", TARGET),
        claim("We apply 11.5x to our 2026 EBITDA estimate.", TARGET),
    )
    stale, other = result.sentences
    assert stale.labels == ["stale_number"] and other.labels == []
    source = result.shown.sources[stale.citations[0] - 1]
    assert source.current and source.current.price_target == 38.0
    assert source.current.as_of == "2025-09-26"
    assert stale.citations != other.citations  # a source never changes after it was sent


@pytest.mark.parametrize("amount", ["36.10", "36.50", "1,036.35"])
async def test_a_stale_target_with_cents(desk: Desk, amount: str) -> None:
    """A float does not hold 36.10 exactly, and the sentence is stale all the same."""

    def stated(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for row in rows:
            if row["document_id"] == "RPT000123":
                row["box"]["price_target"] = float(amount.replace(",", ""))
        return rows

    await desk.change("report_box.jsonl", stated)
    text = f"We raise our target to ${amount} from $34.00."
    file = json.loads(await desk.ports.files.get("passages", "RPT000123/v1.json"))
    passages = json.loads(json.dumps(file["passages"]).replace("$36.00", f"${amount}"))
    await desk.change_passages("RPT000123", passages=passages)
    held = desk.search._passages[TARGET]
    desk.search._passages[TARGET] = json.loads(json.dumps(held).replace("$36.00", f"${amount}"))
    result = await on_report(
        desk, claim(text, TARGET), claim("We raise our target from $34.00.", TARGET)
    )
    stale, other = result.sentences
    assert stale.labels == ["stale_number"] and other.labels == []
    source = result.shown.sources[stale.citations[0] - 1]
    assert source.current and source.current.price_target == 38.0


async def test_a_sector_note_that_names_a_restricted_company(desk: Desk) -> None:
    desk.write(
        claim("The 2-year yield fell 12bp.", "RPT000602_v1_0002"),
        claim("It pays an average rate of 4.6% on its debt.", "RPT000501_v1_0002"),
    )
    result = await desk.ask("a rate yield of Region A fell this week, average rate on debt of 2026")
    # RPT000501 names ZZBK, which is restricted, in another passage.
    opens = {source.document_id: source.can_open for source in result.shown.sources}
    assert opens == {"RPT000602": True, "RPT000501": False}
    sent = [data["can_open"] for name, data in result.events if name == "source"]
    assert sent == [True, False]


async def test_a_fact_of_a_report_that_does_not_open(desk: Desk) -> None:
    target = claim("The price target is [[fact:f2]].", fact_ids=["f2"])
    assert (await on_report(desk, target)).shown.sources[0].can_open
    # The report names ZZPL. A scope on it was accepted before ZZPL became restricted.
    restrict_at(desk, "source_line", key=PIPELINES)
    (source,) = (await on_report(desk, target)).shown.sources
    assert source.kind == "fact" and not source.can_open


# --- Economics and fixed income ---------------------------------------------------------


async def test_a_rate_forecast(desk: Desk) -> None:
    text = "Yield forecasts for Region A: 4.25% for 10-year, end 2025."
    table = "RPT000602_v1_0005"
    desk.write(claim(text, table))
    result = await desk.ask("Yield forecasts for Region A 10-year")
    assert result.shown.status == "answered", result.failed()
    (source,) = result.shown.sources
    assert source.document_id == "RPT000602" and source.page_from and source.published_at
    assert not {"rating", "price_target"} & {fact.type for fact in result.shown.facts}


async def test_the_models_read_a_table_with_the_names_of_its_columns(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: A wide table. The writer and the support check get the same rows."""
    judged: list[str] = []
    real = desk.fakes.support

    async def support(sentence: str, passages: list[str]) -> float:
        judged.extend(passages)
        return float(await real(sentence, passages))

    monkeypatch.setattr(desk.fakes, "support", support)
    desk.route("report_question")
    desk.write(claim("Forecast policy rate 3.50%, second half 2026.", "RPT000601_v1_0004"))
    result = await desk.ask("Forecasts for Region A policy rate")
    assert result.shown.status == "answered", result.failed()
    row = "Policy rate | 2025 First half Actual: 4.25 | 2025 Second half Forecast: 4.00 | "
    (prompt,) = desk.called("writer")
    assert any(row in passage["answer_text"] for passage in json.loads(prompt)["passages"])
    assert row in judged[-1]
    # The passage that the user reads stays as the report has it.
    assert "Policy rate | 4.25 | " in str(result.shown.sources[0].quote)


@pytest.mark.parametrize("second", [1.0, 0.5])
async def test_a_second_reading_of_a_wide_table(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, second: float
) -> None:
    """Scenario: The support check turns down a sentence on a wide table."""
    judged: list[str] = []

    async def support(sentence: str, passages: list[str]) -> float:
        judged.extend(passages)
        return 0.0 if "Second half Forecast: 4.00" in passages[0] else second

    monkeypatch.setattr(desk.fakes, "support", support)
    text = "Forecast policy rate 3.50%, second half 2026."
    result = await on_report(desk, claim(text, "RPT000601_v1_0004"), report="RPT000601")
    assert result.failed() == ([] if second == 1.0 else ["support"])
    named, printed = judged
    assert "Policy rate | 4.25 | " in printed and "Policy rate | 4.25 | " not in named


async def test_a_sentence_on_no_wide_table_gets_one_reading(desk: Desk) -> None:
    result = await on_report(desk, claim("New wagons arrive every summer.", VOLUMES))
    assert result.failed() == ["support"] and len(desk.called("support")) == 1


async def test_a_recommendation_with_a_rating_word(desk: Desk) -> None:
    passage = "RPT000602_v1_0003"
    text = f"The recommendation is to {rating(1).lower()} 5-year government bonds of Region A."
    result = await on_report(desk, claim(text, passage), report="RPT000602")
    (sentence,) = result.sentences
    checks = {check.check: check.result for check in result.outcome.claims[0].checks}
    assert checks["own_view"] == "pass" and checks["stale_number"] == "pass"
    assert sentence.labels == []


async def test_a_question_over_two_research_areas(desk: Desk) -> None:
    desk.write(
        claim(
            "The 2-year yield fell 12bp to 3.85%.",
            "RPT000602_v1_0002",
        ),
        claim("It pays an average rate of 4.6% on its debt.", "RPT000501_v1_0002"),
    )
    question = "a rate yield of Region A fell this week, average rate on debt of 2026"
    result = await desk.ask(question)
    assert {"RPT000602", "RPT000501"} <= result.cited
    desk.user = user("sales")
    result = await desk.ask(question)
    assert "RPT000602" not in {hit.document_id for hit in result.outcome.retrieved}


async def test_evidence_in_two_reports(desk: Desk) -> None:
    desk.user = user("sales")
    desk.fakes.canned["writer"] = []
    result = await desk.ask(
        "Sample Rail Co. (ZZRL) sold a 10-year bond, pays an average rate on its debt"
    )
    assert "RPT000501" in result.cited and "RPT000602" not in result.cited
    assert "RPT000602" not in {hit.document_id for hit in result.outcome.retrieved}


# --- Degraded modes ---------------------------------------------------------------------


async def test_the_writer_is_down(desk: Desk) -> None:
    desk.fakes.unavailable = {"writer"}
    result = await desk.ask(QUESTION)
    assert result.shown.status == "answered"
    assert result.notices == ["passage_only"]
    passages = [block for block in result.shown.blocks if block.kind == "passage"]
    assert 1 <= len(passages) <= 5 and all(block.citations for block in passages)
    assert result.outcome.control.degraded == ["writer_unavailable"]


@pytest.mark.parametrize("fault", ["support", "ranker", "setting"])
async def test_an_answer_of_passages_only(
    desk: Desk, fault: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    if fault == "support":
        desk.fakes.unavailable = {"support"}
    elif fault == "ranker":
        desk.search.ranker_fails = True
    else:
        monkeypatch.setattr(settings, "passage_only", True)
    result = await desk.ask(QUESTION)
    assert result.notices == ["passage_only"] and not result.sentences
    expected = "passage_only_setting" if fault == "setting" else f"{fault}_unavailable"
    assert result.outcome.control.degraded == [expected]


async def test_the_ranker_is_unavailable(desk: Desk) -> None:
    desk.search.ranker_fails = True
    result = await desk.ask(QUESTION)
    hits = result.outcome.retrieved
    assert hits and all(hit.ranker_score is None for hit in hits)
    gate = result.shown.checks and result.shown.checks.evidence_gate
    assert gate and not gate.passed and not desk.called("writer")
    notice, *passages = result.shown.blocks
    assert notice.notice_kind == "passage_only"
    assert 1 <= len(passages) <= 5 and {block.kind for block in passages} == {"passage"}


async def test_the_embedding_is_unavailable(desk: Desk) -> None:
    desk.fakes.unavailable = {"embed"}
    result = await desk.ask(QUESTION)
    assert result.shown.status == "answered"
    assert [query.vector for query in desk.queries] == [None]
    assert result.outcome.control.degraded == ["embedding_unavailable"]


async def test_a_failed_embedding_is_not_kept(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    step = {"kind": "search", "question": QUESTION, "companies": [RAIL], "lookup": None}
    steps: list[Any] = [step | {"step_id": name, "depends_on": []} for name in ("s1", "s2")]
    desk.route("multi_step", RAIL)
    desk.reply("planner", {"steps": steps})
    desk.write(FLAT)
    await desk.ask(QUESTION)
    # The two steps ask the same question: the second one uses the embedding of the first.
    assert len(desk.queries) == 2 and len(desk.called("embed")) == 1

    embed = desk.fakes.embed

    async def fails_once(asked: Any) -> Any:
        try:
            return await embed(asked)
        finally:
            desk.fakes.unavailable = frozenset()

    monkeypatch.setattr(desk.fakes, "embed", fails_once)
    desk.fakes.unavailable = {"embed"}
    result = await desk.ask(QUESTION)
    assert [query.vector is None for query in desk.queries] == [True, False]
    assert result.text == FLAT["text"]
    assert result.outcome.control.degraded == ["embedding_unavailable"]


async def test_the_search_is_down_for_a_question_on_all_reports(desk: Desk) -> None:
    desk.search.available = False
    result = await desk.ask(QUESTION)
    assert result.decline[0] == "service_problem"
    assert result.outcome.control.degraded == ["search_unavailable"]


async def test_the_record_of_a_turn(desk: Desk) -> None:
    result = await desk.ask(QUESTION)
    outcome = result.outcome
    assert {"router", "writer"} <= outcome.models.keys() == outcome.tokens.keys()
    assert outcome.tokens["writer"]["input"] > 0
    assert outcome.prompts.keys() == {"router", "writer"}
    assert {"checks", "routing", "search", "writing"} <= outcome.timings_ms.keys()
    assert {hit.passage_id for hit in outcome.retrieved if hit.sent} == {
        passage["passage_id"] for passage in outcome.passages
    }
    assert snapshot.current_snapshot().is_restricted(BANK)


async def test_a_value_of_a_report_is_not_called_current(desk: Desk) -> None:
    """Code takes the word out, and gives the date of the report when the sentence has none."""
    desk.write(
        claim("The current price target is $36.00.", TARGET),
        claim("The report gives a current price target of $36.00.", TARGET),
    )
    result = await desk.ask("What does the report say on ZZRL?")
    day = "25 Sep 2025"
    assert [one.text for one in result.sentences] == [
        f"The price target is $36.00, as the report of {day} states.",
        f"The report of {day} gives a price target of $36.00.",
    ]
