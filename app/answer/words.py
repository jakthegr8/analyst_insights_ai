"""Plain text and sentences."""

import re

# Markup and links of a model text. Check 10: code removes them, and builds every link itself.
_MARKUP = (
    (re.compile(r"!?\[([^\]\[]*)\]\([^)]*\)"), r"\1"),
    (re.compile(r"</?[A-Za-z][^<>]*>|<!--.*?-->", re.S), ""),
    (re.compile(r"(?:\w+://|www\.)\S+"), ""),
    (re.compile(r"^\s*(?:#+|>|[-*•]|\d{1,2}[.)])\s+", re.M), ""),
    (re.compile(r"\*+|`+|__|~~"), ""),
    (re.compile(r"\s+"), " "),
)

# A sentence ends at a line end, or at a full stop before a capital, a digit or a quotation mark.
_SENTENCE_END = re.compile(
    r"\s*\n\s*|(?<=[.!?])(?<!\bCo\.)(?<!\bInc\.)(?<!\bLtd\.)(?<!\bCorp\.)\s+(?=[A-Z0-9$\"“])"
)


_ASKS_CAUSE = re.compile(
    r"\bwhy\b|\bwhat (?:has |have |had |is |are |was |were )?(?:caus|dr[io]v|led to|behind|explain)"
    r"|\b(?:cause|reason)s? (?:of|for|behind|why)\b",
    re.I,
)
# The reasons for a view are statements on a company, with no word of a cause.
_ASKS_VIEW = re.compile(
    r"\b(?:views?|stance|opinion|thesis|rat(?:e|es|ed|ing|ings)"
    r"|targets?|recommend\w*|buy|hold|sell|neutral)\b",
    re.I,
)
_GIVES_CAUSE = re.compile(
    r"\b(?:because|since|due to|owing to|thanks to|amid|given|driv(?:e|es|en|ing|ers?)|drove"
    r"|caus\w+|result(?:s|ed|ing)? (?:of|from|in)|as a result|lead(?:s|ing)? to|led (?:to|by)"
    r"|attribut\w+|reflect\w*|reasons?|support\w*|help(?:s|ed)|hurts?|offset\w*|stem\w*"
    r"|weigh\w*|based on|benefit\w*|boost\w*|pressur\w*|impact\w*|affect\w*|contribut\w*|explain\w*"
    r"|justif\w*|underpin\w*|lift\w*|partly"
    r"|(?:by|from|on|with) (?:higher|lower|strong\w*|weak\w*))\b",
    re.I,
)


def asks_cause(question: str) -> bool:
    """Whether a question asks why something happened, and not why a view is held."""
    return bool(_ASKS_CAUSE.search(question)) and not _ASKS_VIEW.search(question)


def gives_cause(sentence: str) -> bool:
    """Whether a sentence has a word of a cause. Wide on purpose: when in doubt, it gives one."""
    return bool(_GIVES_CAUSE.search(sentence))


def plain(text: str) -> str:
    """The text with no markup and no link, on one line."""
    before = None
    while text != before:  # what is left after one round may be markup again
        before = text
        for pattern, kept in _MARKUP:
            text = pattern.sub(kept, text)
        text = text.strip()
    return text


def sentences(text: str) -> list[tuple[int, int]]:
    """The place of each sentence in the text."""
    ends = [found.span() for found in _SENTENCE_END.finditer(text)]
    starts = [0, *(end for _, end in ends)]
    stops = [*(start for start, _ in ends), len(text)]
    return [(a, b) for a, b in zip(starts, stops, strict=True) if text[a:b].strip()]


def _word_set(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def best_sentence(text: str, wanted: str) -> int:
    """The number of the sentence that shares the most words with `wanted`: the first of equals."""
    words = _word_set(wanted)
    shared = [len(words & _word_set(text[a:b])) for a, b in sentences(text)]
    return shared.index(max(shared)) if shared else 0


def quote(text: str, wanted: str, limit: int = 400) -> str | None:
    """Up to `limit` characters of the text as it stands, from the sentence that fits best."""
    text = text.strip()
    if len(text) > limit:
        text = text[sentences(text)[best_sentence(text, wanted)][0] :]
    if len(text) > limit:
        text = text[: limit + 1].rsplit(maxsplit=1)[0][:limit]
    return text or None


def phrase(words: str, *, ignore_case: bool = True) -> re.Pattern[str]:
    """Finds the words as whole words, whatever the white space between them."""
    middle = r"\s+".join(re.escape(word) for word in words.split())
    return re.compile(rf"(?<!\w){middle}(?!\w)", re.I if ignore_case else 0)
