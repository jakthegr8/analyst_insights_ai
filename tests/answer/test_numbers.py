"""Check 2: the numbers, the periods and the currency of a sentence."""

from datetime import date
from typing import Any

import pytest

from app.answer.numbers import number_fault


def fault(sentence: str, answer_text: str, **passage: Any) -> str | None:
    """What fails, when the claim cites one passage with this text."""
    held = {
        "answer_text": answer_text,
        "text": answer_text,
        "report_currency": "USD",
        "report_date": date(2025, 9, 25).isoformat(),
        "number_source": True,
        **passage,
    }
    return number_fault(sentence, {"RPT000123_v1_0001": held}, [])


MILLIONS = "Table 1: Results\n$ millions | 2024 | 2025E\nRevenue | 1,234 | 3,620"
RATES = (
    "Table 1: Rates\nIndicator | 2025 | 2026\n"
    "Unemployment rate (%) | 6.4 | 6.6\nPolicy rate | 2.50 | 2.25"
)


def test_the_scale_changes() -> None:
    assert fault("Revenue was $1.234 billion.", MILLIONS) is None
    assert fault("Revenue was $1.23 billion.", MILLIONS)


def test_a_scale_letter_on_the_number() -> None:
    text = "It bought back 5MM shares for $1.2B, at 400K a day, and added 265MW."
    assert fault("It bought back 5 million shares.", text) is None
    assert fault("It paid $1.2 billion.", text) is None
    assert fault("It bought 400 thousand shares a day.", text) is None
    assert fault("It paid $1.2 million.", text) == "$1.2 million"
    assert fault("It added 265 million.", text) == "265 million"  # MW is no scale
    # The same unit after a space is the same unit. Another unit, or none, is not.
    assert fault("It added 265 MW.", text) is None
    assert fault("It added 265MW.", "It added 265 MW of power.") is None
    assert fault("It added 265 GW.", text) == "265"
    assert fault("It added 265.", text) == "265"


def test_a_rounded_number() -> None:
    assert fault("It rose to 39%.", "The margin rose to 39.4%.") == "39%"


def test_percent_and_points() -> None:
    text = "margin rose 2 points to 41%"
    assert fault("The margin rose 2%.", text) == "2%"
    assert fault("The margin rose 2 percentage points.", text) is None


def test_basis_points() -> None:
    text = "We expect a cut of 25bp."
    assert fault("It expects a cut of 25 basis points.", text) is None
    assert fault("It expects a cut of 0.25%.", text) == "0.25%"


def test_a_range_with_one_unit_sign() -> None:
    text = "a target range of 3.50 - 3.75%"
    assert fault("It gives a range of 3.50% to 3.75%.", text) is None
    assert fault("It gives a range of 3.50% to 3.80%.", text) == "3.80%"


def test_the_unit_is_in_the_row_label() -> None:
    assert fault("Unemployment is 6.6%.", RATES) is None


def test_a_table_cell_with_no_unit() -> None:
    assert fault("It has a policy rate of 2.25.", RATES) is None
    assert fault("It has a policy rate of 2.25%.", RATES) == "2.25%"


def test_a_number_of_the_header() -> None:
    header = {"text": "Page 7 | 48%\nVolumes rose."}
    assert fault("Volumes rose 48%.", "Volumes rose.", **header) == "48%"


def test_a_year() -> None:
    assert fault("The 2026 estimate rose.", "We raise our 2026E EBITDA.") is None
    assert fault("The 2027 estimate rose.", "We raise our 2026E EBITDA.") == "2027"


def test_a_month_with_the_year_of_the_report() -> None:
    """The report is of 25 Sep 2025. Its passage names a month alone."""
    closed = "It follows the August close of the deal."
    assert fault("The deal closed in August 2025.", closed) is None
    assert fault("The deal closed in August 2024.", closed) == "August 2024"  # another year
    assert fault("The deal closed in July 2025.", closed) == "July 2025"  # another month
    # A month after the report date can be that of another year: it is not taken.
    assert fault("It closes in December 2025.", "It closes in December.") == "December 2025"
    # Only the name of the month counts: "Market" is not March, and "may" is not May.
    other = "Market share rose. The margin may rise in the Maritime region."
    assert fault("The deal closed in March 2025.", other) == "March 2025"
    assert fault("The deal closed in May 2025.", other) == "May 2025"
    assert fault("The deal closed in Sep 2025.", "It closed in Sept.") is None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("The cost is $36.00.", "a cost of 36 USD"),
        ("The cost is 1.2 million.", "a cost of 1.2mn"),
        ("It fell 41 per cent.", "a fall of 41%"),
        ("The multiple is 11.5x.", "we apply 11.5x"),
        ("The change was -12.3%.", "Table 1: Change (%)\nRow | 2025\nCoal | (12.3)"),
        ("It has 1 234 cars.", "1,234 cars"),
        ("In the past 12 months it rose 6.2%.", "It rose 6.2% in the past 12 months."),
    ],
)
def test_the_same_number_in_another_form(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("The cost is 36.", "a cost of $36.00"),  # no unit
        ("The cost is $36.", "a cost of $36 million"),  # another scale
        ("The cost is $36B.", "a cost of $36"),  # a unit that the table does not have
        ("Net debt was €5.", "Net debt was $5."),
        ("FY26 is better.", "2026 is better."),  # a fiscal year is not the calendar year
        ("It grew in Q3 2025.", "It grew in Q2 2025."),
        ("The value in EUR rose.", "The value rose."),
    ],
)
def test_a_number_that_is_not_equal(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is not None


def test_a_number_that_only_another_passage_states() -> None:
    """A claim lists no numbers: code finds them in the sentence, and the cited passages decide."""
    assert fault("It rose 6.2%.", "It rose 6.2%.") is None
    other = {"answer_text": "It rose 6.2%.", "report_currency": "USD", "number_source": True}
    cited = {"answer_text": "Volumes rose.", "report_currency": "USD", "number_source": True}
    dated = {"text": "", "report_date": "2025-09-25"}
    assert number_fault("It rose 6.2%.", {"p1": cited | dated}, []) == "6.2%"
    assert number_fault("It rose 6.2%.", {"p1": cited | dated, "p2": other | dated}, []) is None


def test_a_passage_that_is_no_number_source_gives_no_number() -> None:
    assert fault("It rose 6.2%.", "It rose 6.2%.", number_source=False) == "6.2%"


def test_a_bare_dollar_sign_with_no_report_currency_equals_only_itself() -> None:
    assert fault("It cost $5.", "It cost $5.", report_currency=None) is None
    assert fault("It cost US$5.", "It cost $5.", report_currency=None) == "US$5"
