"""The sentence checks run beside the writer stream, and the sentences leave in its order.

A test forces an order with events: the support call of a sentence waits for what the test
names, and the writer of a test gives its claims and then fails or writes on.
"""

import asyncio
import gc
import json
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from types import SimpleNamespace
from typing import Any

import pytest

from app.answer.checks import Verdict, check_again
from app.answer.pipeline import TurnOutcome
from contracts.ports import StreamItem, Unavailable
from tests.answer.conftest import PIPELINES, Desk, Result, claim

QUESTION = "How did weekly carloads of ZZRL move in September?"  # the search finds both passages
REPORT = "RPT000123"
VOLUMES, PRICING = "RPT000123_v1_0003", "RPT000123_v1_0005"  # the second names ZZPL as well
CLAIMS = [
    claim("Fuel costs fell 4%.", VOLUMES, numbers=["4%"]),
    claim("Staff costs rose 2%.", VOLUMES, numbers=["2%"]),
    claim("Bulk freight led the recovery.", VOLUMES),
    claim("Grain carloads rose 11.4%.", VOLUMES, numbers=["11.4%"]),
    claim("Fertiliser carloads rose 8.3%.", VOLUMES, numbers=["8.3%"]),
    claim("Intermodal volumes fell 1.5%.", VOLUMES, numbers=["1.5%"]),
    claim("The operating margin rose to 39%.", VOLUMES, numbers=["39%"]),
    claim("Carloads rose 6.2% on a year earlier.", VOLUMES, numbers=["6.2%"]),
    claim("Two customers moved freight to road haulage.", VOLUMES),
]
FIRST, SECOND, THIRD, FOURTH = CLAIMS[:4]
ONE, TWO, THREE, FOUR = (one["text"] for one in CLAIMS[:4])
WRONG = claim("The margin rose to 41%.", VOLUMES, numbers=["41%"])
NAMES = claim("Rates matter for Sample Bank Co. too.", VOLUMES)
CRUDE = claim("Crude oil by rail stays a small business for the company.", PRICING)


async def never() -> None:
    await asyncio.Event().wait()


class Support:
    """The support model of a test. A call waits for what `waits` names for its sentence."""

    def __init__(self, desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
        self.waits: dict[str, Callable[[], Awaitable[object]]] = {}
        self.begun: defaultdict[str, asyncio.Event] = defaultdict(asyncio.Event)
        self.ended: defaultdict[str, asyncio.Event] = defaultdict(asyncio.Event)
        self.started: list[str] = []
        self.finished: list[str] = []
        self.cancelled: list[str] = []
        self.in_flight = self.most = 0
        self._real = desk.fakes.support
        monkeypatch.setattr(desk.fakes, "support", self)

    async def __call__(self, sentence: str, passages: Sequence[str]) -> float:
        self.started.append(sentence)
        self.in_flight += 1
        self.most = max(self.most, self.in_flight)
        self.begun[sentence].set()
        try:
            if sentence in self.waits:
                await self.waits[sentence]()
            return float(await self._real(sentence, passages))
        except asyncio.CancelledError:
            self.cancelled.append(sentence)
            raise
        finally:
            self.in_flight -= 1
            self.finished.append(sentence)
            self.ended[sentence].set()


@pytest.fixture
def support(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> Support:
    return Support(desk, monkeypatch)


class Writer:
    """A writer that gives the claims, and then fails with `then` or writes on with no end."""

    def __init__(self, *claims: dict[str, Any], then: Exception | None = None) -> None:
        self.claims, self.then = claims, then
        self.given = asyncio.Event()  # every claim was read
        self.closed = False

    async def stream_items(self, *_: object) -> AsyncIterator[StreamItem]:
        try:
            for item in self.claims:
                yield StreamItem(data=item)
            self.given.set()
            if self.then:
                raise self.then
            await never()
        finally:
            self.closed = True


def writer_of(
    desk: Desk,
    monkeypatch: pytest.MonkeyPatch,
    *claims: dict[str, Any],
    then: Exception | None = None,
) -> Writer:
    writer = Writer(*claims, then=then)
    monkeypatch.setattr(desk.fakes, "stream_items", desk.by_name(writer.stream_items))
    return writer


async def soon[T](wait: Awaitable[T]) -> T:
    """Not a wait that makes an order: it ends a test that would wait for ever when one is lost."""
    async with asyncio.timeout(5):
        return await wait


async def ask(desk: Desk, *claims: dict[str, Any]) -> Result:
    """One turn. With claims, the fake writer gives them."""
    if claims:
        desk.write(*claims)
    return await soon(desk.ask(QUESTION))


def recorded(outcome: TurnOutcome) -> list[str]:
    return [result.claim.text for result in outcome.claims]


async def review_items(desk: Desk, kind: str) -> int:
    items = await desk.ports.files.list("facts", "review/")
    kinds = [json.loads(await desk.ports.files.get("facts", item.path))["kind"] for item in items]
    return kinds.count(kind)


# --- The order -------------------------------------------------------------------------


async def test_a_later_check_ends_first(desk: Desk, support: Support) -> None:
    support.waits[ONE] = support.ended[THREE].wait
    result = await ask(desk, FIRST, SECOND, THIRD)
    assert support.finished == [TWO, THREE, ONE]
    assert [block.text for block in result.shown.blocks] == [ONE, TWO, THREE]
    assert recorded(result.outcome) == [ONE, TWO, THREE]
    assert [one.block_seq for one in result.outcome.claims] == [1, 2, 3]


async def test_the_checks_overlap_and_at_most_four_run_at_one_time(
    desk: Desk, support: Support
) -> None:
    texts = [one["text"] for one in CLAIMS]
    # A call ends when the call three claims on has begun: the four of them are in flight then.
    for held, fourth in zip(texts, texts[3:], strict=False):
        support.waits[held] = support.begun[fourth].wait
    result = await ask(desk, *CLAIMS)
    assert support.started == texts and support.most == 4
    assert [block.text for block in result.sentences] == texts


async def test_at_most_four_claims_are_ahead_of_the_release(desk: Desk, support: Support) -> None:
    """A slot is free again when the claim is decided at its turn, not when its check has ended."""
    texts = [one["text"] for one in CLAIMS]
    hold = asyncio.Event()
    support.waits[texts[0]] = hold.wait
    turn = asyncio.create_task(ask(desk, *CLAIMS))
    await soon(support.ended[texts[3]].wait())
    for _ in range(20):  # turns of the loop, in which a fifth check would start
        await asyncio.sleep(0)
    assert support.started == texts[:4]
    hold.set()
    result = await soon(turn)
    assert [block.text for block in result.sentences] == texts and support.most <= 4


# --- The ways out ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("claims", "notices"),
    [
        ((FIRST, WRONG, WRONG, THIRD), ["sentence_removed", "answer_stopped"]),
        ((FIRST, NAMES, THIRD, FOURTH), ["answer_stopped"]),
    ],
    ids=["two_sentences_fail", "restricted"],
)
async def test_a_stop_cancels_the_checks_of_the_later_sentences(
    desk: Desk,
    support: Support,
    monkeypatch: pytest.MonkeyPatch,
    claims: tuple[dict[str, Any], ...],
    notices: list[str],
) -> None:
    later = [one["text"] for one in claims if one["text"] in (THREE, FOUR)]
    for text in later:
        support.waits[text] = never
    writer = writer_of(desk, monkeypatch, *claims)  # it still writes when the answer stops
    tasks = asyncio.all_tasks()
    result = await ask(desk)
    assert result.shown.status == "answered" and result.outcome.fault is None
    assert result.text == ONE and result.notices == notices
    assert recorded(result.outcome) == [one["text"] for one in claims if one["text"] not in later]
    assert support.started == [ONE, *later] and support.cancelled == later
    assert writer.closed and asyncio.all_tasks() == tasks


async def test_the_cancelled_checks_have_ended_when_the_answer_stops(
    desk: Desk, support: Support, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def ends_slowly() -> None:
        try:
            await never()
        except asyncio.CancelledError:
            for _ in range(1000):  # the way out of a real call takes turns of the loop
                await asyncio.sleep(0)
            raise

    support.waits[THREE] = ends_slowly
    writer_of(desk, monkeypatch, FIRST, WRONG, WRONG, THIRD)
    tasks = asyncio.all_tasks()
    result = await ask(desk)
    assert result.notices == ["sentence_removed", "answer_stopped"]
    assert support.cancelled == [THREE] and asyncio.all_tasks() == tasks


async def test_a_stopped_answer_holds_no_writer_tokens(desk: Desk, support: Support) -> None:
    """The usage is the last item of the stream: the reader has it, and the answer left before."""
    result = await ask(desk, FIRST, WRONG, WRONG, THIRD)
    assert result.notices == ["sentence_removed", "answer_stopped"]
    assert "writer" not in result.outcome.tokens


async def test_the_stream_breaks_with_another_fault(
    desk: Desk, support: Support, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not only `Unavailable` ends a stream: any fault comes at its place, and nothing waits."""
    writer = writer_of(desk, monkeypatch, FIRST, SECOND, then=RuntimeError("broken"))
    tasks = asyncio.all_tasks()
    result = await ask(desk)
    assert [block.text for block in result.shown.blocks[:2]] == [ONE, TWO]
    assert result.outcome.fault == "RuntimeError" and result.outcome.control.degraded == []
    assert writer.closed and asyncio.all_tasks() == tasks


async def test_a_stop_while_the_reader_waits_for_a_slot(
    desk: Desk, support: Support, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reader is then not in the stream: only the caller's close ends the writer."""
    writer = writer_of(desk, monkeypatch, FIRST, NAMES, *CLAIMS[1:8])
    tasks = asyncio.all_tasks()
    result = await ask(desk)
    assert result.notices == ["answer_stopped"] and result.text == ONE
    assert not writer.given.is_set()  # the writer was not read to its end
    assert writer.closed and asyncio.all_tasks() == tasks


async def test_the_support_check_fails_while_an_earlier_one_runs(
    desk: Desk, support: Support
) -> None:
    async def fail() -> None:
        raise Unavailable("The support model is switched off")

    support.waits[ONE] = support.ended[THREE].wait
    support.waits[TWO] = support.waits[THREE] = fail
    result = await ask(desk, FIRST, SECOND, THIRD)
    assert support.finished == [TWO, THREE, ONE]
    assert result.shown.blocks[0].text == ONE and len(result.sentences) == 1
    assert recorded(result.outcome) == [ONE]
    assert result.outcome.control.degraded == ["support_unavailable"]
    assert result.notices == ["passage_only"]
    gc.collect()  # a task that nobody asked for its fault fails the test when it is collected


async def test_the_writer_fails_after_two_claims(
    desk: Desk, support: Support, monkeypatch: pytest.MonkeyPatch
) -> None:
    writer = writer_of(
        desk, monkeypatch, FIRST, SECOND, then=Unavailable("The writer is switched off")
    )
    support.waits[ONE] = writer.given.wait  # the stream has failed before the first check ends
    result = await ask(desk)
    assert [block.text for block in result.shown.blocks[:2]] == [ONE, TWO]
    assert [one.released for one in result.outcome.claims] == [True, True]
    assert result.outcome.control.degraded == ["writer_unavailable"]
    assert result.notices == ["passage_only"] and writer.closed


async def test_a_cancelled_turn_leaves_no_task_behind(
    desk: Desk, support: Support, monkeypatch: pytest.MonkeyPatch
) -> None:
    for text in (ONE, TWO, THREE):
        support.waits[text] = never
    writer = writer_of(desk, monkeypatch, FIRST, SECOND, THIRD)
    tasks = asyncio.all_tasks()
    turn = asyncio.create_task(ask(desk))
    await soon(writer.given.wait())
    assert support.started == [ONE, TWO, THREE] and not support.finished
    turn.cancel()
    with pytest.raises(asyncio.CancelledError):
        await turn
    assert support.cancelled == [ONE, TWO, THREE]
    assert writer.closed and asyncio.all_tasks() == tasks


# --- The snapshot changes while a sentence waits ---------------------------------------


async def test_a_company_becomes_restricted_while_a_sentence_waits(
    desk: Desk, support: Support
) -> None:
    async def restrict() -> None:
        await support.ended[CRUDE["text"]].wait()  # the checks of the second claim have passed
        row = {"company_key": PIPELINES, "effective_from": "2025-09-01T00:00:00Z"}
        await desk.change("restricted.jsonl", lambda rows: [*rows, row | {"effective_to": None}])

    support.waits[ONE] = restrict
    result = await ask(desk, FIRST, CRUDE, SECOND)
    assert result.text == ONE and result.notices == ["answer_stopped"]
    assert result.shown.status == "answered" and recorded(result.outcome) == [ONE, CRUDE["text"]]
    checks = {check.check: check.result for check in result.outcome.claims[1].checks}
    assert checks["support"] == "pass" and result.failed(2) == ["restricted"]
    assert result.outcome.control.restricted_hits == ["sentence"]
    assert await review_items(desk, "restricted_in_answer") == 1


async def test_a_report_is_withdrawn_while_a_sentence_waits(desk: Desk, support: Support) -> None:
    async def withdraw() -> None:
        await support.ended[TWO].wait()
        await desk.change(
            "catalog/documents.jsonl",
            lambda rows: [
                row | {"status": "withdrawn"} if row["document_id"] == REPORT else row
                for row in rows
            ],
        )

    support.waits[ONE] = withdraw
    result = await ask(desk, FIRST, SECOND)
    assert not result.sentences and result.notices == ["sentence_removed", "answer_stopped"]
    for number in (1, 2):
        checks = {check.check: check.result for check in result.outcome.claims[number - 1].checks}
        assert checks["support"] == "pass" and result.failed(number) == ["status"]


def test_a_check_that_failed_stays_failed() -> None:
    """Such a claim got no support call: it is not released when the restriction has ended."""
    verdict = Verdict(text="A sentence.", passages=[], facts=[])
    verdict.note("restricted", None, failed=True)
    verdict.note("status", None, failed=True)
    all_clear: Any = SimpleNamespace(
        names_restricted=lambda text: False,
        passage_is_restricted=lambda passage: False,
        passage_is_live=lambda passage: True,
        fact_is_live=lambda fact: True,
    )
    check_again(all_clear, verdict)
    assert [result.result for result in verdict.results] == ["fail", "fail"]
