"""Check 2: the numbers, the periods and the currency of a sentence."""

from datetime import date
from typing import Any

import pytest

from app.answer.numbers import as_printed, find_numbers, number_fault, with_upsides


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
