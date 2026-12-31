"""Who said it: a sentence from a note names a speaker only when the note does.

The writer reads "Met the CFO", and gives each later line of the note as words of the CFO. The
model that checks a sentence accepts that. So code compares the name with the one sentence of the
note that the claim rests on (docs/specs/19-notes-and-drafts.md).
"""

import re
from collections.abc import Sequence

from app.answer.words import sentences

_SAID = (
    r"(?:said|says|stated|states|mentioned|mentions|expressed|indicated|indicates|explained"
    r"|explains|noted|notes|added|adds|confirmed|confirms|reported|reports|told|commented"
    r"|emphasi[sz]ed|highlighted)"
)
_HOLDS = (
    r"(?:expects?|expected|believes?|believed|sees|saw|thinks?|thought|anticipates?|attributes?)"
)
_WHO = r"(?P<who>(?:[\w&’'-]+\.? ){1,9}?)"
_START = r"(?:^|(?<=: )|(?<=\bthat )|(?<=, and )|(?<=, but )|(?<=, while )|(?<=; )|(?<=\. ))"
_REPORTED = re.compile(rf"{_START}{_WHO}(?:also )?{_SAID}\b(?P<that> that\b)?")
# "The permit is expected" is no view of a person.
_HOLDER = r"(?P<who>(?:(?!(?:that|is|are|was|were|be)\b)[\w&’'-]+\.? ){1,9}?)"
_HELD = re.compile(rf"{_START}{_HOLDER}(?:also )?{_HOLDS}\b")
_ACCORDING = re.compile(r"\b(?P<lead>[Aa]ccording to )(?P<who>(?:[\w&’'-]+\.? ?){1,9})(?=[,.;]|$)")
# "The note of the call states": the note speaks, and no person.
_THE_NOTE = re.compile(
    r"(?:the |my |your |both )?(?:notes?|handout|document|report|transcript|recording|text)\b", re.I
)
_PERSON = re.compile(
    r"\b(?:C[EFOT]O|chief|head|management|managers?|directors?|chair\w*|president"
    r"|investor relations|traders?|planners?|engineers?|analysts?|speaker \d+)\b",
    re.I,
)
_LABEL = re.compile(r"([A-Z][\w .]{0,40}): ")
_SMALL = frozenset(
    "a an and are as at by for from has have in is it its of on or that the to".split()
)


def _words(text: str) -> set[str]:
    return set(re.findall(r"\d[\d.,]*\d|\w+", text.lower())) - _SMALL


def _told(passages: Sequence[str]) -> list[set[str]]:
    """The words of each sentence. A line that starts with its speaker names them in each one."""
    found = []
    for line in "\n".join(passages).splitlines():
        label = _LABEL.match(line)
        said_by = _words(label[1]) if label else set()
        found += [_words(line[a:b]) | said_by for a, b in sentences(line)]
    return found


def _is_named(who: str, claim: str, told: list[set[str]]) -> bool:
    name = _words(re.sub(r" (?:of|at|from) (?=[A-Z]|the company).*", "", who))
    wanted = _words(claim)

    def fit(words: set[str]) -> tuple[int, int, bool]:
        same = wanted & words
        return sum(word[0].isdigit() for word in same), len(same), name <= words

    return bool(told) and name <= max(told, key=fit)


def named_by_the_note(text: str, passages: Sequence[str]) -> str:
    """The sentence with "the note" in place of a speaker that the note does not name there."""
    told = _told(passages)

    def swap(found: re.Match[str]) -> str:
        who = found["who"].strip()
        if _THE_NOTE.match(who) or _is_named(who, text[found.end() :], told):
            return found[0]
        if not found["that"] and not _PERSON.search(who):
            return found[0]  # "Net debt reported to be $150 million": no one speaks here
        before = text[: found.start()]
        if found["that"] and before.endswith("that ") and _THE_NOTE.match(before):
            return ""  # "The note mentions that the CFO stated that": the note is enough
        note = "the note" if before and not before.endswith((": ", ". ")) else "The note"
        return f"{note} says that" if found["that"] else found[0].replace(who, note, 1)

    def source(found: re.Match[str]) -> str:
        who = found["who"].strip()
        rest = text[: found.start()] + text[found.end() :]
        if _THE_NOTE.match(who) or _is_named(who, rest, told):
            return found[0]
        return f"{found['lead']}the note"

    changed = _ACCORDING.sub(source, _REPORTED.sub(swap, text))
    return re.sub(r" {2,}", " ", changed)


def guessed_holder(text: str, passages: Sequence[str]) -> str | None:
    """A person whose view the sentence gives, when the note does not name them there. "The CFO
    expects" cannot be put as words of the note, so such a sentence is not shown."""
    told = _told(passages)
    for found in _HELD.finditer(text):
        who = found["who"].strip()
        if (
            _PERSON.search(who)
            and not _THE_NOTE.match(who)
            and not _is_named(who, text[found.end() :], told)
        ):
            return who
    return None
