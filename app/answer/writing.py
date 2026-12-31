"""The writer: its prompt, the checks on each claim, and the end of an answer."""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any, Literal

from app import texts
from app.answer.checks import Verdict, check_again, check_claim
from app.answer.numbers import SLOT, with_column_names
from app.answer.reader import Passage
from app.answer.state import Answer, Declined, Finished, Labels, headings, section
from app.answer.words import asks_cause, gives_cause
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
)
# The claims whose checks run beside the writer stream, and so the most support calls at one
# time. A stop wastes the checks of the claims after it: at most this many.
_CHECKS_AT_ONE_TIME = 4
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_Check = asyncio.Task[tuple[Claim, Verdict]]
# What the reader hands on, in the order of the stream: the check of a claim, the usage item,
# the fault that ended the stream, or None at its end.
_Ahead = asyncio.Queue[_Check | StreamItem | Exception | None]


# The words of a sentence that only gives a rating or a target, with its report.
_PLAIN_STATEMENT = frozenset(
    "a an and as at by dated for from gave given gives had has in is it its of on per price "
    "published rated rating report research set share stated states target that the this to was "
    "with".split()
)


def _words(text: str) -> set[str]:
    """`25 September 2025` and `25 Sep 2025` are alike, and so are `36` and `36.00`."""
    text = re.sub(rf"\b({_MONTHS})[a-z]*", r"\1", text.casefold())
    return {
        word.rstrip("0").rstrip(".") if "." in word else word
        for word in re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+", text.replace(",", ""))
    }


def _says_again(text: str, said: Sequence[str], company: str) -> bool:
    """Whether a sentence has nothing that one earlier sentence does not have. Any other word,
    such as "cut" or "not", or another number keeps it. The name of the only `company` of the
    answer is nothing new: the sentence on the upside does not give it."""
    new = _words(text) - _PLAIN_STATEMENT - _words(company)
    return any(new <= _words(one) for one in said)


def no_evidence(a: Answer, *, in_report: bool) -> Declined:
    if in_report:
        return Declined(
            "no_evidence",
            texts.text("decline.no_evidence_report"),
            Offer(kind="ask_all_reports", options=[]),
        )
    return Declined("no_evidence", texts.text("decline.no_evidence"))


def _prompt(
    a: Answer,
    task: Task,
    passages: Sequence[Passage],
    names: Mapping[str, str],
    only: str | None,
    said: Sequence[str],
) -> str:
    # A report on a sector has one part on risks for each company, and only a wider heading names
    # the company. With passages of one report alone the writer could not tell whose risks they are.
    of_one_report = len({p["document_id"] for p in passages}) == 1
    # What repeats stands first: the service reads a start that it has seen from its cache.
    return json.dumps(
        {
            "passages": [
                {field: p[field] for field in _FOR_THE_WRITER}
                | {
                    "passage_id": name,
                    "section": headings(p) if of_one_report else section(p),
                    "answer_text": with_column_names(p["answer_text"], p["report_date"]),
                }
                for name, p in zip(names, passages, strict=True)
            ],
            "facts": [] if only else [fact.as_json() for fact in a.shown.facts],
            "task": task,
            "question": only or a.question or None,
            "companies": [
                {"company_key": key, "name": a.reader.company_name(key)} for key in a.company_keys
            ],
            "already_said": said,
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
    only: str | None = None,
    said: Sequence[str] | None = None,
    stopped: str | None = None,
    of_notes: bool = False,
) -> bool:
    """Write the answer, sentence by sentence. False when the writer or the support check is not
    there: the caller then shows passages. Raises `Declined` when no sentence was released.

    `only`: the part of the question that code has not answered. The writer gets it in the place
    of the question, and no facts: with them it gives the values again and stops there.
    `said`: the sentences that it must not give again, else all of the answer so far.
    `stopped`: for one part of an answer, the notice of a stop for removed sentences. That stop
    then ends this call and not the turn, and a part with no sentence raises nothing.
    `of_notes`: the passages are of private notes, and the prompt says so."""
    if said is None:
        said = [block.text for block in a.shown.blocks if block.kind == "sentence"]
    if settings.passage_only:
        a.degrade("passage_only_setting")
        return False
    sent = {passage["passage_id"]: passage for passage in passages}
    # A claim names its passages, and the length of the reply is most of the time of the call.
    # So the prompt of this call gives each passage a short name in the place of its key.
    names = {f"p{number}": p["passage_id"] for number, p in enumerate(passages, start=1)}
    a.outcome.passages = list(passages)
    for retrieved in a.outcome.retrieved:
        retrieved.sent = retrieved.sent or retrieved.passage_id in sent

    await a.status("reading")
    version, system = system_prompt("writer")
    a.outcome.prompts["writer"] = version
    if of_notes:
        a.outcome.prompts["writer_private"], more = system_prompt("writer_private")
        system = f"{system}\n\n{more}"
    await a.status("writing")
    stream = ports().models.stream_items(
        "writer", system, _prompt(a, task, passages, names, only, said), Claim.model_json_schema()
    )
    labels: Labels = ["partial"] if partial else []
    with a.timed("writing"):
        try:
            claims = await _release_claims(a, stream, sent, names, labels, said, stopped)
        except Unavailable:
            return False
        finally:
            # shortcut: the usage is the last item of the stream, and an answer that stops does
            # not come to it: the stream is closed early, or the item was read ahead and is left.
            # So the tokens of a stopped answer are not in its cost. Let the adapter report them
            # if stops become common.
            close = getattr(stream, "aclose", None)
            if close:
                await close()
    asked = task == "answer" and only is None and not of_notes  # the text below names reports
    if a.released and asked and asks_cause(a.question):
        # The writer makes up a cause that no passage states, and the checks remove it. Without a
        # word on it, the figure alone reads as the answer.
        if not any(gives_cause(b.text) for b in a.shown.blocks if b.kind == "sentence"):
            text = "cause_removed" if _cause_in_doubt(a) else "no_cause"
            await a.release("notice", texts.text(f"reply.{text}{'_in_report' * in_report}"))
    if a.released or stopped:
        return True
    if not claims:
        raise no_evidence(a, in_report=in_report)
    raise _nothing_passed(a)


def _cause_in_doubt(a: Answer) -> bool:
    """Whether a removed sentence gave a cause that the reports may state.

    The support check also fails a true cause, for one detail that the passages do not give. Only
    its lowest score says that they do not state the cause at all."""
    for one in a.outcome.claims:
        claim, failed = one.claim, [check for check in one.checks if check.result == "fail"]
        if one.released or not failed or not (claim.passage_ids or claim.fact_ids):
            continue
        made_up = all(check.check == "support" and check.detail == 0 for check in failed)
        if gives_cause(claim.text) and not made_up:
            return True
    return False


def _nothing_passed(a: Answer) -> Declined:
    # Not "the report gives no cause": the checks may have removed one that it does give.
    reason = "no_cause_passed" if asks_cause(a.question) else "nothing_passed"
    return Declined("no_evidence", texts.text(f"decline.{reason}"))


async def _release_claims(
    a: Answer,
    stream: AsyncIterator[StreamItem],
    sent: dict[str, Passage],
    names: Mapping[str, str],
    labels: Labels,
    said: Sequence[str],
    stopped: str | None,
) -> int:
    """The number of claims. Raises `Unavailable` for the writer and for the support check.

    A claim that names no passage and no fact is not counted: it states nothing that could be
    shown, most often that the research does not cover the question. It is in the record, and
    the turn goes on as if the writer had not written it.

    The checks run beside the writer stream: a reader starts the check of each claim when the
    writer has given it, and `_in_order` takes the verdicts in the order of the stream. No task
    outlives this call, whatever ends it: the caller closes the stream next, and a stream that
    the reader still waits on cannot be closed.
    """
    ahead: _Ahead = asyncio.Queue()
    slots = asyncio.Semaphore(_CHECKS_AT_ONE_TIME)
    checks: list[_Check] = []

    async def read() -> None:
        try:
            async for item in stream:
                if item.data is None:
                    ahead.put_nowait(item)
                    continue
                await slots.acquire()  # the reader goes no further ahead of the release
                checks.append(asyncio.create_task(_check(a, item.data, sent, names)))
                ahead.put_nowait(checks[-1])
        except Exception as fault:  # raised at its place in the order, after the claims before it
            ahead.put_nowait(fault)
        else:
            ahead.put_nowait(None)

    reader = asyncio.create_task(read())
    try:
        return await _in_order(a, ahead, slots, labels, said, stopped)
    finally:
        for task in (reader, *checks):
            task.cancel()
        await asyncio.gather(reader, *checks, return_exceptions=True)


async def _check(
    a: Answer, data: Mapping[str, Any], sent: dict[str, Passage], names: Mapping[str, str]
) -> tuple[Claim, Verdict]:
    """Give each short name of the claim its key again, then run the checks.

    Nothing reads the claim before this, so a check, a source and the record hold keys. The
    writer knows a passage by the name of its prompt only. Any other word stays as written and
    names a passage that was not sent: also the key of one that was, which no prompt gave.
    """
    claim = Claim.model_validate(data)
    unknown = {one for one in claim.passage_ids if one not in names}
    claim.passage_ids = [names.get(one, one) for one in claim.passage_ids]
    # A key that the writer wrote itself must find no passage: the checks get `sent` without it.
    known = {key: passage for key, passage in sent.items() if key not in unknown}
    return claim, await check_claim(a, claim, known)


async def _in_order(
    a: Answer,
    ahead: _Ahead,
    slots: asyncio.Semaphore,
    labels: Labels,
    said: Sequence[str],
    stopped: str | None,
) -> int:
    """Decide on each claim at its turn, and release it when its checks passed."""
    claims = removed = empty = 0
    company = a.reader.company_name(a.company_keys[0]) if len(a.company_keys) == 1 else ""
    while True:
        item = await ahead.get()
        if item is None:
            return claims - empty
        if isinstance(item, Exception):
            if isinstance(item, Unavailable):
                a.degrade("writer_unavailable")
            raise item
        if isinstance(item, StreamItem):
            if item.usage:
                a.used("writer", item.usage)
            continue
        claims += 1
        if claims == 1:
            await a.status("checking")
        try:
            claim, verdict = await item
        except Unavailable:
            a.degrade("support_unavailable")
            raise
        slots.release()
        check_again(a, verdict)  # the snapshot may have changed while the claim waited
        result = ClaimResult(claim=claim, checks=verdict.results, released=False, block_seq=None)
        a.outcome.claims.append(result)

        if not verdict.failed():
            if _says_again(verdict.text, said, company):
                empty += 1
                continue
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
        # Only the values that code gave above, in one more order: the reader misses nothing.
        if not verdict.failed("restricted", "own_view") and _says_again(
            verdict.text, [" ".join(said)], company
        ):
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
        elif stopped:
            await a.release("notice", stopped)
            return claims - empty
        await a.notice("answer_stopped")
        if a.released:
            raise Finished
        raise _nothing_passed(a)
