"""The policy snapshot (docs/specs/01-input.md, 08-turns-and-records.md, 13)."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from app.api.health import get_health
from app.policy import snapshot
from app.policy.snapshot import SnapshotStale, current_lists, current_snapshot
from app.ports import Ports, set_ports
from contracts.ports import FileStore, Unavailable
from tests.conftest import TestClock
from tests.contract.schemas import check
from tests.facts.catalogue import (
    BANK,
    CATALOGUE,
    PIPELINES,
    RAIL,
    change,
    put_loaded,
    put_rows,
    rows_of,
)

RESTRICTED, ENTITLEMENTS = "restricted.jsonl", "entitlements.jsonl"
ENDED = {
    "company_key": BANK,
    "effective_from": "2025-01-01T00:00:00Z",
    "effective_to": "2025-02-01T00:00:00Z",
}
BAD_ROW = b'{"company_key": "ZZPL:XZZA", "effective_from": "private words", "effective_to": null}\n'


@pytest.fixture
async def files(fixture_store: FileStore) -> AsyncIterator[FileStore]:
    await put_loaded(fixture_store)
    await snapshot.startup()
    yield fixture_store
    await snapshot.shutdown()


async def events(files: FileStore) -> list[dict[str, Any]]:
    found = [
        json.loads(await files.get("records", info.path))
        for info in await files.list("records", "policy/")
    ]
    for event in found:
        check("records", "policy_event", event)
    return sorted(found, key=lambda event: event["snapshot_at"])


def listed(event: dict[str, Any], path: str) -> dict[str, Any]:
    (found,) = [one for one in event["lists"] if one["path"] == path]
    return dict(found)


async def test_a_store_has_no_estimates_list(ports: Ports, fixtures_dir: Path) -> None:
    """The decline of a question on it: `test_no_estimate_for_the_company`."""
    facts = fixtures_dir / "store" / "facts"
    for path in ("companies.jsonl", RESTRICTED, ENTITLEMENTS):
        await ports.files.put("facts", path, (facts / path).read_bytes())
    await snapshot.startup()
    current_snapshot()  # not stale
    held = current_lists()
    assert not held.estimates and not held.model_scores and not held.glossary
    assert (await get_health()).status == "ok"
    await snapshot.shutdown()


async def test_a_valid_list_is_replaced(files: FileStore, clock: TestClock) -> None:
    rows = await rows_of(files, "coverage.jsonl")
    await put_rows(files, "coverage.jsonl", [rows[0] | {"price_target": 41.0}])
    clock.advance(seconds=10)
    await snapshot.refresh()
    assert [row.price_target for row in current_lists().coverage] == [41.0]
    current_snapshot()


async def test_an_invalid_list_is_replaced(
    files: FileStore, clock: TestClock, log_lines: list[dict[str, Any]]
) -> None:
    good = await files.get("facts", RESTRICTED)
    await files.put("facts", RESTRICTED, good + BAD_ROW, overwrite=True)
    clock.advance(seconds=5)
    await snapshot.refresh()
    assert current_snapshot().is_restricted(BANK)  # the rows it holds stay in force
    (line,) = [line for line in log_lines if "rule" in line]
    assert (line["path"], line["line"]) == ("facts/restricted.jsonl", 3)
    assert line["rule"] == "effective_from: string_pattern_mismatch"
    assert "private words" not in str(log_lines)
    assert (await get_health()).status == "ok"

    clock.advance(seconds=54)
    current_snapshot()
    clock.advance(seconds=1)
    with pytest.raises(SnapshotStale):
        current_snapshot()
    assert (await get_health()).status == "degraded"

    log_lines.clear()
    for _ in range(12):  # two minutes of checks
        await snapshot.refresh()
        clock.advance(seconds=10)
    assert [(line["event"], line["level"]) for line in log_lines] == [("policy", "error")] * 2

    await files.put("facts", RESTRICTED, good, overwrite=True)
    await snapshot.refresh()
    assert current_snapshot().is_restricted(BANK)


@pytest.mark.parametrize(
    ("rows", "rule"),
    [
        ([], "no_row"),
        ([ENDED | {"company_key": "ZZBK:XZZ"}], "company_key: not_in_the_company_list"),
    ],
)
async def test_a_restricted_list_that_restricts_nothing_by_mistake(
    files: FileStore,
    clock: TestClock,
    log_lines: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    rule: str,
) -> None:
    await put_rows(files, RESTRICTED, rows)
    clock.advance(seconds=5)
    await snapshot.refresh()
    assert current_snapshot().is_restricted(BANK)  # the held rows stay
    assert [line["rule"] for line in log_lines if "rule" in line] == [rule]
    assert not listed((await events(files))[-1], "facts/restricted.jsonl")["valid"]
    clock.advance(seconds=55)
    await snapshot.refresh()
    assert (await get_health()).status == "degraded"

    await snapshot.startup()  # at start there are no held rows
    with pytest.raises(SnapshotStale):
        current_snapshot()

    await put_rows(files, RESTRICTED, [ENDED])  # a firm with no restriction
    await snapshot.refresh()
    assert current_snapshot().restricted_keys() == frozenset()


async def test_a_company_list_that_loses_a_restricted_company(
    files: FileStore, clock: TestClock
) -> None:
    companies = await rows_of(files, "companies.jsonl")
    without = [row for row in companies if row["company_key"] != BANK]
    await put_rows(files, "companies.jsonl", without)
    clock.advance(seconds=60)
    await snapshot.refresh()
    with pytest.raises(SnapshotStale):
        current_snapshot()
    # The restricted list is valid again with the company list, and its file did not change.
    await put_rows(files, "companies.jsonl", companies)
    await snapshot.refresh()
    assert current_snapshot().is_restricted(BANK)


@pytest.mark.parametrize("path", [RESTRICTED, ENTITLEMENTS])
async def test_a_list_is_missing_at_start(
    ports: Ports, fixture_store: FileStore, path: str
) -> None:
    """Scenario: A list is missing at start. And: The list is missing at start (13)."""
    content = await fixture_store.get("facts", path)
    empty = type(ports.files)()
    for info in await fixture_store.list("facts"):
        if info.path != path:
            await empty.put("facts", info.path, await fixture_store.get("facts", info.path))
    set_ports(Ports(empty, ports.parser, ports.search, ports.models, ports.adapters))
    await snapshot.startup()
    with pytest.raises(SnapshotStale):
        current_snapshot()
    await empty.put("facts", path, content)
    await snapshot.refresh()
    current_snapshot()
    await snapshot.shutdown()


async def test_a_start_in_the_future(files: FileStore, clock: TestClock) -> None:
    held = current_snapshot()
    clock.set(datetime(2025, 9, 27, 8, 59, 59, tzinfo=UTC))
    assert not held.is_restricted(PIPELINES)
    clock.advance(seconds=1)
    # The same object: the period is decided at each call, and no file was read again.
    assert held.is_restricted(PIPELINES)
    assert held.restricted_keys() == {BANK, PIPELINES}


async def test_a_row_that_has_ended(files: FileStore, clock: TestClock) -> None:
    row = {"company_key": BANK, "effective_from": "2025-08-01T00:00:00Z"}
    await put_rows(files, RESTRICTED, [row | {"effective_to": "2025-09-26T09:00:01Z"}])
    await snapshot.refresh()
    held = current_snapshot()
    assert held.is_restricted(BANK)
    clock.advance(seconds=1)
    assert not held.is_restricted(BANK)


async def test_a_store_that_fails_confirms_nothing(
    files: FileStore, clock: TestClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(*_: Any) -> None:
        raise Unavailable

    monkeypatch.setattr(files, "stat", fail)
    clock.advance(seconds=59)
    await snapshot.refresh()
    current_snapshot()
    clock.advance(seconds=2)
    await snapshot.refresh()
    with pytest.raises(SnapshotStale):
        current_snapshot()


async def test_the_live_version(files: FileStore) -> None:
    held = current_snapshot()
    assert held.is_live("RPT000123") and held.is_live("RPT000123", 1)
    assert not held.is_live("RPT000123", 2) and not held.is_live("RPT999999")
    await change(files, CATALOGUE, "RPT000123", status="replaced")
    await snapshot.refresh()
    assert not current_snapshot().is_live("RPT000123")


async def test_a_publishing_record_that_cannot_be_read_confirms_nothing(
    files: FileStore, clock: TestClock
) -> None:
    await files.put("raw", "metadata/publishing.jsonl", b"{", overwrite=True)
    clock.advance(seconds=60)
    await snapshot.refresh()
    with pytest.raises(SnapshotStale):
        current_snapshot()


async def test_a_grant_is_taken_away(files: FileStore, clock: TestClock) -> None:
    both = {"role": "trading", "research_areas": ["equity", "ficc"], "doc_kinds": None}
    await put_rows(files, ENTITLEMENTS, [both])
    await snapshot.refresh()
    assert current_snapshot().may_read("trading", "ficc", "Rates note")
    await put_rows(files, ENTITLEMENTS, [both | {"research_areas": ["equity"]}])
    clock.advance(seconds=10)
    await snapshot.refresh()
    assert not current_snapshot().may_read("trading", "ficc", "Rates note")
    assert current_snapshot().may_read("trading", "equity", "Company report")


async def test_who_may_read(files: FileStore) -> None:
    """Scenario: A PDF only, with no ticker: no user can read a report with no research area."""
    one_kind = {"role": "marketing", "research_areas": ["equity"], "doc_kinds": ["Sector note"]}
    await put_rows(files, ENTITLEMENTS, [*await rows_of(files, ENTITLEMENTS), one_kind])
    await snapshot.refresh()
    held = current_snapshot()
    assert held.may_read("marketing", "equity", "Sector note")
    assert not held.may_read("marketing", "equity", "Company report")
    assert not held.may_read("sales", "ficc", "Rates note")
    assert not held.may_read("analyst", None, "Company report")
    assert held.entitlement("administrator") is None
    assert not held.may_read("administrator", "equity", "Company report")


async def test_the_restricted_list_is_replaced(files: FileStore, clock: TestClock) -> None:
    (first,) = await events(files)
    assert first["snapshot_at"] == "2025-09-26T09:00:00Z"
    assert listed(first, "facts/restricted.jsonl")["rows"] == 2
    assert listed(first, "raw/metadata/publishing.jsonl")["valid"]
    clock.advance(seconds=10)
    await put_rows(files, RESTRICTED, (await rows_of(files, RESTRICTED))[:1])
    await snapshot.refresh()
    _, second = await events(files)
    now, info = listed(second, "facts/restricted.jsonl"), await files.stat("facts", RESTRICTED)
    assert info
    assert (now["rows"], now["etag"], now["valid"]) == (1, info.etag, True)
    assert now["file_hash"] != listed(first, "facts/restricted.jsonl")["file_hash"]
    assert [one.as_json() for one in current_snapshot().list_status()] == second["lists"]


async def test_an_invalid_list(files: FileStore, clock: TestClock) -> None:
    clock.advance(seconds=10)
    await files.put("facts", RESTRICTED, BAD_ROW, overwrite=True)
    await snapshot.refresh()
    await snapshot.refresh()
    _, second = await events(files)
    now = listed(second, "facts/restricted.jsonl")
    assert (now["valid"], now["rows"]) == (False, None)


async def test_nothing_changed(files: FileStore) -> None:
    await snapshot.refresh()
    assert len(await events(files)) == 1
    # The loader's files are not lists: a load leaves no policy event.
    await put_rows(files, CATALOGUE, [])
    await snapshot.refresh()
    assert not current_snapshot().is_live("RPT000123")
    assert len(await events(files)) == 1


async def test_an_event_that_could_not_be_written_is_written_later(
    files: FileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fail(*_: Any, **__: Any) -> None:
        raise Unavailable

    await put_rows(files, RESTRICTED, [ENDED])
    with monkeypatch.context() as patched:
        patched.setattr(files, "put", fail)
        await snapshot.refresh()
    assert not current_snapshot().is_restricted(BANK)  # the list acts all the same
    assert len(await events(files)) == 1
    await snapshot.refresh()
    assert len(await events(files)) == 2
    assert RAIL not in current_snapshot().restricted_keys()
