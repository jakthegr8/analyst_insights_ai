"""The passage file of a report: read once for each process, and screened at every turn."""

import asyncio
import copy
import json
from dataclasses import replace
from typing import Any

import pytest

from app import texts
from app.adapters.fake_files import MemoryFileStore
from app.answer import pipeline
from app.policy import snapshot
from app.ports import set_ports
from tests.answer.conftest import BANK, Desk, Result, claim, user

RAIL_FILE = "RPT000123/v1.json"
SUMMARY = "RPT000123_v1_0002"
CATALOGUE, RESTRICTED = "catalog/documents.jsonl", "restricted.jsonl"
FUEL = claim("Fuel costs fell 4%.", "RPT000123_v1_0003")


@pytest.fixture
async def stored(desk: Desk) -> bytes:
    """The passage file of RPT000123, as the loader wrote it."""
    return await desk.ports.files.get("passages", RAIL_FILE)


@pytest.fixture
def passage_reads(desk: Desk, stored: bytes, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The paths of the passage files that are read from now on, in their order."""
    # `stored` is read before the count starts: so the count holds the reads of the turns only.
    get = desk.ports.files.get
    paths: list[str] = []

    async def counted(area: Any, path: str) -> bytes:
        if area == "passages":
            paths.append(path)
        return await get(area, path)

    monkeypatch.setattr(desk.ports.files, "get", counted)
    return paths


async def put(desk: Desk, content: bytes, version: int = 1) -> None:
    path = f"RPT000123/v{version}.json"
    await desk.ports.files.put("passages", path, content, overwrite=True)


async def change_row(desk: Desk, **values: Any) -> None:
    """Set fields of the catalogue row of RPT000123."""
    await desk.change(
        CATALOGUE,
        lambda rows: [row | values if row["document_id"] == "RPT000123" else row for row in rows],
    )


def written(stored: bytes, *, version: int = 1, summary: str | None = None) -> bytes:
    """The file as a later run or a later version writes it: `summary` is its stored summary."""
    file = json.loads(stored) | {"version": version}
    for entry in file["passages"]:
        passage = entry["index_doc"]
        passage["version"] = version  # check 8 wants the passages of the live version
        if summary and passage["passage_id"] == SUMMARY:
            passage["answer_text"] = summary
    return json.dumps(file).encode()


async def short_summary(desk: Desk) -> Result:
    result = await desk.ask(report="RPT000123", action="summary_short")
    assert result.shown.path == "D"
    return result


async def test_a_second_turn_on_a_report_reads_no_passage_file(
    desk: Desk, passage_reads: list[str]
) -> None:
    desk.write(FUEL)
    asked: list[dict[str, Any]] = [
        {"action": "summary_short"},
        {"question": "What did fuel cost?"},
        {"action": "summary_long"},
    ]
    turns = [await desk.ask(report="RPT000123", **request) for request in asked]
    # Each of the three paths on one report loads the file.
    assert [turn.shown.path for turn in turns] == ["D", "I", "E"]
    assert all(turn.shown.status == "answered" for turn in turns)
    assert all("load" in turn.outcome.timings_ms for turn in turns)

    # What a turn gets is its own: a change to it does not reach the kept file.
    sent = copy.deepcopy(turns[1].outcome.passages)
    for passage in turns[1].outcome.passages:
        assert isinstance(passage, dict)
        passage["company_keys"].append(BANK)
        passage["answer_text"] = ""
    again = await desk.ask("What did fuel cost?", report="RPT000123")
    assert again.outcome.passages == sent and again.text == turns[1].text
    assert passage_reads == [RAIL_FILE]


async def test_a_report_that_was_loaded_again_is_read_again(
    desk: Desk, stored: bytes, passage_reads: list[str]
) -> None:
    first = (await short_summary(desk)).text
    assert first and (await short_summary(desk)).text == first
    # A run that stopped left version 1 unfinished, and the next run writes its file again.
    await put(desk, written(stored, summary="Volumes rose in the later run."))
    await change_row(desk, load_job_id="load_20250926_02")
    assert (await short_summary(desk)).text == "Volumes rose in the later run."

    later = written(stored, version=2, summary="Volumes rose in the later version.")
    await put(desk, later, version=2)
    await change_row(desk, version=2)
    for _ in range(2):
        assert (await short_summary(desk)).text == "Volumes rose in the later version."
    assert passage_reads == [RAIL_FILE, RAIL_FILE, "RPT000123/v2.json"]


async def test_a_company_that_was_restricted_after_the_file_was_kept(
    desk: Desk, passage_reads: list[str]
) -> None:
    on_rail, on_bank = "RPT000501_v1_0002", "RPT000501_v1_0003"  # two passages of the sector note

    async def restricted_from(moment: str) -> None:
        await desk.change(
            RESTRICTED, lambda rows: [row | {"effective_from": moment} for row in rows]
        )

    async def ask(*, restricted_in_the_turn: bool = False) -> Result:
        steps = 0

        async def restrict(_: str) -> None:
            nonlocal steps
            steps += 1
            # The step `lookup`: the report was accepted, and its file is not used yet.
            if restricted_in_the_turn and steps == 3:
                await restricted_from("2025-08-01T00:00:00Z")

        desk.emitted = restrict
        return await desk.ask("What is the rating?", report="RPT000501")

    def sent(result: Result) -> set[str]:
        # The prompt holds short names: the turn holds the passages that the writer got.
        (prompt,) = desk.called("writer")
        ids = {passage["passage_id"] for passage in result.outcome.passages}
        assert len(json.loads(prompt)["passages"]) == len(ids)
        return ids

    desk.route("coverage_fact", lookup="current_rating")
    desk.write()
    await restricted_from("2026-01-01T00:00:00Z")
    # The file is read for a turn that may not use the passage on the bank, and is kept whole.
    first = await ask(restricted_in_the_turn=True)
    assert sent(first) & {on_rail, on_bank} == {on_rail}
    assert "passages" in first.outcome.control.restricted_hits
    await restricted_from("2026-01-01T00:00:00Z")
    free = await ask()
    assert {on_rail, on_bank} <= sent(free) and not free.outcome.control.restricted_hits

    # The bank becomes restricted in a turn that had accepted the report, and then stays so.
    late = await ask(restricted_in_the_turn=True)
    assert sent(late) & {on_rail, on_bank} == {on_rail}
    assert "passages" in late.outcome.control.restricted_hits
    closed = await ask()
    assert closed.decline == ("restricted", texts.text("decline.restricted_report"))
    assert not closed.shown.blocks and not closed.shown.sources and not desk.called("writer")
    assert passage_reads == ["RPT000501/v1.json"]


async def test_a_kept_file_of_a_report_that_another_user_may_not_read(
    desk: Desk, passage_reads: list[str]
) -> None:
    async def summary_of_the_economics_note() -> Result:
        return await desk.ask(report="RPT000601", action="summary_short")

    assert (await summary_of_the_economics_note()).shown.status == "answered"
    desk.user = user("sales")  # the role reads equity research only
    result = await summary_of_the_economics_note()
    assert result.decline == ("no_evidence", texts.text("decline.restricted_report"))
    assert not result.shown.blocks and not result.shown.sources
    assert passage_reads == ["RPT000601/v1.json"]


async def test_the_passage_file_used_longest_ago_goes_first(
    desk: Desk, passage_reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert pipeline._PASSAGE_FILES_KEPT == 32  # the number of docs/specs/06-answering.md
    monkeypatch.setattr(pipeline, "_PASSAGE_FILES_KEPT", 2)
    asked = ["RPT000123", "RPT000124", "RPT000123", "RPT000125", "RPT000123", "RPT000124"]
    for number in asked:
        result = await desk.ask(report=number, action="summary_short")
        assert result.shown.status == "answered"
    # RPT000123 is the older one and was used last, so RPT000124 went when RPT000125 came.
    read = ["RPT000123", "RPT000124", "RPT000125", "RPT000124"]
    assert passage_reads == [f"{number}/v1.json" for number in read]


async def test_a_passage_file_that_cannot_be_read_is_not_kept(
    desk: Desk, stored: bytes, passage_reads: list[str]
) -> None:
    await put(desk, b"{}")  # not a passage file
    result = await short_summary(desk)
    assert (result.decline[0], result.outcome.fault) == ("service_problem", "ValidationError")
    await put(desk, stored)
    assert (await short_summary(desk)).shown.status == "answered"

    await change_row(desk, version=2)  # the store has no file of version 2
    result = await short_summary(desk)
    assert (result.decline[0], result.outcome.fault) == ("service_problem", "FileMissing")
    await put(desk, written(stored, version=2), version=2)
    for _ in range(2):
        assert (await short_summary(desk)).shown.status == "answered"
    assert passage_reads == [RAIL_FILE, RAIL_FILE, *["RPT000123/v2.json"] * 2]


async def test_a_kept_passage_file_holds_no_vector(desk: Desk, stored: bytes) -> None:
    file = json.loads(stored)
    in_store = [entry["index_doc"] for entry in file["passages"]]
    assert all(len(passage["vector"]) == 1024 for passage in in_store)
    assert all(passage["text_exact"] == passage["text"] for passage in in_store)
    in_store[0]["text_exact"] = "Other words."
    await put(desk, json.dumps(file).encode())
    await short_summary(desk)
    (kept,) = pipeline._PASSAGE_FILES[desk.ports.files].values()
    first, *others = (entry.index_doc for entry in kept.passages)
    assert [first.passage_id, *(passage.passage_id for passage in others)] == [
        passage["passage_id"] for passage in in_store
    ]
    assert first.vector is None and all(passage.vector is None for passage in others)
    # The loader writes the words of a passage twice. The kept file holds them once.
    assert first.text_exact == "Other words."
    assert all(passage.text_exact is passage.text for passage in others)


async def test_the_kept_passage_files_of_two_file_stores_are_apart(
    desk: Desk, stored: bytes
) -> None:
    """The same row in two stores, as in two tests: each store gives its own file."""
    row = next(row for row in snapshot.current_lists().catalogue if row.document_id == "RPT000123")
    for tokens in (1, 2):
        store = MemoryFileStore()
        content = json.dumps(json.loads(stored) | {"token_count": tokens}).encode()
        await store.put("passages", RAIL_FILE, content)
        set_ports(replace(desk.ports, files=store))
        assert (await pipeline._passage_file(row)).token_count == tokens


# --- The read beside the router ---------------------------------------------------------


@pytest.fixture
def read_at_the_router(
    desk: Desk, passage_reads: list[str], monkeypatch: pytest.MonkeyPatch
) -> list[list[str]]:
    """The passage files that were read when the router replied, for each router call."""
    structured = desk.fakes.structured
    seen: list[list[str]] = []

    async def slow_router(role: str, *prompt: Any) -> Any:
        if role == "router":
            for _ in range(20):  # the router is a call to a service: other steps run meanwhile
                await asyncio.sleep(0)
            seen.append(list(passage_reads))
        return await structured(role, *prompt)

    monkeypatch.setattr(desk.fakes, "structured", slow_router)
    return seen


def calls(desk: Desk) -> list[str]:
    return [name for name, _ in desk.fakes.calls]


async def test_the_passage_file_is_read_while_the_router_is_asked(
    desk: Desk, passage_reads: list[str], read_at_the_router: list[list[str]]
) -> None:
    desk.write(FUEL)
    for _ in range(2):
        result = await desk.ask("What did fuel cost?", report="RPT000123")
        assert (result.shown.path, result.shown.status) == ("I", "answered")
        assert calls(desk)[:3] == ["personal_data", "shield", "router"]
        assert result.outcome.router and "load" in result.outcome.timings_ms
    # The file was there before the first reply of the router, and the second turn read none.
    assert read_at_the_router == [[RAIL_FILE], [RAIL_FILE]]
    assert passage_reads == [RAIL_FILE]


async def test_advice_asked_on_a_report_declines_after_the_read(
    desk: Desk, passage_reads: list[str], read_at_the_router: list[list[str]]
) -> None:
    desk.route("sensitive")
    desk.write(FUEL)
    result = await desk.ask("Should I buy it?", report="RPT000123")
    assert result.shown.path == "H"
    assert result.decline == ("out_of_scope", texts.text("decline.out_of_scope"))
    assert not result.shown.blocks and not result.shown.sources and not result.outcome.passages
    assert not desk.called("writer") and "load" not in result.outcome.timings_ms
    assert read_at_the_router == [[RAIL_FILE]]


async def test_personal_data_in_a_question_on_a_report(
    desk: Desk, passage_reads: list[str]
) -> None:
    result = await desk.ask("Is 4111 1111 1111 1111 in it?", report="RPT000123")
    assert result.decline == ("out_of_scope", texts.text("decline.personal_data"))
    assert calls(desk) == ["personal_data"] and not passage_reads


async def test_a_restricted_company_named_in_a_question_on_a_report(
    desk: Desk, passage_reads: list[str]
) -> None:
    desk.write(FUEL)
    result = await desk.ask("How does it compare with ZZBK?", report="RPT000123")
    assert result.decline == ("restricted", texts.text("decline.restricted", tickers="ZZBK"))
    assert result.outcome.control.restricted_hits == ["question"]
    assert not result.shown.blocks and not result.shown.sources and not result.outcome.passages
    assert not desk.called("writer") and not desk.search.calls


@pytest.mark.parametrize(
    ("role", "report", "reason"),
    [("sales", "RPT000601", "no_evidence"), ("analyst", "RPT000301", "restricted")],
)
async def test_a_report_that_the_user_may_not_read_is_not_read_ahead(
    desk: Desk, passage_reads: list[str], role: Any, report: str, reason: str
) -> None:
    desk.user = user(role)
    result = await desk.ask("What are the risks?", report=report)
    assert result.decline == (reason, texts.text("decline.restricted_report"))
    assert desk.called("router") and not passage_reads


async def test_a_passage_file_that_cannot_be_read_ahead(
    desk: Desk, stored: bytes, passage_reads: list[str], read_at_the_router: list[list[str]]
) -> None:
    await change_row(desk, version=2)  # the store has no file of version 2
    desk.write(FUEL)
    result = await desk.ask("What did fuel cost?", report="RPT000123")
    assert (result.decline[0], result.outcome.fault) == ("service_problem", "FileMissing")
    # A turn that needs no file ends as it does with a file.
    desk.route("sensitive")
    result = await desk.ask("Should I buy it?", report="RPT000123")
    assert (result.decline[0], result.outcome.fault) == ("out_of_scope", None)
    await put(desk, written(stored, version=2), version=2)
    desk.route()
    assert (await desk.ask("What did fuel cost?", report="RPT000123")).shown.status == "answered"
    assert passage_reads == ["RPT000123/v2.json"] * 3


async def test_a_question_on_risks_reads_the_part_on_risks(desk: Desk) -> None:
    """Scenario: A short part on risks. The search does not find it, and the writer gets it."""
    path = "RPT000125/v1.json"  # the best report for these questions
    file = json.loads(await desk.ports.files.get("passages", path))
    part = copy.deepcopy(next(p for p in file["passages"] if p["index_doc"]["number_source"]))
    part |= {"seq": 99, "section_path": ["Risks"]}
    part["index_doc"] |= {
        "passage_id": "RPT000125_v1_0099",
        "content_type": "prose",
        "answer_text": "A late harvest may hurt volumes.",
    }
    file["passages"].append(part)
    await desk.change_passages("RPT000125", passages=file["passages"])
    desk.write(FUEL)
    for question, read in (
        ("How did weekly carloads of ZZRL move, and what is the risk?", True),
        ("How did weekly carloads of ZZRL move?", False),
    ):
        await desk.ask(question)
        prompt = desk.called("writer")[0]
        assert ("A late harvest may hurt volumes." in prompt) is read


async def test_a_name_that_entered_the_company_list_after_the_load(desk: Desk) -> None:
    """The stored passages have no key of the company. The screen reads their words."""
    question = "How did weekly carloads of ZZRL move?"
    desk.write(FUEL)
    before = await desk.ask(question)
    word = next(p for p in before.outcome.passages if p["passage_id"] == FUEL["passage_ids"][0])

    def named(rows: list[Any]) -> list[Any]:
        return [
            row | {"aliases": ["fuel costs"]} if row["company_key"] == BANK else row for row in rows
        ]

    assert "fuel costs" in word["answer_text"].lower() and BANK not in word["company_keys"]
    await desk.change("companies.jsonl", named)
    after = await desk.ask(question)
    sent = [passage["answer_text"].lower() for passage in after.outcome.passages]
    assert not any("fuel costs" in text for text in sent)
    assert "passages" in after.outcome.control.restricted_hits
