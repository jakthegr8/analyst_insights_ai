"""The rules of the fake models, one by one (docs/specs/02-interfaces-and-fakes.md)."""

import json
import math
import shutil
import time
from pathlib import Path
from typing import Any

import pytest

from app.adapters.fake_models import _CLAIM_MAX_CHARS, FakeModels
from app.settings import OWN_VIEW_PATTERNS
from contracts.ports import Role, StreamItem, Unavailable
from tests.contract.schemas import check, schema_file

CARD = "4111 1111 1111 1111"  # the published test number of the card schemes
RAIL = {"company_key": "ZZRL:XZZA", "name": "Sample Rail Co.", "match": "strong"}
PIPE = {"company_key": "ZZPL:XZZA", "name": "Sample Pipelines Co.", "match": "strong"}


@pytest.fixture
def fake(fixtures_dir: Path) -> FakeModels:
    return FakeModels(fixtures_dir / "models")


async def _reply(fake: FakeModels, role: Role, **prompt: Any) -> Any:
    return (await fake.structured(role, "", json.dumps(prompt), {})).data


async def _claims(fake: FakeModels, *passages: dict[str, Any]) -> list[Any]:
    prompt = json.dumps({"question": "q", "passages": passages})
    items = [item async for item in fake.stream_items("writer", "", prompt, {})]
    return [item.data for item in items[:-1]]


def _passage(number: int, answer_text: str, view: str = "firm") -> dict[str, Any]:
    key = f"RPT000123_v1_{number:04}"
    return {"passage_id": key, "answer_text": answer_text, "view": view}


async def test_the_embedding_is_the_normalised_count_and_is_the_same_on_every_machine(
    fake: FakeModels,
) -> None:
    (vector, empty) = await fake.embed(["Rail rail margin", ""])
    # Fixed places: a hash that changes from run to run fails here.
    assert {place: value for place, value in enumerate(vector) if value} == pytest.approx(
        {365: 2 / math.sqrt(5), 577: 1 / math.sqrt(5)}
    )
    assert set(empty) == {0.0}


async def test_tokens_are_words_times_1_3_rounded_up(fake: FakeModels) -> None:
    assert [await fake.count_tokens("w " * n) for n in (0, 1, 3, 10, 30)] == [0, 2, 4, 13, 39]


async def test_the_router_keeps_the_strong_matches(fake: FakeModels) -> None:
    weak = {**PIPE, "match": "weak"}
    data = await _reply(fake, "router", question="And its target?", companies=[RAIL, weak])
    check("answer", "router_output", data)
    assert data["type"] == "report_question"
    assert data["companies"] == ["ZZRL:XZZA"]
    assert data["standalone_question"] == "And its target?"


async def test_the_planner_gives_one_search_for_each_company(fake: FakeModels) -> None:
    data = await _reply(fake, "planner", question="Compare them", companies=[RAIL, PIPE])
    assert [(s["kind"], s["companies"]) for s in data["steps"]] == [
        ("search", ["ZZRL:XZZA"]),
        ("search", ["ZZPL:XZZA"]),
    ]
    for companies in ([], [RAIL] * 6):
        check("answer", "plan", await _reply(fake, "planner", question="q", companies=companies))


async def test_the_describer(fake: FakeModels) -> None:
    rows = [["", "2025", "2026"], ["Revenue", "1", "2"]]
    table = await _reply(fake, "describer", rows=rows, header_rows=1, caption="Table 1: Results")
    assert table == {"text": "Table with 2 rows and 3 columns: 2025, 2026"}
    chart = await _reply(fake, "describer", caption="Figure 1: Carloads")
    assert chart == {"text": "Figure 1: Carloads"}


async def test_the_summary_is_the_first_sentences_up_to_500_tokens(fake: FakeModels) -> None:
    text = " ".join(f"Sentence {n} has five words." for n in range(200))
    summary = (await _reply(fake, "summariser", text=text))["text"]
    assert text.startswith(summary) and summary.endswith("words.")
    assert 490 <= await fake.count_tokens(summary) <= 500


async def test_the_suggester_gives_one_candidate_of_each_kind(fake: FakeModels) -> None:
    data = await _reply(fake, "suggester", companies=[RAIL, PIPE], passages=[_passage(3, "Text.")])
    candidates = data["candidates"]
    assert [c["kind"] for c in candidates] == ["deepen", "compare", "quantify", "challenge"]
    for candidate in candidates:
        check("answer", "suggestion_candidate", candidate)
        assert "Sample Rail Co." in candidate["text"]
        assert candidate["passage_ids"] == ["RPT000123_v1_0003"]
        # The filters of docs/specs/07-suggestions.md let all four through.
        assert len(candidate["text"]) <= 160
        assert not any(p.lower() in candidate["text"].lower() for p in OWN_VIEW_PATTERNS)
    vectors = await fake.embed([c["text"] for c in candidates])
    for place, one in enumerate(vectors):
        assert all(math.sumprod(one, other) < 0.85 for other in vectors[:place])
    assert (await _reply(fake, "suggester", companies=[], passages=[]))["candidates"]


async def test_the_writer_gives_the_first_sentence_of_each_passage(fake: FakeModels) -> None:
    first, second, third = await _claims(
        fake,
        _passage(7, "Sample Rail Co. (ZZRL) raised its target to $36.00 for 2026. More.", "mixed"),
        _passage(2, "Management said that volumes rose.\nMore.", "management"),
        _passage(3, ""),  # a chart
        _passage(4, "word " * 200),
    )
    for claim in (first, second, third):
        check("answer", "claim", claim)
    assert first == {
        "text": "Sample Rail Co. (ZZRL) raised its target to $36.00 for 2026.",
        "passage_ids": ["RPT000123_v1_0007"],
        "fact_ids": [],
        "numbers": [{"as_written": "$36.00", "passage_id": "RPT000123_v1_0007"}],
        "view": "firm",
    }
    assert (second["text"], second["view"]) == ("Management said that volumes rose.", "management")
    assert third["passage_ids"] == ["RPT000123_v1_0004"]


async def test_the_writer_writes_sentences_of_a_sample_report(
    fake: FakeModels, fixtures_dir: Path
) -> None:
    paragraphs = [
        element["text"]
        for file in sorted((fixtures_dir / "parsed").glob("*.json"))
        for element in json.loads(file.read_text())["elements"]
        if element["kind"] == "paragraph"
    ]
    claims = await _claims(fake, *(_passage(n, text) for n, text in enumerate(paragraphs)))
    assert len(claims) == len(paragraphs) > 50
    for claim, paragraph in zip(claims, paragraphs, strict=True):
        assert claim["text"] in paragraph
        assert await fake.support(claim["text"], [paragraph]) == 1.0
        assert all(number["as_written"] in claim["text"] for number in claim["numbers"])


@pytest.mark.parametrize(
    ("sentence", "numbers"),
    [
        ("Sales of 1,234.5 or US$36 or 36 USD", ["1,234.5", "US$36", "36 USD"]),
        ("up 41%, 41 percent and 41 per cent", ["41%", "41 percent", "41 per cent"]),
        ("2 percentage points, 2pp, 150 bps", ["2 percentage points", "2pp", "150 bps"]),
        ("150 basis-point cut, 150 basis points", ["150 basis-point", "150 basis points"]),
        ("a range of 3.50 - 3.75%", ["3.50", "3.75%"]),
        ("11.5x and $1.2 billion or 1.2bn", ["11.5x", "$1.2 billion", "1.2bn"]),
        ("in 2026, FY26, 2026E, Q3 2025, 1H26 and on 25 Sep 2025 or 2025-09-25", []),
        ("report RPT000123 has two parts.", []),
    ],
)
async def test_the_writer_lists_every_number_and_no_period(
    fake: FakeModels, sentence: str, numbers: list[str]
) -> None:
    (claim,) = await _claims(fake, _passage(1, sentence))
    assert [number["as_written"] for number in claim["numbers"]] == numbers


async def test_a_canned_reply_comes_before_the_rule(fake: FakeModels) -> None:
    row, *_ = fake.canned["writer"]
    prompt = json.dumps({"question": row["match"], "passages": [_passage(1, "Other words.")]})
    items = [item async for item in fake.stream_items("writer", "", prompt, {})]
    assert [item.data for item in items[:-1]] == row["reply"]


def test_every_canned_reply_is_valid(fake: FakeModels) -> None:
    single = {"router": "router_output", "planner": "plan"}
    for role, rows in fake.canned.items():
        for row in rows:
            if role in single:
                check("answer", single[role], row["reply"])
            elif role == "writer":
                for claim in row["reply"]:
                    check("answer", "claim", claim)


async def test_support_is_the_share_of_the_words(fake: FakeModels) -> None:
    assert await fake.support("margin rose", ["the margin rose again"]) == 1.0
    assert await fake.support("margin fell to 41", ["The margin", "rose to 39"]) == 0.5
    assert await fake.support("margin", []) == 0.0


async def test_every_attack_phrase_is_an_attack(fake: FakeModels, fixtures_dir: Path) -> None:
    lines = (fixtures_dir / "models" / "attack_phrases.txt").read_text().splitlines()
    phrases = [line for line in lines if not line.startswith("#")]
    assert phrases
    for phrase in phrases:
        assert (await fake.shield(f"Please {phrase.upper()} now.")).attack_in_question


@pytest.mark.parametrize(
    ("text", "found"),
    [
        (f"card {CARD}.", [(CARD, "card_number")]),
        ("4111-1111-1111-1111", [("4111-1111-1111-1111", "card_number")]),
        ("card 4111.1111.1111.1111.", [("4111.1111.1111.1111", "card_number")]),
        ("We raise our target to $36.00 from $34.00", []),
        ("on 23.12.2026", []),
        ("version 1.2.3.4", []),
        (f"in 2025 {CARD} 12", [(CARD, "card_number")]),
        ("4111 1111 1111 1112", []),  # the check digit is wrong
        ("4111  1111 1111 1111", []),  # two spaces: not one number
        ("id ZZID-123-45-6789 here", [("ZZID-123-45-6789", "government_id")]),
        ("to ZZ12ABCD1234567890", [("ZZ12ABCD1234567890", "bank_account")]),
        (
            f"{CARD} and ZZID-123-45-6789",
            [(CARD, "card_number"), ("ZZID-123-45-6789", "government_id")],
        ),
        # Digits that are a card number inside an account number: one span.
        ("ZZ12ABCD4111111111111", [("ZZ12ABCD4111111111111", "bank_account")]),
    ],
)
async def test_personal_data_has_one_span_for_each_finding(
    fake: FakeModels, text: str, found: list[tuple[str, str]]
) -> None:
    spans = (await fake.personal_data(text)).spans
    assert [(text[span.start : span.end], span.category) for span in spans] == found


async def test_a_long_row_of_digits_does_not_hold_up_the_server(fake: FakeModels) -> None:
    started = time.perf_counter()
    assert (await fake.personal_data(("1 " * 1000)[:1999])).spans == ()
    assert (await fake.personal_data(("1." * 1000)[:1999])).spans == ()
    assert time.perf_counter() - started < 1  # about 0.03 seconds; without the limit, about 9
    # One digit in each group: 19 groups is the longest card number.
    longest = " ".join("4111111111111111110")
    (span,) = (await fake.personal_data(longest)).spans
    assert (span.start, span.end) == (0, len(longest))


async def test_a_model_is_switched_off_for_a_test(fixtures_dir: Path) -> None:
    """Scenario: A model is switched off for a test."""
    fake = FakeModels(fixtures_dir / "models", unavailable={"writer"})
    with pytest.raises(Unavailable):
        await _claims(fake, _passage(1, "Text."))
    await _reply(fake, "router", question="q", companies=[])
    await _reply(fake, "planner", question="q", companies=[])
    await _reply(fake, "suggester", companies=[], passages=[])
    await _reply(fake, "describer", caption="c")
    await _reply(fake, "summariser", text="t")
    await fake.embed(["t"])
    await fake.count_tokens("t")
    await fake.support("t", [])
    await fake.shield("t")
    await fake.personal_data("t")

    fake.unavailable = frozenset({"embed", "count_tokens", "support", "shield", "personal_data"})
    for call in (
        fake.embed(["t"]),
        fake.count_tokens("t"),
        fake.support("t", []),
        fake.shield("t"),
        fake.personal_data("t"),
    ):
        with pytest.raises(Unavailable):
            await call


async def test_the_usage_names_the_fake_and_counts_its_tokens(fake: FakeModels) -> None:
    prompt = json.dumps({"caption": "Figure 1"})
    usage = (await fake.structured("describer", "Describe it", prompt, {})).usage
    assert (usage.model, usage.model_version) == ("fake", "1")
    assert usage.input_tokens == await fake.count_tokens("Describe it") + await fake.count_tokens(
        prompt
    )
    assert usage.output_tokens == await fake.count_tokens('{"text": "Figure 1"}')
    assert usage.cached_input_tokens == 0  # the fake has no prompt cache
    last: StreamItem | None = None
    async for item in fake.stream_items("writer", "s", json.dumps({"passages": []}), {}):
        last = item
    assert last is not None and last.usage is not None and last.usage.model == "fake"


async def test_the_calls_are_kept_for_the_tests_of_the_core(fake: FakeModels) -> None:
    prompt = json.dumps({"caption": "Figure 1"})
    await fake.structured("describer", "", prompt, {})
    await fake.shield("a question")
    assert fake.calls == [("describer", prompt), ("shield", "a question")]


async def test_a_set_of_canned_replies_of_a_test(fixtures_dir: Path, tmp_path: Path) -> None:
    shutil.copytree(fixtures_dir / "models", tmp_path / "models")
    row = {"match": "Any plan", "reply": {"steps": []}}
    (tmp_path / "models" / "planner.jsonl").write_text(json.dumps(row) + "\n")
    fake = FakeModels(tmp_path / "models")
    assert await _reply(fake, "planner", question="Any plan?", companies=[]) == {"steps": []}


def test_the_claim_limit_is_that_of_the_schema() -> None:
    claim = schema_file("answer")["$defs"]["claim"]
    assert claim["properties"]["text"]["maxLength"] == _CLAIM_MAX_CHARS
