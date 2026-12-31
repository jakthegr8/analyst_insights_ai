"""A note that is hidden, brought back or erased, and what other items hold of it.

Rules: docs/specs/19-notes-and-drafts.md, "A deleted note is erased after 30 days".
"""

from datetime import timedelta

from app import clock
from app.log import log
from app.models.notes import Draft, ModelInput, NavModel, Note, NoteQuote
from app.notes import index, store
from app.notes import turns as note_turns
from app.notes.store import Shelf
from app.ports import ports
from app.settings import settings


def erased_at(note: Note) -> str | None:
    """When a deleted note is erased."""
    if note.deleted_at is None:
        return None
    period = timedelta(days=settings.notes_erased_after_days)
    return clock.to_text(clock.from_text(note.deleted_at) + period)


def model_uses(model: NavModel, note_id: str) -> bool:
    return any(
        (one.source and one.source.note_id == note_id)
        or any(proposal.source.note_id == note_id for proposal in one.proposals)
        for one in model.inputs
    ) or any(one.source.note_id == note_id for one in model.refused)


def draft_uses(draft: Draft, note_id: str) -> bool:
    return any(source.note_id == note_id for source in draft.sources) or model_uses(
        draft.model, note_id
    )


async def show_passages(held: Shelf, note: Note) -> None:
    stored = await store.passages_of(held.owner, note.note_id)
    if stored:
        await index.replace([], [passage.as_json() for passage in stored.passages])


async def hide(held: Shelf, note: Note) -> None:
    """Call it with the lock of the owner."""
    hidden = note.model_copy(update={"deleted_at": clock.to_text(clock.now())})
    await store.save_note(held, hidden)  # first: no answer cites it from here on
    if stored := await store.passages_of(held.owner, note.note_id):
        await index.replace([passage.passage_id for passage in stored.passages], [])
    for model in list(held.models.values()):
        if model_uses(model, note.note_id):
            await _change(held, model, [_hidden(one, note) for one in model.inputs], note)


async def bring_back(held: Shelf, note: Note) -> Note:
    """Call it with the lock of the owner. A note that was not read yet is read by the caller."""
    back = note.model_copy(update={"deleted_at": None})
    if note.status == "ready":
        await show_passages(held, note)
    await store.save_note(held, back)
    return back


async def _change(held: Shelf, model: NavModel, inputs: list[ModelInput], note: Note) -> None:
    changed = model.model_copy(
        update={
            "version": model.version + 1,
            "inputs": inputs,
            "refused": [one for one in model.refused if one.source.note_id != note.note_id],
            "changed_at": clock.to_text(clock.now()),
        }
    )
    await store.save_model(held, changed)


def _hidden(one: ModelInput, note: Note) -> ModelInput:
    """The value stays until the erasure, with no approval and no words of the note."""
    proposals = [p for p in one.proposals if p.source.note_id != note.note_id]
    if one.source and one.source.note_id == note.note_id:
        # Only the identifier: the erasure finds by it the value to empty.
        empty = NoteQuote(
            note_id=note.note_id, title="", event_date=note.event_date, place="", quote=""
        )
        return one.model_copy(
            update={"state": "proposed", "source": empty, "proposals": proposals}
        )
    state = "blank" if one.state == "proposed" and not proposals and not one.source else one.state
    return one.model_copy(update={"state": state, "proposals": proposals})


def _emptied(one: ModelInput, note: Note) -> ModelInput:
    if one.source is None or one.source.note_id != note.note_id:
        return one
    state = "proposed" if one.proposals else "blank"
    return one.model_copy(update={"values": [None], "source": None, "state": state})


async def erase_due() -> None:
    """Erase each note whose 30 days are over."""
    now = clock.now()
    for held in store.shelves():
        for note in list(held.notes.values()):
            due = erased_at(note)
            if due and clock.from_text(due) <= now:
                async with held.lock:
                    # The owner may have brought it back while another erasure ran.
                    if (still := held.notes.get(note.note_id)) and still.deleted_at:
                        await _erase(held, still)


async def _erase(held: Shelf, note: Note) -> None:
    """The row of the note goes last: a stop before it, and the next run does all of it again."""
    if stored := await store.passages_of(held.owner, note.note_id):
        await index.replace([passage.passage_id for passage in stored.passages], [])
    for model in list(held.models.values()):
        if model_uses(model, note.note_id):
            await _change(held, model, [_emptied(one, note) for one in model.inputs], note)
    for draft in list(held.drafts.values()):
        if draft_uses(draft, note.note_id):
            await store.remove(held, "drafts", draft.draft_id)
    await note_turns.erase(held.owner, note.note_id)
    for folder, name in (
        ("passages", f"{note.note_id}.json"),
        ("parsed", f"{note.note_id}.json"),
        ("files", note.note_id),
    ):
        await ports().files.delete("notes", store.path(held.owner, folder, name))
    await store.remove(held, "notes", note.note_id)
    held.words.pop(note.note_id, None)
    log("note_erased", note_id=note.note_id)
