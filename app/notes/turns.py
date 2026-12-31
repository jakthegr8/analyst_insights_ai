"""The answers of turns that read notes. They lie beside the notes, and no record holds their words.

Rules: docs/specs/19-notes-and-drafts.md, "A deleted note is erased after 30 days".
"""

import hashlib

from app import texts
from app.models.answer import Block, Claim, Decline, Source, Turn
from app.models.notes import Note, NoteTurn
from app.models.records import CheckResult, ClaimResult, TurnRecord
from app.notes import store
from app.ports import ports
from contracts.ports import FileMissing

# shortcut: the first question of each conversation on notes, kept until a restart.
_questions: dict[str, str | None] = {}


def note_of(user_key: str, note_id: str) -> Note | None:
    """The note of a source: of the user, or a sample. None when it is deleted or erased."""
    for owner in (user_key, store.SAMPLES):
        note = store.shelf(owner).notes.get(note_id)
        if note:
            return None if note.deleted_at else note
    return None


# --- The answer ------------------------------------------------------------------------


async def save(user_key: str, shown: Turn) -> tuple[str, str]:
    """Store the turn as it was shown. Gives the path of the file and the hash of its content."""
    note_ids = list(dict.fromkeys(s.note_id for s in shown.sources if s.note_id))
    content = NoteTurn(turn=shown, note_ids=note_ids).model_dump_json().encode()
    path = store.path(user_key, "turns", f"{shown.turn_id}.json")
    await ports().files.put("notes", path, content, overwrite=True)
    return path, hashlib.sha256(content).hexdigest()


async def read(path: str) -> Turn | None:
    """The turn as it may be shown now. None when its file is gone."""
    try:
        content = await ports().files.get("notes", path)
    except FileMissing:
        return None
    return as_now(NoteTurn.model_validate_json(content).turn, path.partition("/")[0])


async def question(path: str) -> str | None:
    """The question of a turn, for the title of its conversation."""
    if path not in _questions:
        turn = await read(path)
        _questions[path] = turn.question if turn else None
    return _questions[path]


def as_now(shown: Turn, user_key: str) -> Turn:
    """Each source tells what became of its note, and the words of a deleted note are gone."""
    sources, deleted = [], set[str]()
    for source in shown.sources:
        if source.kind == "note" and source.note_id:
            note = note_of(user_key, source.note_id)
            if note is None:
                deleted.add(source.note_id)
            elif note.version != source.version:
                source = source.model_copy(update={"note_state": "changed"})
        sources.append(source)
    return without(shown.model_copy(update={"sources": sources}), deleted)


def without(shown: Turn, note_ids: set[str]) -> Turn:
    """The turn with no word of these notes."""
    gone = {source.no for source in shown.sources if source.note_id in note_ids}
    if not gone:
        return shown

    def source_now(source: Source) -> Source:
        if source.no not in gone:
            return source
        return source.model_copy(
            update={"title": None, "quote": None, "place": None, "note_state": "deleted"}
        )

    def block_now(block: Block) -> Block:
        if gone.isdisjoint(block.citations):
            return block
        return block.model_copy(update={"text": texts.text("notes.deleted")})

    return shown.model_copy(
        update={
            "sources": [source_now(source) for source in shown.sources],
            "blocks": [block_now(block) for block in shown.blocks],
        }
    )


async def erase(user_key: str, note_id: str) -> None:
    """Take the words of a note out of every stored answer."""
    # shortcut: this reads every answer on notes of the owner. Keep the notes of each answer in
    # memory when an owner has thousands of them.
    for info in await ports().files.list("notes", store.path(user_key, "turns", "")):
        stored = NoteTurn.model_validate_json(await ports().files.get("notes", info.path))
        if note_id in stored.note_ids:
            left = NoteTurn(
                turn=without(stored.turn, {note_id}),
                note_ids=[one for one in stored.note_ids if one != note_id],
            )
            content = left.model_dump_json().encode()
            await ports().files.put("notes", info.path, content, overwrite=True)


# --- The record -------------------------------------------------------------------------


def _claim(result: ClaimResult) -> ClaimResult:
    text = hashlib.sha256(result.claim.text.encode()).hexdigest()
    claim: Claim = result.claim.model_copy(update={"text": text})
    checks = [
        check
        if check.detail is None or isinstance(check.detail, float)
        else CheckResult(check=check.check, result=check.result, detail=None)
        for check in result.checks
    ]
    return result.model_copy(update={"claim": claim, "checks": checks})


def without_words(record: TurnRecord, path: str, file_hash: str) -> TurnRecord:
    """The record of a turn on notes: identifiers, checks, times and cost, and no word of it."""
    shown = record.shown
    decline = shown.decline
    if decline:
        key: str = "restricted_content" if decline.reason == "restricted" else decline.reason
        key = "no_evidence_notes" if key == "no_evidence" else key
        known = f"decline.{key}" in texts.TEXTS
        text = texts.text(f"decline.{key}") if known else texts.text("decline.out_of_scope")
        decline = Decline(reason=decline.reason, text=text, offer=None)
    bare = shown.model_copy(
        update={
            "question": None,
            "company_key": None,
            "source_line": None,
            "blocks": [],
            "sources": [],
            "facts": [],
            "suggestions": [],
            "decline": decline,
        }
    )
    return record.model_copy(
        update={
            "shown": bare,
            "router": None,
            "plan": None,
            "from_suggestion": None,
            # The company of the question is a word of it.
            "filters": [
                [c for c in clauses if (c.field, c.op) != ("company_keys", "any_in")]
                for clauses in record.filters
            ],
            "claims": [_claim(result) for result in record.claims],
            "notes_file": path,
            "notes_hash": file_hash,
        }
    )
