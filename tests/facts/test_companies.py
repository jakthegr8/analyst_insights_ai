"""Company matching (docs/specs/06-answering.md, D-17)."""

import pytest

from app.facts.companies import find_companies, title_keys
from app.policy import snapshot
from app.policy.snapshot import SnapshotStale
from app.ports import Ports
from contracts.ports import FileStore
from tests.facts.catalogue import BANK, HOLDINGS, PIPELINES, RAIL, ZINC, put_rows, rows_of

Found = list[tuple[str, tuple[str, ...], str]]


def found(text: str) -> Found:
    mentions = find_companies(text)
    assert all(text[m.start : m.end] == m.text for m in mentions)
    assert mentions == sorted(mentions, key=lambda m: m.start)
    return [(m.text, m.company_keys, m.strength) for m in mentions]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The key ZZRL:XZZA is exact", [("ZZRL:XZZA", (RAIL,), "strong")]),
        ("Rating on ZZRL?", [("ZZRL", (RAIL,), "strong")]),
        ('("ZZRL", ZZPL)', [("ZZRL", (RAIL,), "strong"), ("ZZPL", (PIPELINES,), "strong")]),
        ("ZZBK's target", [("ZZBK", (BANK,), "strong")]),
        ("ZZBK: loans slow", [("ZZBK", (BANK,), "strong")]),
        ("ZZRLX and XZZRL", []),
        ("our view on SAMPLE  bank co", [("SAMPLE  bank co", (BANK,), "strong")]),
        ("Sample Bank Company", [("Sample Bank", (BANK,), "strong")]),
        ("Sample Banking", []),
        ("Sample Railway grew", [("Sample Railway", (RAIL,), "strong")]),
        # The longest mention counts, and a name of two companies gives both.
        ("Sample Rail Co. grew", [("Sample Rail Co.", (RAIL,), "strong")]),
        ("Sample Rail Holdings grew", [("Sample Rail Holdings", (HOLDINGS,), "strong")]),
        ("Sample Rail grew", [("Sample Rail", (RAIL, HOLDINGS), "strong")]),
        # A short ticker.
        ("About $ZZ now", [("ZZ", (ZINC,), "strong")]),
        ("ZZ is a mine", [("ZZ", (ZINC,), "weak")]),
        ("zz is a sleep", []),
        ("", []),
    ],
)
async def test_the_matching_rule(files: FileStore, text: str, expected: Found) -> None:
    assert found(text) == expected


async def test_a_ticker_that_is_also_a_common_word(files: FileStore) -> None:
    """Scenario: A ticker that is also a common word: the match is weak, so it needs the router."""
    assert found("a word like zzbk in a sentence") == [("zzbk", (BANK,), "weak")]


async def test_a_plain_word_is_no_ticker(files: FileStore) -> None:
    """Scenario: A plain word of a question. In capitals the ticker still counts."""
    row = {
        **(await rows_of(files, "companies.jsonl"))[0],
        "ticker": "ARE",
        "company_key": "ARE:XZZA",
    }
    row |= {"name": "Sample Estates Co.", "aliases": []}
    await put_rows(files, "companies.jsonl", [*await rows_of(files, "companies.jsonl"), row])
    await snapshot.refresh()
    assert found("What are the main risks? Are they new?") == []
    assert found("What is the target of ARE?") == [("ARE", ("ARE:XZZA",), "strong")]


async def test_a_ticker_in_lower_case(files: FileStore) -> None:
    assert found("what is our rating on zzrl?") == [("zzrl", (RAIL,), "weak")]


async def test_a_short_ticker(files: FileStore) -> None:
    assert found("Sample Zinc Co. (ZZ)") == [
        ("Sample Zinc Co.", (ZINC,), "strong"),
        ("ZZ", (ZINC,), "strong"),
    ]
    assert not [m for m in find_companies("ZZ alone") if m.strength == "strong"]
    # The name in the same text supports the ticker, at any place.
    assert found("ZZ rose. Sample Zinc said so.")[0] == ("ZZ", (ZINC,), "strong")


async def _list_company(files: FileStore, ticker: str, name: str) -> str:
    rows = await rows_of(files, "companies.jsonl")
    key = f"{ticker}:XZZA"
    row = rows[0] | {"company_key": key, "ticker": ticker, "name": name, "aliases": []}
    await put_rows(files, "companies.jsonl", [*rows, row])
    await snapshot.refresh()
    return key


@pytest.mark.parametrize(
    "text",
    [
        "Market cap (US$B)",
        "Net value ($B) | 1.00",
        "Net sales (B) | 2.00",
        "under section 1(a)(B) of the rules",
        "ZZHB/B CN | Outperform | TSX: ZZHB/B CN",
    ],
)
async def test_one_letter_is_no_company_without_its_name(files: FileStore, text: str) -> None:
    """Scenario: A ticker of one letter: billions, a column, a clause or a class of shares."""
    key = await _list_company(files, "B", "Sample Harbour Co.")
    assert {m.strength for m in find_companies(text)} == {"weak"}
    assert ("B", (key,), "strong") in found(f"{text} | Sample Harbour")


async def test_a_ticker_that_is_also_an_abbreviation(files: FileStore) -> None:
    """Scenario: A ticker that is also an abbreviation."""
    key = await _list_company(files, "COO", "Sample Harbour Co.")
    officer = 'She was promoted to COO in 2022. The operating officer ("COO") reports to the board.'
    assert found(officer) == [("COO", (key,), "weak")] * 2
    for real in (
        "Sample Harbour: COO rose",
        "$COO rose",
        "Harbour (COO)",
        "Harbour (COO-T) rose",
        "Harbour (COO-NYSE, an analyst)",
        "Harbour (COO:TSXV)",
        "TSX: COO",
        "COO CN rose",
    ):
        assert ("COO", (key,), "strong") in found(real), real


async def test_a_text_that_spells_out_the_letters_of_a_ticker(files: FileStore) -> None:
    """Scenario: A text that spells out the letters of a ticker."""
    key = await _list_company(files, "SHA", "Sample Harbour Co.")
    strong, weak = ("SHA", (key,), "strong"), ("SHA", (key,), "weak")
    for words in (
        "the State Health Agency (SHA)",
        "the state-health agency (“SHA”)",
        "the State of Health and Agency (SHA)",
    ):
        assert found(f"SHA said so. In May {words} approved it.") == [weak, weak], words
    spelled = "the State Health Agency (SHA) approved it."
    assert strong in found(f"{spelled} Sample Harbour rose.")
    assert strong in found(f"{spelled} TSX: SHA rose.")
    assert strong in found(f"{spelled} Harbour (SHA) rose.")
    # Without the words that spell it, or with others, it is the ticker.
    for real in (
        "SHA approved it",
        "Harbour (SHA)",
        "State Agency (SHA)",
        "State | Health Agency (SHA)",
    ):
        assert found(real) == [strong], real


async def test_a_ticker_listed_on_two_exchanges(files: FileStore) -> None:
    rows = await rows_of(files, "companies.jsonl")
    second = rows[0] | {"company_key": "ZZRL:XZZB", "exchange": "XZZB", "name": "Sample Other Co."}
    await put_rows(files, "companies.jsonl", [*rows, second | {"aliases": []}])
    await snapshot.refresh()
    assert found("ZZRL") == [("ZZRL", (RAIL, "ZZRL:XZZB"), "strong")]
    assert found("ZZRL:XZZB") == [("ZZRL:XZZB", ("ZZRL:XZZB",), "strong")]


async def test_no_text_is_searched_without_a_company_list(ports: Ports) -> None:
    await snapshot.startup()
    with pytest.raises(SnapshotStale):
        find_companies("Sample Bank Co.")
    await snapshot.shutdown()


async def test_the_keys_of_a_title_follow_the_company_list(files: FileStore) -> None:
    """The keys are kept, and a company that enters the list still closes an older report."""
    title = "Sample Harbour Co.: a first look"
    assert title_keys(title) == title_keys(title) == ()
    rows = await rows_of(files, "companies.jsonl")
    harbour = {"company_key": "ZZHB:XZZA", "ticker": "ZZHB", "name": "Sample Harbour Co."}
    await put_rows(files, "companies.jsonl", [*rows, {**rows[0], **harbour, "aliases": []}])
    await snapshot.refresh()
    assert title_keys(title) == ("ZZHB:XZZA",)
    await snapshot.shutdown()
    with pytest.raises(SnapshotStale):
        title_keys(title)
