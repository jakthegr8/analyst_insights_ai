"""The notes, the models and the drafts of every owner: in memory, and in the area `notes`.

Every path starts with the key of the owner. Rules: docs/specs/19-notes-and-drafts.md.

shortcut: all of them are in the memory of one instance. Read them from the files at each use
before a second instance runs.
"""

import asyncio
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import batched
from typing import Literal

from app import clock
from app.errors import ApiError
from app.log import log_fault
from app.models.api import User
from app.models.base import Model
from app.models.notes import Draft, NavModel, Note, NotePassages
from app.policy import snapshot as policy
from app.ports import ports
from contracts.ports import FileMissing

SAMPLES = "samples"  # the owner of the sample items. The key of an account starts with `u_`.
_READS = 16  # files that the start reads at the same time

Folder = Literal["notes", "models", "drafts"]


@dataclass
class Shelf:
    """What one owner has."""

    owner: str
    notes: dict[str, Note] = field(default_factory=dict)
    models: dict[str, NavModel] = field(default_factory=dict)
    drafts: dict[str, Draft] = field(default_factory=dict)
    words: dict[str, str] = field(default_factory=dict)  # by note: its text, for the list
    # Around each change, so that two requests of one owner do not overwrite each other.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


_shelves: dict[str, Shelf] = {}
# shortcut: a restart forgets the runs of the day. The daily cost cap holds after it as well.
_runs: Counter[tuple[str, str, date]] = Counter()


def shelf(owner: str) -> Shelf:
    return _shelves.setdefault(owner, Shelf(owner))


def shelves() -> list[Shelf]:
    return list(_shelves.values())


def new_id(letter: Literal["N", "M", "D"]) -> str:
    return f"{letter}{uuid.uuid4().hex}"


# --- Who reads and who saves ----------------------------------------------------------


def owner_of(user: User) -> str | None:
    """The owner whose items the user sees. None: the notes are off."""
    if ports().internal is None or user.notes == "off":
        return None
    return user.user_key if user.notes == "own" else SAMPLES


def readable(user: User) -> Shelf:
    owner = owner_of(user)
    if owner is None:
        raise ApiError(404, "not_found")
    return shelf(owner)


def writable(user: User) -> Shelf:
    held = readable(user)
    if held.owner == SAMPLES:
        raise ApiError(403, "notes_read_only")
    return held


def note_of(held: Shelf, note_id: str) -> Note:
    """A note that is not deleted, or 404."""
    note = held.notes.get(note_id)
    if note is None or note.deleted_at:
        raise ApiError(404, "not_found")
    return note


def check_open(company_key: str) -> None:
    """403 for a company of the restricted list, by the list in force now."""
    if policy.current_snapshot().is_restricted(company_key):
        raise ApiError(403, "company_restricted")


def model_of(held: Shelf, model_id: str) -> NavModel:
    model = held.models.get(model_id)
    if model is None:
        raise ApiError(404, "not_found")
    return model


def draft_of(held: Shelf, draft_id: str) -> Draft:
    draft = held.drafts.get(draft_id)
    if draft is None:
        raise ApiError(404, "not_found")
    return draft


# --- The limits of a day --------------------------------------------------------------


def added_today(held: Shelf, source: str) -> int:
    """The notes of this source that the owner saved on this UTC day, deleted ones too."""
    today = clock.now().date().isoformat()
    return sum(n.source == source and n.created_at[:10] == today for n in held.notes.values())


def day_limit() -> ApiError:
    now = clock.now()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    wait_s = max(1, round((midnight - now).total_seconds()))
    return ApiError(429, "day_limit", headers={"Retry-After": str(wait_s)})


def take_run(owner: str, kind: str, limit: int) -> None:
    key = (owner, kind, clock.now().date())
    if _runs[key] >= limit:
        raise day_limit()
    _runs[key] += 1


# --- Files ------------------------------------------------------------------------------


def path(owner: str, folder: str, name: str) -> str:
    return f"{owner}/{folder}/{name}"


async def _put(where: str, item: Model) -> None:
    await ports().files.put("notes", where, item.model_dump_json().encode(), overwrite=True)


async def save_note(held: Shelf, note: Note) -> None:
    await _put(path(held.owner, "notes", f"{note.note_id}.json"), note)
    held.notes[note.note_id] = note
    held.words.pop(note.note_id, None)


async def save_model(held: Shelf, model: NavModel) -> None:
    await _put(path(held.owner, "models", f"{model.model_id}.json"), model)
    held.models[model.model_id] = model


async def save_draft(held: Shelf, draft: Draft) -> None:
    await _put(path(held.owner, "drafts", f"{draft.draft_id}.json"), draft)
    held.drafts[draft.draft_id] = draft


async def remove(held: Shelf, folder: Folder, item_id: str) -> None:
    await ports().files.delete("notes", path(held.owner, folder, f"{item_id}.json"))
    getattr(held, folder).pop(item_id, None)


async def passages_of(owner: str, note_id: str) -> NotePassages | None:
    """The stored passages of a note, each with its vector. None before its first reading."""
    try:
        content = await ports().files.get("notes", path(owner, "passages", f"{note_id}.json"))
    except FileMissing:
        return None
    return NotePassages.model_validate_json(content)


async def save_passages(owner: str, held: NotePassages) -> None:
    await _put(path(owner, "passages", f"{held.note_id}.json"), held)


async def words_of(held: Shelf, note: Note) -> str:
    """The text of a note without its title, for the filter and the first lines of the list."""
    if note.note_id not in held.words:
        texts = [note.text or "", *(p.text for p in note.parts or ())]
        if note.source == "pdf" and (stored := await passages_of(held.owner, note.note_id)):
            texts += [passage.answer_text for passage in stored.passages]
        held.words[note.note_id] = " ".join(" ".join(texts).split())
    return held.words[note.note_id]


# --- The start --------------------------------------------------------------------------

_KINDS: dict[str, type[Note] | type[NavModel] | type[Draft]] = {
    "notes": Note,
    "models": NavModel,
    "drafts": Draft,
}


async def startup() -> None:
    _shelves.clear()
    _runs.clear()
    if ports().internal is None:
        return
    paths: Sequence[str] = [info.path for info in await ports().files.list("notes")]
    # The passages, the files and the turns are read when somebody needs them.
    wanted = [one for one in paths if one.count("/") == 2 and one.split("/")[1] in _KINDS]
    for chunk in batched(wanted, _READS):
        contents = await asyncio.gather(*(ports().files.get("notes", one) for one in chunk))
        for one, content in zip(chunk, contents, strict=True):
            owner, folder, name = one.split("/")
            try:
                item = _KINDS[folder].model_validate_json(content)
            except ValueError as fault:  # one file that is not valid does not stop the start
                log_fault(fault, item=name)
                continue
            getattr(shelf(owner), folder)[name.removesuffix(".json")] = item
