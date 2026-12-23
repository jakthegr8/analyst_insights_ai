"""Check 2: the numbers, the periods and the currency of a sentence."""

from datetime import date
from typing import Any

import pytest

from app.answer.numbers import number_fault
from app.models.answer import ClaimNumber


def fault(sentence: str, answer_text: str, *numbers: str, **passage: Any) -> str | None:
    """What fails, when the claim lists `numbers`."""
    held = {
        "answer_text": answer_text,
        "text": answer_text,
        "report_currency": "USD",
        "report_date": date(2025, 9, 25).isoformat(),
        "number_source": True,
        **passage,
    }
    listed = [ClaimNumber(as_written=number, passage_id="RPT000123_v1_0001") for number in numbers]
    return number_fault(sentence, listed, {"RPT000123_v1_0001": held}, [])


MILLIONS = "Table 1: Results\n$ millions | 2024 | 2025E\nRevenue | 1,234 | 3,620"
RATES = (
    "Table 1: Rates\nIndicator | 2025 | 2026\n"
    "Unemployment rate (%) | 6.4 | 6.6\nPolicy rate | 2.50 | 2.25"
)


def test_the_scale_changes() -> None:
    assert fault("Revenue was $1.234 billion.", MILLIONS, "$1.234 billion") is None
    assert fault("Revenue was $1.23 billion.", MILLIONS, "$1.23 billion")


def test_a_scale_letter_on_the_number() -> None:
    text = "It bought back 5MM shares for $1.2B, at 400K a day, and added 265MW."
    assert fault("It bought back 5 million shares.", text, "5MM") is None
    assert fault("It paid $1.2 billion.", text, "$1.2B") is None
    assert fault("It bought 400 thousand shares a day.", text, "400K") is None
    assert fault("It paid $1.2 million.", text, "$1.2B") == "$1.2 million"
    assert fault("It added 265 million.", text, "265MW") == "265 million"  # MW is no scale


def test_a_rounded_number() -> None:
    assert fault("It rose to 39%.", "The margin rose to 39.4%.", "39%") == "39%"


def test_percent_and_points() -> None:
    text = "margin rose 2 points to 41%"
    assert fault("The margin rose 2%.", text, "2%") == "2%"
    assert fault("The margin rose 2 percentage points.", text, "2 percentage points") is None


def test_basis_points() -> None:
    text = "We expect a cut of 25bp."
    assert fault("It expects a cut of 25 basis points.", text, "25 basis points") is None
    assert fault("It expects a cut of 0.25%.", text, "0.25%") == "0.25%"


def test_a_range_with_one_unit_sign() -> None:
    text = "a target range of 3.50 - 3.75%"
    assert fault("It gives a range of 3.50% to 3.75%.", text, "3.50%", "3.75%") is None
    assert fault("It gives a range of 3.50% to 3.80%.", text, "3.50%", "3.80%") == "3.80%"


def test_the_unit_is_in_the_row_label() -> None:
    assert fault("Unemployment is 6.6%.", RATES, "6.6%") is None


def test_a_table_cell_with_no_unit() -> None:
    assert fault("It has a policy rate of 2.25.", RATES, "2.25") is None
    assert fault("It has a policy rate of 2.25%.", RATES, "2.25%") == "2.25%"


def test_a_number_of_the_header() -> None:
    header = {"text": "Page 7 | 48%\nVolumes rose."}
    assert fault("Volumes rose 48%.", "Volumes rose.", "48%", **header) == "48%"


def test_a_year() -> None:
    assert fault("The 2026 estimate rose.", "We raise our 2026E EBITDA.") is None
    assert fault("The 2027 estimate rose.", "We raise our 2026E EBITDA.") == "2027"


@pytest.mark.parametrize(
    ("sentence", "passage", "number"),
    [
        ("The cost is $36.00.", "a cost of 36 USD", "$36.00"),
        ("The cost is 1.2 million.", "a cost of 1.2mn", "1.2 million"),
        ("It fell 41 per cent.", "a fall of 41%", "41 per cent"),
        ("The multiple is 11.5x.", "we apply 11.5x", "11.5x"),
        ("The change was -12.3%.", "Table 1: Change (%)\nRow | 2025\nCoal | (12.3)", "-12.3%"),
        ("It has 1 234 cars.", "1,234 cars", "1 234"),
    ],
)
def test_the_same_number_in_another_form(sentence: str, passage: str, number: str) -> None:
    assert fault(sentence, passage, number) is None


@pytest.mark.parametrize(
    ("sentence", "passage", "numbers"),
    [
        ("The cost is 36.", "a cost of $36.00", ["36"]),  # no unit
        ("The cost is $36.", "a cost of $36 million", ["$36"]),  # another scale
        ("The cost is $36B.", "a cost of $36", ["$36B"]),  # a unit that the table does not have
        ("It rose 6.2%.", "It rose 6.2%.", []),  # not listed by the writer
        ("Net debt was €5.", "Net debt was $5.", ["€5"]),
        ("FY26 is better.", "2026 is better.", []),  # a fiscal year is not the calendar year
        ("It grew in Q3 2025.", "It grew in Q2 2025.", []),
        ("The value in EUR rose.", "The value rose.", []),
    ],
)
def test_a_number_that_is_not_equal(sentence: str, passage: str, numbers: list[str]) -> None:
    assert fault(sentence, passage, *numbers) is not None


def test_a_passage_that_is_no_number_source_gives_no_number() -> None:
    assert fault("It rose 6.2%.", "It rose 6.2%.", "6.2%", number_source=False) == "6.2%"


def test_a_bare_dollar_sign_with_no_report_currency_equals_only_itself() -> None:
    assert fault("It cost $5.", "It cost $5.", "$5", report_currency=None) is None
    assert fault("It cost US$5.", "It cost $5.", "US$5", report_currency=None) == "US$5"
