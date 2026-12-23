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
