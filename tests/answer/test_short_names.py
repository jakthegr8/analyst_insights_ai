"""The writer knows each passage by a short name, and everything after its reply holds the key."""

import json
from collections.abc import AsyncIterator
from typing import Any

import pytest

from app.policy import snapshot
from contracts.ports import StreamItem
from tests.answer.conftest import RAIL, Desk, Result, claim
from tests.conftest import TestClock

QUESTION = "How did weekly carloads of ZZRL move in September?"
REPORT = "RPT000123"  # a question on it sends its passages in reading order: VOLUMES is `p3`
VOLUMES, TARGET = "RPT000123_v1_0003", "RPT000123_v1_0006"
FUEL = "Fuel costs fell 4%."
RAISED = "We raise our target to $36.00 from $34.00."


def keys(result: Result) -> list[str]:
    """The passages that the writer got, in the order of its prompt."""
    return [passage["passage_id"] for passage in result.outcome.passages]


def cited(result: Result) -> list[list[str]]:
    """The passages of each claim, as the turn record holds them."""
    return [one.claim.passage_ids for one in result.outcome.claims]


async def as_written(
    desk: Desk, monkeypatch: pytest.MonkeyPatch, *claims: dict[str, Any], report: str = REPORT
) -> Result:
    """The writer gives the claims as they stand: the Desk puts no name in the place of a key."""

    async def stream_items(*_: object) -> AsyncIterator[StreamItem]:
        for one in claims:
            yield StreamItem(data=one)

    monkeypatch.setattr(desk.fakes, "stream_items", stream_items)
    return await desk.ask("What does it say?", report=report)


def plan(*questions: str) -> dict[str, Any]:
    return {
        "steps": [
            {
                "step_id": f"s{number}",
                "kind": "search",
                "question": question,
                "companies": [RAIL],
                "lookup": None,
                "depends_on": [],
            }
            for number, question in enumerate(questions, start=1)
        ]
    }


async def test_a_short_name_in_a_claim(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> None:
    """Scenario: A short name in a claim."""
    desk.fakes.canned["writer"] = []  # the fake writes a claim on each passage, by its name
    result = await desk.ask(QUESTION)
    sent = {passage["passage_id"]: passage for passage in result.outcome.passages}
    names = [f"p{number}" for number in range(1, len(sent) + 1)]
    (prompt,) = desk.called("writer")
    read = json.loads(prompt)["passages"]
    assert len(sent) > 1 and [passage["passage_id"] for passage in read] == names
    assert [p["answer_text"] for p in read] == [p["answer_text"] for p in sent.values()]
    assert not any(key in prompt for key in sent)

    claims = [one.claim for one in result.outcome.claims]
    for one in claims:
        (key,) = one.passage_ids  # the passage whose first sentence the fake copied
        assert one.text in sent[key]["answer_text"]
        assert {number.passage_id for number in one.numbers} <= {key}
    assert any(one.numbers for one in claims)
    assert result.sentences and {source.passage_id for source in result.shown.sources} <= set(sent)
    after = json.dumps([result.shown.as_json(), result.events, [c.as_json() for c in claims]])
    assert not any(f'"{name}"' in after for name in names)

    # A claim that names `p3` and `p6`: the record and the sources hold the two keys.
    result = await as_written(
        desk, monkeypatch, claim(f"{FUEL} {RAISED}", "p3", "p6", numbers=["4%", "$36.00"])
    )
    assert (keys(result)[2], keys(result)[5]) == (VOLUMES, TARGET)
    (recorded,) = result.outcome.claims
    assert recorded.released and recorded.claim.passage_ids == [VOLUMES, TARGET]
    assert [number.passage_id for number in recorded.claim.numbers] == [VOLUMES, VOLUMES]
    (sentence,) = result.sentences
    sources = [result.shown.sources[no - 1].passage_id for no in sentence.citations]
    assert sources == [VOLUMES, TARGET]


async def test_a_name_that_the_prompt_did_not_give(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: A name that the prompt did not give."""
    ends = []
    # The key of no passage, a name after the last one, and the key of a passage that was sent.
    for word in ("RPT000999_v1_0001", "p99", VOLUMES):
        result = await as_written(desk, monkeypatch, claim(FUEL, word, numbers=["4%"]))
        assert keys(result)[2] == VOLUMES  # the writer got the passage, under the name `p3`
        (one,) = result.outcome.claims
        assert one.claim.passage_ids == [word] and one.claim.numbers[0].passage_id == word
        assert [(c.result, c.detail) for c in one.checks if c.check == "citation"] == [
            ("fail", word)
        ]
        ends.append((result.failed(), result.notices, result.decline, result.shown.sources))
    assert ends[0] == ends[1] == ends[2] and ends[0][1] == ["sentence_removed"]
    # The name of the passage passes. Beside that name, the key is still no passage of the call.
    assert (await as_written(desk, monkeypatch, claim(FUEL, "p3"))).text == FUEL
    result = await as_written(desk, monkeypatch, claim(FUEL, "p3", VOLUMES))
    assert "citation" in result.failed() and not result.sentences
    # A key in one claim takes the passage from that claim only: the next one names it and passes.
    result = await as_written(desk, monkeypatch, claim(FUEL, VOLUMES), claim(FUEL, "p3"))
    assert [one.released for one in result.outcome.claims] == [False, True]


async def test_each_writer_call_has_names_of_its_own(desk: Desk) -> None:
    """A multi-step question has one writer call, for the passages of all its steps."""
    carloads, target = "Weekly carloads of ZZRL", "raise our target to apply EBITDA estimate ZZRL"
    desk.route("multi_step", RAIL)
    desk.write(claim(FUEL, VOLUMES, numbers=["4%"]), claim(RAISED, TARGET, numbers=["$36.00"]))
    named = []
    for steps in ((carloads, target), (target, carloads)):
        desk.reply("planner", plan(*steps))
        result = await desk.ask("How did the carloads and the target of ZZRL move?")
        assert len(desk.queries) == 2 and len(desk.called("writer")) == 1
        assert cited(result) == [[VOLUMES], [TARGET]]
        assert [block.text for block in result.sentences] == [FUEL, RAISED]
        named.append(dict(desk.named))  # the name that the writer of this call gave for each key
    # The second call knew the same two passages by other names, and the same keys came back.
    assert named[0].keys() == named[1].keys() == {VOLUMES, TARGET}
    assert named[0][VOLUMES] != named[1][VOLUMES] and named[0][TARGET] != named[1][TARGET]


@pytest.mark.parametrize("days", [0, 2], ids=["today", "zzpl_restricted"])
async def test_the_canned_replies_name_the_passages_that_they_mean(
    desk: Desk, clock: TestClock, days: int
) -> None:
    """A reply of `fixtures/models/writer.jsonl` names a passage by its place in the prompt.

    The place moves when the search ranks otherwise: write the names of the file again then. The
    browser tests ask on the clock of the day, when ZZPL is restricted as well, and a passage
    that names it is not in the prompt.
    """
    clock.advance(days=days)
    await snapshot.refresh()
    result = await desk.ask("How far did the operating margin rise at ZZRL?")
    assert cited(result) == [[VOLUMES]] and result.failed() == ["number"]
    result = await desk.ask("How did the margin and the target of ZZRL move?")
    assert cited(result) == [[VOLUMES], [TARGET], [VOLUMES]]
    assert len(result.sentences) == 2 and result.notices == ["sentence_removed"]
