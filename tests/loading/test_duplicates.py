"""Loading a file again, stopped runs and withdrawals (docs/specs/04-loading.md)."""

import asyncio
import dataclasses
import json
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.facts import companies
from app.facts.companies import CompanyMention
from app.loading import load
from app.policy import snapshot
from app.settings import settings
from contracts.ports import Clause, FileMissing, Unavailable
from tests.contract.schemas import check
from tests.loading.conftest import World, document, element, reworded

REPORTS = 10


class Stopped(BaseException):
    """The process ends: no handler of the loader runs."""


async def test_the_same_pdf_is_loaded_twice(world: World) -> None:
    first = await world.run()
    assert {o.outcome for o in first.values()} == {"loaded"} and len(first) == REPORTS
    keys = world.indexed()
    assert keys
    world.forget_calls()

    second = await world.run()
    assert {o.outcome for o in second.values()} == {"unchanged"} and len(second) == REPORTS
    assert world.no_calls()
    assert world.indexed() == keys


async def test_the_same_pdf_under_another_file_name(world: World) -> None:
    await world.run()
    await world.put_pdf("RPT000999", await world.pdf("RPT000123"))
    world.forget_calls()
    for _ in range(2):  # the item is opened once, for as long as it is open
        outcome = (await world.run())["RPT000999"]
        assert (outcome.outcome, outcome.duplicate_of) == ("duplicate_content", "RPT000123")
        assert not any(key.startswith("RPT000999") for key in world.indexed())
        (item,) = await world.reviews("duplicate_content")
        assert item["document_id"] == "RPT000999"
        check("loading", "review_item", item)
    assert world.no_calls()


async def test_the_same_text_under_another_file_name_with_other_bytes(world: World) -> None:
    await world.run()
    data = await world.pdf("RPT000123")
    await world.put_pdf("RPT000999", data + b"% copy\n", await world.parser.parse(data))
    outcome = (await world.run())["RPT000999"]
    assert (outcome.outcome, outcome.duplicate_of) == ("duplicate_content", "RPT000123")
    assert not any(key.startswith("RPT000999") for key in world.indexed())


async def test_a_report_is_saved_again_without_a_change_of_text(world: World) -> None:
    await world.run()
    before, keys = await world.passage_file("RPT000123"), world.indexed()
    (old,) = await world.catalogue("RPT000123")
    await world.edit("RPT000123", lambda parsed: parsed)
    world.forget_calls()

    outcome = (await world.run())["RPT000123"]
    assert (outcome.outcome, outcome.version) == ("unchanged_text", 1)
    assert not world.models.calls and not world.search.calls
    assert await world.passage_file("RPT000123") == before and world.indexed() == keys
    (row,) = await world.catalogue("RPT000123")
    assert row == {**old, "file_hash": outcome.file_hash} and row != old
    assert (await world.run())["RPT000123"].outcome == "unchanged"


async def test_a_corrected_report_replaces_a_live_one(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.run()
    await world.edit("RPT000123", reworded("39%", "38%"))
    statuses = []
    count = world.search.count

    async def watched(clauses: Any) -> int:
        statuses.append([row["status"] for row in await world.catalogue("RPT000123")])
        assert any(key.startswith("RPT000123_v1_") for key in world.indexed())
        return int(await count(clauses))

    monkeypatch.setattr(world.search, "count", watched)
    outcome = (await world.run())["RPT000123"]
    monkeypatch.undo()
    assert (outcome.outcome, outcome.version) == ("new_version", 2)
    assert statuses == [["live", "loading"]]  # version 1 is live until the verify step passed
    rows = await world.catalogue("RPT000123")
    assert [row["status"] for row in rows] == ["replaced", "live"]
    assert outcome.passage_count == await world.count("RPT000123", 2)


async def test_after_a_new_version(world: World) -> None:
    await world.run()
    assert await world.count("RPT000123", 1) > 0
    await world.run(force=["RPT000123"])
    assert await world.count("RPT000123", 1) == 0
    assert await world.count("RPT000123", 2) > 0


async def test_the_publishing_record_changes(world: World) -> None:
    await world.run()
    await world.set_record("RPT000123", sector="Freight")
    outcomes = await world.run()
    assert outcomes["RPT000123"].outcome == "new_version"
    assert {p["sector"] for p in await world.passages("RPT000123", 2)} == {"Freight"}
    assert outcomes["RPT000124"].outcome == "unchanged"


async def test_an_industry_is_added_to_a_live_report(world: World) -> None:
    await world.run()
    (before,) = await world.catalogue("RPT000124")
    passages = await world.passages("RPT000124")
    values = {"industry": "Freight", "report_reason": "Industry update"}
    await world.set_record("RPT000124", **values)
    assert (await world.run())["RPT000124"].outcome == "unchanged"
    # Only the row changes: the same version, passages and hashes.
    assert await world.catalogue("RPT000124") == [{**before, **values}]
    assert await world.passages("RPT000124") == passages
    # Another value beside them still asks for a load, and a tag that goes leaves the row.
    await world.set_record("RPT000124", sector="Freight", industry=None)
    assert (await world.run())["RPT000124"].outcome == "new_version"
    row = (await world.catalogue("RPT000124"))[-1]
    assert (row["sector"], row["industry"]) == ("Freight", None)


async def test_the_web_page_changes(world: World) -> None:
    await world.run()
    page = await world.files.get("raw", "reports/RPT000123.html")
    await world.files.put("raw", "reports/RPT000123.html", page + b"\n", overwrite=True)
    assert (await world.run())["RPT000123"].outcome == "new_version"


async def test_the_loader_rules_change(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    await world.run()
    world.forget_calls()
    monkeypatch.setattr(settings, "loader_version", "next")
    assert {o.outcome for o in (await world.run()).values()} == {"new_version"}
    # The result of the parser was stored at the first load, and is read from the store now.
    assert not world.parser.calls
    assert {o.outcome for o in (await world.run()).values()} == {"unchanged"}


async def add_company(world: World) -> None:
    rows = await world.rows("facts", "companies.jsonl")
    new = {**rows[0], "company_key": "ZZNW:XZZA", "ticker": "ZZNW"}
    new.update(name="Sample New Co.", aliases=[])
    content = "\n".join(json.dumps(row) for row in [*rows, new]).encode()
    await world.files.put("facts", "companies.jsonl", content, overwrite=True)


async def test_a_company_enters_the_list_after_its_report_was_loaded(world: World) -> None:
    await world.only("RPT000123", "RPT000401")

    def change(parsed: Any) -> Any:
        elements = [
            dataclasses.replace(
                e, rows=tuple((a, "ZZNW" if a == "Ticker" else b) for a, b in e.rows)
            )
            if e.rows and e.page == 1
            else e
            for e in parsed.elements
        ]
        return dataclasses.replace(parsed, elements=tuple(elements))

    await world.edit("RPT000401", change)
    await world.run()
    (row,) = await world.catalogue("RPT000401")
    assert "ZZNW:XZZA" not in row["named_company_keys"]

    await add_company(world)
    outcomes = await world.run()
    assert {(o.outcome, o.version) for o in outcomes.values()} == {("new_version", 2)}
    row = (await world.catalogue("RPT000401"))[-1]
    assert row["status"] == "live" and "ZZNW:XZZA" in row["named_company_keys"]
    assert all("ZZNW:XZZA" in p["company_keys"] for p in await world.passages("RPT000401", 2))
    assert {o.outcome for o in (await world.run()).values()} == {"unchanged"}


async def test_the_company_list_is_replaced_while_a_run_starts(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The tags may come from either list, so the next run loads the report again."""
    await world.only("RPT000123")
    with monkeypatch.context() as patch:
        patch.setattr(snapshot, "startup", lambda: add_company(world))
        assert (await world.run())["RPT000123"].outcome == "loaded"
    assert (await world.run())["RPT000123"].outcome == "new_version"


async def test_one_report_is_forced(world: World) -> None:
    await world.run()
    outcomes = await world.run(force=["RPT000123"])
    assert outcomes.pop("RPT000123").outcome == "new_version"
    assert {o.outcome for o in outcomes.values()} == {"unchanged"}


async def test_two_new_files_with_the_same_content_in_one_run(world: World) -> None:
    await world.only("RPT000123")
    data = await world.pdf("RPT000123")
    await world.put_pdf("RPT000122", data)
    await world.put_pdf("RPT000121", data)
    await world.set_record("RPT000122")  # the same time: the lower identifier is loaded
    await world.set_record("RPT000121", published_at="2025-09-26T00:00:00Z")
    outcomes = await world.run()
    assert outcomes["RPT000122"].outcome == "loaded"
    for other in ("RPT000121", "RPT000123"):
        assert outcomes[other].outcome == "duplicate_content"
        assert outcomes[other].duplicate_of == "RPT000122"


async def test_a_run_loads_several_reports_at_the_same_time(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: Several reports at the same time."""
    parse = world.parser.parse
    open_now, most = 0, 0

    async def slow(data: bytes) -> Any:
        nonlocal open_now, most
        open_now += 1
        most = max(most, open_now)
        await asyncio.sleep(0.01)  # the other reports go on meanwhile
        open_now -= 1
        return await parse(data)

    data = await world.pdf("RPT000123")
    await world.put_pdf("RPT000999", data + b"% copy\n", await parse(data))  # the same text
    monkeypatch.setattr(world.parser, "parse", slow)
    monkeypatch.setattr(settings, "load_concurrency", 4)
    outcomes = await world.run()
    assert most == 4
    assert list(outcomes) == sorted(outcomes, key=list(outcomes).index)  # the order of one by one
    twins = sorted(outcomes[name].outcome for name in ("RPT000123", "RPT000999"))
    assert twins == ["duplicate_content", "loaded"]  # never both
    others = {o.outcome for name, o in outcomes.items() if name not in ("RPT000123", "RPT000999")}
    assert others == {"loaded"}
    # No row of the catalogue was lost to a write of another report.
    rows = await world.rows("facts", "catalog/documents.jsonl")
    assert sorted(row["document_id"] for row in rows if row["status"] == "live") == sorted(
        name for name, outcome in outcomes.items() if outcome.outcome == "loaded"
    )

    monkeypatch.setattr(settings, "load_concurrency", 1)
    monkeypatch.setattr(world.parser, "parse", parse)
    again = await world.run()
    assert {o.outcome for o in again.values()} <= {"unchanged", "duplicate_content"}


async def test_a_run_stops_after_the_push(
    world: World, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    async def stop(document_id: str, version: int) -> int:
        raise Stopped

    await world.only("RPT000123")
    with monkeypatch.context() as patch:
        patch.setattr(load, "_count", stop)
        with pytest.raises(Stopped):
            await world.run()
    pushed = world.indexed()
    assert pushed
    assert [row["status"] for row in await world.catalogue("RPT000123")] == ["loading"]
    clock.advance(minutes=6)

    # The file got shorter in the meantime: no passage of the first try may stay.
    await world.edit("RPT000123", reworded("Freight in Region A", "Freight in the Region A"))
    outcome = (await world.run())["RPT000123"]
    assert (outcome.outcome, outcome.version) == ("loaded", 1)
    assert world.indexed() == pushed
    assert [row["status"] for row in await world.catalogue("RPT000123")] == ["live"]


async def test_a_stopped_version_leaves_no_passage_behind(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def short(document_id: str, version: int) -> int:
        return 0

    await world.only("RPT000123")
    with monkeypatch.context() as patch:
        patch.setattr(load, "_count", short)
        assert (await world.run())["RPT000123"].error == "count_mismatch"
    more = len(world.indexed())

    def shorter(parsed: Any) -> Any:
        return dataclasses.replace(
            parsed, elements=tuple(e for e in parsed.elements if e.page not in (3,))
        )

    await world.edit("RPT000123", shorter)
    outcome = (await world.run())["RPT000123"]
    assert outcome.outcome == "loaded" and outcome.passage_count == len(world.indexed()) < more


async def test_the_count_does_not_match(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    await world.only("RPT000123")
    await world.run()
    await world.edit("RPT000123", reworded("39%", "38%"))
    upsert = world.search.upsert

    async def loses_one(passages: Any) -> None:
        await upsert(passages[:-1])

    with monkeypatch.context() as patch:
        patch.setattr(world.search, "upsert", loses_one)
        outcome = (await world.run())["RPT000123"]
    assert (outcome.outcome, outcome.error) == ("failed", "count_mismatch")
    rows = await world.catalogue("RPT000123")
    assert [row["status"] for row in rows] == ["live", "loading"]
    assert len(await world.reviews("count_mismatch")) == 1
    assert await world.count("RPT000123", 1) == len(await world.passages("RPT000123", 1))

    outcome = (await world.run())["RPT000123"]
    assert (outcome.outcome, outcome.version) == ("new_version", 2)


async def test_one_file_fails(world: World) -> None:
    data = await world.pdf("RPT000124") + b"% other\n"
    await world.put_pdf("RPT000124", data)  # the fake parser has no elements for it
    outcomes = await world.run()
    failed = outcomes.pop("RPT000124")
    assert (failed.outcome, failed.error) == ("failed", "parse: Unavailable")
    assert {o.outcome for o in outcomes.values()} == {"loaded"} and len(outcomes) == REPORTS - 1
    # That the tool exits with a non-zero code: tests/loading/test_tools.py.


async def whole(world: World, version: int) -> bool:
    """The index holds every passage of this version of the report."""
    return await world.count("RPT000123", version) == len(
        await world.passages("RPT000123", version)
    )


@pytest.mark.parametrize("taken", [True, False])
async def test_the_delete_of_the_replaced_version_fails(
    world: World, monkeypatch: pytest.MonkeyPatch, taken: bool
) -> None:
    """`taken`: the service did the delete, and only its reply was lost."""
    await world.only("RPT000123")
    await world.run()
    await world.edit("RPT000123", reworded("39%", "38%"))
    delete = world.search.delete

    async def fails(ids: list[str]) -> None:
        if taken:
            await delete(ids)
        raise Unavailable("switched off")

    with monkeypatch.context() as patch:
        patch.setattr(world.search, "delete", fails)
        outcome = (await world.run())["RPT000123"]
        assert (outcome.outcome, outcome.error) == ("failed", "remove: Unavailable")
        rows = await world.catalogue("RPT000123")
        assert [row["status"] for row in rows] == ["loading", "live"]
        assert await whole(world, 2)
        # The next run tries again, and says so when it fails again.
        assert (await world.run())["RPT000123"].error == "remove: Unavailable"

    world.forget_calls()
    assert (await world.run())["RPT000123"].outcome == "unchanged"
    assert not world.parser.calls and not world.models.calls
    rows = await world.catalogue("RPT000123")
    assert [row["status"] for row in rows] == ["replaced", "live"]
    assert await world.count("RPT000123", 1) == 0 and await whole(world, 2)
    world.forget_calls()
    assert (await world.run())["RPT000123"].outcome == "unchanged" and world.no_calls()


async def test_a_run_stops_while_a_version_is_replaced(
    world: World, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    """The process stops before each write to the index or the catalogue, one after the other."""
    await world.only("RPT000123")
    await world.run()
    version, stops = 1, 0
    while True:
        left = stops

        def stopping(call: Any) -> Any:
            async def stop_or_call(*args: Any, **values: Any) -> Any:
                nonlocal left
                if args[0] == "facts" and args[1] != load.CATALOGUE:
                    return await call(*args, **values)
                if left == 0:
                    raise Stopped
                left -= 1
                return await call(*args, **values)

            return stop_or_call

        with monkeypatch.context() as patch:
            patch.setattr(world.search, "upsert", stopping(world.search.upsert))
            patch.setattr(world.search, "delete", stopping(world.search.delete))
            patch.setattr(world.files, "put", stopping(world.files.put))
            try:
                await world.run(force=["RPT000123"])
                stopped = False
            except Stopped:
                stopped = True
        (live,) = [r for r in await world.catalogue("RPT000123") if r["status"] == "live"]
        assert await whole(world, live["version"]), f"stopped before write {stops}"
        if not stopped:
            break

        clock.advance(minutes=6)
        await world.run()
        rows = await world.catalogue("RPT000123")
        assert {row["status"] for row in rows[:-1]} <= {"replaced"}
        assert rows[-1]["status"] == "live" and rows[-1]["version"] >= version
        version = rows[-1]["version"]
        assert world.indexed() == {
            p["passage_id"] for p in await world.passages("RPT000123", version)
        }
        stops += 1
    assert stops >= 6


async def test_the_application_still_reads_the_earlier_catalogue(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The old passages stay until the application has read which version is live."""
    await world.only("RPT000123")
    await world.run()
    waits = []
    real_sleep = asyncio.sleep

    async def sleep(seconds: float) -> None:
        if seconds != 7:
            await real_sleep(seconds)
        else:
            rows = await world.catalogue("RPT000123")
            assert [row["status"] for row in rows] == ["loading", "live"]
            assert await whole(world, 1) and await whole(world, 2)
            waits.append(seconds)

    monkeypatch.setattr(settings, "snapshot_stale_after_s", 7)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    assert (await world.run(force=["RPT000123"]))["RPT000123"].outcome == "new_version"
    assert waits == [7]
    assert await world.count("RPT000123", 1) == 0


async def test_a_withdrawal_that_fails_is_taken_back(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The record is again as it was: the report is loaded again and not `unchanged`."""
    await world.only("RPT000123")
    await world.run()
    before = await world.files.get("raw", "metadata/publishing.jsonl")
    await world.set_record("RPT000123", withdrawn=True)
    delete = world.search.delete

    async def lost_reply(ids: list[str]) -> None:
        await delete(ids)
        raise Unavailable("switched off")

    with monkeypatch.context() as patch:
        patch.setattr(world.search, "delete", lost_reply)
        assert (await world.run())["RPT000123"].error == "withdraw: Unavailable"
    await world.files.put("raw", "metadata/publishing.jsonl", before, overwrite=True)
    assert (await world.run())["RPT000123"].outcome == "new_version"
    rows = await world.catalogue("RPT000123")
    assert [row["status"] for row in rows] == ["withdrawn", "live"] and await whole(world, 2)


async def fail_to_withdraw(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """A withdrawal whose delete fails, and then the record is again as it was."""
    before = await world.files.get("raw", "metadata/publishing.jsonl")
    await world.set_record("RPT000123", withdrawn=True)

    async def fails(ids: list[str]) -> None:
        raise Unavailable("switched off")

    with monkeypatch.context() as patch:
        patch.setattr(world.search, "delete", fails)
        assert (await world.run())["RPT000123"].error == "withdraw: Unavailable"
    await world.files.put("raw", "metadata/publishing.jsonl", before, overwrite=True)


async def test_a_withdrawal_that_fails_is_taken_back_with_a_new_text(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Answers name the passages of version 1: other text never gets their identifiers."""
    await world.only("RPT000123")
    await world.run()
    first = await world.passage_file("RPT000123")
    await fail_to_withdraw(world, monkeypatch)
    await world.edit("RPT000123", reworded("39%", "38%"))
    outcome = (await world.run())["RPT000123"]
    assert (outcome.outcome, outcome.version) == ("new_version", 2)
    assert await world.passage_file("RPT000123") == first
    rows = await world.catalogue("RPT000123")
    assert [row["status"] for row in rows] == ["withdrawn", "live"]
    assert await world.count("RPT000123", 1) == 0 and await whole(world, 2)


async def test_a_withdrawal_that_fails_is_taken_back_and_a_duplicate_is_live(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.only("RPT000123")
    await world.run()
    await fail_to_withdraw(world, monkeypatch)
    await world.put_pdf("RPT000999", await world.pdf("RPT000123"))
    pdf = await world.pdf("RPT000123")
    await world.only("RPT000999")
    assert (await world.run())["RPT000999"].outcome == "loaded"
    await world.put_pdf("RPT000123", pdf)
    assert (await world.run())["RPT000123"].outcome == "duplicate_content"
    (row,) = await world.catalogue("RPT000123")
    assert row["status"] == "withdrawn" and await world.count("RPT000123", 1) == 0


async def test_the_next_report_is_loaded_while_a_replaced_version_waits(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: The application still reads the earlier catalogue: one wait for the whole run."""
    await world.run()
    ids = sorted((await world.run()).keys())
    monkeypatch.setattr(settings, "snapshot_stale_after_s", 7)
    real_sleep, waiting = asyncio.sleep, []

    async def sleep(seconds: float) -> None:
        if seconds != 7:
            return await real_sleep(seconds)
        waiting.append(seconds)
        while len(waiting) < len(ids):  # ends only when every report waits at the same time
            await real_sleep(0.001)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    outcomes = await asyncio.wait_for(world.run(force=ids), 30)
    assert {one.outcome for one in outcomes.values()} == {"new_version"}
    assert len(waiting) == len(ids) == REPORTS


async def test_a_withdrawal_that_fails_is_done_by_the_next_run(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    await world.only("RPT000123")
    await world.run()
    await world.set_record("RPT000123", withdrawn=True)

    async def fails(ids: list[str]) -> None:
        raise Unavailable("switched off")

    with monkeypatch.context() as patch:
        patch.setattr(world.search, "delete", fails)
        assert (await world.run())["RPT000123"].outcome == "failed"
    assert (await world.run())["RPT000123"].outcome == "withdrawn"
    assert not world.indexed()


async def test_a_report_is_withdrawn(world: World) -> None:
    """The snapshot's part of the scenario is tested in session S4."""
    await world.run()
    await world.set_record("RPT000202", withdrawn=True)
    outcome = (await world.run())["RPT000202"]
    assert (outcome.outcome, outcome.version) == ("withdrawn", 1)
    assert await world.count("RPT000202", 1) == 0
    assert [row["status"] for row in await world.catalogue("RPT000202")] == ["withdrawn"]

    world.forget_calls()
    assert (await world.run())["RPT000202"].outcome == "withdrawn"
    assert world.no_calls()
    await world.set_record("RPT000202", withdrawn=False)
    outcome = (await world.run())["RPT000202"]
    assert (outcome.outcome, outcome.version) == ("new_version", 2)


async def test_a_withdrawn_report_that_was_never_seen(world: World) -> None:
    await world.set_record("RPT000202", withdrawn=True)
    outcome = (await world.run())["RPT000202"]
    assert (outcome.outcome, outcome.version) == ("withdrawn", None)
    assert not await world.catalogue("RPT000202")


async def test_the_index_is_rebuilt(world: World) -> None:
    await world.run()
    await world.run(force=["RPT000123"])
    held = dict(world.search._passages)
    world.search._passages.clear()
    world.forget_calls()
    await world.run(rebuild_index=True)
    assert world.search._passages == held
    assert not world.models.calls and not world.parser.calls
    assert world.job.counts == {"rebuilt": REPORTS, "failed": 0}


async def test_the_job_file(world: World) -> None:
    await world.put_pdf("RPT000998", b"This is plain text.")
    await world.run()
    content = await world.files.get("records", f"loads/{world.job.load_job_id}.json")
    job = json.loads(content)
    check("loading", "load_job", job)
    pdfs = [i for i in await world.files.list("raw", "reports/") if i.path.endswith(".pdf")]
    assert len(job["outcomes"]) == len(pdfs) == REPORTS + 1
    assert job["counts"]["loaded"] == REPORTS and job["counts"]["failed"] == 1


async def test_a_passage_on_two_companies_one_restricted_is_held_back(world: World) -> None:
    await world.run()
    clause = Clause("company_keys", "none_in", ["ZZPL:XZZA"])
    held = await world.search.count([Clause("document_id", "eq", "RPT000123")])
    left = await world.search.count([Clause("document_id", "eq", "RPT000123"), clause])
    assert left == held - 1


@pytest.mark.parametrize("why_kept", ["", "page header", "no parser result"])
async def test_a_wrong_tag_is_taken_away(
    world: World, monkeypatch: pytest.MonkeyPatch, why_kept: str
) -> None:
    """The matching rule changed. A tag stays while any text of the report names the company."""
    words, key, report = "the pipeline fills faster", "ZZRH:XZZA", "RPT000202"
    if why_kept == "page header":

        def change(parsed: Any) -> Any:
            header = element("page_header", "Sample Rail Holdings Co.")
            return document([*parsed.elements, header], parsed.page_count)

        await world.edit(report, change)
    right = companies.find_companies

    def find_companies(text: str) -> list[CompanyMention]:
        at = text.find(words)
        wrong = [CompanyMention(at, at + len(words), words, (key,), "strong")] if at >= 0 else []
        return [*right(text), *wrong]

    with monkeypatch.context() as before:
        before.setattr(companies, "find_companies", find_companies)
        await world.run()
    tagged = [p for p in await world.passages(report) if key in p["company_keys"]]
    assert tagged and all("zzrh" in p["tickers"] for p in tagged)
    (row,) = await world.catalogue(report)
    assert key in row["named_company_keys"]
    if why_kept == "no parser result":
        monkeypatch.setattr(load, "read_parsed", AsyncMock(side_effect=FileMissing))

    world.forget_calls()
    await world.run(tag_again=True)
    assert not world.models.calls and not world.parser.calls
    (after,) = await world.catalogue(report)
    kept = [k for k in row["named_company_keys"] if why_kept or k != key]
    assert sorted(after["named_company_keys"]) == sorted(kept)
    for old in tagged:
        new = world.search._passages[old["passage_id"]]
        assert (key in new["company_keys"]) == ("zzrh" in new["tickers"]) == bool(why_kept)
        assert new["company_keys"] == [k for k in old["company_keys"] if why_kept or k != key]


async def test_the_reports_are_tagged_again(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """A name that entered the company list after the load, with no parser and no model call."""
    await world.run()
    file = json.loads(await world.files.get("passages", "RPT000202/v1.json"))
    words = "the pipeline fills faster"
    passage = next(
        e["index_doc"] for e in file["passages"] if words in e["index_doc"]["answer_text"]
    )
    before = (await world.catalogue("RPT000202"))[0]
    key = "ZZRH:XZZA"
    assert key not in passage["company_keys"] and key not in before["named_company_keys"]
    rows = [json.loads(r) for r in (await world.files.get("facts", "companies.jsonl")).splitlines()]
    for row in rows:
        if row["company_key"] == key:
            row["aliases"] = [*row["aliases"], words]
    content = "".join(json.dumps(row) + "\n" for row in rows).encode()
    await world.files.put("facts", "companies.jsonl", content, overwrite=True)

    before_change = companies.find_companies  # the double of this package reads the first list

    def find_companies(text: str) -> list[CompanyMention]:
        at = text.find(words)
        new = [CompanyMention(at, at + len(words), words, (key,), "strong")] if at >= 0 else []
        return [*before_change(text), *new]

    monkeypatch.setattr(companies, "find_companies", find_companies)

    world.forget_calls()
    await world.run(tag_again=True)
    assert world.job.counts == {"tagged": REPORTS, "failed": 0}
    assert not world.models.calls and not world.parser.calls
    found = world.search._passages[passage["passage_id"]]
    assert key in found["company_keys"] and "zzrh" in found["tickers"]
    assert set(passage["company_keys"]) <= set(found["company_keys"])
    assert found["vector"] == passage["vector"]
    (after,) = await world.catalogue("RPT000202")
    assert key in after["named_company_keys"] and after["company_keys"] == before["company_keys"]
    assert after["load_job_id"] == world.job.load_job_id != before["load_job_id"]
    # The next run has nothing to do.
    assert {outcome.outcome for outcome in (await world.run()).values()} == {"unchanged"}
