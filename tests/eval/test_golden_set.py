"""The golden set of `eval/`: the question templates and the builder of the coverage cases."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from eval import build_coverage_cases, render_questions_html
from eval.build_coverage_cases import build, money, upside
from tests.contract.schemas import check
from tests.eval.conftest import ROOT, SCALE_FILE

SCALE: list[dict[str, Any]] = json.loads(SCALE_FILE.read_text())
TEMPLATES = [
    json.loads(line)
    for line in (ROOT / "eval/golden_questions.jsonl").read_text("utf-8").splitlines()
]


def snapshot() -> list[dict[str, Any]]:
    """Two personas. `AAA` is the ticker of two companies, and `BBB` is restricted."""
    return [
        dict(persona="P01", ticker="AAA", rating="BUY", price="US$10.00", target="US$15.00"),
        dict(persona="P01", ticker="BBB", rating="R", price="US$5.00", target="--"),
        dict(persona="P01", ticker="CCC", rating="HOLD", price="US$2,000.00", target="US$1,900"),
        dict(persona="P02", ticker="AAA", rating="HOLD", price="C$20.00", target="C$21.00"),
    ]


def cases(dist: dict[str, dict[str, int]] | None = None) -> dict[str, dict[str, Any]]:
    industry = {"P01": "Railways", "P02": "Banks"}
    rows = [{**row, "industry": industry[row["persona"]]} for row in snapshot()]
    return {case["id"]: case for case in build(rows, SCALE, dist)}


def test_an_amount_is_read_with_its_currency() -> None:
    assert money("C$2,798.49") == ("CAD", 2798.49)
    assert money("US$30.40") == ("USD", 30.40)
    assert money("--") == (None, None)
    assert upside(30.02, 40.0) == 33
    assert upside(53.28, 51.0) == -4


def test_each_built_case_is_a_case_of_the_runner() -> None:
    built = cases()
    assert len(built) == 9
    for case in built.values():
        check("acceptance", "acceptance_case", case)


def test_a_rating_case_takes_its_words_from_the_rating_scale() -> None:
    expected = cases()["cov-P01-CCC-rating"]["expected"]
    assert expected == {
        "rating": "Hold",
        "target": 1900.0,
        "currency": "USD",
        "horizon": "12 months",
        "upside_pct": -5,
    }


def test_a_rating_with_no_horizon_takes_that_of_the_first_rating() -> None:
    scale = [{**row, "horizon": None} if row["code"] == "HOLD" else row for row in SCALE]
    rows = [{**row, "industry": "Railways"} for row in snapshot()]
    built = {case["id"]: case for case in build(rows, scale)}
    assert built["cov-P01-CCC-rating"]["expected"]["horizon"] == "12 months"


def test_a_restricted_name_gets_no_rating_and_is_not_counted() -> None:
    built = cases({"P01": {"BUY": 1, "HOLD": 1, "SELL": 0}})
    assert built["cov-P01-BBB-restricted"]["expected"] == {"rating": "Restricted", "target": None}
    counts = built["cov-P01-distribution"]
    assert counts["question"] == "How many of my names are BUY vs HOLD right now?"
    assert counts["expected"] == {
        "total_rated": 2,
        "Buy": 1,
        "Hold": 1,
        "restricted_excluded": ["BBB"],
    }
    assert built["cov-P01-top-upside"]["expected"] == {"ticker": "AAA", "upside_pct": 50}


def test_a_ticker_of_two_companies_is_asked_with_the_industry() -> None:
    built = cases()
    assert built["cov-P01-AAA-rating"]["question"] == "What's our rating and PT on AAA (Railways)?"
    both = built["cov-ambiguous-AAA"]
    assert both["personas"] == ["P01", "P02"]
    assert [one["industry"] for one in both["expected"]["clarify_or_answer_both"]] == [
        "Railways",
        "Banks",
    ]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"rating": "STRONG"}, "unknown rating"),
        ({"rating": "NR"}, "unknown rating"),
        ({"target": "--"}, "only restricted names may lack a target"),
        ({"price": "--"}, "AAA: a rated name needs a price above zero"),
        ({"price": "US$0.00"}, "AAA: a rated name needs a price above zero"),
        ({"target": "C$15.00"}, "AAA: the price and the target differ in currency"),
    ],
)
def test_a_wrong_row_stops_the_builder(change: dict[str, str], message: str) -> None:
    rows = [{**snapshot()[0], "industry": "Railways", **change}]
    with pytest.raises(ValueError, match=message):
        build(rows, SCALE)


def test_one_persona_with_two_companies_of_one_ticker_gets_a_case_for_each() -> None:
    first, _, _, second = snapshot()
    rows = [{**first, "industry": "Railways"}, {**second, "persona": "P01", "industry": "Banks"}]
    built = {case["id"]: case for case in build(rows, SCALE)}
    assert {"cov-P01-AAA-railways-rating", "cov-P01-AAA-banks-rating"} <= set(built)
    for case in built.values():
        check("acceptance", "acceptance_case", case)
    # The same company twice: the runner would refuse the second case.
    with pytest.raises(ValueError, match="two rows give the case cov-P01-AAA-railways-rating"):
        build([{**first, "industry": "Railways"}, {**first, "industry": "Railways"}], SCALE)


def test_a_persona_with_restricted_names_only_gets_no_upside_case() -> None:
    rows = [{**snapshot()[1], "industry": "Railways"}]
    built = {case["id"]: case for case in build(rows, SCALE)}
    assert set(built) == {"cov-P01-BBB-restricted", "cov-P01-distribution"}
    assert built["cov-P01-distribution"]["expected"]["total_rated"] == 0


def test_counts_that_differ_from_the_published_counts_stop_the_builder() -> None:
    with pytest.raises(ValueError, match="P01: snapshot counts"):
        cases({"P01": {"BUY": 2, "HOLD": 1}})


def test_the_cases_are_not_written_into_the_repository(tmp_path: Path) -> None:
    file = tmp_path / "snapshot.tsv"
    file.write_text("persona\tticker\trating\tprice\ttarget\tindustry\n")
    inside = ROOT / "eval" / "cases.jsonl"
    with pytest.raises(SystemExit, match="outside the repository"):
        build_coverage_cases.main(
            [str(file), "--rating-scale", str(SCALE_FILE), "--out", str(inside)]
        )
    assert not inside.exists()


def test_each_template_is_whole_and_names_known_roles() -> None:
    table = (ROOT / "eval/README.md").read_text("utf-8").split("\n## Roles\n")[1].split("\n## ")[0]
    roles = set(re.findall(r"^\| `(\w+)` \|", table, re.M)) | {"all"}
    fields = ["id", "category", "roles", "question", "expected", "must_not", "grading", "needs"]
    assert len({row["id"] for row in TEMPLATES}) == len(TEMPLATES) > 100
    for row in TEMPLATES:
        assert list(row) == fields, row["id"]
        assert row["roles"] and set(row["roles"]) <= roles, row["id"]
        assert row["grading"] in ("exact", "numeric", "rubric"), row["id"]
        assert set(row["needs"]) <= {"report", "coverage", "history"}, row["id"]


def test_the_page_shows_every_template() -> None:
    page = render_questions_html.page()
    assert all(row["id"] in page for row in TEMPLATES)
    assert "What&#x27;s our rating and PT on {ticker}?" in page
    assert "<td>banks_insurers</td><td>Banks and insurers</td>" in page
