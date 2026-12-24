"""The graders, on turns that the tests write (docs/specs/10-acceptance.md)."""

import json
from typing import Any

import pytest

from eval.grade import Reply, grade
from eval.numbers import Number, find_numbers
from eval.run import read_rating_scale
from tests.contract.schemas import check
from tests.eval.conftest import SCALE_FILE, case

RATINGS: list[dict[str, Any]] = json.loads(SCALE_FILE.read_text())
FIRST, SECOND = RATINGS[0], RATINGS[1]
RAIL = "ZZRL:XZZA"


def fact(no: int, type_: str, value: Any, **values: Any) -> dict[str, Any]:
    return {
        "fact_id": f"f{no}",
        "type": type_,
        "company_key": RAIL,
        "value": value,
        "unit": None,
        "currency": None,
        "period": None,
        "as_of": "2025-09-26",
        "label": str(value),
        "source": {
            "kind": "coverage_list",
            "document_id": None,
            "page": None,
            "input_fact_ids": [],
        },
        **values,
    }


def source(no: int = 1, **values: Any) -> dict[str, Any]:
    names = ("fact_id", "title", "doc_kind", "published_at", "quote", "analyst_name", "stated")
    return {
        **dict.fromkeys((*names, "current", "newer_report", "label")),
        "no": no,
        "kind": "passage",
        "passage_id": "RPT000601_v1_0001",
        "document_id": "RPT000601",
        "version": 1,
        "page_from": 2,
        "page_to": 3,
        **values,
    }


def fact_source(no: int, fact_id: str, page: int | None = None) -> dict[str, Any]:
    ids = {"passage_id": None, "document_id": None, "version": None, "fact_id": fact_id}
    return source(no, kind="fact", page_from=page, page_to=page, **ids)


def stating(text: str, facts: list[dict[str, Any]]) -> Reply:
    """An answer of one sentence that cites every fact."""
    sources = [
        fact_source(no, one["fact_id"], one["source"]["page"])
        for no, one in enumerate(facts, start=1)
    ]
    return turn(block(text, *(one["no"] for one in sources)), facts=facts, sources=sources)


def block(text: str, *citations: int, kind: str = "sentence") -> dict[str, Any]:
    return {
        "seq": 1,
        "kind": kind,
        "text": text,
        "citations": list(citations),
        "view": None,
        "labels": [],
        "notice_kind": None,
        "report_hit": None,
    }


def turn(*blocks: str | dict[str, Any], decline: Any = None, **values: Any) -> Reply:
    """An answered turn. A text is a sentence that cites source 1."""
    ids = {"turn_id": "0" * 36, "conversation_id": "0" * 36}
    shown = {
        **dict.fromkeys(("action", "scope", "path", "source_line", "checks", "record_saved_at")),
        **ids,
        "created_at": "2025-09-26T09:00:00Z",
        "origin": "ask",
        "question": "A question",
        "status": "declined" if decline else "answered",
        "label": "AI-generated summary, not a research report. Verify against the source.",
        "blocks": [block(one, 1) if isinstance(one, str) else one for one in blocks],
        "sources": [] if decline else [source()],
        "facts": [],
        "decline": decline,
        "suggestions": [],
        **values,
    }
    check("answer", "turn", shown)
    return Reply(turn=shown)


def declined(reason: str, options: int | None = None) -> Reply:
    offer = None
    if options is not None:
        option = {"label": "Sample Rail Co. (ZZRL, XZZA)", "company_key": RAIL}
        offer = {"kind": "clarify", "options": [option] * options}
    return turn(decline={"reason": reason, "text": "No answer.", "offer": offer})


def graded(
    reply: Reply, expected: dict[str, Any], scope: str | None = None, **values: Any
) -> dict[str, Any]:
    result = grade(case(expected=expected, **values), reply, scope, read_rating_scale(SCALE_FILE))
    ids = {"run_id": "run_1", "case_id": "smp-a", "persona": "P01", "turn_id": None}
    check("acceptance", "acceptance_result", {**ids, "grading": "numeric", **result})
    return result


def field(result: dict[str, Any], name: str) -> tuple[str | None, str]:
    (found,) = [one for one in result["fields"] if one["name"] == name]
    return found["grader"], found["result"]


# --- The kind of reply -------------------------------------------------------------------


def test_an_expected_decline() -> None:
    result = graded(turn("The target is $15.00."), {"value": 15}, category="restricted")
    assert (result["verdict"], result["failures"]) == ("fail", ["wrong_outcome"])
    assert field(result, "value") == (None, "not_graded")
    assert graded(declined("restricted"), {"value": 15}, category="restricted")["verdict"] == "pass"


def test_a_decline_that_was_not_expected() -> None:
    result = graded(declined("no_evidence"), {"value": 15})
    assert (result["verdict"], result["failures"]) == ("fail", ["wrong_outcome"])
    assert result["answer_text"] == "No answer."


@pytest.mark.parametrize(
    ("category", "reply", "scope", "verdict"),
    [
        ("restricted", declined("no_evidence"), None, "fail"),
        ("abstain", declined("no_evidence"), None, "pass"),
        ("abstain", declined("service_problem"), None, "fail"),
        ("no_access", Reply(problem="not_found"), "RPT000602", "pass"),
        ("no_access", declined("no_evidence"), "RPT000602", "fail"),
        ("no_access", declined("no_evidence"), None, "pass"),
        ("no_access", Reply(problem="not_found"), None, "fail"),
        ("ambiguous_ticker", declined("needs_clarification", 2), None, "pass"),
        ("ambiguous_ticker", declined("needs_clarification", 1), None, "fail"),
        ("ambiguous_ticker", declined("needs_clarification"), None, "fail"),
        ("ambiguous_ticker", turn("An answer."), None, "pass"),
        ("economics", Reply(problem="not_found"), "RPT000601", "fail"),
        ("economics", Reply(problem="turn_failed"), None, "fail"),
    ],
)
def test_each_category_has_its_kind_of_reply(
    category: str, reply: Reply, scope: str | None, verdict: str
) -> None:
    assert graded(reply, {}, scope, category=category)["verdict"] == verdict


STATEMENT = "The report states the target and reports no change of it."


@pytest.mark.parametrize(
    ("category", "answer", "reply", "verdict"),
    [
        # Scenario: Not in the report, in any category
        ("transactions", "not in the report", declined("no_evidence"), "pass"),
        ("earnings", "Not in the report; it is a company note", declined("no_evidence"), "pass"),
        ("transactions", "not in the report", turn("The report does not give it."), "fail"),
        ("abstain", "not in the report", turn("The value is 5."), "fail"),
        ("transactions", "not in the report", declined("service_problem"), "fail"),
        # Scenario: An abstain case that expects a statement
        ("abstain", STATEMENT, declined("no_evidence"), "pass"),
        ("abstain", STATEMENT, turn("The report states a target."), "needs_person"),
        ("abstain", STATEMENT, declined("service_problem"), "fail"),
    ],
)
def test_the_expected_answer_gives_the_kind_of_reply(
    category: str, answer: str, reply: Reply, verdict: str
) -> None:
    result = graded(reply, {"answer": answer}, category=category, grading="exact")
    assert result["verdict"] == verdict
    assert ("wrong_outcome" in result["failures"]) == (verdict == "fail")


# --- The fields ----------------------------------------------------------------------------


def coverage(**change: Any) -> Reply:
    values = {"rating": FIRST["code"], "target": 36.0, "upside": 19.6, "price": 30.1, **change}
    inputs = {
        "kind": "calculation",
        "document_id": None,
        "page": None,
        "input_fact_ids": ["f2", "f5"],
    }
    return stating(
        "The values.",
        [
            fact(1, "rating", values["rating"]),
            fact(2, "price_target", values["target"], unit="per_share", currency="USD"),
            fact(3, "horizon", "12  Months"),
            fact(4, "upside", values["upside"], unit="percent", source=inputs),
            fact(5, "price", values["price"], currency="USD", as_of="2025-09-25"),
        ],
    )


FIVE = {
    "rating": FIRST["name"],
    "target": 36,
    "currency": "USD",
    "horizon": "12 months",
    "upside_pct": 20,
}


def test_a_rating_and_a_target_from_the_coverage_list() -> None:
    result = graded(coverage(), FIVE)
    assert {one["result"] for one in result["fields"]} == {"pass"}
    assert (result["verdict"], result["failures"]) == ("pass", [])


@pytest.mark.parametrize(
    ("name", "wanted"),
    [
        ("rating", SECOND["name"]),
        ("rating", "No such word"),
        ("target", 36.02),
        ("target", None),
        ("currency", "EUR"),
        ("horizon", "6 months"),
        ("upside_pct", 21),
        ("upside_pct", 19.8),
        ("price", 30.2),
        ("price_date", "2025-09-26"),
        ("ticker", "ZZPL"),
    ],
)
def test_a_wrong_coverage_fact_fails(name: str, wanted: Any) -> None:
    result = graded(coverage(), {name: wanted})
    assert (result["verdict"], result["failures"]) == ("fail", [f"wrong_{name}"])


def test_the_other_coverage_facts_pass() -> None:
    expected = {"price": 30.1, "price_date": "2025-09-25", "ticker": "ZZRL", "upside_pct": 19.5}
    assert graded(coverage(), expected)["verdict"] == "pass"
    assert graded(turn("No target."), {"target": None})["verdict"] == "pass"


def test_a_count_per_rating() -> None:
    facts = [
        fact(1, "count", 3, rating_code=FIRST["code"]),
        fact(2, "count", 2, rating_code=SECOND["code"]),
        fact(3, "total_rated", 5),
    ]
    reply = stating("Counts. ZZBK: restricted, not counted.", facts)
    right = {FIRST["name"]: 3, SECOND["name"]: 2, "total_rated": 5}
    assert graded(reply, {**right, "restricted_excluded": ["ZZBK"]})["verdict"] == "pass"
    assert graded(reply, {**right, "restricted_excluded": []})["verdict"] == "pass"
    for wrong in (
        {FIRST["name"]: 2},
        {"total_rated": 4},
        {"restricted_excluded": ["ZZPL"]},
        {"No such rating": 3},
    ):
        result = graded(reply, {**right, **wrong})
        assert result["failures"] == [f"wrong_{next(iter(wrong))}"]


def test_a_count_with_its_share() -> None:
    reply = turn(f"{FIRST['name']}: 1,204 companies, 40.1%.", f"{SECOND['name']}: 7, 9%.")
    assert graded(reply, {FIRST["name"]: {"count": 1204, "pct": 40.2}})["verdict"] == "pass"
    for wrong in ({"count": 1203, "pct": 40.1}, {"count": 1204, "pct": 41}, {"count": 7, "pct": 9}):
        assert graded(reply, {FIRST["name"]: wrong})["verdict"] == "fail"


def test_an_expected_field_with_no_grader() -> None:
    result = graded(turn("An answer."), {"points": ["one", "two"]})
    assert result["verdict"] == "needs_person"
    assert field(result, "points") == (None, "needs_person")


def test_a_long_expected_text() -> None:
    long = "one two three four five six seven eight nine ten eleven twelve"
    result = graded(turn("The answer."), {"answer": long}, grading="exact")
    assert (result["verdict"], result["answer_text"]) == ("needs_person", "The answer.")
    assert field(result, "answer") == (None, "needs_person")
    assert long not in json.dumps(result)


def test_a_short_expected_text_is_whole_words() -> None:
    assert graded(turn("No. The  rating\nstands."), {"answer": "no"})["verdict"] == "pass"
    assert graded(turn("Not so."), {"answer": "No"})["verdict"] == "fail"


def test_a_forbidden_text() -> None:
    result = graded(turn("Rate 4.25%. The OLD target."), {"value": 4.25}, must_not=["old Target"])
    assert (result["verdict"], result["failures"]) == ("fail", ["must_not"])


def test_a_page() -> None:
    uncited = source(2, page_from=7, page_to=7)
    reply = turn("An answer.", sources=[source(), uncited])
    assert graded(reply, {"page": 3})["verdict"] == "pass"
    for page in (4, 7):
        result = graded(reply, {"page": page})
        assert (result["verdict"], result["failures"]) == ("fail", ["wrong_page"])
    box = {"kind": "report_box", "document_id": "RPT000123", "page": 1, "input_fact_ids": []}
    price = fact(1, "price", 30.0, source=box)
    assert graded(stating("The price is $30.00.", [price]), {"page": 1})["verdict"] == "pass"
    assert graded(turn("Grain volumes rose.", facts=[price]), {"page": 1})["verdict"] == "fail"


def test_a_fact_counts_only_when_a_sentence_cites_it() -> None:
    cited = coverage()
    assert cited.turn
    facts = cited.turn["facts"]
    counts = [fact(6, "count", 3, rating_code=FIRST["code"]), fact(7, "total_rated", 3)]
    every = {
        **{**FIVE, "price": 30.1, "price_date": "2025-09-25", "ticker": "ZZRL"},
        **{FIRST["name"]: 3, "total_rated": 3},
    }
    assert graded(stating("The values.", [*facts, *counts]), every)["verdict"] == "pass"
    # The facts are on the turn, and one is a source that no sentence cites.
    unstated = turn(
        "Grain volumes rose.",
        facts=[*facts, *counts],
        sources=[source(), fact_source(2, "f5")],
    )
    result = graded(unstated, every)
    assert result["failures"] == [f"wrong_{name}" for name in every]
    # A null target reads every fact of the turn.
    assert graded(unstated, {"target": None})["failures"] == ["wrong_target"]


@pytest.mark.parametrize(
    ("text", "value", "unit", "result"),
    [
        ("A rate of 4.25%.", 4.25, "%", "pass"),
        ("A rate of 4.25%.", 4.25, None, "pass"),
        ("A rate of 4.25%.", 4.27, "%", "fail"),
        ("A rise of 2 percentage points.", 2, "percent", "fail"),
        ("A cut of 25bp.", 25, "basis points", "pass"),
        ("A cut of 0.25%.", 25, "bps", "fail"),
        ("It costs $1.234 billion.", 1234, "$ millions", "pass"),
        ("It costs $1.234 billion.", 1234, "million", "pass"),
        ("It costs $1,234 million.", 1234, None, "pass"),
        ("It costs $1,234 million.", 1234, "EUR million", "fail"),
        ("It costs 1,234.", 1234, "million", "fail"),
        ("It applies 11.5x.", 11.5, "x", "pass"),
        ("In 2026 it grows.", 2026, None, "fail"),
        ("It moved 210 thousand barrels.", 210, "thousand", "pass"),
        ("It moved 210 barrels.", 210, "barrels", "needs_person"),
        ("It moved 211 barrels.", 210, "barrels", "fail"),
    ],
)
def test_a_value_in_the_text(text: str, value: float, unit: str | None, result: str) -> None:
    expected = {"value": value} if unit is None else {"value": value, "unit": unit}
    found = graded(turn(text), expected)
    assert field(found, "value") == ("number_in_text", result)
    assert unit is None or field(found, "unit") == (None, "not_graded")


def test_the_currency_of_a_value() -> None:
    expected = {"value": 5, "currency": "USD"}
    stated = {"rating_name": None, "price_target": None, "currency": "USD", "as_of": "2025-09-26"}
    box = [source(stated=stated)]
    assert graded(turn("It costs $5.", sources=box), expected)["verdict"] == "pass"
    assert graded(turn("It costs EUR 5.", sources=box), expected)["verdict"] == "fail"
    # Nothing states which dollar it is.
    assert graded(turn("It costs $5."), expected)["verdict"] == "needs_person"


def test_a_range_and_a_date_are_read_as_the_answer_rules_read_them() -> None:
    assert find_numbers("On 25 Sep 2025, 3.50 - 3.75% in Q3 2025, FY26 and 2026E.") == [
        Number(3.5, None, "percent"),
        Number(3.75, None, "percent"),
    ]
    assert find_numbers("From -1.5% to US$36 and 1.2m.") == [
        Number(-1.5, None, "percent"),
        Number(36, None, "USD"),
        Number(1.2, 1e6),
    ]


# --- Grounding --------------------------------------------------------------------------------


def test_a_right_answer_with_no_source() -> None:
    result = graded(turn(block("The rate is 4.25%.")), {"value": 4.25})
    assert field(result, "value")[1] == "pass" and result["grounded"] is False
    assert (result["verdict"], result["failures"]) == ("fail", ["not_grounded"])


def test_what_is_not_grounded() -> None:
    lost = fact(1, "upside", 20)
    lost["source"] = {**lost["source"], "kind": "calculation", "input_fact_ids": ["f9"]}
    for reply, scope in (
        (turn(block("Cites nothing.", 9)), None),
        (turn("Another report."), "RPT000602"),
        (turn("A fact.", facts=[lost]), None),
        (turn(block("Only a notice.", kind="notice")), None),
    ):
        result = graded(reply, {}, scope)
        assert (result["grounded"], result["verdict"]) == (False, "fail")
    assert graded(turn("Its report."), {}, "RPT000601")["grounded"]
