"""The turns of a user, read from the records.

A turn comes back as it was shown. The one change: a turn that covers a company of the
restricted list in force now keeps its question and loses its answer.
"""

from app import texts
from app.facts.companies import find_companies
from app.models.answer import Decline, Turn
from app.models.records import TurnRecord
from app.policy.snapshot import Snapshot, current_lists, current_snapshot
from app.records import store


def _covers_restricted(record: TurnRecord, snapshot: Snapshot) -> bool:
    shown = record.shown
    keys = {fact.company_key for fact in shown.facts if fact.company_key}
    words = [shown.question, shown.source_line, *(s.text for s in shown.suggestions)]
    if record.router:
        keys.update(record.router.companies)
        words.append(record.router.standalone_question)
    reports = {shown.scope.document_id} if shown.scope else set()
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
    for row in current_lists().catalogue:
        if row.document_id in reports:
            keys.update(row.company_keys)
    for text in filter(None, words):
        for mention in find_companies(text):
            if mention.strength == "strong":
                keys.update(mention.company_keys)
    return any(snapshot.is_restricted(key) for key in keys)


async def read_turns(entries: list[store.Entry]) -> list[Turn]:
    """The turns as shown, screened against the restricted list in force now.

    Raises `SnapshotStale`: without the list nothing is shown.
    """
    snapshot = current_snapshot()
    turns = []
    for entry in entries:
        record = await store.read_record(entry.path)
        shown = record.shown
        has_answer = shown.blocks or shown.sources or shown.facts or shown.source_line
        if has_answer and _covers_restricted(record, snapshot):
            shown = shown.model_copy(
                update={
                    "status": "declined",
                    "source_line": None,
                    "blocks": [],
                    "sources": [],
                    "facts": [],
                    "suggestions": [],
                    "decline": Decline(
                        reason="restricted",
                        text=texts.text("decline.restricted_content"),
                        offer=None,
                    ),
                }
            )
        turns.append(shown)
    return turns
