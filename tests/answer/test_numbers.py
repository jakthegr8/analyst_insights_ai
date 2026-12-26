"""Check 2: the numbers, the periods and the currency of a sentence."""

from datetime import date
from typing import Any

import pytest

from app.answer.numbers import (
    as_printed,
    find_numbers,
    gives_the_scale,
    number_fault,
    rows_over_values,
    with_column_names,
    with_upsides,
)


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


def test_a_scale_in_brackets_after_the_dollar_sign() -> None:
    for scale, word in (("M", "million"), ("MM", "million"), ("mm", "million"), ("B", "billion")):
        table = f"FYE Dec 31 | 2025A | 2026E\nRevenue (${scale}) | $0.0 | $51.5"
        assert fault(f"The 2026 revenue estimate is $51.5 {word}.", table) is None
        assert fault("The 2026 revenue estimate is $51.5 thousand.", table)
        assert fault("The 2026 revenue estimate is $51.5.", table)


@pytest.mark.parametrize(
    ("sentence", "shown"),
    [
        ("Revenue is USD 51.5 million.", "Revenue is $51.5 million."),
        ("Revenue is US$51.5 million in 2026.", "Revenue is $51.5 million in FY2026."),
        ("Revenue is C$51.5 million.", "Revenue is $51.5 million."),
        ("Revenue is 51.5 million USD.", "Revenue is $51.5 million."),
        ("EBITDA is -4.5 million USD.", "EBITDA is -$4.5 million."),
        # What a passage states as written stays, and so does what no passage states.
        ("Debt is USD 7 million in 2024.", "Debt is USD 7 million in 2024."),
        ("Revenue is USD 52 million in 2027.", "Revenue is USD 52 million in 2027."),
        ("Revenue is EUR 51.5 million.", "Revenue is EUR 51.5 million."),
        ("[[fact:f1]] is not USD 51.5 million.", "[[fact:f1]] is not $51.5 million."),
    ],
)
def test_an_amount_and_a_year_take_the_form_of_the_passage(sentence: str, shown: str) -> None:
    text = (
        "Debt was USD 7 million in 2024.\n"
        "FY Dec | FY2026F\nRevenue ($M) | $51.5\nEBITDA ($M) | ($4.5)"
    )
    passage = {
        "answer_text": text,
        "report_currency": None,
        "report_date": "2025-09-25",
        "number_source": True,
    }
    assert as_printed(sentence, {"RPT000123_v1_0001": passage}, []) == shown


# A table that prints no unit: a rate forecast, and a history of price targets.
BARE = "Forecast | Target | 3M\nQ4:2026 | 2.35 | 2.38\n06 Feb'25 | 480.00 | 3"


@pytest.mark.parametrize(
    ("sentence", "shown"),
    [
        ("The target rate is 2.35% for Q4 2026.", "The target rate is 2.35 for Q4 2026."),
        ("The rate is 2.38 per cent.", "The rate is 2.38."),
        ("The target was USD 480.00.", "The target was 480.00."),
        ("The target was $480.00.", "The target was 480.00."),
        ("The target was 480.00 CAD.", "The target was 480.00."),
        # A whole number is in a table by chance too often, and no cell holds 2.80.
        ("The rate is 3%.", "The rate is 3%."),
        ("The rate is 2.40%.", "The rate is 2.40%."),
        ("The target was USD 480.00 million.", "The target was USD 480.00 million."),
    ],
)
def test_a_unit_that_the_table_does_not_print_is_taken_away(sentence: str, shown: str) -> None:
    passage = {
        "answer_text": BARE,
        "report_currency": None,
        "report_date": "2026-05-11",
        "number_source": True,
    }
    assert as_printed(sentence, {"RPT000123_v1_0001": passage}, []) == shown


@pytest.mark.parametrize(
    ("sentence", "shown"),
    [
        ("The price is $1,870 an ounce.", "The price is US$1,870 an ounce."),
        ("It pays $3.0 billion.", "It pays C$3.0 billion."),
        ("The change is -$2.15.", "The change is -US$2.15."),
        # Two dollars state it, or none does: the sentence stays, and check 2 drops it.
        ("The fee is $40.", "The fee is $40."),
        ("It pays $3.1 billion.", "It pays $3.1 billion."),
        ("It pays US$3.0 billion.", "It pays US$3.0 billion."),
    ],
)
def test_a_bare_dollar_takes_the_sign_of_the_passage(sentence: str, shown: str) -> None:
    text = (
        "Gold is at US$1,870/oz, and it pays C$3.0 billion. The fee is C$40 or US$40.\n"
        "Item | Q4/24\nPrice change (US$/bbl) | -$2.15"
    )
    passage = {
        "answer_text": text,
        "report_currency": None,
        "report_date": "2025-09-25",
        "number_source": True,
    }
    cited = {"RPT000123_v1_0001": passage}
    assert as_printed(sentence, cited, []) == shown
    assert (number_fault(shown, cited, []) is None) == (sentence != shown)


def test_a_unit_stays_where_the_passage_gives_one() -> None:
    text = "Rates\nIndicator | 2025\nPolicy rate (%) | 2.50\nSpread | 2.50"
    passage = {
        "answer_text": text,
        "report_currency": None,
        "report_date": "2026-05-11",
        "number_source": True,
    }
    cited = {"RPT000123_v1_0001": passage}
    assert as_printed("The rate is 2.50%.", cited, []) == "The rate is 2.50%."


def test_an_upside_that_code_calculated_keeps_its_sign() -> None:
    passage = {
        "answer_text": "Price | Target | Upside\n512.40 | 610.00 | 19.0",
        "report_currency": None,
        "report_date": "2026-05-11",
        "number_source": True,
    }
    sentence = "The upside from 512.40 to 610.00 is 19.0%."
    assert as_printed(sentence, {"RPT000123_v1_0001": passage}, []) == sentence


def test_a_fall_states_a_negative_cell() -> None:
    text = "Study | 2020 | 2026 | Change\nAfter-Tax IRR | 41.6% | 29.0% | -1,260 bps"
    assert fault("The IRR decreased by 1,260 basis points.", text) is None
    assert fault("The IRR fell by about 1,260 bps.", text) is None
    assert fault("The IRR rose by 1,260 basis points.", text) == "1,260 basis points"
    assert fault("The IRR decreased by 1,620 basis points.", text)


@pytest.mark.parametrize(
    ("sentence", "cell"),
    [
        ("The rate is 2.35 in Q4 2026.", "Q4:2026"),
        ("The rate is 2.35 on 11 May 2026.", "11-May-26"),
        ("The rate is 2.35 on May 11, 2026.", "11 May'26"),
        ("The rate is 2.35 on 11 May 2026.", "11-May-2026"),
    ],
)
def test_a_period_as_a_table_writes_it(sentence: str, cell: str) -> None:
    table = f"Quarter | Target\n{cell} | 2.35"
    assert fault(sentence, table) is None
    assert fault(sentence.replace("2026", "2027"), table)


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


# A quarter by its last month. The quarters of a fiscal year end in other months.
MONTHS = "Item | Q1 Mar-24 | Q2 Jun-24 | Q4 E Dec-25 | Q1 Sep-26\nSales | 5.1 | 5.2 | 5.4 | 5.5"
QUARTERS = "Item | Q1/25A | Q2/25E\nSales ($M) | 100.5 | 120.0"


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("An updated study is due in Q1 2027.", ". Updated study - Q1/27"),
        ("An updated study is due in Q1/27.", "an updated study in Q1 2027"),
        ("An updated study is due in 2027.", ". Updated study - Q1/27"),
        ("It fell in Q3 2021.", "from Q3'21 to Q3'22"),
        ("It fell in Q3 2021.", "from Q3\u201921 to Q3\u201922"),
        ("It fell in Q3 2024.", "8% YoY in Q3 '24"),
        ("It fell in Q1 2022.", "Item | Q1-22 | Q2-22\nSales | 5.1 | 5.2"),
        ("The rate is 4.25% in Q4 2026.", "Quarter | Target (%)\nQ4:2026 | 4.25"),
        ("It produces in H2 2027.", "to begin producing in H2/27"),
        ("Approval is due in 2Q26.", "expected around 2Q:26."),
        ("Sales were $100.5 million in Q1 2025.", QUARTERS),
        ("Sales are $120.0 million in Q2 2025.", QUARTERS),
        ("The note is of 25Q2.", "a note of Q2 2025"),
        ("It fell in Q2 2025.", "Item | 25Q1 | 2025Q2E\nSales | 5.1 | 5.2"),
        ("It had 310 stores in the second quarter of fiscal year 2025.", "310 stores in 2QFY25"),
        ("Sales were 5.2 in Q2 2024.", MONTHS),
        ("Sales are 5.4 in Q4 2025.", MONTHS),
        # The report is of 25 Sep 2025, and its passage names a quarter alone.
        ("It fell in Q1 2025.", "The shares fell in Q1."),
        ("It fell in Q3 2025.", "The shares fell in Q3 to date."),
    ],
)
def test_a_quarter_in_another_form(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is None


@pytest.mark.parametrize(
    "sentence",
    [
        "Due in Q2 2027.",
        "Due in Q1 2026.",
        "Due in H1 2027.",
        "Due in FY2027.",
        "It drills 27 holes.",
    ],
)
def test_another_quarter(sentence: str) -> None:
    assert fault(sentence, ". Updated study - Q1/27") is not None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("Sales were 5.1 in Q2 2024.", MONTHS),  # the value of the column before
        ("Sales are 5.5 in Q1 2026.", MONTHS),  # a quarter of a fiscal year
        ("It fell in Q4 2025.", "The shares fall in Q4."),  # after the report of Sep 2025
        ("It fell in Q1 2024.", "The shares fell in Q1."),
        ("It fell in Q1 2025.", "The shares fell in Q1/24."),
        ("It fell in Q1 2025.", "The shares fell in Q1 FY24."),
        ("It fell in fiscal year 2025.", "The shares fell in Q2 2025."),
    ],
)
def test_a_quarter_that_the_passage_does_not_state(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is not None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("It is effective May 1, 2026.", "assets effective May 1st, 2026."),
        ("It is effective 1 May 2026.", "assets effective May 1st, 2026."),
        ("It is effective May 1st, 2026.", "assets effective 1 May 2026."),
        ("It is effective May 1.", "assets effective May 1st, 2026."),
        ("It is effective May 1st.", "assets effective May 1, 2026."),
        ("It is effective May 1.", "assets effective May 1st."),
        ("On September 9, 2025, it closed.", "On September 9th, it closed."),  # of the report
        ("On Sept. 9, 2025, it closed.", "It closed on September 9 at last."),
        ("In May 10 holes were drilled.", "It drilled 10 holes in May."),
    ],
)
def test_a_day_in_another_form(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("It is effective May 2, 2026.", "assets effective May 1st, 2026."),
        ("It is effective May 1, 2025.", "assets effective May 1st, 2026."),
        ("It is effective May 2.", "assets effective May 1st, 2026."),
        ("It is effective June 1.", "assets effective May 1st, 2026."),
        ("It rose in May 1%.", "assets effective May 1st, 2026."),
        # The report is of 25 Sep 2025: a later day can be that of another year.
        ("It closes on December 9, 2025.", "It closes on December 9th."),
        ("It closed on September 9, 2025.", "It closed on September 9th, 2024."),
        ("It closed on September 9, 2024.", "It closed on September 9th."),
        ("It closed on September 1, 2025.", "It closed on September 19th."),
    ],
)
def test_another_day(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is not None


def test_an_upside_that_code_can_calculate_again() -> None:
    table = "Share Price (USD) | 40.00\nTarget Price (USD) | 50.00"
    assert (
        fault("The target is USD 50.00 and the price USD 40.00, an upside of 25.0%.", table) is None
    )
    for wrong in (
        "The target is USD 50.00 and the price USD 40.00, an upside of 26.0%.",
        "The target is USD 50.00 and the price USD 40.00, a downside of 25.0%.",
        "The target is USD 50.00, an upside of 25.0%.",
        "The target is USD 60.00 and the price USD 48.00, an upside of 25.0%.",
        "The target of USD 50.00 is 25.0% over USD 40.00.",
    ):
        assert fault(wrong, table) is not None


def test_code_puts_an_upside_in_its_slot() -> None:
    table = "Share Price (USD) | 1,040.00\nTarget Price (USD) | 1,300.00 | 988.00"
    for target, shown in (("1,300.00", "25.0%"), ("988.00", "-5.0%")):
        text = with_upsides(
            f"The target is USD {target} and the price USD 1,040.00, an upside of "
            f"[[upside:{target}/1,040.00]]."
        )
        assert f"an upside of {shown}." in text
        assert fault(text, table) is None
    # The two amounts must stand in the sentence, and a price of 0 fills no slot.
    assert fault(with_upsides("It has an upside of [[upside:1,300.00/1,040.00]]."), table)
    assert with_upsides("[[upside:50/0]]") == "[[upside:50/0]]"


def test_the_heading_over_a_table_gives_its_unit() -> None:
    table = {"answer_text": "FY Dec | FY2026F\nSales | 2,345", "section": "Summary (USD MN)"}
    passage = {**table, "report_currency": None, "number_source": True}
    passages = {"p1": {**passage, "report_date": "2025-07-22"}}
    for right in ("2,345 million USD", "2,345 million", "2,345"):
        assert number_fault(f"Sales are {right}.", passages, []) is None
    assert number_fault("Sales are 2,345 billion USD.", passages, []) is not None


DRILLING = "Hole | From (m) | Interval (m) | Au (g/t)\nH-1 | 120.5 | 40.5 | 3.10"
RESERVES = "Summary (USD MN)\nCategory | Tonnes (Mt) | Zn (kt)\nProven | 3.75 | 140.6"


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("It cut 3.10 g/t over 40.5 meters.", "3.10 g/t over 40.5m, incl. 6.20 g/t"),
        ("It cut 3.10 g/t over 40.5 metres.", "3.10 g/t over 40.5m"),
        ("It cut 3.10 g/t over 40.5m.", "3.10 g/t over 40.5 metres"),
        ("It cut 3.10 g/t over 40.5 m.", "3.10 g/t over 40.5m"),
        ("It drilled 6,120 meters.", "results for 6,120m in eight holes"),
        ("It starts a 30,000-metre program.", "a 30,000m drill program"),
        ("It is 200 to 300 metres deep.", "a depth of 200-300m"),
        ("It cut 40.5 metres from 120.5 metres.", DRILLING),
        ("Reserves are 3.75 million tonnes.", "Reserves total 3.75Mt"),
        ("Reserves are 3.75 million metric tons.", "Reserves total 3.75Mt"),
        ("Reserves are 3.75 Mt.", "Reserves total 3.75 million tonnes"),
        ("Zinc is 140,600 tonnes.", "140.6Kt of zinc"),
        ("It is 1.0 to 1.2 million tonnes.", "1.0-1.2Mt a year"),
        ("It made 48.5 tonnes in 2023.", "48.5t in 2023"),
        ("Reserves are 3.75 million tonnes with 140.6kt of zinc.", RESERVES),
        # `m` is still a scale: the text of a report does not say which of the two it is.
        ("It has 1.2 million shares.", "1.2m shares"),
        ("It made 1.2 million tonnes.", "production of 1.2m tonnes"),
        ("It holds 18.4 million ounces of silver.", "0.90% Pb (18.4Moz Ag, 210Kt Zn)"),
        ("It holds 2,050,000 ounces.", "a resource of 2,050Koz Au"),
        ("It makes 160,000 ounces per year.", "producing ~160 koz/year"),
        ("It has 14 million ounces.", "14mn oz of gold"),
        ("It has 200 to 400 thousand ounces.", "a 200-400 thousand ounce producer"),
        ("It adds 310 million pounds of copper.", "310Mlbs of contained copper"),
        ("It adds 310 million pounds of copper.", "adding 310Mlb of contained copper"),
        ("It has 6.2 billion pounds.", "6.2Blbs in the pit"),
        ("It holds 9.4 million ounces.", "Category | Ounces (Moz Ag)\nP&P | 9.4"),
        ("It made 130 thousand ounces.", "Item | 2025\nOunces Produced (AuEq, Koz) | 130"),
        ("It made 130,000 ounces.", "Item | 2025\nGold produced (000's oz) | 130"),
        ("It cut 0.61 grams per tonne.", "40.5m of 0.61gpt gold"),
        ("It cut 0.61 g/t.", "40.5m of 0.61 grams per tonne"),
    ],
)
def test_a_length_or_a_weight_in_another_form(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("It cut 41.5 metres.", "3.10 g/t over 40.5m"),
        ("It cut 40.5 million metres.", "3.10 g/t over 40.5m"),
        ("It cut 40.5 tonnes.", "3.10 g/t over 40.5m"),
        ("It cut 40.5 metres.", "a cost of $40.5m"),
        ("It cut 40.5 metres.", "a cost of R40.5m"),
        ("It cut 40.5 metres.", "a speed of 40.5m/s"),
        ("It is 200 metres deep.", "a cost of $200-300m"),
        ("Reserves are 3.75 tonnes.", "Reserves total 3.75Mt"),
        ("Reserves are 3.75 tonnes.", RESERVES),
        ("Reserves are 3.75 thousand tonnes.", "Reserves total 3.75Mt"),
        ("Reserves are 3.75 million tons.", "Reserves total 3.75Mt"),  # a short ton is less
        ("Reserves are $3.75 million.", RESERVES),  # the title is not said of the tonnes
        ("The price is for 26 million tonnes.", "26mt"),  # or 26 metric tons
        ("It holds 18.4 thousand ounces.", "18.4Moz Ag"),
        ("It holds 18.4 million tonnes.", "18.4Moz Ag"),
        ("It holds 18.4 million pounds.", "18.4Moz Ag"),
        ("It holds 18.5 million ounces.", "18.4Moz Ag"),
        ("It holds 1.7 thousand ounces.", "a grade of 1.7koz/t"),
        ("It is worth 18.4 million ounces.", "a value of $18.4M"),
        ("It made 1,500 thousand ounces.", "US$ | 2025\nAISC (per oz) | 1,500"),
        ("It made 130 ounces.", "Item | 2025\nGold produced (000's oz) | 130"),
        ("It cut 0.61 tonnes.", "40.5m of 0.61gpt gold"),
    ],
)
def test_another_length_or_weight(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is not None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("The cost is $36.00.", "a cost of 36 USD"),
        ("The cost is 1.2 million.", "a cost of 1.2mn"),
        ("It fell 41 per cent.", "a fall of 41%"),
        ("The multiple is 11.5x.", "we apply 11.5x"),
        ("The change was -12.3%.", "Table 1: Change (%)\nRow | 2025\nCoal | (12.3)"),
        ("It has 1 234 cars.", "1,234 cars"),
        ("Sales are 2,345 in fiscal year 2026.", "FY Dec | FY2026F\nSales | 2,345"),
        ("The target is USD 60 (before: USD 50).", "a revised target of USD60 (Prev USD50)"),
        ("Sales are 2,345 in FY2026.", "FY Dec | FY2025A | FY2026F\nSales | 2,100 | 2,345"),
        ("Sales are 2,345 in FY26F.", "FY Dec | FY2025(A) | FY2026(F)\nSales | 2,100 | 2,345"),
        ("Sales are 2,345 in 2026.", "Item | 2025A | 2026F\nSales | 2,100 | 2,345"),
        ("In the past 12 months it rose 6.2%.", "It rose 6.2% in the past 12 months."),
        ("The P/E is 17.4.", "Item | 2025\nP/E (x) | 17.4"),
        ("The P/E is 17.4x.", "Item | 2025\nP/E (x) | 17.4"),
        ("The value is US$6,120 million.", "Item | Base\nNPV (US$M) | $6,120"),
        ("The value is US$6.12 billion.", "Item | Base\nNPV (US$M) | $6,120"),
        ("The result is -$3,200.", "Item | 2025\nResult | $ (3,200)"),
        ("The target is CAD 21.00.", "We raise our target to C$21.00."),
        ("It commits $450 million.", "Phase 1 | $ in millions | 2024 | Total\n | Fee | *** | $450"),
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
        ("The value in CAD rose.", "The value rose to US$21.00."),
        ("The target is USD 21.00.", "We raise our target to C$21.00."),
        ("The margin is 17.4.", "Item | 2025\nMargin (%) | 17.4"),
        ("The value is C$6,120 million.", "Item | Base\nNPV (US$M) | $6,120"),
        ("The value is US$6,120.", "Item | Base\nNPV (US$M) | $6,120"),
    ],
)
def test_a_number_that_is_not_equal(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is not None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("The target is Rmb35.", "Our target is Rmb30."),
        ("The target is RM3.50.", "Our target is RM3.60."),
        ("EPS is Rs45.2.", "EPS of Rs54.2"),
        ("The target is Rs500.", "Our target is Rs450."),
        ("Sales were W75,000bn.", "sales of W57,000bn"),
        ("Sales were R45m.", "sales of R54m"),
        ("The target is THB35.", "Our target is THB30."),
        ("The target is Rmb35.", "Our target is Rs35."),
        ("The target is Rmb35.", "Our target is $35."),
    ],
)
def test_an_amount_that_stands_on_its_currency(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is not None
    assert fault(passage, passage) is None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("The target is Rmb35.", "Our target is Rmb 35."),
        ("The target is Rmb 35.", "Our target is Rmb35."),
        ("The target is 35 yuan.", "Our target is Rmb35."),
        ("The target is Rmb35.", "Our target is CNY35."),
        ("Sales were W75 trillion.", "sales of W75,000bn"),
        ("Sales were Rmb30bn to Rmb35bn.", "sales of Rmb30-35bn"),
        ("EPS is Rs45.2.", "Table 1: Results (Rs)\nItem | 2025\nEPS | 45.2"),
        ("Sales were Rmb35 million.", "Results (Rmb m)\nItem | 2025\nSales | 35"),
        ("Sales were R500 million.", "Results (Rm)\nItem | 2025\nSales | 500"),
        ("Sales were Rs500 million.", "Results (Rs mn)\nItem | 2025\nSales | 500"),
        ("Sales were Rp12 trillion.", "Sales of Rp12tn"),
        ("Sales were W12 trillion.", "sales of W12tn"),
        ("Sales were THB12 trillion.", "sales of THB12trn"),
        ("Net profit was -Rmb35m.", "Results (Rmb m)\nItem | 2025\nNet profit | (35)"),
    ],
)
def test_the_same_amount_with_a_short_form(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is None


@pytest.mark.parametrize(
    ("sentence", "passage"),
    [
        ("Sales were W15tn.", "sales of W12tn"),
        ("Net profit was Rmb35m.", "Net profit was -Rmb35m."),
    ],
)
def test_a_wrong_amount_with_a_short_form(sentence: str, passage: str) -> None:
    assert fault(sentence, passage) is not None


def test_the_sign_of_the_yen_in_a_report_in_yuan() -> None:
    sentence, passage = "The target is Rmb35.", "Our target is \u00a535."
    assert fault(sentence, passage, report_currency="CNY") is None
    assert fault(sentence, passage, report_currency="JPY") is not None


@pytest.mark.parametrize("title", ["Income statement (USD m)", "USD m except per share", "$m"])
def test_a_title_in_millions_and_rows_that_are_not(title: str) -> None:
    table = (
        f"{title}\nItem | 2024 | 2025E\nRevenue | 1,234 | 3,620\nEPS | 3.62 | 4.10\n"
        "Dividend per share | 1.20 | 1.35\nP/E | 12.5 | 11.0\nNet debt/EBITDA | 2.1 | 1.9\n"
        "Employees | 5,400 | 5,600\nShares outstanding | 210 | 205\nStaff costs | 88 | 90"
    )
    right = (
        "Revenue was USD 1,234 million.", "EPS was USD 3.62.", "EPS was $3.62.",
        "The dividend was USD 1.20.", "The P/E is 12.5.", "Net debt is 2.1 times EBITDA.",
        "It has 5,400 employees.", "It has 210 shares.", "Staff costs were USD 88 million.",
    )  # fmt: skip
    assert [text for text in right if fault(text, table, report_currency="USD")] == []
    wrong = ("Revenue was USD 1,234.", "EPS was USD 3.62 million.", "Staff costs were USD 88.")
    assert all(fault(text, table, report_currency="USD") for text in wrong)


@pytest.mark.parametrize(
    "title",
    [
        "(all figures in $USD M, except per share)",
        "Income Statements (in USD$ M)",
        "US$MM",
        "($USD M) Fiscal Year End",
        "Forecast in US$ MM",
    ],
)
def test_a_title_with_the_scale_after_the_dollar_sign(title: str) -> None:
    table = (
        f"{title}\nItem | 2024 | 2025E\nMkt Cap | 1,234 | 3,620\nShare price | 3.62 | 4.10\n"
        "Discount factor | 0.95 | 0.85\nCustomers | 210 | 205\nFuel cost (cents) | 7.2 | 7.4"
    )
    for right in (
        "The market cap was USD 1,234 million.", "The market cap was US$1.234 billion.",
        "The share price was USD 3.62.", "The discount factor is 0.85.", "It has 205 customers.",
        "Fuel cost 7.4 cents.",
    ):  # fmt: skip
        assert fault(right, table, report_currency=None) is None, right
    for wrong in ("The market cap was USD 1,234.", "The share price was USD 3.62 million."):
        assert fault(wrong, table, report_currency=None), wrong


def test_a_box_with_each_label_over_its_value() -> None:
    box = "Price\n$ 7.30\nMarket Cap ($M):\n$ 410.5\nP/E (x)\n17.4\nResult ($M)\n(2.5)\nIt rose."
    for right in (
        "The price is $7.30.", "The market cap is $410.5 million.", "The P/E is 17.4x.",
        "The result is -$2.5 million.",
    ):  # fmt: skip
        assert fault(right, box) is None, right
    assert fault("The price is $7.30 million.", box) == "$7.30 million"
    assert fault("The market cap is $410.5 billion.", box) == "$410.5 billion"


def test_a_dollar_sign_before_a_word_is_no_scale() -> None:
    table = "Item | 2025E\nM&A budget (C$ M&A) | 45.5\nRate (US$/Mt) | 12.5"
    assert fault("The budget is C$45.5.", table) is None
    assert fault("The budget is C$45.5 million.", table) is not None


def test_a_title_that_is_not_said_of_every_row() -> None:
    table = (
        "($MM's unless specified) | Q2/25E | 2025E\nRevenue | 1,234 | 3,620\nJets sold | 38 | 171"
    )
    for right in (
        "Revenue is $3,620 million.",
        "It sells 171 jets.",
        "It sells 38 jets in Q2 2025.",
    ):
        assert fault(right, table) is None
    assert fault("Revenue is $3,620.", table) == "$3,620"
    assert fault("It sells 171 jets.", table.replace(" unless specified", "")) == "171"


@pytest.mark.parametrize(
    "word",
    "Q3 H1 1H 5G 4G Covid19 COVID-19 B2B B2C G7 G20 CO2 A320 B737 K8 M25 W2 R2 R12 R134a MP3 E85 "
    "COP28 PM10 ZZ35 ZZRL1 RPT000123 RPT000123_v1_0003 S&P500 ARM64 FTSE100 TIER1 rs1234 FY25 "
    "4Q25 Q3FY25 3Q25E".split(),
)
def test_a_word_with_a_digit_is_no_amount(word: str) -> None:
    """These words are read as before the short forms of a currency were: no amount in them."""
    assert [n.text for n in find_numbers(word)] == {
        "1H": ["1H"], "5G": ["5G"], "4G": ["4G"], "COVID-19": ["19"]
    }.get(word, [])  # fmt: skip
    if word not in ("1H", "5G", "4G", "COVID-19", "FY25", "4Q25", "Q3FY25", "3Q25E"):
        assert fault(f"Demand for {word} rose.", "Demand rose.") is None


@pytest.mark.parametrize(
    "header",
    [
        "USD m",
        "(USD m)",
        "Income statement (USD m)",
        "EUR m",
        "USDm",
        "$ m",
        "$m",
        "USD mn",
        "CHF m,",
    ],
)
def test_a_header_with_a_currency_code_and_a_scale(header: str) -> None:
    table = f"{header}\nItem | 2024 | 2025E\nRevenue | 1,234 | 3,620"
    code = "EUR" if "EUR" in header else "CHF" if "CHF" in header else "USD"
    assert fault(f"Revenue was {code} 1,234 million.", table) is None
    assert fault(f"Revenue was {code} 1.234 billion.", table) is None
    assert fault(f"Revenue was {code} 1,234.", table) is not None


@pytest.mark.parametrize("header", ["USD k", "USDk", "$ k", "(USD k)"])
def test_a_header_in_thousands(header: str) -> None:
    table = f"{header}\nItem | 2024 | 2025E\nRevenue | 1,234 | 3,620"
    assert fault("Revenue was USD 1.234 million.", table) is None
    assert fault("Revenue was USD 1,234.", table) is not None


@pytest.mark.parametrize(
    "header",
    ["USD", "USD margin", "USD market value", "USD kilo", "USD m2", "USD m\u00b2", "USD per m",
     "Change in USD m/m", "USD m-o-m", "USD, m", "USD M&A"],
)  # fmt: skip
def test_a_header_with_another_word_is_no_scale(header: str) -> None:
    table = f"{header}\nItem | 2024 | 2025E\nPrice | 1,234 | 3,620"
    assert fault("The price was USD 1,234.", table) is None
    assert fault("The price was USD 1,234 million.", table) is not None


@pytest.mark.parametrize(
    "header", ["Length (km)", "Length, m2", "Thermal conductivity (W m-1)", "(k)"]
)
def test_a_header_with_metres_or_a_note_is_no_scale(header: str) -> None:
    table = f"{header}\nItem | 2024 | 2025E\nLine | 1,234 | 3,620"
    assert fault("The value was 1,234.", table) is None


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


# A rate table as a report prints it: a wide one, with the terms and the quarters in short form.
YIELDS = """Forecast summary
Sampleland |  |  |  |
Quarter | Target | 3M | 5Y | 10Y
25-Sep-25 | 1.50 | 1.53 | 2.10 | 2.40
Q4:2025 | 1.50 | 1.55 | 2.20 | 2.45
Q1:2026 | 1.75 | 1.70 | 2.25 | 2.50"""
QUARTERS = """ | 2026 |  | 2027 |  | 2027F
 | Q3 | Q4 | Q3 | Q4 |
Two-year | 2.80 | 2.65 | 2.45 | 2.50 | 2.51"""


def test_a_model_reads_each_value_with_the_header_of_its_column() -> None:
    title, country, header, *rows = with_column_names(YIELDS, "2025-09-25").split("\n")
    assert [title, country, header] == YIELDS.split("\n")[:3]
    assert rows[1] == "Q4:2025 | Target: 1.50 | 3M: 1.55 | 5Y: 2.20 | 10Y: 2.45"
    # The level on the day of the report is no forecast.
    assert rows[0].startswith("25-Sep-25 (day of the report, no forecast) | Target: 1.50 | ")
    assert "day of the report" not in with_column_names(YIELDS, "2025-09-24")
    # A year stands once over its quarters.
    assert with_column_names(QUARTERS, "2025-09-25").endswith(
        "Two-year | 2026 Q3: 2.80 | 2026 Q4: 2.65 | 2027 Q3: 2.45 | 2027 Q4: 2.50 | 2027F: 2.51"
    )


def test_a_second_header_further_down_counts_for_the_rows_below_it() -> None:
    table = (
        "Alpha | 2023 | 2024 | 2025\nRevenue | 1 | 2 | 3\n"
        "Beta | 2024 | 2025 | 2026\nRevenue | 4 | 5 | 6"
    )
    assert with_column_names(table, "2025-09-25").split("\n")[1:] == [
        "Revenue | 2023: 1 | 2024: 2 | 2025: 3",
        "Beta | 2024 | 2025 | 2026",
        "Revenue | 2024: 4 | 2025: 5 | 2026: 6",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Prose with 2.45 and no table.",
        "Rating | Buy | Sector | Rail\nPrice | 5.40 | Cap | 300",  # names beside their values
        "Rating | Buy\nPrice | 5.40",
        "Price | 5.40 | 5.60 | 5.80",  # no header
    ],
)
def test_a_text_that_gets_no_column_names(text: str) -> None:
    assert with_column_names(text, "2025-09-25") == text


def test_rows_of_days_alone_are_a_history() -> None:
    history = "Date | Price | Target | Upside (%)\n25-Sep-25 | 5.40 | 6.00 | 11.1"
    assert with_column_names(history, "2025-09-25").endswith(
        "\n25-Sep-25 | Price: 5.40 | Target: 6.00 | Upside (%): 11.1"
    )


@pytest.mark.parametrize(
    "sentence",
    [
        "The 10-year yield is 2.45 for Q4 2025.",
        "The 10Y yield is 2.50 in the first quarter, after 2.45 for Q4 2025.",
        "The 3-month rate is 1.70 for Q1 2026.",
        "The target rate is 1.75 for Q1 2026.",
        "The 10-year yield rises to 2.50 in Q1 2026 from 2.45 in Q4 2025.",
        "The 10-year yield is 2.50 for Q1 2026, up from 2.45 in the previous quarter.",
        "The 10-year yield is 2.45 at the end of 2025.",
    ],
)
def test_a_value_of_the_column_and_the_row_that_the_sentence_names(sentence: str) -> None:
    assert fault(sentence, YIELDS) is None


@pytest.mark.parametrize(
    ("sentence", "wrong"),
    [
        ("The 10-year yield is 2.20 for Q4 2025.", "2.20"),  # the 5-year value
        ("The 5-year yield is 2.45 for Q4 2025.", "2.45"),
        ("The 10-year yield is 2.40 for Q4 2025.", "2.40"),  # the row of another day
        ("The 10-year yield is 2.50 for Q4 2025.", "2.50"),
        ("The 3-month rate is 1.55 for Q1 2026, up from 1.53 a quarter ago.", None),
        ("The 7-year yield is 2.45 for Q4 2025.", "7"),
        ("The 10-month rate is 2.45 for Q4 2025.", "10"),
    ],
)
def test_a_value_of_another_column_or_row(sentence: str, wrong: str | None) -> None:
    assert fault(sentence, YIELDS) == wrong


def test_a_quarter_under_the_year_of_its_header() -> None:
    assert fault("The two-year yield is 2.50 for Q4 2027.", QUARTERS) is None
    assert fault("The two-year yield is 2.65 for Q4 2027.", QUARTERS) == "2.65"
    assert fault("The two-year yield is 2.50 for Q1 2027.", QUARTERS) == "Q1 2027"


def test_a_number_below_zero_in_the_brackets_of_its_table() -> None:
    table = "Year over year | 3Q24 | 4Q24\nSearch interest | 5.1% | (12.3%)\nFares | 2.0% | 5.1%"
    held = {"answer_text": table, "report_currency": "USD", "number_source": True}
    passages = {"a": {**held, "report_date": "2025-07-07"}}

    def printed(sentence: str) -> str:
        return as_printed(sentence, passages, [])

    assert printed("In 4Q24 it was (12.3%).") == "In 4Q24 it was -12.3%."
    assert fault("In 4Q24 it was -12.3%.", table) is None
    assert fault(printed("In 3Q24 it was (12.3%)."), table)  # the value of another quarter
    # A number that the table prints above zero stands in brackets for another reason.
    assert printed("Interest rose in 3Q24 (5.1%).") == "Interest rose in 3Q24 (5.1%)."
    assert printed("In 4Q24 it was 12.3%.") == "In 4Q24 it was 12.3%."


def test_the_passage_that_gives_an_amount_its_scale() -> None:
    def held(document_id: str, answer_text: str) -> dict[str, Any]:
        return {
            "document_id": document_id,
            "answer_text": answer_text,
            "report_currency": "USD",
            "number_source": True,
        }

    bare = {"a": held("RPT1", "Company | 2024 | 2025E\nSample Rail | $1,234 | $3,620")}
    sent = {**bare, "b": held("RPT2", MILLIONS), "c": held("RPT1", MILLIONS)}
    assert gives_the_scale("The 2025 revenue estimate is $3,620 million.", bare, sent) == ["c"]
    # Another scale, another year, and an amount that the cited passage does not print.
    assert gives_the_scale("The 2025 revenue estimate is $3,620 billion.", bare, sent) == []
    assert gives_the_scale("The 2024 revenue estimate is $3,620 million.", bare, sent) == []
    assert gives_the_scale("Revenue is $3,620 million.", {"d": held("RPT1", "None.")}, sent) == []
    assert gives_the_scale("Revenue is $3,620.", bare, sent) == []
    assert gives_the_scale("Revenue is $3,620 million.", {"c": sent["c"]}, sent) == []


def test_the_heading_over_a_passage_names_its_period() -> None:
    prices = "ZZRL | 41.2%\nZZPL | 38.6%"
    sentence = "In Q2 2025 the share price of ZZRL rose 41.2%."
    assert fault(sentence, prices) == "Q2 2025"
    assert fault(sentence, prices, section="Q2/25 share price performance") is None


def test_the_header_of_a_table_that_marks_none() -> None:
    title, years = ["Model (in $M)", "", ""], ["Estimates:", "2025", "2026E"]
    revenue = ["Revenue", "1,234", "1,310"]
    assert rows_over_values([title, years, revenue]) == 2
    assert rows_over_values([title, years, ["Key drivers", "", ""], revenue]) == 2
    assert rows_over_values([revenue, revenue]) == 0
    assert rows_over_values([title, years]) == 0  # no values: nothing says what is a header
    assert rows_over_values([["Term", "Meaning", ""]] * 9 + [revenue]) == 0


def test_a_quarter_written_as_one_word_over_a_column() -> None:
    table = "Fares | 3Q24 | 4Q24 | Q125 | Q225\nIndex | 5.1% | (3.7%) | 1.2% | 6.4%"
    named = with_column_names(table, "2025-07-07").split("\n")
    assert named[1] == "Index | 3Q24: 5.1% | 4Q24: (3.7%) | Q1/25: 1.2% | Q2/25: 6.4%"
    assert fault("The index was 6.4% in 2Q25.", table) is None
    assert fault("The index was 1.2% in 2Q25.", table) == "1.2%"


def test_the_target_before_an_arrow_and_after_it() -> None:
    box = "ZZRL; CAD 9.75\nPrice Target CAD 12.00 ↓ 14.00"
    assert fault("The target is CAD 12.00, down from CAD 14.00.", box) is None
    assert fault("The target is CAD 12.00, down from USD 14.00.", box) == "USD 14.00"
    assert fault("The target is CAD 12.00, down from CAD 15.00.", box) == "CAD 15.00"
    assert fault("The volume is CAD 14.00.", "Price CAD 12.00, volume 14.00")
