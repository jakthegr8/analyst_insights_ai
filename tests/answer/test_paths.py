"""The paths that need no search, or more than one, and the paths on one report."""

import json
import re
from typing import Any

import pytest

from app import texts
from app.answer import coverage, pipeline, templates
from app.facts import brief, lookups
from app.models.answer import Turn
from app.models.base import Role
from app.models.loading import PassageEntry
from app.policy.snapshot import current_snapshot
from app.settings import settings
from tests.answer.conftest import (
    BANK,
    HOLDINGS,
    PIPELINES,
    RAIL,
    SCALE,
    Desk,
    claim,
    rating,
    user,
)

VOLUMES = "RPT000123_v1_0003"
RESTRICTED = "restricted.jsonl"
FUEL = claim("Fuel costs fell 4%.", VOLUMES)
WRONG = claim("The margin rose to 41%.", VOLUMES)
GRAIN = claim("Grain carloads rose 13.0%.", "RPT000124_v1_0002")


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


@pytest.mark.parametrize(
    ("question", "count", "end"),
    [
        ("Which company has the highest upside?", 1, "highest"),
        ("Which of my names has the highest upside?", 1, "highest"),
        ("Which company has the highest 12-month upside in 2027?", 1, "highest"),
        ("Which company has the highest upside over 12 months?", 1, "highest"),
        ("Which company has the highest upside and the lowest downside risk?", 1, "highest"),
        ("Which company has the lowest upside?", 1, "lowest"),
        ("Which ten covered companies have the highest upside to the target?", 10, "highest"),
        ("What are the top 5 names by upside?", 5, "highest"),
        ("Top-3 names by upside", 3, "highest"),
        ("What are the 7 highest upsides?", 7, "highest"),
        ("Which three mining companies have the lowest upside?", 3, "lowest"),
        ("Which companies have the highest upside?", 10, "highest"),
        ("Which companies have at least 20% upside?", 10, "highest"),
        ("Rank our companies by upside.", 10, "highest"),
        ("Which companies trade above their price target?", None, "over"),
        ("Which stocks are trading over our target?", None, "over"),
        ("Which stocks trade above the firm's price target?", None, "over"),
        ("Which names have a price target below the current share price?", None, "over"),
        ("Which companies have negative upside?", None, "over"),
        ("Which companies have the most downside to target?", None, "over"),
        ("Which 3 companies are furthest above their target?", 3, "over"),
        ("Which companies have the highest upside over the price target?", 10, "highest"),
    ],
)
def test_the_rows_that_a_ranking_asks_for(question: str, count: int | None, end: str) -> None:
    asked = coverage._ranking(question)
    assert asked == {"count": count, "lowest": end != "highest", "over_target": end == "over"}


async def test_the_top_of_a_ranking(desk: Desk) -> None:
    """Scenario: The top of a ranking."""
    desk.route("coverage_fact", lookup="highest_upside", list_owner="firm")
    result = await desk.ask("Which two companies have the highest upside?")
    first, rail, pipelines = [one.text for one in result.sentences]
    assert first == "Companies with the highest upside on the coverage list: 2."
    assert "ZZRL" in rail and "25.0%" in rail and "$38.00" in rail and "$30.40" in rail
    assert "ZZPL" in pipelines and "4.0%" in pipelines and "25 Sep 2025" in pipelines
    result = await desk.ask("Which company has the lowest upside?")
    assert len(result.sentences) == 1 and "ZZPL" in result.text
    assert "The lowest upside on the coverage list" in result.text


async def test_prices_above_the_target(desk: Desk) -> None:
    """Scenario: Prices above the target. The restricted company is the only one at first."""
    firm: dict[str, Any] = {"list_owner": "firm"}
    question = "Which companies trade above their price target?"
    desk.route("coverage_fact", lookup="highest_upside", **firm)
    result = await desk.ask(question)
    assert result.text == templates.none_over_target("the coverage list")
    assert "ZZBK" not in json.dumps(result.shown.as_json())

    await desk.change(
        "coverage.jsonl",
        lambda rows: [
            row | {"price_target": 45.0} if row["company_key"] == PIPELINES else row for row in rows
        ],
    )
    result = await desk.ask(question)
    first, row = [one.text for one in result.sentences]
    assert first == "Companies with a price above the price target on the coverage list: 1."
    assert "ZZPL" in row and "-10.0%" in row
    assert "ZZBK" not in json.dumps(result.shown.as_json())

    # The router takes the same question with a rating in it for a count.
    desk.route("coverage_fact", lookup="count_by_rating", ratings=[rating(2)], **firm)
    result = await desk.ask(f"Which {rating(2)} names have a target below the current price?")
    assert f"on the coverage list ({rating(2)}): 1." in result.text and "ZZPL" in result.text
    assert "Total rated" not in result.text
    desk.route("coverage_fact", lookup="count_by_rating", ratings=[rating(1)], **firm)
    result = await desk.ask(f"Which {rating(1)} names have a target below the current price?")
    assert result.text == templates.none_over_target(f"the coverage list ({rating(1)})")

    # A ranking of the companies that the question names is not one of the list.
    desk.route("coverage_fact", RAIL, PIPELINES, lookup="highest_upside", **firm)
    result = await desk.ask("Which has the highest upside, ZZRL or ZZPL?")
    assert "ZZRL" in result.text and "25.0%" in result.text
    assert "ZZPL" in result.text and "-10.0%" in result.text and "The highest" not in result.text

    # A question on one company that no list has is no ranking.
    desk.route("coverage_fact", lookup="highest_upside", **firm)
    desk.write()
    result = await desk.ask("Is Other Co. trading above its price target?")
    assert result.shown.path == "A" and "ZZPL" not in result.text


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
    for number_only in ("How many railways are", "Show me how many railways are"):
        result = await desk.ask(f"{number_only} {rating(2)}?")
        assert "Total rated" in result.text and "ZZRH" not in result.text
    desk.route(
        "coverage_fact",
        lookup="count_by_rating",
        sectors=["Railways"],
        ratings=[rating(2)],
        **firm,
    )
    for names in ("Show me the railways rated", "Give me all railways rated"):
        result = await desk.ask(f"{names} {rating(2)}")
        assert "ZZRH" in result.text and "ZZRL" not in result.text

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


async def test_a_company_with_no_coverage_row_is_looked_up_in_the_reports(desk: Desk) -> None:
    """The company list has it, and the coverage list does not."""
    await desk.change(
        "coverage.jsonl", lambda rows: [row for row in rows if row["company_key"] != PIPELINES]
    )
    desk.route("coverage_fact", PIPELINES, lookup="current_rating")
    desk.write()
    assert (await desk.ask("What is the rating on ZZPL?")).shown.path == "A"
    assert any(PIPELINES in str(query.filter) for query in desk.queries)
    desk.route("coverage_fact", RAIL, lookup="current_rating")
    assert (await desk.ask("What is the rating on ZZRL?")).shown.path == "F"


async def test_no_coverage_list_is_loaded(desk: Desk) -> None:
    """Scenario: No coverage list is loaded."""
    await desk.change("coverage.jsonl", lambda rows: [])
    for question in ("What is the rating on ZZRL?", "What is the rating of Analyst A on ZZRL?"):
        desk.route("coverage_fact", RAIL, lookup="current_rating")
        result = await desk.ask(question)
        assert result.shown.path == "F" and "No report by" not in result.text
        assert f"{rating(1)} and the price target is $38.00, as of 26 Sep 2025" in result.text
        source = result.shown.sources[0]
        assert (source.document_id, source.page_from) == ("RPT000124", 1)  # the newest
        assert "coverage list" not in result.text
    for lookup in ("coverage_list", "count_by_rating", "highest_upside"):
        desk.route("coverage_fact", lookup=lookup, list_owner="firm", sectors=["Railways"])
        result = await desk.ask("Which company has the highest upside in Railways?")
        assert result.decline == ("no_evidence", templates.NO_COVERAGE_LIST), lookup
    # "Energy" is a sector of the reports, and not a company that no list has.
    desk.route("coverage_fact", lookup="count_by_rating", list_owner="firm", sectors=["Energy"])
    result = await desk.ask("How do the ratings on Energy differ across the analysts?")
    assert result.decline == ("no_evidence", templates.NO_COVERAGE_LIST)


async def test_with_no_coverage_list_an_outside_target_is_not_ours(desk: Desk) -> None:
    await desk.change("coverage.jsonl", lambda rows: [])
    await desk.change(
        "report_box.jsonl",
        lambda rows: [row | {"box": row["box"] | {"rating_code": None}} for row in rows],
    )
    found = await lookups.current_rating(current_snapshot(), "analyst", RAIL)
    assert found.facts == []


async def test_a_change_of_rating_that_the_router_takes_for_a_report_question(desk: Desk) -> None:
    """Scenario: How a rating changed."""
    desk.route("report_question", RAIL, lookup="rating_history", time_intent="history")
    desk.write()
    result = await desk.ask("How has the rating on ZZRL changed?")
    assert result.shown.path == "F" and "states the rating" in result.text
    # The router is not steady: the words decide, and not its lookup or its type.
    for type_, lookup, metric in (
        ("report_question", "price_target", "price target"),
        ("report_question", None, "price target"),
        ("coverage_fact", "price_target", None),
    ):
        desk.route(type_, RAIL, lookup=lookup, metric=metric)
        result = await desk.ask("How has the price target on ZZRL changed?")
        assert result.shown.path == "F" and "The report of" in result.text
    desk.route("report_question", RAIL, lookup="price_target", metric="price target")
    assert (await desk.ask("How was the price target on ZZRL set?")).shown.path == "A"
    desk.route("report_question", RAIL, metric="volumes")
    assert (await desk.ask("How have the volumes of ZZRL changed?")).shown.path == "A"
    # Only the text of a report can give a reason.
    assert (await desk.ask("Why has the rating on ZZRL changed?")).shown.path == "A"


async def test_the_value_in_force_leads(desk: Desk) -> None:
    """Scenario: A target of an older report."""
    desk.route("report_question", RAIL, metric="price target", time_intent="current")
    desk.write(FUEL)
    result = await desk.ask("What is the target on ZZRL and what drives it?")
    assert "is $38.00, as of 26 Sep 2025" in result.sentences[0].text
    assert json.loads(desk.called("writer")[0])["already_said"] == [
        sentence.text for sentence in result.sentences[:4]
    ]
    assert "horizon" in result.sentences[1].text and result.sentences[2].labels == ["calculated"]
    assert "states the rating" in result.sentences[3].text and "$36.00" in result.sentences[3].text
    assert result.sentences[3].labels == ["stale_number"]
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
    # Nor is the upside given twice, once without and once with the name of the company.
    (now,) = [f for f in result.shown.facts if f.type == "upside" and f.label == "25.0%"]
    named = f"The upside for Sample Rail Co. (ZZRL) is [[fact:{now.fact_id}]]."
    desk.write(claim(named, fact_ids=[now.fact_id]), FUEL)
    again = await desk.ask("What is the target on ZZRL and what drives it?")
    assert [one.text for one in again.sentences] == [one.text for one in result.sentences]
    # The writer has nothing to add: the value in force stands.
    desk.write()
    assert (await desk.ask("What is the target on ZZRL and what drives it?")).sentences
    # Nor does an older report give the upside alone.
    desk.route("report_question", RAIL, metric="upside", time_intent="current")
    upside = await desk.ask("What is the upside on ZZRL?")
    assert "$38.00" in upside.text and "calculated" in upside.sentences[2].labels
    # The router sends the same question to either path: both give the value, horizon and upside.
    for metric, lookup in (("price target", "price_target"), ("rating", "current_rating")):
        question = f"What is the {metric} on ZZRL?"
        desk.route("report_question", RAIL, metric=metric, time_intent="current")
        from_reports = await desk.ask(question)
        desk.route("coverage_fact", RAIL, lookup=lookup, metric=metric, time_intent="current")
        from_list = await desk.ask(question)
        assert (from_reports.shown.path, from_list.shown.path) == ("A", "F")
        said = [one.text for one in from_reports.sentences[:3]]
        assert said == [one.text for one in from_list.sentences[:3]] and "upside" in said[2]
    # A question on the risks to the target does not ask for the target.
    desk.route("report_question", RAIL, metric="risks to the price target", time_intent="current")
    desk.write(FUEL)
    result = await desk.ask("What are the risks to the target on ZZRL?")
    assert "38.00" not in result.text


async def test_why_a_rating_that_no_report_explains(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: The reason for a rating that the reports do not have."""
    question = "What is our rating on ZZRL and why?"
    name = "Sample Rail Co. (ZZRL)"
    no_reason = texts.text("reply.no_reason", company=name)
    desk.route("report_question", RAIL, metric="rating", time_intent="current")
    # A question on the rating finds the first-page tables by their row "Rating", so the passage
    # on the volumes is not among the ten of the writer: the claim cites the one on the tariffs.
    tariffs = claim("Base tariffs rose 3.5%.", "RPT000123_v1_0005")
    desk.write(tariffs)
    # The newest report has the rating in force: its reasons are the reasons.
    result = await desk.ask(question)
    assert no_reason not in [block.text for block in result.shown.blocks]
    sent = json.loads(desk.called("writer")[0])
    assert sent["question"] == templates.view_question(name)
    assert sent["facts"] == [] and result.sentences[-1].text == tariffs["text"]
    # The list has another rating now, and no passage names it.
    codes = {str(one["name"]): one["code"] for one in SCALE}

    await desk.change(
        "coverage.jsonl",
        lambda rows: [
            row | ({"rating_code": codes[rating(3)]} if row["company_key"] == RAIL else {})
            for row in rows
        ],
    )
    result = await desk.ask(question)
    shown = [block.text for block in result.shown.blocks]
    assert rating(3) in shown[0]
    stated = shown[shown.index(no_reason) + 1]
    assert stated.startswith("The report of") and f"the rating {rating(1)}" in stated
    assert sum("states the rating" in text for text in shown) == 1
    # The question on the target is not one on the rating.
    desk.route("report_question", RAIL, metric="price target", time_intent="current")
    result = await desk.ask("What is the target on ZZRL and what drives it?")
    assert no_reason not in [block.text for block in result.shown.blocks]
    # A value that code gave, again and in other words: no notice says that something is missing.
    (horizon,) = [f for f in result.shown.facts if f.type == "horizon" and f.as_of > "2025-09-25"]
    desk.write(claim(f"Its horizon is [[fact:{horizon.fact_id}]].", fact_ids=[horizon.fact_id]))

    async def support(sentence: str, passages: list[str]) -> float:
        return 0.0

    monkeypatch.setattr(desk.fakes, "support", support)
    result = await desk.ask("What is the target on ZZRL and what drives it?")
    assert result.failed() == ["support"] and "sentence_removed" not in result.notices
    # With a cause that nothing supports, the notice stays.
    invented = f"Its horizon is [[fact:{horizon.fact_id}]] because of a takeover."
    desk.write(claim(invented, fact_ids=[horizon.fact_id]))
    result = await desk.ask("What is the target on ZZRL and what drives it?")
    assert "sentence_removed" in result.notices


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


async def test_a_role_without_equity_gets_no_coverage_fact(desk: Desk) -> None:
    await desk.change(
        "entitlements.jsonl",
        lambda rows: [row | {"research_areas": ["economics"]} for row in rows],
    )
    desk.route("coverage_fact", RAIL, lookup="current_rating")
    result = await desk.ask("what is our rating on ZZRL?")
    assert result.decline[0] == "no_evidence" and not result.shown.facts


# --- Estimates, model scores and definitions ---------------------------------------------

EPS_2026 = "What is the EPS estimate for Sample Rail Co. for 2026?"
SCORE = "What is the model score of Sample Rail Co.?"
# Asked with no `route`: the router gives the canned reply of fixtures/models/router.jsonl.
ON_THE_FAKES = {
    EPS_2026: "is $2.45, as of 26 Sep 2025",
    "What is the EPS estimate for Sample Rail Co. for FY2026?": "is $2.45, as of 26 Sep 2025",
    "What is the EPS estimate for Sample Rail Co. for FY2025?": "is $2.10, as of 26 Sep 2025",
    "What is the EPS estimate for Sample Rail Holdings Co. for FY2026?": "is $1.10, as of 19 Sep",
    SCORE: "is 0.62, as of 26 Sep 2025",
    "What is the model score of Sample Rail Holdings Co.?": "is -0.20, as of 26 Sep 2025",
    "What does upside mean?": "The gap between the price target and the share price",
}


def source_labels(result: Any, block: Any) -> list[str | None]:
    return [result.shown.sources[no - 1].label for no in block.citations]


async def test_an_estimate_and_the_value_before(desk: Desk) -> None:
    result = await desk.ask(EPS_2026)
    now, before = result.sentences
    assert (
        now.text == "The EPS estimate for Sample Rail Co. for FY2026 is $2.45, as of 26 Sep 2025."
    )
    assert before.text == "The estimate before was $2.30, as of 7 Aug 2025."
    assert result.shown.path == "F" and not desk.called("writer")
    facts = [(f.type, f.metric, f.period, f.value, f.unit) for f in result.shown.facts]
    assert facts == [
        ("estimate", "EPS", "FY2026", 2.45, "per_share"),
        ("previous_estimate", "EPS", "FY2026", 2.3, "per_share"),
    ]
    # The source is the report of the row, under the name and the date of the list.
    assert source_labels(result, now) == ["Estimates list, as of 26 Sep 2025"]
    assert result.cited == {"RPT000124"}


async def test_the_rows_of_an_estimate_question(desk: Desk) -> None:
    """Every row of the company with no metric and no year, and the metric with the case ignored."""
    desk.route("coverage_fact", RAIL, lookup="estimate")
    result = await desk.ask("What are our estimates for ZZRL?")
    assert [f.label for f in result.shown.facts if f.type == "estimate"] == [
        "$2.10",
        "$2.45",
        "$1,240 million",
    ]
    assert "The Revenue estimate for Sample Rail Co. for FY2026 is $1,240 million" in result.text
    assert result.cited == {"RPT000124", None}  # the row of the revenue names no report
    desk.route("coverage_fact", RAIL, lookup="estimate", metric="revenue")
    assert len((await desk.ask("What is the revenue estimate for ZZRL?")).sentences) == 1
    # A value before that the row gives no date stands with no date.
    await desk.change(
        "estimates.jsonl",
        lambda rows: [row | {"previous_value": 1200, "source_document_id": None} for row in rows],
    )
    result = await desk.ask("What is the revenue estimate for ZZRL?")
    assert result.sentences[1].text == "The estimate before was $1,200 million."
    assert source_labels(result, result.sentences[1]) == ["Estimates list, as of 26 Sep 2025"]


async def test_no_estimate_for_the_company(desk: Desk) -> None:
    """A report may state the estimate, so the turn goes to the reports."""

    async def in_the_reports(question: str) -> bool:
        desk.queries.clear()
        result = await desk.ask(question)
        return result.shown.path == "A" and bool(desk.queries) and not result.shown.facts

    desk.route("coverage_fact", PIPELINES, lookup="estimate")
    assert await in_the_reports("What is the EPS estimate for ZZPL?")
    # Nor for a metric or a year that the list does not hold for the company.
    desk.route("coverage_fact", RAIL, lookup="estimate", metric="EBITDA")
    assert await in_the_reports("What is our 2026 EBITDA estimate for ZZRL?")
    period = {"from": "2028-01-01", "to": "2028-12-31", "label": "FY2028"}
    desk.route("coverage_fact", RAIL, lookup="estimate", metric="EPS", period=period)
    assert await in_the_reports("What is the EPS estimate for ZZRL for FY2028?")
    # Nor for a company that no list has. A metric or a year in capitals is not a company.
    desk.route("coverage_fact", lookup="estimate", metric="EPS")
    assert await in_the_reports("What is the EPS estimate for Other Co. for FY2026?")
    assert (await desk.ask("What is the EPS estimate for FY2026?")).decline[0] == (
        "needs_clarification"
    )
    # Beside a company that has one, the answer says which company has none.
    desk.route("coverage_fact", RAIL, PIPELINES, lookup="estimate", metric="EPS")
    result = await desk.ask("What are the EPS estimates for ZZRL and ZZPL?")
    assert "is $2.45" in result.text
    assert result.sentences[-1].text == (
        "The estimates list holds no such estimate for Sample Pipelines Co. (ZZPL)."
    )
    # A store with no estimates list.
    await desk.change("estimates.jsonl", lambda rows: [])
    desk.route("coverage_fact", RAIL, lookup="estimate", metric="EPS")
    assert await in_the_reports(EPS_2026)


async def test_an_estimate_of_a_restricted_company(desk: Desk) -> None:
    for lookup, value in (("estimate", "3.00"), ("model_score", "0.55")):
        desk.route("coverage_fact", BANK, lookup=lookup)
        result = await desk.ask(f"What is the {lookup.replace('_', ' ')} of Sample Bank Co.?")
        assert result.decline[0] == "restricted"
        assert not result.shown.facts and not result.shown.blocks and not result.shown.sources
        assert value not in json.dumps([data for _, data in result.events])


async def test_a_rating_and_a_model_score(desk: Desk) -> None:
    result = await desk.ask(SCORE)
    current, score, factors, changes = result.sentences
    assert rating(1) in current.text and "$38.00" in current.text and "26 Sep 2025" in current.text
    assert source_labels(result, current) == ["Coverage list, as of 26 Sep 2025"] * 2
    assert score.text == "The model score of Sample Rail Co. (ZZRL) is 0.62, as of 26 Sep 2025."
    assert factors.text == (
        "By factor: Value 0.40, Growth 0.55, Momentum 0.80, Low volatility 0.30, Size 0.65, "
        "Quality 0.70."
    )
    assert changes.text == "The change of the score is +0.05 over 1 month and +0.10 over 3 months."
    for block in (score, factors, changes):
        assert source_labels(result, block) == ["Model scores list, as of 26 Sep 2025"]
    assert len(result.shown.sources) == 3  # the rating, the target, and one row of the scores
    types = [fact.type for fact in result.shown.facts]
    assert (
        types
        == ["rating", "price_target", "model_score", *["model_factor"] * 6] + ["model_change"] * 2
    )
    assert not desk.called("writer") and not desk.called("support")
    # No sentence holds both values, and none says how they stand to each other.
    for block in result.sentences:
        assert not ("score" in block.text and re.search("rating|target", block.text))
    verdict = r"\b(agree|differ|consistent|in line|contrast|but|while|however|although|whereas)"
    assert not re.search(verdict, result.text, re.IGNORECASE)


async def test_a_company_with_no_model_score(desk: Desk) -> None:
    await desk.change(
        "model_scores.jsonl", lambda rows: [row for row in rows if row["company_key"] != RAIL]
    )
    current, none = (await desk.ask(SCORE)).sentences
    assert rating(1) in current.text and "$38.00" in current.text
    assert none.text == "The model scores list has no score for Sample Rail Co. (ZZRL)."
    # A row with no factor and no change gives the score alone.
    bare: dict[str, Any] = {"change_1m": None, "change_3m": None, "factors": []}
    await desk.change("model_scores.jsonl", lambda rows: [row | bare for row in rows])
    desk.route("coverage_fact", HOLDINGS, lookup="model_score")
    result = await desk.ask("What is the model score of ZZRH?")
    assert [block.text for block in result.sentences[1:]] == [
        "The model score of Sample Rail Holdings Co. (ZZRH) is -0.20, as of 26 Sep 2025."
    ]


async def test_an_estimate_or_a_model_score_with_no_company_or_no_access(desk: Desk) -> None:
    for lookup in ("estimate", "model_score"):
        desk.route("coverage_fact", lookup=lookup)
        result = await desk.ask(f"What is the {lookup.replace('_', ' ')}?")
        assert result.decline[0] == "needs_clarification"
    await desk.change(
        "entitlements.jsonl",
        lambda rows: [row | {"research_areas": ["economics"]} for row in rows],
    )
    for question in (EPS_2026, SCORE):
        result = await desk.ask(question)
        assert result.decline[0] == "no_evidence" and not result.shown.facts


async def test_a_term_of_the_glossary(desk: Desk) -> None:
    result = await desk.ask("What does upside mean?")
    stored = (
        "The gap between the price target and the share price, as a percentage of the share price."
    )
    (block,) = result.shown.blocks
    assert block.text == stored and result.shown.path == "G"
    assert source_labels(result, block) == ["Glossary, as of 1 Sep 2025"]
    (fact,) = result.shown.facts
    assert (fact.type, fact.value, fact.label, fact.as_of) == (
        "definition",
        "Upside",
        stored,
        "2025-09-01",
    )
    assert fact.source.kind == "glossary"
    assert not desk.called("writer") and not desk.queries


async def test_a_glossary_term_inside_a_longer_one(desk: Desk) -> None:
    desk.route("definition")
    # "price target" stands inside an alias of the entry on the upside: it does not count.
    result = await desk.ask("What does upside to the price target mean?")
    assert [fact.value for fact in result.shown.facts] == ["Upside"]
    # Each entry in the order of the file, by an alias and whatever the letter case.
    result = await desk.ask("What are the TIME HORIZON and the target price?")
    assert [fact.value for fact in result.shown.facts] == ["Price target", "Horizon"]
    target, horizon = result.sentences
    assert target.text.startswith("Price target: ") and horizon.text.startswith("Horizon: ")
    assert not desk.called("writer")


async def test_a_term_that_the_glossary_lacks(desk: Desk) -> None:
    desk.route("definition")
    result = await desk.ask("What does carloads mean?")
    assert result.shown.path == "A" and desk.queries
    assert not any(fact.type == "definition" for fact in result.shown.facts)
    # A word that only holds a term is not that term.
    assert (await desk.ask("What do upsides mean?")).shown.path == "A"
    # Another type of question asks no glossary, whatever its words.
    desk.route("report_question", RAIL)
    assert (await desk.ask("What is the upside case for ZZRL?")).shown.path == "A"


@pytest.mark.parametrize("question", ON_THE_FAKES)
async def test_the_questions_of_the_brief_are_answered_on_the_fakes(
    desk: Desk, question: str
) -> None:
    result = await desk.ask(question)
    assert ON_THE_FAKES[question] in result.text
    # The canned reply is for the question of the turn, and not for one of an earlier turn.
    after = await desk.ask("What does the report say on carloads?", history=[result.shown])
    assert after.shown.path == "A"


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


async def test_a_report_over_the_cap(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "report_question_max_tokens", 500)
    desk.write(FUEL)
    result = await desk.ask("Fuel costs fell and staff costs rose", report="RPT000123")
    (query,) = desk.queries
    assert next(c.value for c in query.filter if c.field == "document_id") == "RPT000123"
    assert result.text == "Fuel costs fell 4%."
    result = await desk.ask("xa xb xc", report="RPT000123")
    assert result.decline[1] == texts.text("decline.no_evidence_report")


async def test_the_size_of_a_report_counts_the_column_names(desk: Desk) -> None:
    """A table takes more tokens in the prompt than the loader counted in the report."""
    table = " | 1Q24 | 2Q24 | 3Q24 | 4Q24\nIndex return | 1.4% | 2.5% | 3.1% | 14.6%"
    file = json.loads(await desk.ports.files.get("passages", "RPT000123/v1.json"))
    entry = PassageEntry.model_validate(file["passages"][0] | {"tokens": 400})
    entry.index_doc.answer_text = "Fuel costs fell 4%."
    assert pipeline._size([entry]) == 450
    entry.index_doc.answer_text = table
    assert pipeline._size([entry]) > 550


async def test_the_wider_headings_in_the_prompt_on_one_report(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last heading alone does not say which company a part of a sector report is on."""
    file = json.loads(await desk.ports.files.get("passages", "RPT000123/v1.json"))
    for entry in file["passages"]:
        doc = entry["index_doc"]
        path = "Company profiles > Sample Rail > Risks"
        doc["text"] = f"{doc['title']} | {doc['report_date']} | {doc['doc_kind']} | {path} | page 1"
    await desk.change_passages("RPT000123", passages=file["passages"])
    desk.route()
    desk.write()
    await desk.ask("What are the risks?", report="RPT000123")
    first = json.loads(desk.called("writer")[0])["passages"]
    assert {p["section"] for p in first} == {"Company profiles > Sample Rail > Risks"}

    # Scenario: A part under a wider heading on risks. The support check gets the same headings.
    judged: list[str] = []

    async def support(sentence: str, passages: list[str]) -> float:
        judged.extend(passages)
        return 1.0

    monkeypatch.setattr(desk.fakes, "support", support)
    desk.write(FUEL)
    await desk.ask("What are the risks?", report="RPT000123")
    assert 'section "Company profiles > Sample Rail > Risks"]' in judged[0]


async def test_a_stored_summary(desk: Desk) -> None:
    result = await desk.ask(report="RPT000123", action="summary_short")
    assert result.shown.path == "D" and not desk.fakes.calls
    assert len(result.sentences) == 5
    assert all(block.citations == [1] for block in result.sentences)
    assert result.shown.sources[0].page_from == 1


async def test_the_source_of_a_stored_summary(desk: Desk) -> None:
    """Scenario: The source of a stored summary."""
    file = json.loads(await desk.ports.files.get("passages", "RPT000123/v1.json"))
    for entry in file["passages"]:
        if entry["index_doc"]["content_type"] == "doc_summary":
            entry["index_doc"]["number_source"] = False
    await desk.change_passages("RPT000123", passages=file["passages"])
    summary = await desk.ask(report="RPT000123", action="summary_short")
    assert [source.whole_report for source in summary.shown.sources] == [True]
    desk.write(FUEL)
    answer = await desk.ask("Fuel costs fell and staff costs rose", report="RPT000123")
    assert [source.whole_report for source in answer.shown.sources] == [False]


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


# --- A report named by its place ------------------------------------------------------------


@pytest.mark.parametrize(
    ("question", "reports"),
    [
        ("What does the newest report on ZZRL say?", ["RPT000124"]),
        ("What does the most recent ZZRL traffic note say?", ["RPT000124"]),
        ("What does the last report on ZZRL say?", ["RPT000124"]),
        ("What does the new report on ZZRL say?", ["RPT000124"]),
        ("What did the previous report on ZZRL say?", ["RPT000123"]),
        ("What did the initiation report on ZZRL say?", ["RPT000125"]),
        ("What has changed on ZZRL since the initiation?", ["RPT000125", "RPT000124"]),
        ("What has changed since the previous ZZRL report?", ["RPT000123", "RPT000124"]),
        ("Compare the initiation of ZZRL with its latest report.", ["RPT000125", "RPT000124"]),
        ("Compare the previous and the latest report on ZZRL.", ["RPT000123", "RPT000124"]),
        ("Compare the latest and the previous report on ZZRL.", ["RPT000123", "RPT000124"]),
        ("Compare the previous ZZRL report to the newest one.", ["RPT000123", "RPT000124"]),
        ("Compare the last two reports on ZZRL.", ["RPT000123", "RPT000124"]),
        ("What do the latest reports on ZZRL say?", []),
        ("What do the new volumes in the August report on ZZRL show?", []),
        ("What did last year's report on ZZRL say?", []),
        ("What is the latest volume in the August report on ZZRL?", []),
        ("What drives the volumes of ZZRL?", []),
    ],
)
async def test_the_report_that_a_question_names_by_its_place(
    desk: Desk, question: str, reports: list[str]
) -> None:
    await _initiation(desk, "RPT000125")
    desk.route("report_question", RAIL)
    desk.write()
    result = await desk.ask(question)
    if not reports:
        assert desk.queries  # as a question that names no report
        return
    sent = [passage["document_id"] for passage in result.outcome.passages]
    assert list(dict.fromkeys(sent)) == reports and not desk.queries
    assert result.shown.path == "A" and result.shown.source_line
    assert result.shown.source_line.startswith("Read one" if len(reports) == 1 else "Read 2")


async def _initiation(desk: Desk, document_id: str, **values: str) -> None:
    values = values or {"title": "ZZRL: Initiation"}
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [row | (values if row["document_id"] == document_id else {}) for row in rows],
    )


async def test_an_initiation_by_its_type(desk: Desk) -> None:
    """Scenario: The report type says that a report is the initiation."""
    await _initiation(desk, "RPT000125", report_reason="Initiating Coverage")
    desk.route("report_question", RAIL)
    desk.write()
    result = await desk.ask("What did the initiation report on ZZRL say?")
    assert {passage["document_id"] for passage in result.outcome.passages} == {"RPT000125"}


async def test_a_summary_of_the_newest_report(desk: Desk) -> None:
    """Scenario: A summary of the newest report."""
    desk.route("summary_stored", RAIL)
    desk.write()
    result = await desk.ask("Summarise the newest report on ZZRL for the morning meeting.")
    assert result.shown.path in ("D", "E")
    assert {passage["document_id"] for passage in result.outcome.passages} == {"RPT000124"}
    assert (await desk.ask("Summarise the report on ZZRL.")).decline[0] == "needs_clarification"
    # Two companies have two newest reports.
    desk.route("summary_stored", RAIL, PIPELINES)
    result = await desk.ask("Summarise the newest report on ZZRL and ZZPL.")
    assert result.decline[0] == "needs_clarification"


@pytest.mark.parametrize("case", ["as loaded", "published at one time", "names a restricted one"])
async def test_the_question_of_the_brief(desk: Desk, case: str) -> None:
    """Scenario: The question of the brief. The answer is on the report that its item links to."""

    def changed(row: dict[str, Any]) -> dict[str, Any]:
        if row["document_id"] == "RPT000123" and case == "published at one time":
            return row | {"published_at": "2025-09-26T10:00:00Z"}
        if row["document_id"] == "RPT000124":
            row = row | {"published_at": "2025-09-26T10:00:00Z"}
            if case == "names a restricted one":
                row["named_company_keys"] = [*row["named_company_keys"], BANK]
        return row

    await desk.change("catalog/documents.jsonl", lambda rows: [changed(row) for row in rows])
    items = (await brief.brief(current_snapshot(), desk.user)).items
    item = next(one for one in items if (one.kind, one.company_key) == ("new_report", RAIL))
    assert item.document_id == ("RPT000124" if case == "as loaded" else "RPT000123")
    desk.route("summary_stored", RAIL)
    desk.write()
    result = await desk.ask(item.question)
    assert result.shown.status == "answered" and result.shown.path in ("D", "E")
    assert result.cited == {item.document_id}


async def test_a_summary_of_the_newest_report_when_none_opens(desk: Desk) -> None:
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [
            row | {"named_company_keys": [BANK]} if RAIL in row["company_keys"] else row
            for row in rows
        ],
    )
    desk.route("summary_stored", RAIL)
    result = await desk.ask("Summarise the new report on ZZRL.")
    assert result.decline == ("restricted", texts.text("decline.restricted_report"))


async def test_a_change_between_two_reports(desk: Desk) -> None:
    """Scenario: A change between two reports. The router may also take it for a plan."""
    await _initiation(desk, "RPT000125")
    desk.write()
    for type_ in ("report_question", "multi_step"):
        desk.route(type_, RAIL)
        question = "What changed in the view on ZZRL between the initiation and the newest report?"
        result = await desk.ask(question)
        assert result.shown.source_line == ("Read 2 reports, published 7 Aug 2025 and 26 Sep 2025.")
        prompt = json.loads(desk.called("writer")[0])
        assert prompt["question"] == templates.views_question(question)
        assert not desk.called("planner") and not desk.queries
    # A question on something else than the view goes to the writer as it is.
    desk.route("report_question", RAIL)
    await desk.ask("How did volumes change between the previous and the newest report on ZZRL?")
    assert "Say first" not in json.loads(desk.called("writer")[0])["question"]


async def test_a_named_report_that_does_not_hold_the_answer(desk: Desk) -> None:
    """Scenario: The named report does not hold the answer."""
    desk.route("report_question", RAIL)
    desk.write()
    result = await desk.ask("What are the main risks in the newest report on ZZRL?")
    assert result.decline == ("no_evidence", texts.text("decline.no_evidence_named"))
    assert result.shown.decline and result.shown.decline.offer is None


async def test_two_long_reports_are_searched(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "report_question_max_tokens", 500)
    desk.route("report_question", RAIL)
    desk.write()
    await desk.ask("How did volumes change between the previous and the latest report on ZZRL?")
    asked = [str(query.filter) for query in desk.queries]
    assert len(asked) == 2 and "RPT000123" in asked[0] and "RPT000124" in asked[1]


async def test_a_place_that_no_loaded_report_has(desk: Desk) -> None:
    """No report on the company is an initiation: the question runs as one that names none."""
    desk.route("report_question", RAIL)
    desk.write()
    await desk.ask("What has changed on ZZRL since the initiation?")
    assert desk.queries


# --- A report named by its title -----------------------------------------------------------


@pytest.mark.parametrize(
    ("ref", "question", "report"),
    [
        ("Rail Monitor", "In the Rail Monitor report, what drives volumes?", "RPT000124"),
        ("newest Rail Monitor", "What drives volumes in the newest Rail Monitor?", "RPT000124"),
        ("Rail Monitor of 25 Sep 2025", "In the Rail Monitor of 25 Sep 2025, why?", "RPT000123"),
        # The router may leave the date out: then nothing says which one is meant.
        ("Rail Monitor", "In the Rail Monitor of 25 Sep 2025, what drives volumes?", None),
        ("Rail Monitor of May 2024", "In the Rail Monitor of May 2024, what drives it?", None),
        ("Rail Monitor", "How did volumes change across the Rail Monitor reports?", None),
        ("ZZRL report", "What does the ZZRL report say?", None),
        ("the report", "What does the report say?", None),
        (None, "What drives the volumes of ZZRL?", None),
    ],
)
async def test_the_edition_of_a_report_that_a_question_names(
    desk: Desk, ref: str | None, question: str, report: str | None
) -> None:
    """Scenario: Two editions of a report."""
    await _two_editions(desk)
    desk.route("report_question", RAIL, document_ref=ref)
    desk.write()
    result = await desk.ask(question)
    sent = {passage["document_id"] for passage in result.outcome.passages}
    if report:
        assert sent == {report} and not desk.queries
        assert str(result.shown.source_line).startswith("Read one report")
    else:
        assert desk.queries  # as a question that names no report


async def _two_editions(desk: Desk) -> None:
    title = {"title": "Sample Publisher: Rail Monitor"}
    editions = ("RPT000123", "RPT000124")
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [row | title if row["document_id"] in editions else row for row in rows],
    )


async def test_a_value_of_a_named_report_is_not_that_of_the_coverage_list(desk: Desk) -> None:
    """Scenario: The target that a named report states."""
    await _two_editions(desk)
    desk.route("coverage_fact", RAIL, lookup="price_target", document_ref="Rail Monitor")
    desk.write()
    result = await desk.ask("In the Rail Monitor report, what is the price target on ZZRL?")
    assert result.shown.path == "A" and not result.shown.facts
    assert {passage["document_id"] for passage in result.outcome.passages} == {"RPT000124"}


# --- Reports that a question compares -------------------------------------------------------


async def _titles(desk: Desk, **titles: str) -> None:
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [
            row | {"title": titles.get(row["document_id"], row["title"])} for row in rows
        ],
    )


@pytest.mark.parametrize(
    ("question", "written", "sent"),
    [
        ('Compare the reports "Sample: Fuel" and "Sample: Rail Volumes".', None, {"123", "124"}),
        ("How do sample: fuel and Sample: Rail Volumes differ on costs?", None, {"123", "124"}),
        # The router may correct a title.
        ("Compare Sample: Fuel with Sample: Rail Volumes", "Compare the two", {"123", "124"}),
        # "Sample: Rail" stands only inside a longer title.
        ("What does Sample: Rail Volumes say?", None, None),
        ("Compare Sample: Rail, Sample: Fuel", None, {"125", "124"}),
    ],
)
async def test_reports_compared_by_their_titles(
    desk: Desk, question: str, written: str | None, sent: set[str] | None
) -> None:
    """Scenario: Two reports named by their titles."""
    await _titles(
        desk,
        RPT000123="Sample: Rail Volumes",
        RPT000124="Sample: Fuel",
        RPT000125="Sample: Rail",
    )
    desk.route("multi_step", **({"standalone_question": written} if written else {}))
    desk.reply("planner", {"steps": [step(1, companies=[])]})
    desk.write()
    result = await desk.ask(question)
    if sent is None:
        assert desk.called("planner")
        return
    assert {p["document_id"][-3:] for p in result.outcome.passages} == sent
    assert result.shown.path == "A" and not desk.called("planner") and not desk.queries


async def test_what_the_writer_is_asked_on_compared_reports(desk: Desk) -> None:
    await _titles(desk, RPT000123="Sample: Rail Volumes", RPT000124="Sample: Fuel")
    desk.route("multi_step")
    desk.write()
    result = await desk.ask("Compare the reports Sample: Fuel and Sample: Rail Volumes")
    asked = json.loads(desk.called("writer")[0])["question"]
    assert asked == templates.compare_question()
    # Code gives the values of each box: no passage may hold the rating in words.
    assert sum("states the rating" in block.text for block in result.sentences) == 2
    question = "Compare Sample: Fuel and Sample: Rail Volumes on the main costs"
    result = await desk.ask(question)
    asked = json.loads(desk.called("writer")[0])["question"]
    assert asked == templates.compare_on_topic("costs") and not result.sentences


async def test_one_of_the_compared_reports_gives_nothing(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: One of the compared reports gives nothing. Also when they are too long together."""
    await _titles(desk, RPT000123="Sample: Rail Volumes", RPT000124="Sample: Fuel")
    question = "Compare Sample: Fuel and Sample: Rail Volumes"
    both = {"RPT000123", "RPT000124"}
    desk.route("multi_step")
    desk.write()
    result = await desk.ask(question)
    assert {p["document_id"] for p in result.outcome.passages} == both
    # Code has given both boxes, and the writer gave nothing more on either report.
    silent = [texts.text("reply.nothing_in_report", day=f"{day} Sep 2025") for day in (25, 26)]
    assert len(result.sentences) == 2 and [b.text for b in result.shown.blocks[2:]] == silent

    monkeypatch.setattr(settings, "report_question_max_tokens", 500)
    result = await desk.ask(question)
    assert len(desk.called("writer")) == 2 and not desk.queries
    assert {p["document_id"] for p in result.outcome.passages} == both
    await desk.ask(f"{question} on fuel costs")  # a search in each, with its own title only
    assert [query.text for query in desk.queries] == [
        "Sample: Rail Volumes: fuel costs",
        "Sample: Fuel: fuel costs",
    ]


async def _write_on_each(desk: Desk, first: list[Any], second: list[Any]) -> None:
    """What the writer gives on each of two reports. The first one is the older one."""
    await _titles(desk, RPT000123="Sample: Rail Volumes", RPT000124="Sample: Fuel")
    desk.route("multi_step")
    desk.fakes.canned["writer"] = [
        {"match": '"report_date": "2025-09-25', "reply": first},
        {"match": '"report_date": "2025-09-26', "reply": second},
    ]


@pytest.mark.parametrize("topic", ["", " on costs"])
@pytest.mark.parametrize("before", [[], [FUEL]])
async def test_one_of_the_compared_reports_is_cut_short(
    desk: Desk, topic: str, before: list[Any]
) -> None:
    """Two removed sentences end the part of their report, and the next report is still read."""
    await _write_on_each(desk, [*before, WRONG, WRONG, FUEL], [GRAIN])
    result = await desk.ask(f"Compare Sample: Fuel and Sample: Rail Volumes{topic}")
    boxes = 0 if topic else 2  # code gives the box of each report when there is no topic
    silent = [texts.text("reply.nothing_in_report", day="25 Sep 2025")]
    assert [block.text for block in result.shown.blocks[boxes:]] == [
        *(one["text"] for one in before),
        texts.text("notice.sentence_removed"),
        texts.text("reply.report_stopped", day="25 Sep 2025"),
        GRAIN["text"],
        *([] if before else silent),
    ]
    assert result.shown.status == "answered" and len(desk.called("writer")) == 2


async def test_no_compared_report_has_a_sentence_that_passes(desk: Desk) -> None:
    """The reports may hold it, so the decline does not say that they do not."""
    await _write_on_each(desk, [WRONG], [WRONG, WRONG])
    result = await desk.ask("Compare Sample: Fuel and Sample: Rail Volumes on costs")
    assert result.decline == ("no_evidence", texts.text("decline.nothing_passed"))
    assert len(desk.called("writer")) == 2


@pytest.mark.parametrize(
    ("text", "check", "decline"),
    [
        ("Rates matter for Sample Bank Co. too.", "restricted", "restricted_content"),
        ("We recommend the shares.", "own_view", "nothing_passed"),
    ],
)
async def test_a_stop_that_ends_the_whole_comparison(
    desk: Desk, text: str, check: str, decline: str
) -> None:
    """Checks 6 and 7 end the turn, also when a sentence was released. No other report is read."""
    await _write_on_each(desk, [claim(text, VOLUMES)], [GRAIN])
    question = "Compare Sample: Fuel and Sample: Rail Volumes"
    result = await desk.ask(question)
    assert check in result.failed() and result.shown.status == "answered"
    assert result.notices == ["answer_stopped"] and len(result.sentences) == 2  # the two boxes
    assert len(desk.called("writer")) == 1

    result = await desk.ask(f"{question} on costs")
    assert result.decline[1] == texts.text(f"decline.{decline}")
    assert not result.sentences and len(desk.called("writer")) == 1


async def test_a_compared_report_is_not_told_what_the_other_one_said(desk: Desk) -> None:
    """Two reports may name one risk, and the writer leaves out what is already said."""
    await _titles(desk, RPT000123="Sample: Rail Volumes", RPT000124="Sample: Fuel")
    desk.route("multi_step")
    desk.write(FUEL)
    result = await desk.ask("Compare Sample: Fuel and Sample: Rail Volumes")
    boxes = [block.text for block in result.sentences[:2]]
    assert [b.text for b in result.sentences[2:]] == [FUEL["text"]]
    for prompt in desk.called("writer"):
        assert json.loads(prompt)["already_said"] == boxes


async def test_a_compared_title_of_several_companies(desk: Desk) -> None:
    """No company of the question decides: one report less would be another comparison."""
    await _titles(desk, RPT000123="Sample: First", RPT000201="Sample: First", RPT000124="Sample: B")
    desk.route("report_question")
    desk.write()
    await desk.ask("Compare Sample: First and Sample: B")
    assert desk.queries


async def test_a_compared_report_on_a_restricted_company(desk: Desk) -> None:
    await _titles(desk, RPT000123="Sample: First", RPT000201="Sample: Second")
    row = {"company_key": PIPELINES, "effective_from": "2025-01-01T00:00:00Z"}
    await desk.change(RESTRICTED, lambda rows: [*rows, {**rows[0], **row, "effective_to": None}])
    desk.route("report_question")
    result = await desk.ask("Compare Sample: First and Sample: Second")
    assert result.decline == ("restricted", texts.text("decline.restricted_report"))
    assert not desk.called("writer")


@pytest.mark.parametrize("type_", ["coverage_fact", "report_question", "multi_step"])
async def test_the_analysts_on_one_company(desk: Desk, type_: str) -> None:
    """Scenario: The analysts on one company. The newest report of each author counts."""
    await _publisher(desk, "RPT000123")
    offering = {"doc_kind": "Offering document", "author_ids": ["pub_02"]}
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [
            row | (offering if row["document_id"] == "RPT000125" else {}) for row in rows
        ],
    )
    lookup = "current_rating" if type_ == "coverage_fact" else None
    desk.route(type_, RAIL, lookup=lookup)
    desk.write()
    result = await desk.ask("How do the ratings on ZZRL differ across the analysts?")
    assert result.shown.path == "A" and not desk.queries
    sent = {passage["document_id"] for passage in result.outcome.passages}
    assert sent == {"RPT000123", "RPT000124"}


async def test_the_analysts_on_a_company_that_no_list_has(desk: Desk) -> None:
    """Scenario: The analysts on a company that no list has."""
    values = {"lookup": "count_by_rating", "list_owner": "firm", "sectors": ["Railways"]}
    desk.route("coverage_fact", **values)
    desk.write()
    result = await desk.ask("How do the ratings on Samplon differ across the analysts?")
    assert result.shown.path == "A" and not result.shown.facts
    # With no such name it stays a question on the list.
    result = await desk.ask("How do the ratings on Railways differ across the analysts?")
    assert result.shown.path == "F" and result.sentences


# --- A publisher that the question names -----------------------------------------------------


async def _publisher(desk: Desk, *reports: str, name: str = "Sample Publisher") -> None:
    """These reports are of an outside publisher, which covers no company."""
    row = {"analyst_key": "pub_01", "name": name}
    await desk.change("analysts.jsonl", lambda rows: [*rows, row])
    author = {"author_ids": ["pub_01"]}
    await desk.change(
        "catalog/documents.jsonl",
        lambda rows: [row | author if row["document_id"] in reports else row for row in rows],
    )


@pytest.mark.parametrize(
    ("question", "sent"),
    [
        ("What fair value does Sample Publisher give for ZZRL?", {"RPT000123"}),
        ("what is sample publisher's price target on ZZRL?", {"RPT000123"}),
        # The newest report on the company is of another author.
        ("What target does the latest Sample Publisher report on ZZRL give?", {"RPT000123"}),
        ("What target did Sample Publisher give for ZZRL in 2025?", {"RPT000125", "RPT000123"}),
        ("How has the target of Sample Publisher on ZZRL changed?", {"RPT000125", "RPT000123"}),
    ],
)
@pytest.mark.parametrize("type_", ["coverage_fact", "report_question"])
async def test_the_value_that_a_publisher_gives(
    desk: Desk, type_: str, question: str, sent: set[str]
) -> None:
    """Scenario: The target of an outside publisher."""
    await _publisher(desk, "RPT000123", "RPT000125")
    lookup = "price_target" if type_ == "coverage_fact" else None
    values = {"lookup": lookup, "metric": "price target", "time_intent": "current"}
    desk.route(type_, RAIL, **values)
    desk.write()
    result = await desk.ask(question)
    assert result.shown.path == "A" and not result.shown.facts and not desk.queries
    assert {passage["document_id"] for passage in result.outcome.passages} == sent


async def test_a_report_of_a_publisher_on_a_sector(desk: Desk) -> None:
    """It is on no company, and names some of them. One on the company alone comes before it."""
    await _publisher(desk, "RPT000123", "RPT000124")
    sector = {
        "company_keys": [],
        "title": "Sample Publisher: Transport",
        "named_company_keys": [RAIL],
    }
    values = {"lookup": "price_target", "metric": "price target", "time_intent": "current"}
    desk.route("coverage_fact", RAIL, **values)
    desk.write()
    for changed, sent in (("RPT000124", "RPT000123"), ("RPT000123", "RPT000124")):
        await desk.change(
            "catalog/documents.jsonl",
            lambda rows, changed=changed: [
                row | sector if row["document_id"] == changed else row for row in rows
            ],
        )
        result = await desk.ask("What target does Sample Publisher give for ZZRL?")
        assert {passage["document_id"] for passage in result.outcome.passages} == {sent}


async def test_our_target_beside_that_of_a_publisher(desk: Desk) -> None:
    await _publisher(desk, "RPT000123")
    values = {"lookup": "price_target", "metric": "price target", "time_intent": "current"}
    desk.route("coverage_fact", RAIL, **values)
    desk.write()
    result = await desk.ask("How does our target on ZZRL compare with that of Sample Publisher?")
    assert result.shown.facts
    assert {passage["document_id"] for passage in result.outcome.passages} == {"RPT000123"}


@pytest.mark.parametrize(
    ("name", "question", "notice"),
    [
        ("Sample Publisher", "What target does Sample Publisher give for ZZRL?", True),
        # The analyst who covers the company: that view is the coverage list.
        ("Sample Publisher", "What target does Analyst A give for ZZRL?", False),
        # Another name of the company, a part of its name, and a period in the list of names.
        ("SRC", "What is the price target on Sample Rail Co. (SRC)?", False),
        ("SRC", "What is the price target on SRC (ZZRL)?", False),
        ("Sample Rail", "What is the price target on Sample Rail Co.?", False),
        ("2025 Q1", "What was the price target on ZZRL in 2025 Q1?", False),
    ],
)
async def test_a_publisher_with_no_report_on_the_company(
    desk: Desk, name: str, question: str, notice: bool
) -> None:
    """Scenario: A publisher with no report on the company."""
    await _publisher(desk, name=name)
    values = {"lookup": "price_target", "metric": "price target", "time_intent": "current"}
    desk.route("coverage_fact", RAIL, **values)
    result = await desk.ask(question)
    assert result.shown.path == "F" and result.shown.status == "answered" and result.shown.facts
    told = result.shown.blocks[0].text.startswith("No report by Sample Publisher on Sample Rail")
    assert told == notice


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


@pytest.mark.parametrize(
    ("sector", "gate_pass", "listed"),
    [
        # The company list gives the sector. The search finds the newer reports on the railway
        # with the same score, and their own sector keeps them out.
        ("Energy", 2.6, ["RPT000202", "RPT000201"]),
        # The coverage list gives the industry of the company of a report.
        ("Railways", 2.6, ["RPT000124", "RPT000123", "RPT000125"]),
        # No list says what the two notes on rates and on growth are on: the score decides.
        ("Energy", 2.2, ["RPT000602", "RPT000202", "RPT000201"]),
        # The coverage list has no such name, so the sector of a report is not another one.
        ("Grain", 3.2, ["RPT000124", "RPT000123", "RPT000202", "RPT000125"]),
    ],
)
async def test_the_reports_of_a_sector(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, sector: str, gate_pass: float, listed: list[str]
) -> None:
    """Scenario: The reports of a sector."""
    monkeypatch.setattr(settings, "gate_pass", gate_pass)
    desk.route("find_by_attributes", sectors=[sector])
    result = await desk.ask("Is there a recent report in this sector?")
    hits = [block.report_hit for block in result.shown.blocks if block.report_hit]
    assert [hit.document_id for hit in hits] == listed and len(hits) == len(result.shown.blocks)
    assert all(hit.snippet and hit.page and hit.ranker_score for hit in hits)
    assert result.shown.path == "C1" and not desk.called("writer")
    (query,) = desk.queries
    assert query.text == f"Report on a company in the sector {sector}"
    line = f"Searched the published research on {sector}. Found {len(listed)} reports."
    assert result.shown.source_line == line


async def test_the_reports_of_a_sector_in_a_period(desk: Desk) -> None:
    """The other filters of the question hold, also for a report that the search finds."""
    period = {"from": "2025-01-01", "to": "2025-09-01", "label": "until August 2025"}
    desk.route("find_by_attributes", sectors=["Energy"], period=period)
    result = await desk.ask("Which reports on energy until August 2025?")
    assert [b.report_hit and b.report_hit.document_id for b in result.shown.blocks] == ["RPT000202"]
    period |= {"from": "2023-01-01", "to": "2023-12-31"}
    desk.route("find_by_attributes", sectors=["Energy"], period=period)
    assert (await desk.ask("Which reports on energy in 2023?")).decline[0] == "no_evidence"


async def test_a_company_and_its_sector(desk: Desk) -> None:
    """The company says it all: no search, and the reports on that company."""
    desk.route("find_by_attributes", RAIL, sectors=["Energy"])
    result = await desk.ask("Which reports on ZZRL?")
    assert len(result.shown.blocks) == 3 and not desk.queries


@pytest.mark.parametrize("follows", [False, True])
async def test_the_reports_of_a_sector_with_no_coverage_list(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, follows: bool
) -> None:
    """Scenario: The reports of a sector with no coverage list."""
    await desk.change("coverage.jsonl", lambda rows: [])
    history: list[Turn] = []
    if follows:
        desk.route("report_question", RAIL)
        desk.write(FUEL)
        for question in ("How did the fuel costs of ZZRL move?", "And in September?"):
            history.append((await desk.ask(question, history=history)).shown)
    monkeypatch.setattr(settings, "gate_pass", 2.6)  # as above: keeps out the two notes
    desk.route("find_by_attributes", sectors=["Energy"])
    result = await desk.ask("Show me the latest energy reports", history=history)
    # The names come from the reports. Only reports that name the restricted bank have the other
    # two of the store: the sector "Banks" and the industry "Freight".
    assert json.loads(desk.called("router")[0])["sectors"] == [
        "Energy",
        "Materials",
        "Transportation",
    ]
    hits = [block.report_hit for block in result.shown.blocks if block.report_hit]
    assert [hit.document_id for hit in hits] == ["RPT000202", "RPT000201"]
    line = "Searched the published research on Energy. Found 2 reports."
    assert (result.shown.path, result.shown.source_line) == ("C1", line)


async def test_the_names_of_the_sectors(desk: Desk) -> None:
    """Those of the lists and of the reports that the role can list, and no "Not classified"."""

    def names(role: Role) -> list[str]:
        return lookups.sector_names(current_snapshot(), role)

    listed = ["Energy", "Materials", "Metals and mining", "Pipelines", "Railways", "Transportation"]
    assert names("analyst") == listed
    await desk.change("coverage.jsonl", lambda rows: [])
    await desk.change(
        "companies.jsonl",
        lambda rows: [
            row | {"sector": "Not classified"} if row["company_key"] == RAIL else row
            for row in rows
        ],
    )
    assert names("analyst") == ["Energy", "Materials", "Transportation"]
    await desk.change(
        "entitlements.jsonl",
        lambda rows: [
            row | {"research_areas": ["economics"]} if row["role"] == "analyst" else row
            for row in rows
        ],
    )
    assert names("analyst") == []


async def test_the_reports_of_a_sector_while_the_ranker_is_unavailable(desk: Desk) -> None:
    """No score says which report is on the sector, so none is listed as if it were."""
    desk.search.ranker_fails = True
    desk.route("find_by_attributes", sectors=["Energy"])
    result = await desk.ask("Is there a recent energy note?")
    assert result.notices == ["passage_only"]
    assert not [block for block in result.shown.blocks if block.report_hit]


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


async def test_a_plan_with_a_ranking(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """The support check reads the place of each company in the ranking."""
    seen: list[str] = []

    async def support(sentence: str, passages: list[str]) -> float:
        seen.extend(passages)
        return 1.0

    monkeypatch.setattr(desk.fakes, "support", support)
    desk.route("multi_step", list_owner="firm")
    lookup: dict[str, Any] = {"kind": "lookup", "question": None, "companies": []}
    desk.reply("planner", {"steps": [step(1, lookup="highest_upside", **lookup)]})
    desk.write()
    question = "Which two companies have the highest upside, and why?"
    await desk.ask(question)
    facts = json.loads(desk.called("writer")[0])["facts"]
    upsides = [f["fact_id"] for f in facts if f["type"] == "upside"]
    desk.write(*(claim(f"The upside is [[fact:{one}]].", fact_ids=[one]) for one in upsides))
    await desk.ask(question)
    assert any("the company with the highest upside on the coverage list" in one for one in seen)
    assert any("number 2 of the 2 companies with the highest upside" in one for one in seen)


async def test_a_plan_with_an_estimate_and_a_model_score(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The steps give every row of the company, and the support check reads what each value is."""
    seen: list[str] = []

    async def support(sentence: str, passages: list[str]) -> float:
        seen.extend(passages)
        return 1.0

    monkeypatch.setattr(desk.fakes, "support", support)
    lookup: dict[str, Any] = {"kind": "lookup", "question": None}
    steps = [step(1, lookup="estimate", **lookup), step(2, lookup="model_score", **lookup)]
    # The metric and the period of the router are those of another part of the question.
    period = {"from": "2025-08-01", "to": None, "label": "since August 2025"}
    desk.route("multi_step", RAIL, metric="rating", period=period)
    desk.reply("planner", {"steps": steps})
    desk.write()
    question = "How do the estimates and the model score of ZZRL stand since August 2025?"
    await desk.ask(question)
    facts = json.loads(desk.called("writer")[0])["facts"]
    types = [fact["type"] for fact in facts]
    assert types.count("estimate") == 3 and types.count("model_factor") == 6
    assert {"rating", "price_target", "model_score", "model_change"} <= set(types)
    eps, growth = (
        next(f["fact_id"] for f in facts if (f["metric"], f["period"]) == named)
        for named in (("EPS", "FY2026"), ("Growth", None))
    )
    desk.write(*(claim(f"It is [[fact:{one}]].", fact_ids=[one]) for one in (eps, growth)))
    result = await desk.ask(question)
    assert [block.text for block in result.sentences] == ["It is $2.45.", "It is 0.55."]
    estimate, factor = seen
    assert "The EPS estimate for FY2026 of Sample Rail Co. (ZZRL) is $2.45 per share" in estimate
    assert "a value of the estimates list, as of 26 Sep 2025." in estimate
    assert "The Growth model factor of Sample Rail Co. (ZZRL) is 0.55, a value of the mod" in factor


async def test_a_plan_with_an_estimate_that_no_list_has(desk: Desk) -> None:
    steps = [step(1, lookup="estimate", kind="lookup", question=None, companies=[PIPELINES])]
    desk.route("multi_step", RAIL, PIPELINES)
    desk.reply("planner", {"steps": steps})
    desk.write()
    await desk.ask("How do the estimates of ZZRL and ZZPL compare?")
    assert "Estimates of Sample Pipelines Co. (ZZPL)" in str(desk.queries)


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
