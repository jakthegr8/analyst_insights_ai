"""The follow-ups of turns that the real pipeline answered (docs/specs/07-suggestions.md).

The tests of `tests/suggestions` use doubles of `run_turn`. These read the sources, the citations,
the passages and the facts as the pipeline leaves them.
"""

import json
from typing import Any

from app.answer.pipeline import TurnContext
from app.models.answer import Suggestion
from app.models.api import TurnRequest
from app.settings import settings
from app.suggestions import engine
from app.turns.release import LiveTurn
from tests.answer.conftest import RAIL, Desk, Result

QUESTION = "How did weekly carloads of ZZRL move in September?"
LATEST = "What do the latest reports say about Sample Rail Co.?"
HISTORY = "How did the rating on Sample Rail Co. change over time?"
RISKS = "Which risks do the reports name for Sample Rail Co.?"
BASIS = "What is the price target on Sample Rail Co. based on?"


async def follow_ups(desk: Desk, result: Result) -> list[Suggestion]:
    async def emit(name: str, data: Any) -> None:
        return None

    request = TurnRequest(origin="ask", question=result.shown.question or "Why?")
    desk.fakes.calls.clear()
    context = TurnContext(LiveTurn(result.shown, emit), desk.user, request)
    return await engine.suggest(context, result.outcome)


def texts_of(suggestions: list[Suggestion]) -> list[str]:
    return [suggestion.text for suggestion in suggestions]


async def test_the_suggester_reads_what_the_answer_cites(desk: Desk) -> None:
    desk.fakes.canned["writer"] = []
    # A question on a chart: the search then gives the charts too, and no sentence cites one.
    result = await desk.ask(QUESTION.replace("weekly carloads", "the chart of weekly carloads"))
    numbers = {no for block in result.sentences for no in block.citations}
    cited = {source.passage_id for source in result.shown.sources if source.no in numbers}
    read = {passage["passage_id"] for passage in result.outcome.passages}
    assert cited and cited < read  # the writer read a passage that no sentence cites

    assert len(await follow_ups(desk, result)) == 3
    (prompt,) = [json.loads(text) for name, text in desk.fakes.calls if name == "suggester"]
    texts = {p["answer_text"][:600] for p in result.outcome.passages if p["passage_id"] in cited}
    assert {passage["answer_text"] for passage in prompt["passages"]} == texts
    names = [passage["passage_id"] for passage in prompt["passages"]]
    assert names == [f"p{number}" for number in range(1, len(cited) + 1)]
    assert max(len(passage["answer_text"]) for passage in prompt["passages"]) <= 600
    assert settings.suggestion_passage_chars == 600


async def test_the_rule_made_questions_of_a_search_answer(desk: Desk) -> None:
    """The first sentence cites a report with a title of its own: code asks for its key points."""
    desk.fakes.canned["writer"] = []
    desk.fakes.unavailable = frozenset({"suggester"})
    result = await desk.ask(QUESTION)
    first = result.shown.sources[0]
    assert first.title and result.sentences[0].citations == [first.no]
    assert texts_of(await follow_ups(desk, result)) == [
        f'What are the key points of the report "{first.title}"?',
        RISKS,
        HISTORY,
    ]
    assert "embed" not in [name for name, _ in desk.fakes.calls]


async def test_a_lookup_answer(desk: Desk) -> None:
    """Scenario: A lookup answer. It rests on no passage: no suggester call, and code asks.

    The answer shows the rating and the target as facts: no question asks for them again.
    """
    desk.route("coverage_fact", RAIL, lookup="current_rating", time_intent="current")
    result = await desk.ask("What is the rating on ZZRL?")
    assert result.shown.path == "F" and not result.outcome.passages
    assert {"rating", "price_target"} <= {fact.type for fact in result.shown.facts}
    assert texts_of(await follow_ups(desk, result)) == [LATEST, HISTORY, RISKS]
    assert not {"suggester", "embed"} & {name for name, _ in desk.fakes.calls}
    # The turn that looked the history up is not asked for the history again.
    desk.route("coverage_fact", RAIL, lookup="rating_history")
    result = await desk.ask("How did the rating on ZZRL change?")
    assert result.shown.path == "F"
    assert HISTORY not in texts_of(await follow_ups(desk, result))


async def test_a_stored_summary(desk: Desk) -> None:
    """Scenario: A stored summary. The stored text is the one passage of the suggester call."""
    result = await desk.ask(report="RPT000123", action="summary_short")
    assert result.shown.path == "D"
    (stored,) = result.outcome.passages
    assert len(await follow_ups(desk, result)) == 3
    (prompt,) = [json.loads(text) for name, text in desk.fakes.calls if name == "suggester"]
    (read,) = prompt["passages"]
    assert read["passage_id"] == "p1" and read["answer_text"] == stored["answer_text"][:600]
    assert prompt["answer"] == [block.text for block in result.sentences]


async def test_the_summary_of_a_report_is_not_asked_for_again(desk: Desk) -> None:
    """The summary shows the price target of the report: code asks what the target rests on."""
    desk.fakes.canned["writer"] = []
    desk.fakes.unavailable = frozenset({"suggester"})
    result = await desk.ask(None, report="RPT000123", action="summary_long")
    assert result.shown.path == "E"
    assert "price_target" in {fact.type for fact in result.shown.facts}
    assert texts_of(await follow_ups(desk, result)) == [BASIS, RISKS, HISTORY]
