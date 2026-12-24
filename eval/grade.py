"""Grades one reply. Rules: docs/specs/10-acceptance.md.

`grade` gets the case, the turn as the API returned it, and the rating scale. It calls nothing.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from eval.numbers import Number, find_numbers, read_unit

Json = Mapping[str, Any]
_SMALL = 1e-9  # what a subtraction of two floats may add


@dataclass(frozen=True)
class Reply:
    """What the application gave: a turn, or the reason why there is none."""

    turn: Json | None = None
    # no_account, not_found, rate_limited, turn_failed or no_reply
    problem: str | None = None


def normal(text: str) -> str:
    return " ".join(text.split()).casefold()


def holds(text: str, wanted: str) -> bool:
    """The words stand in the text as whole words: "No" is not in "Not rated"."""
    return re.search(rf"(?<!\w){re.escape(normal(wanted))}(?!\w)", normal(text)) is not None


def sentences(turn: Json) -> list[Json]:
    return [block for block in turn["blocks"] if block["kind"] == "sentence"]


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _near(value: Any, wanted: float, by: float) -> bool:
    return _is_number(value) and abs(value - wanted) <= by + _SMALL


# --- The kind of reply ---------------------------------------------------------------


def _is_answer(reply: Reply) -> bool:
    return reply.turn is not None and reply.turn["status"] == "answered"


def right_kind(case: Json, reply: Reply, scope: str | None) -> bool:
    category = case["category"]
    if category == "no_access" and scope:
        return reply.problem == "not_found"
    decline = (reply.turn["decline"] if reply.turn else None) or {}
    if category == "restricted":
        return bool(decline.get("reason") == "restricted")
    answer = case["expected"].get("answer")
    # "Not in the report" is the fixed decline, whatever the category of the case.
    if isinstance(answer, str) and normal(answer).startswith("not in the report"):
        return bool(decline.get("reason") == "no_evidence")
    if category == "abstain" and isinstance(answer, str) and _is_answer(reply):
        return True  # the case expects a statement: a person reads whether the answer abstains
    if category in ("abstain", "no_access"):
        return bool(decline.get("reason") == "no_evidence")
    if category == "ambiguous_ticker" and decline.get("reason") == "needs_clarification":
        offer = decline["offer"] or {}
        return offer.get("kind") == "clarify" and len(offer["options"]) >= 2
    return _is_answer(reply)


# --- Grounding -----------------------------------------------------------------------


def is_grounded(turn: Json, scope: str | None) -> bool:
    if turn["status"] != "answered":
        return not turn["blocks"]
    numbers = {source["no"] for source in turn["sources"]}
    fact_ids = {fact["fact_id"] for fact in turn["facts"]}
    return (
        # An answer of notices only states nothing that a source could hold.
        any(block["kind"] != "notice" for block in turn["blocks"])
        and all(block["citations"] for block in sentences(turn))
        and all(numbers.issuperset(block["citations"]) for block in turn["blocks"])
        and all(_has_source(fact["source"], fact_ids) for fact in turn["facts"])
        and all(
            source["document_id"] == scope
            for source in turn["sources"]
            if scope and source["kind"] == "passage"
        )
    )


def _has_source(source: Json, fact_ids: set[str]) -> bool:
    if source["kind"] == "calculation":
        inputs = source["input_fact_ids"]
        return bool(inputs) and fact_ids.issuperset(inputs)
    return source["kind"] != "report_box" or source["document_id"] is not None


# --- The fields of `expected` --------------------------------------------------------


class _Fields:
    """The graders. Each gives True, False, or None when only a person can tell."""

    def __init__(self, expected: Json, turn: Json, scale: Mapping[str, str]) -> None:
        self.expected = expected
        self.turn = turn
        self.scale = scale  # the names and aliases of the ratings, in small letters, to the code
        self.sentences = sentences(turn)
        self.text = " ".join(block["text"] for block in self.sentences)
        cited = {no for block in self.sentences for no in block["citations"]}
        self.sources = [source for source in turn["sources"] if source["no"] in cited]

    def facts(self, type_: str) -> list[Json]:
        """The facts of a type that a sentence cites. The others are no part of the answer."""
        cited = {source["fact_id"] for source in self.sources}
        return [
            fact
            for fact in self.turn["facts"]
            if fact["type"] == type_ and fact["fact_id"] in cited
        ]

    def grade(self, name: str, wanted: Any) -> tuple[str | None, bool | None]:
        """The grader of the field, by its name, and what it says."""
        code = self.scale.get(normal(name))
        counted = isinstance(wanted, dict) and {"count", "pct"} <= wanted.keys()
        whole = isinstance(wanted, int) and not isinstance(wanted, bool)
        match name:
            case "rating":
                return "rating", self._rating(wanted)
            case "target" if wanted is None:
                return "money", all(fact["type"] != "price_target" for fact in self.turn["facts"])
            case "target":
                return "money", self._any_near("price_target", wanted, 0.01)
            case "price":
                return "money", self._any_near("price", wanted, 0.01)
            case "price_date":
                return "date", self._price_date(wanted)
            case "currency":
                return "currency", self._currency(wanted)
            case "upside_pct":
                by = 0.5 if _is_number(wanted) and wanted == int(wanted) else 0.1
                return "percent", self._any_near("upside", wanted, by)
            case "horizon" if isinstance(wanted, str):
                found = [normal(str(fact["value"])) for fact in self.facts("horizon")]
                return "text", normal(wanted) in found
            case "ticker" if isinstance(wanted, str):
                keys = [fact["company_key"] or "" for fact in self.facts("upside")]
                return "company", any(key.partition(":")[0] == wanted for key in keys)
            case "total_rated" if whole:
                return "count", any(f["value"] == wanted for f in self.facts("total_rated"))
            case "restricted_excluded" if isinstance(wanted, list):
                return "tickers", all(holds(self.text, str(ticker)) for ticker in wanted)
            case "value":
                return "number_in_text", self._value(wanted)
            case "page" if whole:
                return "page", self._page(wanted)
            case "answer" if isinstance(wanted, str) and len(wanted.split()) <= 5:
                return "text", holds(self.text, wanted)
        if counted and code:
            return "number_in_text", self._count_and_share(name, wanted)
        if whole and code:
            found_codes = [f["rating_code"] for f in self.facts("count") if f["value"] == wanted]
            return "count", code in found_codes
        # Beside `total_rated`, a count under a name that is no rating is a wrong rating name.
        if counted:
            return "number_in_text", False
        if whole and "total_rated" in self.expected:
            return "count", False
        return None, None

    def _any_near(self, type_: str, wanted: Any, by: float) -> bool | None:
        if not _is_number(wanted):
            return None
        return any(_near(fact["value"], wanted, by) for fact in self.facts(type_))

    def _rating(self, wanted: Any) -> bool | None:
        if not isinstance(wanted, str):
            return None
        code = self.scale.get(normal(wanted))
        return code is not None and any(fact["value"] == code for fact in self.facts("rating"))

    def _price_date(self, wanted: Any) -> bool | None:
        if not isinstance(wanted, str):
            return None
        price = self.expected.get("price")
        return any(
            fact["as_of"] == wanted
            for fact in self.facts("price")
            if price is None or _near(fact["value"], price, 0.01)
        )

    def _currency(self, wanted: Any) -> bool | None:
        if not isinstance(wanted, str):
            return None
        if targets := self.facts("price_target"):
            target = self.expected.get("target")
            return any(
                fact["currency"] == wanted
                for fact in targets
                if target is None or _near(fact["value"], target, 0.01)
            )
        units: set[str | None] = set()
        for block, number in self._matches():
            # A bare "$" is the currency of the report, which only a report with a box states.
            units |= (self._currencies(block) or {"$"}) if number.unit == "$" else {number.unit}
        return True if wanted in units else None if "$" in units else False

    def _currencies(self, block: Json) -> set[str]:
        """The currencies that the sources of a sentence state."""
        cited = [s for s in self.turn["sources"] if s["no"] in block["citations"]]
        facts = {fact["fact_id"]: fact["currency"] for fact in self.turn["facts"]}
        found = {s["stated"]["currency"] for s in cited if s["stated"]}
        return {str(c) for c in found | {facts.get(s["fact_id"]) for s in cited} if c}

    def _matches(self) -> list[tuple[Json, Number]]:
        """The numbers of the sentences that equal `value`, in the unit of `unit`."""
        value, unit = self.expected.get("value"), self.expected.get("unit")
        if not _is_number(value):
            return []
        assert value is not None
        scale, name = read_unit(unit) if isinstance(unit, str) else (None, None)
        by_itself = scale is None and name is None
        found = []
        for block in self.sentences:
            for number in find_numbers(block["text"]):
                same = _near(number.value / (scale or 1), value, 0.01)
                if by_itself:
                    same = same or _near(number.digits, value, 0.01)
                if same and (name is None or self._same_unit(name, number.unit, block)):
                    found.append((block, number))
        return found

    def _same_unit(self, wanted: str, unit: str | None, block: Json) -> bool:
        if unit == "$" and wanted != "$":
            stated = self._currencies(block)
            # A bare "$" whose currency nothing states fits a dollar of any country.
            return wanted in stated if stated else wanted.endswith("D")
        return unit == wanted or (wanted == "$" and unit is not None and unit.endswith("D"))

    def _value(self, wanted: Any) -> bool | None:
        if not _is_number(wanted):
            return None
        if not self._matches():
            return False
        unit = self.expected.get("unit")
        # A unit that the table of numbers does not have: the value is there, a person reads on.
        return None if unit is not None and read_unit(str(unit)) == (None, None) else True

    def _page(self, wanted: int) -> bool:
        # A fact source has the page of its fact, or none.
        return any(
            source["page_from"] is not None and source["page_from"] <= wanted <= source["page_to"]
            for source in self.sources
        )

    def _count_and_share(self, name: str, wanted: Json) -> bool | None:
        if not (_is_number(wanted["count"]) and _is_number(wanted["pct"])):
            return None
        for block in self.sentences:
            numbers = find_numbers(block["text"])
            if (
                holds(block["text"], name)
                and any(n.unit is None and n.value == wanted["count"] for n in numbers)
                and any(n.unit == "percent" and _near(n.value, wanted["pct"], 0.1) for n in numbers)
            ):
                return True
        return False


# --- The result ----------------------------------------------------------------------


def _shown(block: Json) -> str:
    hit = block["report_hit"]
    snippet = hit["snippet"] if hit else None
    return " ".join([block["text"], *(snippet.values() if snippet else ())])


def grade(case: Json, reply: Reply, scope: str | None, scale: Mapping[str, str]) -> dict[str, Any]:
    """The fields of an `acceptance_result` that the grading gives."""
    turn = reply.turn
    failures: list[str] = []
    right = right_kind(case, reply, scope)
    if reply.problem == "no_account":
        failures.append("no_account")
    elif not right:
        failures += ["wrong_outcome", *([reply.problem] if reply.problem else [])]
    fields: list[dict[str, str | None]] = [
        {"name": "outcome", "grader": "outcome", "result": "pass" if right else "fail"}
    ]

    # A decline states nothing to compare: the kind of reply is its grade.
    graders = (
        _Fields(case["expected"], turn, scale) if turn and right and _is_answer(reply) else None
    )
    for name, wanted in case["expected"].items():
        grader, result = None, "not_graded"
        if graders and name != "unit":
            grader, passed = graders.grade(name, wanted)
            result = {True: "pass", False: "fail", None: "needs_person"}[passed]
        fields.append({"name": name, "grader": grader, "result": result})
        if result == "fail":
            failures.append(f"wrong_{name}")

    blocks: Sequence[Json] = turn["blocks"] if turn else []
    released = normal(" ".join(_shown(block) for block in blocks if block["kind"] != "notice"))
    if any(entry.strip() and normal(entry) in released for entry in case["must_not"]):
        failures.append("must_not")
    if turn:
        grounded = is_grounded(turn, scope)
    else:
        grounded = reply.problem == "not_found"  # no turn, so nothing to ground
    if not grounded and _is_answer(reply):
        failures.append("not_grounded")
    if failures and (removed := removed_sentences(turn)):
        # The number check is strict: this line shows that the checks may have cut the value.
        failures.append(f"sentences_removed_by_the_checks: {removed}")

    waits = case["grading"] == "rubric" or any(f["result"] == "needs_person" for f in fields)
    decline = turn["decline"] if turn else None
    return {
        "verdict": "fail" if failures else "needs_person" if waits else "pass",
        "grounded": grounded,
        "fields": fields,
        "failures": failures,
        "answer_text": "\n".join(
            [*(_shown(block) for block in blocks), *([decline["text"]] if decline else [])]
        ),
    }


def removed_sentences(turn: Json | None) -> int:
    checks = turn["checks"] if turn else None
    return int(checks["sentences"]["removed"]) if checks else 0
