"""The paths that need no search, or more than one, and the paths on one report."""

import json
from typing import Any

import pytest

from app import texts
from app.answer import templates
from app.settings import settings
from tests.answer.conftest import HOLDINGS, PIPELINES, RAIL, SCALE, Desk, claim, rating, user

VOLUMES = "RPT000123_v1_0003"
RESTRICTED = "restricted.jsonl"
FUEL = claim("Fuel costs fell 4%.", VOLUMES)


def step(number: int, **values: Any) -> dict[str, Any]:
    return {
        "step_id": f"s{number}",
        "kind": "search",
        "question": "Weekly carloads of ZZRL",
        "companies": [RAIL],
        "lookup": None,
        "depends_on": [],
        **values,
    }


# --- Path F -------------------------------------------------------------------------


async def test_the_current_rating_of_a_company(desk: Desk) -> None:
    desk.route("coverage_fact", RAIL, lookup="current_rating")
    result = await desk.ask("what is our rating on ZZRL?")
    first = result.sentences[0].text
    assert rating(1) in first and "$38.00" in first and "26 Sep 2025" in first
    assert {"rating", "price_target", "horizon", "price", "upside"} <= {
        fact.type for fact in result.shown.facts
    }
    calculated = next(b for b in result.sentences if "calculated" in b.labels)
    assert "25.0%" in calculated.text and "$30.40" in calculated.text
    assert not first.startswith(("Yes", "No"))
    assert len(desk.called("router")) == 1 and not desk.called("writer")
    assert all(block.citations for block in result.sentences)


async def test_a_ticker_in_lower_case_counts_when_the_router_lists_it(desk: Desk) -> None:
    desk.route("coverage_fact", RAIL, lookup="current_rating")
    assert "ZZRL" in (await desk.ask("what is our rating on zzrl?")).text
    desk.route("coverage_fact", lookup="current_rating")
    result = await desk.ask("what is our rating on zzrl?")
    assert result.decline[0] == "needs_clarification"


async def test_a_wrong_premise(desk: Desk) -> None:
    desk.route("coverage_fact", RAIL, lookup="current_rating")
    result = await desk.ask(f"we are at {rating(2)} on ZZRL, right?")
    assert result.text.startswith("No.")
    assert rating(1) in result.sentences[0].text and "26 Sep 2025" in result.sentences[0].text
    assert rating(2) in result.sentences[1].text and "7 Aug 2025" in result.sentences[1].text
    result = await desk.ask(f"we are at {rating(1)} on ZZRL, right?")
    assert result.text.startswith("Yes.")
    result = await desk.ask("is the target of ZZRL $34?")
    assert result.text.startswith("No.") and "7 Aug 2025" in result.sentences[1].text
    # The premise is read in the words of the user, also when the router leaves it out.
    wording = "What is the current rating on ZZRL?"
    desk.route("coverage_fact", RAIL, lookup="current_rating", standalone_question=wording)
    result = await desk.ask(f"we are at {rating(2)} on ZZRL, right?")
    assert result.text.startswith("No.")


async def test_a_gap_in_the_history(desk: Desk) -> None:
    desk.route("coverage_fact", RAIL, lookup="rating_history")
    result = await desk.ask("How did our rating on ZZRL develop?")
    assert "The date of the change is not in the loaded reports." in result.text
    assert rating(1) in result.text and rating(2) in result.text
    # The newest report states the values in force: no sentence on the coverage list follows.
    assert "coverage list" not in result.text


async def test_the_history_up_to_now(desk: Desk) -> None:
    await desk.change(
        "coverage.jsonl",
        lambda rows: [
            row | ({"price_target": 40.0} if row["company_key"] == RAIL else {}) for row in rows
        ],
    )
    desk.route("coverage_fact", RAIL, lookup="rating_history")
    result = await desk.ask("How did our view on ZZRL change since August?")
    stated, now, gap = result.sentences[-3:]
    assert "$38.00" in stated.text  # what the newest report states
    assert rating(1) in now.text and "$40.00" in now.text and "26 Sep 2025" in now.text
    assert gap.text == templates.gap_to_now("2025-09-26", "2025-09-26")
    assert "The dates of the changes are not in the loaded reports." in gap.text
    kinds = {str(result.shown.sources[no - 1].label).split(",")[0] for no in gap.citations}
    assert kinds == {"Coverage list", "First page of the report of 26 Sep 2025"}


async def test_a_count_on_my_names(desk: Desk) -> None:
    """Scenario: A count on "my names"."""
    await desk.change(
        "restricted.jsonl",
        lambda rows: [
            row | {"effective_from": "2025-09-01T00:00:00Z"}
            if row["company_key"] == PIPELINES
            else row
            for row in rows
        ],
    )
    desk.route("coverage_fact", lookup="count_by_rating", list_owner="me")
    result = await desk.ask(f"How many of my names are rated {rating(1)}?")
    assert f"{rating(1)} 1" in result.text and f"{rating(2)} 1" in result.text
    assert "ZZPL: restricted, not counted." in result.text
    total = next(fact for fact in result.shown.facts if fact.type == "total_rated")
    assert total.value == 2


async def test_a_rating_that_is_not_rated_is_not_in_the_total(desk: Desk) -> None:
    desk.route("coverage_fact", lookup="count_by_rating", list_owner="firm")
    result = await desk.ask("How many companies per rating?")
    outside = next(row for row in SCALE if not row["rated"])
    assert f"Not in that total: {outside['name']} 1." in result.text
    assert "ZZBK: restricted, not counted." in result.text


async def test_a_screen_for_the_highest_upside(desk: Desk) -> None:
    await desk.change(
        "coverage.jsonl",
        lambda rows: [
            row | {"price_target": 90.0} if row["company_key"] == "ZZBK:XZZA" else row
            for row in rows
        ],
    )
    desk.route("coverage_fact", lookup="highest_upside", list_owner="firm")
    result = await desk.ask("Which company has the highest upside?")
    assert "ZZRL" in result.text and "25.0%" in result.text
    assert "ZZBK" not in json.dumps(result.shown.as_json())


async def test_the_filters_of_a_list_question(desk: Desk) -> None:
    """Scenario: A list by sector and rating."""
    firm: dict[str, Any] = {"list_owner": "firm"}
    desk.route(
        "coverage_fact", lookup="coverage_list", sectors=["railways"], ratings=[rating(2)], **firm
    )
    result = await desk.ask("Which railways are rated Hold?")
    assert f"the coverage list (Railways, {rating(2)}): 1," in result.text
    assert "ZZRH" in result.text and "ZZRL" not in result.text and "ZZPL" not in result.text

    desk.route("coverage_fact", lookup="count_by_rating", sectors=["Railways"], **firm)
    result = await desk.ask("How many railways do we rate?")
    assert "Total rated on the coverage list (Railways): 2" in result.text
    assert "restricted" not in result.text  # the restricted company is a bank

    # Scenario: A count and the names.
    desk.route(
        "coverage_fact",
        lookup="count_by_rating",
        sectors=["Railways"],
        ratings=[rating(1), rating(2)],
        **firm,
    )
    result = await desk.ask(f"How many railways are {rating(1)}, and which are {rating(2)}?")
    assert "Total rated on the coverage list (Railways): 2" in result.text
    assert "ZZRH" in result.text and "ZZRL" not in result.text
    result = await desk.ask(f"How many railways are {rating(2)}?")
    assert "Total rated" in result.text and "ZZRH" not in result.text

    desk.route("coverage_fact", lookup="highest_upside", sectors=["Pipelines"], **firm)
    result = await desk.ask("Which pipeline name has the highest upside?")
    assert "ZZPL" in result.text and "4.0%" in result.text


async def test_a_filter_with_no_company_or_no_such_group(desk: Desk) -> None:
    """A filter is never left out in silence, and a rating filter names no restricted company."""
    lookup: dict[str, Any] = {"lookup": "coverage_list", "list_owner": "firm"}
    desk.route("coverage_fact", sectors=["Pipelines"], ratings=[rating(1)], **lookup)
    result = await desk.ask("Which pipelines are rated Buy?")
    assert result.decline[0] == "no_evidence" and f"(Pipelines, {rating(1)})" in result.decline[1]
    desk.route("coverage_fact", sectors=["Airlines"], **lookup)
    result = await desk.ask("Which airlines do we cover?")
    assert result.decline[0] == "needs_clarification" and "Railways" in result.decline[1]
    assert "Banks" not in result.decline[1]  # only a restricted company is in it


async def test_a_plan_with_a_lookup_on_a_company_that_is_not_covered(desk: Desk) -> None:
    """The coverage list does not have it, so the reports are searched for the values."""
    desk.route("multi_step")
    lookup: dict[str, Any] = {"kind": "lookup", "question": None, "lookup": "current_rating"}
    desk.reply("planner", {"steps": [step(1, companies=["Other Co.", "Third Co."], **lookup)]})
    desk.write()
    await desk.ask("Compare the ratings of Other Co. and Third Co.")
    texts_sent = [one.text for one in desk.queries]
    assert texts_sent == [
        f"Rating and price target of {name}" for name in ("Other Co.", "Third Co.")
    ]


async def test_a_company_that_no_list_has_is_looked_up_in_the_reports(desk: Desk) -> None:
    """Scenario: The upside of a company that is not covered."""
    firm: dict[str, Any] = {"lookup": "highest_upside", "list_owner": "firm"}
    desk.route("coverage_fact", **firm)
    desk.write()
    result = await desk.ask("What is the upside on Other Co.?")
    assert result.shown.path == "A" and "highest upside" not in result.text
    desk.route("coverage_fact", lookup="price_target")
    assert (await desk.ask("What is the price target on Other Co.?")).shown.path == "A"
    assert (await desk.ask("What is the price target?")).decline[0] == "needs_clarification"
    desk.route("coverage_fact", PIPELINES, **firm)
    result = await desk.ask("What is the upside on ZZPL?")
    assert "ZZPL" in result.sentences[0].text and "highest upside" not in result.text


async def test_the_value_in_force_leads(desk: Desk) -> None:
    """Scenario: A target of an older report."""
    desk.route("report_question", RAIL, metric="price target", time_intent="current")
    desk.write(FUEL)
    result = await desk.ask("What is the target on ZZRL and what drives it?")
    assert "is $38.00, as of 26 Sep 2025" in result.sentences[0].text
    assert json.loads(desk.called("writer")[0])["already_said"] == [
        sentence.text for sentence in result.sentences[:2]
    ]
    assert "states the rating" in result.sentences[1].text and "$36.00" in result.sentences[1].text
    assert result.sentences[1].labels == ["stale_number"]
    # A sentence that only says the old values again is dropped, one with a cause is not.
    (box,) = [f for f in result.shown.facts if f.type == "price_target" and f.label == "$36.00"]
    slot = f"The report states a price target of [[fact:{box.fact_id}]]"
    desk.write(
        claim(f"{slot}.", fact_ids=[box.fact_id]),
        claim(f"{slot} per share.", fact_ids=[box.fact_id]),
        FUEL,
    )
    again = await desk.ask("What is the target on ZZRL and what drives it?")
    assert [one.text for one in again.sentences] == [one.text for one in result.sentences]
    assert not again.notices
    # The writer has nothing to add: the value in force stands.
    desk.write()
    assert (await desk.ask("What is the target on ZZRL and what drives it?")).sentences
    # Nor does an older report give the upside alone.
    desk.route("report_question", RAIL, metric="upside", time_intent="current")
    upside = await desk.ask("What is the upside on ZZRL?")
    assert "$38.00" in upside.text and "calculated" in upside.sentences[1].labels
    # A question on the risks to the target does not ask for the target.
    desk.route("report_question", RAIL, metric="risks to the price target", time_intent="current")
    desk.write(FUEL)
    result = await desk.ask("What are the risks to the target on ZZRL?")
    assert "38.00" not in result.text


async def test_my_names_without_a_list(desk: Desk) -> None:
    """Scenario: "My names" without a list."""
    desk.user = user(analyst_key=None)
    desk.route("coverage_fact", lookup="coverage_list", list_owner="me")
    result = await desk.ask("Show my names")
    assert result.decline == ("needs_clarification", templates.MY_NAMES_EMPTY)


async def test_the_list_of_a_named_analyst(desk: Desk) -> None:
    desk.route(
        "coverage_fact", lookup="coverage_list", list_owner="named_analyst", analyst_ref="analyst a"
    )
    result = await desk.ask("Which companies does Analyst A cover?")
    assert "ZZRL" in result.text and "ZZRH" in result.text and "ZZ)" not in result.text


async def test_an_estimate(desk: Desk) -> None:
    desk.route("coverage_fact", RAIL, lookup="estimate")
    result = await desk.ask("What is our 2026 EBITDA estimate for ZZRL?")
    assert result.decline[1] == texts.text("decline.estimate")


async def test_a_role_without_equity_gets_no_coverage_fact(desk: Desk) -> None:
    await desk.change(
        "entitlements.jsonl",
        lambda rows: [row | {"research_areas": ["economics"]} for row in rows],
    )
    desk.route("coverage_fact", RAIL, lookup="current_rating")
    result = await desk.ask("what is our rating on ZZRL?")
    assert result.decline[0] == "no_evidence" and not result.shown.facts


# --- One report -----------------------------------------------------------------------


async def test_a_rating_question_inside_a_report(desk: Desk) -> None:
    desk.route("coverage_fact", lookup="current_rating", time_intent="current")
    result = await desk.ask("What is the current rating?", report="RPT000125")
    assert result.shown.path == "I"
    stated, horizon, upside, now = result.sentences
    assert rating(2) in stated.text and "$34.00" in stated.text and "7 Aug 2025" in stated.text
    assert stated.labels == ["stale_number"]
    assert horizon.text == "The horizon is 12 months."
    # 34.00 / 29.10 - 1
    assert "16.8%" in upside.text and "$29.10 on 6 Aug 2025" in upside.text
    assert upside.labels == ["calculated", "stale_number"]
    assert rating(1) in now.text and "$38.00" in now.text and "26 Sep 2025" in now.text

    facts = {fact.fact_id: fact.type for fact in result.shown.facts}
    cited = [
        {facts[str(result.shown.sources[no - 1].fact_id)] for no in sentence.citations}
        for sentence in (stated, horizon, upside)
    ]
    assert cited == [{"rating", "price_target"}, {"horizon"}, {"upside", "price_target", "price"}]

    result = await desk.ask("What is the current rating?", report="RPT000124")
    assert len(result.sentences) == 3  # nothing differs
    assert result.sentences[2].labels == ["calculated"]


async def test_a_question_on_what_a_report_stated(desk: Desk) -> None:
    desk.route("coverage_fact", lookup="current_rating", time_intent="history")
    result = await desk.ask("What was the rating in this report?", report="RPT000125")
    stated, horizon, upside = result.sentences  # no sentence on the values in force now
    assert rating(2) in stated.text and "$34.00" in stated.text and "7 Aug 2025" in stated.text
    assert stated.labels == ["stale_number"]
    assert upside.labels == ["calculated", "stale_number"]
    assert rating(1) not in result.text and "$38.00" not in result.text


@pytest.mark.parametrize(("missing", "kept"), [("price", "The horizon"), ("horizon", "The upside")])
async def test_a_report_box_with_no_price_or_no_horizon(
    desk: Desk, missing: str, kept: str
) -> None:
    await desk.change(
        "report_box.jsonl",
        lambda rows: [row | {"box": row["box"] | {missing: None}} for row in rows],
    )
    desk.route("coverage_fact", lookup="price_target")
    result = await desk.ask("What is the target?", report="RPT000124")
    stated, other = result.sentences
    assert "$38.00" in stated.text and other.text.startswith(kept)


async def test_the_report_does_not_hold_the_answer(desk: Desk) -> None:
    desk.write()
    result = await desk.ask("What does it say about shipping?", report="RPT000124")
    assert result.decline == ("no_evidence", texts.text("decline.no_evidence_report"))
    assert result.shown.decline and result.shown.decline.offer
    assert result.shown.decline.offer.kind == "ask_all_reports"


async def test_the_search_service_is_down(desk: Desk) -> None:
    desk.search.available = False
    desk.write(FUEL)
    result = await desk.ask("What did fuel cost?", report="RPT000123")
    assert result.text == "Fuel costs fell 4%." and not desk.queries


async def test_a_passage_on_a_company_restricted_during_the_turn_is_not_read(desk: Desk) -> None:
    async def start(moment: str) -> None:
        await desk.change(
            RESTRICTED, lambda rows: [row | {"effective_from": moment} for row in rows]
        )

    await start("2026-01-01T00:00:00Z")
    desk.route("coverage_fact", lookup="current_rating")
    desk.write()
    steps = 0

    async def restrict(_: str) -> None:
        nonlocal steps
        steps += 1
        if steps == 3:  # the step `lookup`: the report was accepted, and is not read yet
            await start("2025-08-01T00:00:00Z")

    desk.emitted = restrict
    result = await desk.ask("What is the rating?", report="RPT000501")
    # The prompt holds short names: the turn holds the passages that the writer got.
    (prompt,) = desk.called("writer")
    sent = {passage["passage_id"] for passage in result.outcome.passages}
    assert len(json.loads(prompt)["passages"]) == len(sent)
    assert "RPT000501_v1_0002" in sent and "RPT000501_v1_0003" not in sent


async def test_a_report_with_the_ticker_of_a_restricted_company_and_no_key(desk: Desk) -> None:
    # As a report is that was loaded before its company was in the company list.
    unknown = {"company_keys": [], "named_company_keys": [], "tickers": ["zzbk"]}
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [row | unknown if row["document_id"] == "RPT000124" else row for row in rows],
    )
    results = [
        await desk.ask("What are the risks?", report="RPT000124"),
        await desk.ask(report="RPT000124", action="summary_short"),
        await desk.ask(report="RPT000124", action="summary_long"),
    ]
    for result in results:
        assert result.decline == ("restricted", texts.text("decline.restricted_report"))
        assert not result.shown.blocks and not result.shown.sources
    assert not desk.called("writer")
    result = await desk.ask("carloads grain harvest", action="topic_search")
    assert "RPT000124" not in {
        b.report_hit and b.report_hit.document_id for b in result.shown.blocks
    }


async def test_a_report_over_the_cap(desk: Desk) -> None:
    await desk.change_passages("RPT000123", token_count=60_001)
    desk.write(FUEL)
    result = await desk.ask("Fuel costs fell and staff costs rose", report="RPT000123")
    (query,) = desk.queries
    assert next(c.value for c in query.filter if c.field == "document_id") == "RPT000123"
    assert result.text == "Fuel costs fell 4%."
    result = await desk.ask("xa xb xc", report="RPT000123")
    assert result.decline[1] == texts.text("decline.no_evidence_report")


async def test_a_stored_summary(desk: Desk) -> None:
    result = await desk.ask(report="RPT000123", action="summary_short")
    assert result.shown.path == "D" and not desk.fakes.calls
    assert len(result.sentences) == 5
    assert all(block.citations == [1] for block in result.sentences)
    assert result.shown.sources[0].page_from == 1


async def test_no_stored_summary(desk: Desk) -> None:
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [row | {"summary_passage_id": None} for row in rows],
    )
    desk.write(FUEL)
    result = await desk.ask(report="RPT000123", action="summary_short")
    assert result.shown.path == "E" and result.text == "Fuel costs fell 4%."
    assert json.loads(desk.called("writer")[0])["task"] == "summary_short"


async def test_a_long_report(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "whole_report_max_tokens", 500)
    desk.write(FUEL)
    result = await desk.ask(report="RPT000123", action="summary_long")
    assert result.shown.path == "E" and not desk.queries
    assert result.shown.blocks[0].notice_kind == "partial_summary"
    assert all(block.labels == ["partial"] for block in result.sentences) and result.sentences
    sent = json.loads(desk.called("writer")[0])["passages"]
    assert 1 < len(sent) < 11


async def test_a_summary_of_a_report_that_the_question_names(desk: Desk) -> None:
    title = "zzrl: volume recovery supports a higher multiple"
    for ref, reason in (("RPT000123", None), (title, None), ("a note", "needs_clarification")):
        desk.route("summary_stored", document_ref=ref)
        result = await desk.ask("Summarise the note")
        assert (result.shown.decline and result.shown.decline.reason) == reason


# --- Finding reports ---------------------------------------------------------------------


async def test_reports_by_topic(desk: Desk) -> None:
    """Scenario: By topic."""
    result = await desk.ask("carloads grain harvest", action="topic_search")
    (query,) = desk.queries
    assert set(query.content_types) == {"key_points", "doc_summary"}
    hits = [block.report_hit for block in result.shown.blocks]
    assert hits and len({hit.document_id for hit in hits if hit}) == len(hits)
    assert not desk.called("router") and not desk.called("writer")
    for hit in hits:
        assert hit and hit.ranker_score and hit.ranker_score >= 2.0
        assert hit.snippet and hit.snippet.hit and hit.page
        # A report that names a restricted company is not listed.
        assert hit.document_id != "RPT000501"


async def test_by_attributes_in_a_question(desk: Desk) -> None:
    period = {"from": "2025-01-01", "to": "2025-12-31", "label": "this year"}
    desk.route("find_by_attributes", RAIL, period=period)
    result = await desk.ask("which reports did we publish on ZZRL this year?")
    assert [b.report_hit and b.report_hit.document_id for b in result.shown.blocks] == [
        "RPT000124",
        "RPT000123",
        "RPT000125",
    ]
    assert not desk.called("writer") and not desk.queries


# --- Plans ------------------------------------------------------------------------------


async def test_stated_then_and_current_now(desk: Desk) -> None:
    desk.route("multi_step", RAIL)
    lookup = {"kind": "lookup", "question": None}
    desk.reply(
        "planner",
        {
            "steps": [
                step(1, lookup="rating_history", **lookup),
                step(2, lookup="current_rating", **lookup),
            ]
        },
    )
    desk.write()
    probe = await desk.ask("How does the August target of ZZRL compare with today's?")
    prompt = json.loads(desk.called("writer")[0])
    assert probe.shown.facts == []  # a declined turn shows no fact
    then = next(f for f in prompt["facts"] if f["value"] == 34.0)
    now = next(
        f
        for f in prompt["facts"]
        if f["type"] == "price_target" and f["source"]["kind"] == "coverage_list"
    )
    desk.write(
        claim(
            f"The target was [[fact:{then['fact_id']}]] in the report of 7 Aug 2025.",
            fact_ids=[then["fact_id"]],
        ),
        claim(
            f"The target in force is [[fact:{now['fact_id']}]], as of 2025-09-26.",
            fact_ids=[now["fact_id"]],
        ),
    )
    result = await desk.ask("How does the August target of ZZRL compare with today's?")
    assert "was $34.00 in the report of 7 Aug 2025" in result.text
    assert "$38.00, as of 2025-09-26" in result.text
    assert result.sentences[0].labels == ["stale_number"]


async def test_a_plan_with_a_lookup_on_a_list(desk: Desk) -> None:
    """The support check reads what the lookup states and no fact holds: the list, the highest."""
    desk.route("multi_step", list_owner="firm")
    lookup: dict[str, Any] = {"kind": "lookup", "question": None, "companies": []}
    steps = [
        step(1, lookup="highest_upside", **lookup),
        step(2, lookup="count_by_rating", **lookup),
    ]
    desk.reply("planner", {"steps": steps})
    desk.write()
    question = "Which company has the highest upside, and how many are rated?"
    await desk.ask(question)
    facts = json.loads(desk.called("writer")[0])["facts"]
    upside = next(f["fact_id"] for f in facts if f["type"] == "upside")
    total = next(f["fact_id"] for f in facts if f["type"] == "total_rated")
    desk.write(
        claim(
            f"The company with the highest upside on the coverage list has [[fact:{upside}]].",
            fact_ids=[upside],
        ),
        claim(f"The total rated on the coverage list is [[fact:{total}]].", fact_ids=[total]),
    )
    result = await desk.ask(question)
    assert [one.checks[3].result for one in result.outcome.claims] == ["pass", "pass"]
    assert len(result.sentences) == 2
    # With no passage to show in its place, the turn ends as it does when the writer is down.
    desk.fakes.unavailable = {"support"}
    result = await desk.ask(question)
    assert result.decline[0] == "service_problem"
    assert result.outcome.control.degraded == ["support_unavailable"]


async def test_the_fact_lines_of_a_lookup(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """What the support check reads of a value in force, and of a count for one rating."""
    seen: list[str] = []

    async def support(sentence: str, passages: list[str]) -> float:
        seen.extend(passages)
        return 1.0

    monkeypatch.setattr(desk.fakes, "support", support)
    lookup: dict[str, Any] = {"kind": "lookup", "question": None}
    steps = [
        step(1, lookup="price_target", companies=[RAIL], **lookup),
        step(2, lookup="count_by_rating", companies=[], **lookup),
    ]
    desk.route("multi_step", RAIL, list_owner="firm")
    desk.reply("planner", {"steps": steps})
    desk.write()
    question = "What is the target on ZZRL, and how many are rated Buy?"
    await desk.ask(question)
    facts = json.loads(desk.called("writer")[0])["facts"]
    ids = [
        next(f["fact_id"] for f in facts if f["type"] == kind) for kind in ("price_target", "count")
    ]
    desk.write(*(claim(f"It is [[fact:{one}]].", fact_ids=[one]) for one in ids))
    await desk.ask(question)
    target, count = seen
    assert "in force now on the coverage list" in target and "Sample Rail Co." in target
    assert "count of companies rated " in count


async def test_a_coverage_answer_asks_no_support_check(desk: Desk) -> None:
    desk.route("coverage_fact", RAIL, lookup="current_rating")
    result = await desk.ask("What is the rating of ZZRL?")
    assert result.sentences and desk.called("support") == []


async def test_a_plan_with_five_steps(desk: Desk) -> None:
    desk.route("multi_step", RAIL, HOLDINGS)
    desk.reply("planner", {"steps": [step(number) for number in range(1, 6)]})
    result = await desk.ask("Weekly carloads of ZZRL and ZZRH")
    assert len(desk.queries) == 4 and len(desk.called("writer")) == 1
    assert result.outcome.plan and len(result.outcome.plan.steps) == 4


async def test_a_planner_that_is_down(desk: Desk) -> None:
    desk.route("multi_step", RAIL)
    desk.fakes.unavailable = {"planner"}
    assert (await desk.ask("Compare ZZRL then and now")).decline[0] == "service_problem"
