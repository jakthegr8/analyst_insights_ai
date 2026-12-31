"""The routes of the private notes. The owner comes from the session, never from the request.

Rules: docs/specs/19-notes-and-drafts.md.
"""

import hashlib
from collections.abc import Sequence
from datetime import date
from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Query, Response, UploadFile
from pypdf import PdfReader

from app import clock
from app.api.errors import (
    CONFLICT,
    FORBIDDEN,
    INVALID,
    NOT_FOUND,
    NOT_SIGNED_IN,
    NOTES_CLOSED,
    RATE_LIMITED,
)
from app.auth.guards import require_user
from app.errors import ApiError
from app.facts import lookups
from app.loading.load import check_pdf
from app.models.api import CompanyOption, ErrorCode, User
from app.models.notes import (
    Note,
    NoteChange,
    NoteDetail,
    NoteItem,
    NoteKind,
    NoteLimits,
    NoteList,
    NoteSource,
    NoteSummary,
    NoteUse,
)
from app.notes import deletion, places, reading, store
from app.notes.store import Shelf
from app.policy.snapshot import current_snapshot
from app.ports import ports
from app.settings import settings
from contracts.ports import FileMissing

NOTES_PATH = "/api/notes"  # `app/main.py` lets a larger body in here
router = APIRouter(prefix=NOTES_PATH, tags=["notes"])

NoteId = Annotated[str, Path(pattern=r"^N[0-9a-f]{32}$")]
_READS = {**NOT_SIGNED_IN, **FORBIDDEN, **NOT_FOUND}
_WRITES = {**NOT_SIGNED_IN, **NOTES_CLOSED, **NOT_FOUND}
_PDF_FAULTS: dict[str, ErrorCode] = {
    "too_large": "file_too_large",
    "too_many_pages": "too_many_pages",
    "encrypted": "encrypted",
    "not_a_pdf": "not_a_pdf",
}


def _records() -> bool:
    return settings.notes_recording and ports().speech is not None


# --- What the screens get ----------------------------------------------------------------


def _restricted(note: Note) -> bool:
    return note.company is not None and current_snapshot().is_restricted(note.company.company_key)


def _summary(note: Note) -> NoteSummary:
    due = deletion.erased_at(note)
    return NoteSummary(
        **{name: getattr(note, name) for name in NoteSummary.model_fields if hasattr(note, name)},
        restricted=_restricted(note),
        erased_on=due[:10] if due else None,
    )


def _detail(held: Shelf, note: Note) -> NoteDetail:
    models = [m for m in held.models.values() if deletion.model_uses(m, note.note_id)]
    drafts = [d for d in held.drafts.values() if deletion.draft_uses(d, note.note_id)]
    used_by = [
        NoteUse(kind="model", id=m.model_id, name=m.name, created_at=m.created_at) for m in models
    ] + [
        NoteUse(kind="draft", id=d.draft_id, name=d.model.name, created_at=d.created_at)
        for d in drafts
    ]
    return NoteDetail(
        **_summary(note).model_dump(),
        text=note.text,
        parts=note.parts,
        speakers=note.speakers,
        changed_at=note.changed_at,
        used_by=used_by,
    )


def _limits(held: Shelf) -> NoteLimits:
    records = _records()
    return NoteLimits(
        typed_chars=settings.notes_typed_max_chars,
        typed_a_day=settings.notes_typed_per_day,
        typed_today=store.added_today(held, "typed"),
        pdf_pages=settings.notes_pdf_max_pages,
        pdf_mb=settings.notes_pdf_max_bytes // 1024**2,
        pdf_a_day=settings.notes_pdf_per_day,
        pdf_today=store.added_today(held, "pdf"),
        recording_minutes=settings.notes_recording_max_s // 60 if records else 0,
        recording_mb=settings.notes_recording_max_bytes // 1024**2,
        recordings_a_day=settings.notes_recordings_per_day,
        recordings_today=store.added_today(held, "recording"),
    )


# --- What a request gives ------------------------------------------------------------------


def company_of(company_key: str | None) -> CompanyOption | None:
    """The company of the list. 422 for a key that the list does not have."""
    if not company_key:
        return None
    options = lookups.company_options([company_key])
    if not options:
        raise ApiError(422, "invalid_request")
    return options[0]


def _day(text: str | None) -> str:
    if not text:
        return clock.now().date().isoformat()
    try:
        day = date.fromisoformat(text).isoformat()
    except ValueError:
        day = ""
    if day != text:
        raise ApiError(422, "invalid_request")
    return day


def _title(text: str) -> str:
    title = " ".join(text.split())
    if not title:
        raise ApiError(422, "invalid_request")
    return title


def _typed(text: str) -> str:
    text = text.replace("\r\n", "\n")  # as a browser sends the lines of a form
    if len(text) > settings.notes_typed_max_chars:
        raise ApiError(422, "text_too_long")
    if not places.paragraphs(text):
        raise ApiError(422, "invalid_request")
    return text


def _sound_type(data: bytes) -> str | None:
    """The media type of a sound file, by its first bytes. The name of the file does not count."""
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data[:3] == b"ID3" or (data[:1] == b"\xff" and data[1:2] and data[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    if data[4:8] == b"ftyp":
        return "audio/mp4"
    known = {b"OggS": "audio/ogg", b"fLaC": "audio/flac", b"\x1a\x45\xdf\xa3": "audio/webm"}
    return known.get(data[:4])


def _check_file(data: bytes, agreed: bool) -> tuple[NoteSource, str, int | None]:
    """The kind of the note, its media type and the pages of a PDF. 422 for any other file."""
    if b"%PDF-" not in data[:1024]:
        sound = _sound_type(data) if _records() else None
        if sound is None:
            raise ApiError(422, "not_a_recording" if _records() else "not_a_pdf")
        if len(data) > settings.notes_recording_max_bytes:
            raise ApiError(422, "file_too_large")
        if not agreed:
            raise ApiError(422, "not_agreed")
        return "recording", sound, None
    fault = check_pdf(
        data, max_bytes=settings.notes_pdf_max_bytes, max_pages=settings.notes_pdf_max_pages
    )
    if fault:
        raise ApiError(422, _PDF_FAULTS[fault])
    return "pdf", "application/pdf", len(PdfReader(BytesIO(data)).pages)


# --- The routes ------------------------------------------------------------------------------


@router.get("", operation_id="listNotes", responses=_READS)
async def list_notes(
    words: Annotated[str | None, Query(max_length=200)] = None,
    user: User = Depends(require_user),
) -> NoteList:
    held = store.readable(user)
    notes = [note for note in held.notes.values() if not note.deleted_at]
    wanted = (words or "").lower().split()
    shown = []
    for note in notes:
        text = await store.words_of(held, note)
        words = f"{note.title} {note.people} {text}".lower()
        if all(word in words for word in wanted):
            shown.append((note, places.excerpt(text, wanted, settings.notes_excerpt_chars)))
    shown.sort(key=lambda one: (one[0].event_date, one[0].created_at), reverse=True)
    deleted = [note for note in held.notes.values() if note.deleted_at]
    deleted.sort(key=lambda note: note.deleted_at or "", reverse=True)
    return NoteList(
        items=[NoteItem(**_summary(note).model_dump(), excerpt=text) for note, text in shown],
        deleted=[_summary(note) for note in deleted],
        total=len(notes),
        limits=_limits(held),
    )


@router.post(
    "",
    operation_id="createNote",
    status_code=201,
    responses={**_WRITES, **INVALID, **RATE_LIMITED},
)
async def create_note(
    title: Annotated[str, Form(min_length=1, max_length=200)],
    kind: Annotated[NoteKind, Form()],
    event_date: Annotated[str | None, Form()] = None,
    company_key: Annotated[str | None, Form()] = None,
    people: Annotated[str, Form(max_length=200)] = "",
    text: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
    agreed: Annotated[bool, Form()] = False,
    user: User = Depends(require_user),
) -> NoteDetail:
    held = store.writable(user)
    if (file is None) == (not text):
        raise ApiError(422, "invalid_request")
    data = await file.read() if file else None
    source: NoteSource = "typed"
    media_type = pages = None
    if data is None:
        text = _typed(text or "")
    else:
        source, media_type, pages = _check_file(data, agreed)
        text = None
    now = clock.to_text(clock.now())
    note = Note(
        note_id=store.new_id("N"),
        version=1,
        source=source,
        title=_title(title),
        kind=kind,
        event_date=_day(event_date),
        company=company_of(company_key),
        people=people.strip(),
        text=text,
        parts=None,
        speakers=[],
        media_type=media_type,
        file_hash=hashlib.sha256(data).hexdigest() if data is not None else None,
        page_count=pages,
        seconds=None,
        status="reading",
        reason=None,
        left_out=0,
        created_at=now,
        changed_at=now,
        deleted_at=None,
    )
    allowed = {
        "typed": settings.notes_typed_per_day,
        "pdf": settings.notes_pdf_per_day,
        "recording": settings.notes_recordings_per_day,
    }[source]
    async with held.lock:  # two requests at one moment count one after the other
        if store.added_today(held, source) >= allowed:
            raise store.day_limit()
        if data is not None:
            where = store.path(held.owner, "files", note.note_id)
            await ports().files.put("notes", where, data, overwrite=True)
        await store.save_note(held, note)
    reading.begin(held, note)
    return _detail(held, note)


@router.get("/{note_id}", operation_id="getNote", responses=_READS)
async def get_note(note_id: NoteId, user: User = Depends(require_user)) -> NoteDetail:
    held = store.readable(user)
    return _detail(held, store.note_of(held, note_id))


def _texts(note: Note, texts: Sequence[str] | None) -> dict[str, object]:
    """The corrected text of a recording: one text for each part."""
    if texts is None:
        return {}
    if note.parts is None or len(texts) != len(note.parts):
        raise ApiError(422, "invalid_request")
    lines = [" ".join(text.split()) for text in texts]
    if not any(lines):
        raise ApiError(422, "invalid_request")
    pairs = zip(note.parts, lines, strict=True)
    return {"parts": [part.model_copy(update={"text": text}) for part, text in pairs]}


@router.put(
    "/{note_id}", operation_id="updateNote", responses={**_WRITES, **CONFLICT, **INVALID}
)
async def update_note(
    note_id: NoteId, body: NoteChange, user: User = Depends(require_user)
) -> NoteDetail:
    held = store.writable(user)
    async with held.lock:
        note = store.note_of(held, note_id)
        if body.version != note.version:
            raise ApiError(409, "changed_meanwhile")
        values: dict[str, object] = {
            "version": note.version + 1,
            "title": _title(body.title),
            "kind": body.kind,
            "event_date": _day(body.event_date),
            # A company that has left the list since stays with its note.
            "company": note.company
            if note.company and note.company.company_key == body.company_key
            else company_of(body.company_key),
            "people": body.people.strip(),
            "status": "reading",
            "reason": None,
            "left_out": 0,
            "changed_at": clock.to_text(clock.now()),
            **_texts(note, body.part_texts),
        }
        if body.text is not None:
            if note.source != "typed":
                raise ApiError(422, "invalid_request")
            values["text"] = _typed(body.text)
        if body.speakers is not None:
            if len(body.speakers) != len(note.speakers):
                raise ApiError(422, "invalid_request")
            values["speakers"] = [" ".join(name.split()) for name in body.speakers]
        changed = note.model_copy(update=values)
        await store.save_note(held, changed)
    reading.begin(held, changed)
    return _detail(held, changed)


@router.delete(
    "/{note_id}", operation_id="deleteNote", status_code=204, responses=_WRITES
)
async def delete_note(note_id: NoteId, user: User = Depends(require_user)) -> None:
    held = store.writable(user)
    async with held.lock:
        await deletion.hide(held, store.note_of(held, note_id))


@router.post("/{note_id}/restore", operation_id="restoreNote", responses=_WRITES)
async def restore_note(note_id: NoteId, user: User = Depends(require_user)) -> NoteDetail:
    held = store.writable(user)
    async with held.lock:
        note = held.notes.get(note_id)
        due = deletion.erased_at(note) if note else None
        if note is None or due is None or clock.from_text(due) <= clock.now():
            raise ApiError(404, "not_found")
        back = await deletion.bring_back(held, note)
    if back.status == "reading":
        reading.begin(held, back)
    return _detail(held, back)


@router.get(
    "/{note_id}/file",
    operation_id="getNoteFile",
    response_class=Response,
    responses={
        200: {
            "description": "The file.",
            "content": {
                kind: {"schema": {"type": "string", "format": "binary"}}
                for kind in ("application/pdf", "audio/*")
            },
        },
        **_READS,
    },
)
async def get_note_file(note_id: NoteId, user: User = Depends(require_user)) -> Response:
    held = store.readable(user)
    note = store.note_of(held, note_id)
    if note.media_type is None:
        raise ApiError(404, "not_found")
    try:
        data = await ports().files.get("notes", store.path(held.owner, "files", note_id))
    except FileMissing:
        raise ApiError(404, "not_found") from None
    return Response(data, media_type=note.media_type)
