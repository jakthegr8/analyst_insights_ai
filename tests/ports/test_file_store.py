"""What every file store does (docs/specs/02-interfaces-and-fakes.md)."""

import asyncio
from datetime import datetime

import pytest

from contracts.ports import FileChanged, FileExists, FileMissing, FileStore
from tests.ports.conftest import FILE_STORES


def test_the_set_runs_on_two_file_stores(request: pytest.FixtureRequest) -> None:
    """Scenario: The set runs on two file stores."""
    assert {"memory", "local"} <= set(FILE_STORES)
    collected = {item.name for item in request.session.items}
    if len(collected) > 1:  # not when this test runs alone
        for name in FILE_STORES:
            assert any(f"[{name}" in test or f"-{name}]" in test for test in collected), name


async def test_a_stored_file_comes_back(file_store: FileStore) -> None:
    info = await file_store.put("raw", "reports/RPT000123.pdf", b"\x00content")
    assert (info.area, info.path, info.size) == ("raw", "reports/RPT000123.pdf", 8)
    assert info.modified_at.endswith("Z")
    datetime.fromisoformat(info.modified_at)
    assert await file_store.get("raw", "reports/RPT000123.pdf") == b"\x00content"
    assert await file_store.stat("raw", "reports/RPT000123.pdf") == info


async def test_a_path_that_does_not_exist(file_store: FileStore) -> None:
    await file_store.put("facts", "ref/rating_scale.json", b"[]")
    # The last two: a folder, and a path below a file.
    for path in ("companies.jsonl", "ref", "ref/rating_scale.json/more"):
        assert await file_store.stat("facts", path) is None, path
        with pytest.raises(FileMissing):
            await file_store.get("facts", path)
    # The areas are apart.
    assert await file_store.stat("raw", "ref/rating_scale.json") is None


async def test_a_record_is_written_twice(file_store: FileStore) -> None:
    """Scenario: A record is written twice, at the same time: exactly one call succeeds."""
    for turn in range(20):
        path = f"turns/2025/09/26/{turn}.json"
        contents = [f"content of call {call}".encode() * 1000 for call in range(4)]
        results = await asyncio.gather(
            *(file_store.put("records", path, content) for content in contents),
            return_exceptions=True,
        )
        succeeded = [n for n, result in enumerate(results) if not isinstance(result, Exception)]
        assert len(succeeded) == 1
        assert sum(isinstance(result, FileExists) for result in results) == 3
        assert await file_store.get("records", path) == contents[succeeded[0]]


async def test_one_writer_replaces_a_version(file_store: FileStore) -> None:
    """Scenario: Two writers replace one version of a file."""
    info = await file_store.put("facts", "a.json", b"first")
    for turn in range(20):
        contents = [f"{turn} of call {call}".encode() for call in range(4)]
        results = await asyncio.gather(
            *(
                file_store.put("facts", "a.json", content, overwrite=True, if_match=info.etag)
                for content in contents
            ),
            return_exceptions=True,
        )
        succeeded = [n for n, result in enumerate(results) if not isinstance(result, Exception)]
        assert len(succeeded) == 1
        assert sum(isinstance(result, FileChanged) for result in results) == 3
        assert await file_store.get("facts", "a.json") == contents[succeeded[0]]
        found = await file_store.stat("facts", "a.json")
        assert found is not None
        info = found
    with pytest.raises(FileChanged):
        await file_store.put("facts", "none.json", b"x", overwrite=True, if_match=info.etag)
    assert await file_store.stat("facts", "none.json") is None


async def test_overwrite_replaces_a_file(file_store: FileStore) -> None:
    await file_store.put("facts", "a.json", b"new", overwrite=True)
    await file_store.put("facts", "a.json", b"newer", overwrite=True)
    assert await file_store.get("facts", "a.json") == b"newer"
    assert [info.path for info in await file_store.list("facts")] == ["a.json"]


@pytest.mark.parametrize(
    "path",
    ["../facts/a.json", "turns/../../a", "..", "/a.json", "a\\b", "..\\a", "", "a//b", "./a", "a/"],
)
async def test_a_path_that_leaves_its_area(file_store: FileStore, path: str) -> None:
    """Scenario: A path that leaves its area."""
    await file_store.put("facts", "a.json", b"kept")
    with pytest.raises(ValueError):
        await file_store.get("records", path)
    with pytest.raises(ValueError):
        await file_store.put("records", path, b"x", overwrite=True)
    with pytest.raises(ValueError):
        await file_store.stat("records", path)
    if path not in ("", "a/"):  # the whole area, and a folder
        with pytest.raises(ValueError):
            await file_store.list("records", path)
    assert await file_store.list("records") == []
    assert await file_store.get("facts", "a.json") == b"kept"


async def test_a_changed_file_has_a_new_entity_tag(file_store: FileStore) -> None:
    """Scenario: A changed file has a new entity tag."""
    tags = []
    for content in (b"one", b"two", b"six"):  # the same size each time
        await file_store.put("facts", "restricted.jsonl", content, overwrite=True)
        first = await file_store.stat("facts", "restricted.jsonl")
        await file_store.put("facts", "another.jsonl", content, overwrite=True)
        assert await file_store.stat("facts", "restricted.jsonl") == first
        assert first is not None
        tags.append(first.etag)
    assert len(set(tags)) == 3


async def test_a_list_is_sorted_and_starts_with_the_prefix(file_store: FileStore) -> None:
    paths = ["turns/2025/b.json", "turns/2025-a.json", "turns/2024/c.json", "events/2025/d.json"]
    for path in paths:
        await file_store.put("records", path, b"{}")

    async def listed(prefix: str) -> list[str]:
        return [info.path for info in await file_store.list("records", prefix)]

    assert await listed("") == sorted(paths)
    assert await listed("turns/2025") == ["turns/2025-a.json", "turns/2025/b.json"]
    assert await listed("turns/2025/") == ["turns/2025/b.json"]
    assert await listed("no/such/folder/") == []
    assert await file_store.list("passages") == []
    (info,) = await file_store.list("records", "events/")
    assert info == await file_store.stat("records", "events/2025/d.json")
