"""Reads a note in the background: its text, its passages, and their place in the index.

Rules: docs/specs/19-notes-and-drafts.md, "A note becomes passages that point back to it".
"""

import asyncio
from collections import Counter
from collections.abc import Sequence

from app import clock
from app.loading import split as splitting
from app.loading.load import named_companies, parsed_bytes, parsed_from, tickers_of
from app.log import log, log_fault
from app.models.notes import Note, NotePassage, NotePassages, NoteReason, Part
from app.notes import deletion, index, store
from app.notes.places import lines, place
from app.notes.store import Shelf
from app.policy.snapshot import SnapshotStale, current_lists
from app.ports import ports
from app.settings import settings
from app.turns import limits
from contracts.ports import FileMissing, ParsedDocument, ParsedElement, Unavailable

_AT_ONE_TIME = 2
# A service that is down for some minutes costs no note. A file that no service takes is given up.
_TRIES = 10

_tasks: set[asyncio.Task[None]] = set()
_running: set[tuple[str, int]] = set()  # the note and its version
_faults: Counter[str] = Counter()  # by note: how often its file or sound could not be read
_slots = asyncio.Semaphore(_AT_ONE_TIME)
_watcher: asyncio.Task[None] | None = None


class _Failed(Exception):
    def __init__(self, reason: NoteReason) -> None:
        super().__init__(reason)
        self.reason: NoteReason = reason


# --- The life of the readings ----------------------------------------------------------


async def startup() -> None:
    """Called once by `app/main.py`, after `store.startup`."""
    global _watcher, _slots
    _tasks.clear()
    _running.clear()
    _faults.clear()
    _slots = asyncio.Semaphore(_AT_ONE_TIME)
    if ports().internal is None:
        return
    await index.internal().ensure_index()
    _watcher = asyncio.create_task(_watch())


async def shutdown() -> None:
    """A reading that is stopped here starts again after the next start."""
    global _watcher
    stopped = [*_tasks, *([_watcher] if _watcher else [])]
    _watcher = None
    for task in stopped:
        task.cancel()
    await asyncio.gather(*stopped, return_exceptions=True)


async def fill_index() -> None:
    """Put every stored passage in the index again: the fake index is in the memory only."""
    for held in store.shelves():
        for note in list(held.notes.values()):
            if note.status == "ready" and not note.deleted_at:
                await deletion.show_passages(held, note)


async def _watch() -> None:
    while True:
        try:
            start_waiting()
            await deletion.erase_due()
        except Exception as fault:  # the next round tries again
            log_fault(fault)
        await asyncio.sleep(settings.notes_retry_every_s)


def start_waiting() -> None:
    """Read each note that waits: for a service, for the next UTC day, or since a restart."""
    if limits.spent_today() >= settings.cost_cap_usd_per_day:
        return
    for held in store.shelves():
        for note in held.notes.values():
            if note.status == "reading" and not note.deleted_at:
                begin(held, note)


def begin(held: Shelf, note: Note) -> None:
    key = (note.note_id, note.version)
    if key in _running:
        return
    _running.add(key)
    task = asyncio.create_task(_run(held, note))
    _tasks.add(task)

    def ended(task: asyncio.Task[None]) -> None:
        _tasks.discard(task)
        _running.discard(key)

    task.add_done_callback(ended)


async def wait() -> None:
    """Until no reading runs: for the tests."""
    while _tasks:
        await asyncio.wait(_tasks)


async def _run(held: Shelf, note: Note) -> None:
    async with _slots:
        # At the cap of the day the note waits, and `_watch` begins it again after 00:00 UTC.
        if limits.spent_today() >= settings.cost_cap_usd_per_day:
            return
        began = clock.now()
        result = "ready"
        try:
            await _read(held, note)
        except _Failed as failed:
            result = failed.reason
            await _fail(held, note, failed.reason)
        except (Unavailable, SnapshotStale):
            result = "waits"
        except Exception as fault:
            result = "fault"
            log_fault(fault, note_id=note.note_id)
            if _is_given_up(note):
                await _fail(held, note, "not_readable")
        spent = round((clock.now() - began).total_seconds() * 1000)
        log("note_read", note_id=note.note_id, result=result, duration_ms=spent)


def _is_given_up(note: Note) -> bool:
    _faults[note.note_id] += 1
    return _faults[note.note_id] >= _TRIES


async def _fail(held: Shelf, note: Note, reason: NoteReason) -> None:
    async with held.lock:
        if _is_current(held, note):
            now = held.notes[note.note_id]
            failed = now.model_copy(update={"status": "failed", "reason": reason})
            await store.save_note(held, failed)


def _is_current(held: Shelf, note: Note) -> bool:
    """False when the note was changed, deleted or erased while it was read."""
    now = held.notes.get(note.note_id)
    return now is not None and now.version == note.version and now.deleted_at is None


# --- The elements of a note ------------------------------------------------------------


def _document(texts: Sequence[str]) -> ParsedDocument:
    """Texts as the pages of a document, so that the splitter of the loader cuts them."""
    elements = tuple(
        ParsedElement("paragraph", number, number - 1, text)
        for number, text in enumerate(texts, start=1)
    )
    return ParsedDocument(max(1, len(texts)), elements, "note", "1")


async def _parsed_pdf(held: Shelf, note: Note) -> ParsedDocument:
    """The elements of the file. The parser is paid once for a file, also when the note changes."""
    where = store.path(held.owner, "parsed", f"{note.note_id}.json")
    try:
        return parsed_from(await ports().files.get("notes", where))
    except FileMissing:
        pass
    data = await ports().files.get("notes", store.path(held.owner, "files", note.note_id))
    try:
        parsed = await ports().parser.parse(data)
    except Unavailable:
        if _is_given_up(note):
            raise _Failed("not_readable") from None
        raise
    limits.add_cost(clock.now(), parsed.page_count * settings.parser_usd_per_page)
    async with held.lock:  # not after an erasure
        if note.note_id in held.notes:
            await ports().files.put("notes", where, parsed_bytes(parsed), overwrite=True)
    return parsed


async def _with_transcript(held: Shelf, note: Note) -> Note:
    """The note with what was said. The sound is written down once."""
    if note.parts is not None:
        return note
    speech = ports().speech
    if speech is None:
        raise Unavailable("No service writes a recording down")
    sound = await ports().files.get("notes", store.path(held.owner, "files", note.note_id))
    # The names of the companies help the recogniser, as for a spoken question.
    names = [note.company.name, note.company.ticker] if note.company else []
    try:
        heard = await speech.transcribe(sound, names)
    except Unavailable:
        if _is_given_up(note):
            raise _Failed("not_readable") from None
        raise
    # shortcut: the length is known only now, so a longer recording is paid for and refused.
    # Read the length from the file first when that happens.
    limits.add_cost(clock.now(), heard.seconds / 3600 * settings.transcription_usd_per_hour)
    if heard.seconds > settings.notes_recording_max_s:
        raise _Failed("too_long")
    if not heard.parts:
        raise _Failed("no_text")
    parts = [Part(start=p.start, end=p.end, speaker=p.speaker, text=p.text) for p in heard.parts]
    async with held.lock:
        if not _is_current(held, note):
            return note.model_copy(update={"parts": parts})
        written = held.notes[note.note_id].model_copy(
            update={
                "parts": parts,
                "seconds": heard.seconds,
                "speakers": [""] * max(part.speaker for part in parts),
            }
        )
        await store.save_note(held, written)
        return written


# --- The passages ------------------------------------------------------------------------


async def _read(held: Shelf, note: Note) -> None:
    if note.source == "typed":
        parsed = _document(lines(note))
    elif note.source == "pdf":
        parsed = await _parsed_pdf(held, note)
        if (
            len(splitting.normalised_text(parsed))
            < settings.no_text_chars_per_page * parsed.page_count
        ):
            raise _Failed("no_text")
    else:
        note = await _with_transcript(held, note)
        parsed = _document(lines(note))

    drafts, _ = await splitting.split(parsed, ())
    drafts = [draft for draft in drafts if draft.answer_text.strip()]  # a picture has no words
    passages = [_passage(held.owner, note, seq, draft) for seq, draft in enumerate(drafts, start=1)]
    kept = []
    if passages:
        texts = [f"{passage.title}\n{passage.text}" for passage in passages]
        shield = await ports().models.shield("Read this note.", texts)
        kept = [
            passage
            for passage, attack in zip(passages, shield.attack_in_documents, strict=True)
            if not attack
        ]
    if kept:
        vectors = await ports().models.embed([passage.text for passage in kept])
        for passage, vector in zip(kept, vectors, strict=True):
            passage.vector = vector

    async with held.lock:
        if not _is_current(held, note):
            return
        before = await store.passages_of(held.owner, note.note_id)
        await index.replace([p.passage_id for p in before.passages] if before else [], [])
        # The file before the index: at each moment it names every passage that the index holds,
        # so the next reading takes them out, also after a stop between the two.
        stored = NotePassages(note_id=note.note_id, version=note.version, passages=kept)
        await store.save_passages(held.owner, stored)
        await index.replace([], [passage.as_json() for passage in kept])
        ready = held.notes[note.note_id].model_copy(
            update={"status": "ready", "reason": None, "left_out": len(passages) - len(kept)}
        )
        await store.save_note(held, ready)
    _faults.pop(note.note_id, None)


def _passage(owner: str, note: Note, seq: int, draft: splitting.Draft) -> NotePassage:
    cells = splitting.texts_of(draft.source) if draft.source else []
    keys = [note.company.company_key] if note.company else []
    keys += named_companies([note.title, *draft.section_path, draft.answer_text, *cells])
    keys = list(dict.fromkeys(keys))
    companies = {company.company_key: company for company in current_lists().companies}
    where = place(note, draft.page_from, draft.page_to)
    header = [
        f"{note.company.name} ({note.company.ticker})" if note.company else None,
        note.title,
        note.event_date,
        note.kind,
        " > ".join(draft.section_path),
        where.lower(),
    ]
    text = "\n".join((" | ".join(filter(None, header)), draft.search_text))
    company = companies.get(note.company.company_key) if note.company else None
    return NotePassage(
        passage_id=f"{note.note_id}_v{note.version}_{seq:04d}",
        document_id=note.note_id,
        version=note.version,
        load_job_id="note",
        collection="internal",
        content_type="transcript" if note.source == "recording" else draft.content_type,
        company_keys=keys,
        research_area=None,
        sector=company.sector if company else None,
        region=company.region if company else None,
        doc_kind=note.kind,
        language="en",
        author_ids=[owner],
        tickers=tickers_of(None, keys),
        published_at=f"{note.event_date}T00:00:00Z",
        as_of=note.event_date,
        report_date=note.event_date,
        report_currency=None,
        title=note.title,
        text=text,
        text_exact=text,
        answer_text=draft.answer_text,
        page_from=draft.page_from,
        page_to=draft.page_to,
        draft=False,
        number_source=True,
        # The words of a note are never those of the firm.
        view="third_party" if draft.view == "firm" else draft.view,
    )

