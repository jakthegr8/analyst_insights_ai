"""Path J: an answer from the private notes of the user, or from the notes and the reports.

Rules: docs/specs/19-notes-and-drafts.md, "The user chooses where an answer comes from".
"""

from collections.abc import Sequence

from app import texts
from app.answer.reader import Passage
from app.answer.search import RankerDown, embedding, evidence, gate, read
from app.answer.state import Answer, Declined
from app.answer.writing import write
from app.models.answer import Offer
from app.notes import index
from app.settings import settings


async def passages_on(a: Answer, question: str, company_keys: Sequence[str]) -> list[Passage]:
    """The passages of the notes that passed the gate, best first."""
    owner = a.reader.notes_owner
    assert owner  # `createTurn` refuses the request of a user with no notes
    await a.status("searching")
    reply, clauses = index.query(owner, question, await embedding(a, question))
    hits, found = await read(a, reply, clauses)
    if company_keys:
        # Not a clause of the query: a note without a company counts for every company.
        hits = [
            hit
            for hit in hits
            if not hit.passage["company_keys"]
            or not set(company_keys).isdisjoint(hit.passage["company_keys"])
        ]
    kept = gate(a, hits, found, drop_under=settings.gate_notes, pass_at=settings.gate_notes)
    return [hit.passage for hit in kept[: settings.writer_passages_report_question]]


async def _write(a: Answer, passages: Sequence[Passage], *, of_notes: bool) -> bool:
    """One of the two parts. False when it gave nothing."""
    before = len(a.shown.blocks)
    stopped = texts.text("notice.answer_stopped")
    if passages and not await write(
        a, "answer", passages, said=[], stopped=stopped, of_notes=of_notes
    ):
        await a.show_passages(passages)
    return any(block.kind in ("sentence", "passage") for block in a.shown.blocks[before:])


async def _of_notes(a: Answer) -> bool:
    try:
        found = await passages_on(a, a.question, a.company_keys)
    except RankerDown as down:
        await a.show_passages(down.passages)
        return True
    return await _write(a, found, of_notes=True)


async def _of_reports(a: Answer, notice: str | None) -> bool:
    # shortcut: the reports are only searched here. The values of a list, such as the ratings by
    # date, need a question with "Reports". Take the paths of the pipeline when users miss them.
    try:
        found = await evidence(
            a, a.question, a.company_keys, settings.writer_passages_report_question
        )
    except RankerDown as down:
        found = down.passages
        if notice and found:
            await a.release("notice", notice)
        await a.show_passages(found)
        return True
    if notice and found:
        await a.release("notice", notice)
    return await _write(a, found, of_notes=False)


async def answer(a: Answer) -> None:
    both = a.shown.evidence_from == "both"
    # One writer call for each side: no sentence can rest on a note and on a report.
    from_notes = await _of_notes(a)
    if not both:
        if not from_notes:
            text = texts.text("decline.no_evidence_notes")
            raise Declined("no_evidence", text, Offer(kind="ask_reports", options=[]))
        return
    # The notice waits for the search on the reports: with nothing there either, the turn declines.
    if await _of_reports(a, None if from_notes else texts.text("notice.no_notes")):
        return
    if not from_notes:
        raise Declined("no_evidence", texts.text("decline.no_evidence_both"))
    await a.release("notice", texts.text("notice.no_reports"))
