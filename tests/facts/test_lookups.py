"""The facts of path F (docs/specs/06-answering.md), from the lists and the report boxes."""

import asyncio
import json
from dataclasses import replace
from typing import Any

import pytest

from app.adapters.fake_files import MemoryFileStore
from app.api import my_list
from app.facts import lookups
from app.models.answer import Fact
from app.models.api import MyListRequest
from app.policy import snapshot
from app.policy.snapshot import current_snapshot
from app.ports import Ports, set_ports
from contracts.ports import FileInfo, FileMissing, FileStore
from tests.contract.schemas import check
from tests.facts.catalogue import BANK, HOLDINGS, PIPELINES, RAIL, ZINC, code, name, put_rows
from tests.facts.conftest import ANALYST, KEEPER


def by_type(facts: list[Fact]) -> dict[str, Fact]:
    for fact in facts:
        check("answer", "fact", fact.as_json())
    assert len({fact.fact_id for fact in facts}) == len(facts)
    return {fact.type: fact for fact in facts}


async def test_the_current_rating(files: FileStore) -> None:
    answer = await lookups.current_rating(current_snapshot(), "analyst", RAIL)
    facts = by_type(answer.facts)
    assert list(facts) == [
        "rating",
        "price_target",
        "horizon",
        "price",
        "upside",
        "previous_rating",
    ]
    assert (facts["rating"].value, facts["rating"].label) == (code(1), name(1))
    assert facts["rating"].as_of == "2025-09-26"
    assert facts["price_target"].label == "$38.00"
    assert (facts["price"].value, facts["price"].as_of) == (30.4, "2025-09-25")
    assert (facts["upside"].value, facts["upside"].label) == (25.0, "25.0%")
    assert facts["upside"].source.kind == "calculation"
    assert facts["upside"].source.input_fact_ids == [
        facts["price_target"].fact_id,
        facts["price"].fact_id,
    ]
    before = facts["previous_rating"]
    assert (before.value, before.as_of, before.source.document_id) == (
        code(2),
        "2025-08-07",
        "RPT000125",
    )


async def test_the_target_and_what_it_replaced(files: FileStore) -> None:
    facts = by_type((await lookups.price_target(current_snapshot(), "analyst", RAIL)).facts)
    before = facts["previous_price_target"]
    assert (before.value, before.as_of, before.source.document_id, before.source.page) == (
        36.0,
        "2025-09-25",
        "RPT000123",
        1,
    )


async def test_a_row_with_no_price_and_no_target(files: FileStore) -> None:
    held = current_snapshot()
    facts = by_type((await lookups.current_rating(held, "analyst", HOLDINGS)).facts)
    assert set(facts) == {"rating", "price_target", "horizon"}
    facts = by_type((await lookups.price_target(held, "analyst", ZINC)).facts)
    assert set(facts) == {"rating"}


async def test_a_gap_in_the_history(files: FileStore) -> None:
    """Scenario: A gap in the history: each statement has the date of its report, and no other."""
    answer = await lookups.rating_history(current_snapshot(), "analyst", RAIL)
    by_type(answer.facts)
    assert [(fact.type, fact.value, fact.as_of) for fact in answer.facts] == [
        ("rating", code(2), "2025-08-07"),
        ("price_target", 34.0, "2025-08-07"),
        ("rating", code(1), "2025-09-25"),
        ("price_target", 36.0, "2025-09-25"),
        ("rating", code(1), "2025-09-26"),
        ("price_target", 38.0, "2025-09-26"),
    ]


async def test_a_restricted_company_has_no_fact(files: FileStore) -> None:
    held = current_snapshot()
    for lookup in (lookups.current_rating, lookups.price_target, lookups.rating_history):
        assert await lookup(held, "analyst", BANK) == lookups.FactsAnswer([], ["ZZBK"])


async def test_a_question_on_a_rating_without_access(files: FileStore) -> None:
    """Scenario: A question on a rating without access: no lookup gives a fact."""
    row = {"role": "trading", "research_areas": ["economics"], "doc_kinds": None}
    await put_rows(files, "entitlements.jsonl", [row])
    await snapshot.refresh()
    held = current_snapshot()
    nothing = lookups.FactsAnswer([])
    for role in ("trading", "administrator"):
        assert await lookups.current_rating(held, role, RAIL) == nothing
        assert await lookups.price_target(held, role, BANK) == nothing
        assert await lookups.rating_history(held, role, RAIL) == nothing
        for screen in (lookups.count_by_rating, lookups.highest_upside):
            assert await screen(held, role, ANALYST, list_owner="firm") == nothing


async def test_a_count_on_my_names(files: FileStore, clock: Any) -> None:
    """Scenario: A count on "my names"."""
    clock.advance(days=1)  # Sample Pipelines Co. is restricted now
    await snapshot.refresh()
    answer = await lookups.count_by_rating(current_snapshot(), "analyst", ANALYST, list_owner="me")
    by_type(answer.facts)
    assert answer.left_out == ["ZZPL"]
    counts = [(f.rating_code, f.value) for f in answer.facts if f.type == "count"]
    assert counts == [(code(1), 1), (code(2), 1), (code(3), 0), (code(4), 0)]
    assert [f.value for f in answer.facts if f.type == "total_rated"] == [2]


async def test_the_lists_of_a_count(files: FileStore) -> None:
    held = current_snapshot()

    async def total(owner: lookups.ListOwner, **who: Any) -> tuple[Any, list[str]]:
        answer = await lookups.count_by_rating(held, "analyst", KEEPER, list_owner=owner, **who)
        return answer.facts[-1].value if answer.facts else None, answer.left_out

    assert await total("firm") == (3, ["ZZBK"])
    assert await total("named_analyst", analyst_key="an_02") == (0, ["ZZBK"])
    assert await total("named_analyst", analyst_key=None) == (None, [])
    assert await total("me") == (None, [])  # "My names" without a list
    lookups.keep_my_company_keys(KEEPER, [RAIL])  # as `putMyList` does after its write
    assert await total("me") == (1, [])


async def test_a_screen_for_the_highest_upside(files: FileStore) -> None:
    rows = [
        {"analyst_key": "an_01", "company_key": key, "rating_code": code(1), "price": price}
        | {"price_target": 20.0, "industry": "Any", "as_of": "2025-09-26"}
        for key, price in ((BANK, 1.0), (RAIL, 10.0), (PIPELINES, 8.0), (ZINC, 0), (HOLDINGS, None))
    ]
    await put_rows(files, "coverage.jsonl", rows)
    await snapshot.refresh()
    answer = await lookups.highest_upside(current_snapshot(), "analyst", ANALYST, list_owner="firm")
    facts = by_type(answer.facts)
    assert facts["upside"].company_key == PIPELINES
    assert facts["upside"].value == 150.0
    assert facts["price"].as_of == "2025-09-26"
    assert "ZZBK" not in str(answer)


@pytest.mark.parametrize(
    ("company_keys", "tickers", "named"),
    [
        ([BANK], [], True),
        ([], ["zzbk"], True),
        ([], ["ZZBK"], True),
        ([RAIL], ["zzrl"], False),
        ([], [], False),
    ],
)
def test_a_restricted_company_is_found_by_its_key_or_its_ticker(
    company_keys: list[str], tickers: list[str], named: bool
) -> None:
    assert lookups.names_restricted(frozenset([BANK]), company_keys, tickers) is named
    assert not lookups.names_restricted(frozenset(), company_keys, tickers)


# --- The lists that the users keep, in memory (docs/specs/11-lookups.md) ---------------------


async def test_the_kept_lists_of_two_file_stores_are_apart(files: FileStore, ports: Ports) -> None:
    """The same user in two stores, as in two tests: each store gives its own list."""
    held = current_snapshot()
    for company_keys in ([RAIL], [BANK]):
        store = MemoryFileStore()
        content = json.dumps({"company_keys": company_keys}).encode()
        await store.put("facts", lookups.user_list_path(KEEPER), content)
        set_ports(replace(ports, files=store))
        assert await lookups.my_company_keys(held, "analyst", KEEPER) == company_keys


async def test_a_caller_cannot_change_the_kept_list(files: FileStore) -> None:
    held = current_snapshot()
    given = [RAIL]
    lookups.keep_my_company_keys(KEEPER, given)
    given.append(BANK)
    (await lookups.my_company_keys(held, "analyst", KEEPER)).append(PIPELINES)
    assert await lookups.my_company_keys(held, "analyst", KEEPER) == [RAIL]


async def test_a_list_that_is_written_during_a_read_is_not_replaced(
    files: FileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The read began before the write: what it finds is older than the list of the write."""
    held = current_snapshot()
    began, written = asyncio.Event(), asyncio.Event()

    async def late(area: Any, path: str) -> bytes:
        began.set()
        await written.wait()
        raise FileMissing(path)  # the store as it was when the read began

    monkeypatch.setattr(files, "get", late)
    reading = asyncio.create_task(lookups.my_company_keys(held, "analyst", KEEPER))
    await began.wait()
    lookups.keep_my_company_keys(KEEPER, [RAIL])  # what `putMyList` does after its write
    written.set()
    assert await reading == [RAIL]
    assert await lookups.my_company_keys(held, "analyst", KEEPER) == [RAIL]


async def test_two_writes_of_one_user_at_the_same_moment(
    files: FileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The store answers the first write late: the kept list is still the list of the store."""
    put_now = files.put

    async def put_late(area: Any, path: str, data: bytes, *, overwrite: bool = False) -> FileInfo:
        info = await put_now(area, path, data, overwrite=overwrite)
        if RAIL.encode() in data:
            for _ in range(5):  # time for the second write, when nothing makes it wait
                await asyncio.sleep(0)
        return info

    monkeypatch.setattr(files, "put", put_late)
    # A lock of its own: the lock of the module would stay bound to the event loop of this test.
    monkeypatch.setattr(my_list, "_write_lock", asyncio.Lock())
    writes = ([RAIL], [BANK])
    await asyncio.gather(
        *(my_list.put_my_list(MyListRequest(company_keys=keys), KEEPER) for keys in writes)
    )
    stored = await files.get("facts", lookups.user_list_path(KEEPER))
    assert json.loads(stored) == {"company_keys": [BANK]}
    assert await lookups.my_company_keys(current_snapshot(), "analyst", KEEPER) == [BANK]
