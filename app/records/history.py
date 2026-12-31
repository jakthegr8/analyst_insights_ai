"""The turns of a user, read from the records.

A turn comes back as it was shown, with one change. A turn that covers a company of the
restricted list in force now, or that used a report that was restricted or withdrawn since,
keeps its question and loses its answer.
"""

import asyncio
from itertools import chain

from app import texts
from app.facts import lookups
from app.facts.companies import strong_keys
from app.facts.index import index
from app.models.answer import Decline, DeclineReason, RouterOutput, Turn
from app.notes import turns as note_turns
from app.policy.snapshot import Snapshot, current_snapshot
from app.records import store


def _covers_restricted(shown: Turn, router: RouterOutput | None, snapshot: Snapshot) -> bool:
    keys = {fact.company_key for fact in shown.facts if fact.company_key}
    if shown.company_key:
        keys.add(shown.company_key)
    words = [shown.question, shown.source_line, *(s.text for s in shown.suggestions)]
    if router:
        keys.update(router.companies)
        words.append(router.standalone_question)
    reports = {shown.scope.document_id} if shown.scope else set()
    # An answer may cite a report that names a restricted company and does not open (`can_open`).
    # That report was closed when the answer was given, so it closes the answer only by its own
    # company.
    # shortcut: a second company of such a report that is restricted later does not close the
    # answer, record the companies of each cited passage when that has to close it.
    closed_then = {
        source.document_id
        for source in shown.sources
        if source.document_id and not source.can_open and source.document_id not in reports
    }
    for source in shown.sources:
        words += [source.title, source.quote, source.label]
        if source.document_id:
            reports.add(source.document_id)
    for block in shown.blocks:
        # A count of path F may name a company as "restricted, not counted". The companies that
        # its values are about are in `facts`.
        if shown.path != "F":
            words.append(block.text)
        if hit := block.report_hit:
            words += [hit.title, *hit.company_names]
            reports.add(hit.document_id)
            if hit.snippet:
                words.append(hit.snippet.pre + hit.snippet.hit + hit.snippet.post)
    restricted = snapshot.restricted_keys()
    for row in chain.from_iterable(index().reports.get(report or "", ()) for report in reports):
        keys.update(row.company_keys)
        if (
            row.document_id not in closed_then
            and snapshot.is_live(row.document_id, row.version)
            and lookups.names_one_of(row, restricted)
        ):
            return True
    for text in filter(None, words):
        keys.update(strong_keys(text))
    return not restricted.isdisjoint(keys)


def _uses_withdrawn(shown: Turn, snapshot: Snapshot) -> bool:
    """A report that got a newer version is still live."""
    reports = {s.document_id for s in shown.sources if s.kind == "passage" and s.document_id}
    reports |= {block.report_hit.document_id for block in shown.blocks if block.report_hit}
    return any(not snapshot.is_live(report) for report in reports)


def screen(shown: Turn, router: RouterOutput | None = None) -> Turn:
    """The turn itself when it may still be shown, otherwise a copy with a decline.

    Raises `SnapshotStale` for a turn with an answer: without the lists none is shown.
    """
    if not (shown.blocks or shown.sources or shown.facts or shown.source_line):
        return shown  # also the decline of a question that was asked on a stale snapshot
    snapshot = current_snapshot()
    reason: DeclineReason
    if _covers_restricted(shown, router, snapshot):
        reason, key = "restricted", "decline.restricted_content"
    elif _uses_withdrawn(shown, snapshot):
        reason, key = "no_evidence", "decline.withdrawn_content"
    else:
        return shown
    return shown.model_copy(
        update={
            "status": "declined",
            "source_line": None,
            "blocks": [],
            "sources": [],
            "facts": [],
            "suggestions": [],
            "decline": Decline(reason=reason, text=texts.text(key), offer=None),
        }
    )


async def read_turns(entries: list[store.Entry]) -> list[Turn]:
    """The recorded turns, each screened against the lists in force now."""
    # The files are read at the same time: one after the other, a long conversation opens slowly.
    # shortcut: all of them at once, and a failed read does not stop the others. Read
    # `store.START_READS` at a time when a conversation has some hundreds of turns.
    return list(await asyncio.gather(*(_read_turn(entry) for entry in entries)))


async def _read_turn(entry: store.Entry) -> Turn:
    if entry.notes_file and (turn := await note_turns.read(entry.notes_file)):
        return screen(turn)
    record = await store.read_record(entry.path)
    return screen(record.shown, record.router)
