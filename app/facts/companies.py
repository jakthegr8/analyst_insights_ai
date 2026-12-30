"""Company matching (decision D-17).

The matching rule: docs/specs/06-answering.md. The loader, the question checks
and the sentence checks all call `find_companies`.
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Literal

from app.models.input import Company
from app.policy.snapshot import Snapshot, SnapshotStale, current_lists, was_read

_WORD = re.compile(r"\w+")
_SUFFIX = re.compile(r"[,\s]+(co|inc|ltd|corp)\.?$", re.IGNORECASE)

# Tickers of 3 letters or more that are also plain words. Not in capitals, each is the word: a
# question holds one far more often than it means the company.
# shortcut: a fixed list, add a word when a turn record shows it taken for a company.
_PLAIN_WORDS = frozenset(
    "all and any are big can car cost day dow fast for free fun gold has key life live love low "
    "main net new next nice now oil one open ore out pay pet plan play post real run "
    "see shop side sun tap team the tip top toy true two use vet war way well you".split()
)
# Tickers of 3 letters or more that a report also writes for something else, as the office of a
# person or a series of reports. Each one needs the support that a short ticker needs.
# shortcut: a fixed list, add a word when a report shows it taken for a company.
_ABBREVIATIONS = frozenset("cco ceo cfo cio cmo coo cro cto scr".split())

# An exchange beside a ticker: "TSX: ZZ", "ZZ:NYSE", "ZZ-T", "ZZ CN".
_EXCHANGE_BEFORE = re.compile(r"\b(?:TSXV?|NYSE|NASDAQ|CSE)\s?[:\-]\s?$", re.IGNORECASE)
_CLOSES = re.compile(r"\W?\)")
_EXCHANGE_AFTER = re.compile(r"[:\-](?:TSXV?|NYSE|NASDAQ|CSE|[TVNQ])\b|\.TO\b| CN\b")


@dataclass(frozen=True)
class CompanyMention:
    start: int  # index of the first character of the mention in the text
    end: int  # index after its last character
    text: str  # the mention as written
    company_keys: tuple[str, ...]  # every company that it matches; more than one needs a choice
    strength: Literal["strong", "weak"]


_Kind = Literal["key", "ticker", "name"]


@dataclass(frozen=True)
class _Form:
    """One way to write one company."""

    kind: _Kind
    pattern: re.Pattern[str]
    company_key: str


# The first word of a form, in lower case, to the forms that start with it.
_Index = dict[str, list[_Form]]
_built: tuple[tuple[Company, ...], _Index] = ((), {})


def _name_pattern(name: str) -> str:
    suffix = _SUFFIX.search(name)
    stem = name[: suffix.start()] if suffix else name
    words = r"\s+".join(re.escape(word) for word in stem.split())
    words = re.sub("['’]", "['’]", words)
    return words + (rf"(?:,?\s+{suffix[1]}\.?)?" if suffix else "")


def _index(companies: tuple[Company, ...]) -> _Index:
    """The forms of every company. Built again when the company list was read again."""
    global _built
    if _built[0] is companies:
        return _built[1]
    index: _Index = defaultdict(list)

    def add(kind: _Kind, form: str, pattern: str, key: str) -> None:
        if first := _WORD.match(form):
            whole = re.compile(rf"{pattern}(?!\w)", 0 if kind == "key" else re.IGNORECASE)
            index[first[0].lower()].append(_Form(kind, whole, key))

    for company in companies:
        key = company.company_key
        add("key", key, re.escape(key), key)
        add("ticker", company.ticker, re.escape(company.ticker), key)
        for name in (company.name, *company.aliases):
            form = re.sub(r"^\W+", "", name).rstrip()  # a match starts at a word
            add("name", form, _name_pattern(form), key)
    _built = (companies, dict(index))
    return _built[1]


def _supported(text: str, start: int, end: int) -> bool:
    """A ticker with an exchange beside it, directly after `$`, or in brackets.

    Nothing but the name supports one letter: "($B)" is billions, "(B)" is a column or a clause,
    and "ZZ/B CN" is a class of the shares of another company.
    """
    before, after = text[start - 1 : start], text[end : end + 1]
    return end - start > 1 and (
        before == "$"
        or f"{before}{after}" in ("()", "[]", "{}")
        or _EXCHANGE_BEFORE.search(text[max(0, start - 10) : start]) is not None
        or _EXCHANGE_AFTER.match(text, end) is not None
    )


def _spelled_out(text: str, start: int, end: int) -> bool:
    """Whether the words before the brackets spell the letters: "Chief Operating Officer (COO)"."""
    ticker = text[start:end]
    if len(ticker) < 3 or not ticker.isalpha() or not _CLOSES.match(text, end):
        return False
    small = r"(?:(?:of|and|for|the|in|&)\s+)*"
    words = rf"[\s\-]+{small}".join(rf"{letter}\w+" for letter in ticker)
    before = text[max(0, start - 120) : start]
    return re.search(rf"(?<!\w){words}\s*\(\W?$", before, re.IGNORECASE) is not None


def find_companies(text: str) -> list[CompanyMention]:
    """Every mention of a company of the company list in `text`, in text order.

    A token ends where no letter, digit or underscore follows, so "ZZRL's" and "ZZRL:" match as
    well. A mention inside a longer one does not count: "Sample Rail" in "Sample Rail Holdings".

    Raises `SnapshotStale` when no valid company list was read since the start: a text would
    then look as if it named no company.
    """
    if not was_read("companies"):
        raise SnapshotStale
    index = _index(current_lists().companies)
    found = [
        (match.start(), match.end(), form)
        for word in _WORD.finditer(text)
        for form in index.get(word[0].lower(), ())
        if (match := form.pattern.match(text, word.start()))
    ]
    named = {form.company_key for _, _, form in found if form.kind == "name"}

    # `European Medicines Agency (EMA)`: in this text the letters are no ticker, unless one of them
    # has an exchange or `$` beside it.
    spelled = {
        (start, end)
        for start, end, form in found
        if form.kind == "ticker" and _spelled_out(text, start, end)
    }
    letters = {text[start:end] for start, end in spelled}

    # Place in the text to the companies found there, for each strength.
    strong: dict[tuple[int, int], list[str]] = defaultdict(list)
    weak: dict[tuple[int, int], list[str]] = defaultdict(list)
    for start, end, form in found:
        keys = strong
        if form.kind == "ticker":
            ticker = text[start:end]
            short = end - start < 3
            if ticker != ticker.upper():
                if short or ticker.lower() in _PLAIN_WORDS:
                    continue
                keys = weak
            elif (
                (short or ticker.lower() in _ABBREVIATIONS or ticker in letters)
                and form.company_key not in named
                and ((start, end) in spelled or not _supported(text, start, end))
            ):
                keys = weak
        if form.company_key not in keys[start, end]:
            keys[start, end].append(form.company_key)

    mentions = [
        CompanyMention(start, end, text[start:end], tuple(keys), "strong")
        for (start, end), keys in strong.items()
    ] + [
        CompanyMention(start, end, text[start:end], tuple(keys), "weak")
        for (start, end), keys in weak.items()
        if (start, end) not in strong
    ]
    mentions = [
        one
        for one in mentions
        if not any(
            other.start <= one.start
            and one.end <= other.end
            and other.end - other.start > one.end - one.start
            and (other.strength == "strong" or one.strength == "weak")
            for other in mentions
        )
    ]
    return sorted(mentions, key=lambda mention: (mention.start, mention.end))


def strong_keys(text: str) -> tuple[str, ...]:
    """The companies of the strong mentions in `text`, in text order."""
    return tuple(
        key
        for mention in find_companies(text)
        if mention.strength == "strong"
        for key in mention.company_keys
    )


def names_restricted(snapshot: Snapshot, text: str) -> bool:
    """The one screen of a text: the matching rule finds a restricted company in it."""
    return not snapshot.restricted_keys().isdisjoint(strong_keys(text))


# The strong keys of each report title: every list of reports screens every title.
_titles: tuple[tuple[Company, ...], dict[str, tuple[str, ...]]] = ((), {})
_TITLES_KEPT = 50_000


def title_keys(title: str) -> tuple[str, ...]:
    """`strong_keys` of a report title, kept until the company list is read again."""
    global _titles
    companies = current_lists().companies
    if not was_read("companies"):
        raise SnapshotStale
    if _titles[0] is not companies or len(_titles[1]) >= _TITLES_KEPT:
        _titles = (companies, {})
    kept = _titles[1]
    if title not in kept:
        kept[title] = strong_keys(title)
    return kept[title]
