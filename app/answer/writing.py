"""The writer: its prompt, the checks on each claim, and the end of an answer."""

import json
from collections.abc import AsyncIterator, Sequence
from typing import Literal

from app import texts
from app.answer.checks import check_claim
from app.answer.numbers import SLOT
from app.answer.state import Answer, Declined, Finished, Labels, Passage
from app.models.answer import Claim, Offer
from app.models.records import ClaimResult
from app.ports import ports
from app.prompts import system_prompt
from app.settings import settings
from contracts.ports import StreamItem, Unavailable

Task = Literal["answer", "summary_short", "summary_long"]
_FOR_THE_WRITER = (
    "passage_id",
    "title",
    "report_date",
    "report_currency",
    "view",
    "answer_text",
)


def no_evidence(a: Answer, *, in_report: bool) -> Declined:
    if in_report:
        return Declined(
            "no_evidence",
            texts.text("decline.no_evidence_report"),
            Offer(kind="ask_all_reports", options=[]),
        )
    return Declined("no_evidence", texts.text("decline.no_evidence"))


def _prompt(a: Answer, task: Task, passages: Sequence[Passage]) -> str:
    return json.dumps(
        {
            "task": task,
            "question": a.question or None,
            "companies": [
                {"company_key": key, "name": a.company_name(key)} for key in a.company_keys
            ],
            "facts": [fact.as_json() for fact in a.shown.facts],
            "passages": [{name: p[name] for name in _FOR_THE_WRITER} for p in passages],
        },
        ensure_ascii=False,
    )


async def write(
    a: Answer,
    task: Task,
    passages: Sequence[Passage],
    *,
    in_report: bool = False,
    partial: bool = False,
) -> bool:
    """Write the answer, sentence by sentence. False when the writer or the support check is not
    there: the caller then shows passages. Raises `Declined` when no sentence was released."""
    if settings.passage_only:
        a.degrade("passage_only_setting")
        return False
    sent = {passage["passage_id"]: passage for passage in passages}
    a.outcome.passages = list(passages)
    for retrieved in a.outcome.retrieved:
        retrieved.sent = retrieved.sent or retrieved.passage_id in sent

    await a.status("reading")
    version, system = system_prompt("writer")
    a.outcome.prompts["writer"] = version
    await a.status("writing")
    stream = ports().models.stream_items(
        "writer", system, _prompt(a, task, passages), Claim.model_json_schema()
    )
    labels: Labels = ["partial"] if partial else []
    with a.timed("writing"):
        try:
            claims = await _release_claims(a, stream, sent, labels)
        except Unavailable:
            return False
        finally:
            # shortcut: a stream that is closed early gives no usage, so the tokens of a stopped
            # answer are not in its cost. Let the adapter report them if stops become common.
            close = getattr(stream, "aclose", None)
            if close:
                await close()
    if not claims:
        raise no_evidence(a, in_report=in_report)
    if not a.released:
        raise Declined("no_evidence", texts.text("decline.nothing_passed"))
    return True


async def _release_claims(
    a: Answer, stream: AsyncIterator[StreamItem], sent: dict[str, Passage], labels: Labels
) -> int:
    """The number of claims. Raises `Unavailable` for the writer and for the support check.

    A claim that names no passage and no fact is not counted: it states nothing that could be
    shown, most often that the research does not cover the question. It is in the record, and
    the turn goes on as if the writer had not written it.
    """
    claims = removed = empty = 0
    while True:
        try:
            item = await anext(stream)
        except StopAsyncIteration:
            return claims - empty
        except Unavailable:
            a.degrade("writer_unavailable")
            raise
        if item.data is None:
            if item.usage:
                a.used("writer", item.usage)
            continue
        claims += 1
        if claims == 1:
            await a.status("checking")
        claim = Claim.model_validate(item.data)
        try:
            verdict = await check_claim(a, claim, sent)
        except Unavailable:
            a.degrade("support_unavailable")
            raise
        result = ClaimResult(claim=claim, checks=verdict.results, released=False, block_seq=None)
        a.outcome.claims.append(result)

        if not verdict.failed():
            citations = [
                await a.cite_passage(p, verdict.text, stale=p["passage_id"] in verdict.stale)
                for p in verdict.passages
            ] + [await a.cite_fact(fact) for fact in verdict.facts]
            result.block_seq = await a.release(
                "sentence",
                verdict.text,
                citations=citations,
                view=claim.view,
                labels=[*verdict.labels, *labels],
            )
            result.released = True
            a.count(released=True)
            continue

        named = claim.passage_ids or claim.fact_ids or SLOT.search(claim.text)
        if not named and not verdict.failed("restricted", "own_view"):
            empty += 1
            continue
        a.count(released=False)
        removed += 1
        if verdict.failed("restricted"):
            await a.open_review("restricted_in_answer", claims)
            await a.stop_restricted()
        if verdict.failed("own_view"):
            await a.open_review("own_view_in_answer", claims)
        elif removed < settings.dropped_sentences_stop:
            await a.notice("sentence_removed")
            continue
        await a.notice("answer_stopped")
        if a.released:
            raise Finished
        return claims - empty
