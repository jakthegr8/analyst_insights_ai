"""The writer prompt starts with what repeats, and each role counts its cached input tokens."""

import json
import re
from typing import Any

import pytest

from app.prompts import system_prompt
from contracts.ports import Usage
from tests.answer.conftest import Desk

REPORT = "RPT000123"  # a turn on it sends every passage of the report, in reading order


async def writer_prompt(desk: Desk, question: str | None = None, **request: Any) -> str:
    """The prompt of the one writer call of a turn on the report."""
    desk.fakes.canned["writer"] = []  # the fake writes a claim on each passage
    await desk.ask(question, report=REPORT, **request)
    (prompt,) = desk.called("writer")
    return prompt


async def test_two_questions_on_one_report(desk: Desk) -> None:
    """Scenario: Two questions on one report."""
    first = await writer_prompt(desk, "What are the risks?")
    second = await writer_prompt(desk, "How did the margin move?")
    summary = await writer_prompt(desk, action="summary_long")  # it reads the same passages

    start = '{"passages": '
    assert first.startswith(start)
    passages, end = json.JSONDecoder().raw_decode(first, len(start))
    assert len(passages) > 1 and end > len(first) / 2
    assert first[:end] == second[:end] == summary[:end]
    # What differs between the turns comes after the passages.
    assert len({first, second, summary}) == 3
    assert json.loads(second)["question"] == "How did the margin move?"
    assert json.loads(summary)["task"] == "summary_long"


async def test_the_writer_prompt_names_its_input_in_the_order_of_the_user_prompt(
    desk: Desk,
) -> None:
    named = re.findall(r"^- `(\w+)`:", system_prompt("writer")[1], re.M)
    sent = list(json.loads(await writer_prompt(desk, "What are the risks?")))
    assert (
        named
        == sent
        == [
            "passages",
            "facts",
            "task",
            "question",
            "companies",
            "already_said",
        ]
    )


async def test_each_role_counts_its_cached_input_tokens(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: Cached input tokens reach the record. Here: the turn holds them for each role."""
    desk.fakes.canned["writer"] = []
    result = await desk.ask("Weekly carloads of Sample Rail Co. (ZZRL) rose")
    assert result.outcome.tokens.keys() == {"router", "writer"}
    for tokens in result.outcome.tokens.values():  # the fake reports no cached token
        assert tokens.keys() == {"input", "output", "cached"} and tokens["cached"] == 0

    def usage(system: str, user: str, reply: Any) -> Usage:
        return Usage("fake", "1", 1_356, 9, cached_input_tokens=1_152)

    monkeypatch.setattr(desk.fakes, "_usage", usage)
    result = await desk.ask("Weekly carloads of Sample Rail Co. (ZZRL) rose")
    counted = {"input": 1_356, "output": 9, "cached": 1_152}
    assert result.outcome.tokens == {"router": counted, "writer": counted}
