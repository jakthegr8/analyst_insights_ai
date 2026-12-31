"""Where in a note a passage stands, as the screens show it."""

import re

from app.models.notes import Note


def paragraphs(text: str) -> list[str]:
    """Each line with words. The place of a passage of a typed note is the number of its line."""
    return [line.strip() for line in text.splitlines() if line.strip()]


def speaker_name(note: Note, speaker: int) -> str:
    name = note.speakers[speaker - 1] if speaker <= len(note.speakers) else ""
    return name.strip() or f"Speaker {speaker}"


def lines(note: Note) -> list[str]:
    """The paragraphs of a typed note, or the parts of a recording with their speakers. The number
    of a line is the page of its passage."""
    if note.source == "typed":
        return paragraphs(note.text or "")
    return [f"{speaker_name(note, part.speaker)}: {part.text}" for part in note.parts or ()]


def excerpt(text: str, wanted: list[str], length: int) -> str:
    """The first words of a text, or those around the first wanted word that it holds."""
    found = [at for word in wanted if (at := text.lower().find(word)) >= 0]
    start = max(0, min(found, default=0) - length // 4)
    if start:
        start = text.find(" ", start) + 1  # a whole word first
    end = start + length
    if end < len(text):
        end = max(text.rfind(" ", start, end), start + length // 2)
    return ("… " if start else "") + text[start:end] + (" …" if end < len(text) else "")


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}|\d[\d.,]*\d|\d", text.lower()))


def nearest(note: Note, page_from: int, page_to: int, wanted: str) -> tuple[int, str] | None:
    """The line of a passage that has most numbers of a sentence, then most of its words, with its
    number: a passage often holds a whole short note. None for a PDF, whose place is the page.

    shortcut: one line. A sentence that rests on two lines names the closer one.
    """
    if note.source == "pdf":
        return None
    asked = _words(wanted)
    # "The note of the call with the CFO says": these words lead to the line that names the call.
    about = _words(f"{note.title} {note.people} {note.company.name if note.company else ''}")
    held = list(enumerate(lines(note), start=1))[page_from - 1 : page_to]
    if not held:
        return None

    def shared(one: tuple[int, str]) -> tuple[int, int, int]:
        same = asked & _words(one[1])
        return sum(word[0].isdigit() for word in same), len(same - about), len(same)

    return max(held, key=shared)


def clock_time(seconds: float) -> str:
    """`0:04:21`."""
    whole = int(seconds)
    return f"{whole // 3600}:{whole // 60 % 60:02}:{whole % 60:02}"


def place(note: Note, page_from: int, page_to: int) -> str:
    """`Page 14`, `Paragraph 2` or `0:04:21`."""
    if note.source == "recording":
        return clock_time(seconds(note, page_from) or 0)
    name = "Page" if note.source == "pdf" else "Paragraph"
    return f"{name} {page_from}" if page_from == page_to else f"{name}s {page_from}-{page_to}"


def seconds(note: Note, page_from: int) -> float | None:
    """Where the sound of a passage of a recording starts."""
    if note.source != "recording" or not note.parts or page_from > len(note.parts):
        return None
    return note.parts[page_from - 1].start
