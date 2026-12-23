"""The two command-line tools (docs/specs/04-loading.md and docs/specs/01-input.md)."""

import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from app.adapters.local_files import LocalFolderFileStore
from app.cli import load as load_tool
from app.cli import review as review_tool
from app.loading import review
from app.loading.runs import claim_run
from app.ports import set_ports
from app.settings import settings
from tests.contract.schemas import check
from tests.loading.conftest import World


@pytest.fixture
def tools(world: World, monkeypatch: pytest.MonkeyPatch) -> World:
    for tool in (load_tool, review_tool):
        monkeypatch.setattr(tool, "build_ports", lambda: world.ports)
        monkeypatch.setattr(tool, "configure", lambda: None)
    return world


def test_the_exit_codes_of_the_loader(tools: World, capsys: pytest.CaptureFixture[str]) -> None:
    """One file fails: 1. A second run during a load: 3. No file failed: 0."""
    assert load_tool.main([]) == 0
    out = capsys.readouterr().out
    assert "10 loaded" in out and "Open review items: 1" in out
    assert load_tool.main(["--rebuild-index"]) == 0
    asyncio.run(tools.put_pdf("RPT000998", b"This is plain text."))
    assert load_tool.main([]) == 1
    assert load_tool.main(["--force", "RPT000000"]) == 1
    asyncio.run(claim_run("load"))
    assert load_tool.main([]) == 3
    assert "another run is open" in capsys.readouterr().err


def test_the_real_data(
    world: World,
    fixtures_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    log_lines: list[dict[str, Any]],
) -> None:
    """A folder outside the repository, named on the command line, on the local file store."""
    store = tmp_path / "store"
    shutil.copytree(fixtures_dir / "store", store)
    monkeypatch.setattr(settings, "store_root", settings.store_root)  # put back after the test
    monkeypatch.setattr(load_tool, "configure", lambda: None)
    try:
        assert load_tool.main(["--store", str(store)]) == 0
    finally:
        set_ports(None)
    assert (store / "passages" / "RPT000123" / "v1.json").is_file()
    assert not any(LocalFolderFileStore(store).root.glob("records/loads/*.tmp"))
    captured = capsys.readouterr()
    shown = captured.out + captured.err + json.dumps(log_lines)
    assert "RPT0" not in shown and "ZZ" not in shown and "Sample" not in shown
    assert [line["event"] for line in log_lines] == ["start", "load"]


async def test_two_writers_at_the_same_time(world: World) -> None:
    items = await asyncio.gather(
        review.write_item("no_text", "RPT000123", 1, {}),
        review.write_item("no_text", "RPT000123", 1, {}),
    )
    paths = [info.path for info in await world.files.list("facts", "review/")]
    assert sorted(paths) == sorted(f"review/{item.review_id}.json" for item in items)


def opened(kind: str = "no_text") -> str:
    return asyncio.run(review.write_item(kind, "RPT000123", 1, {})).review_id


def close(review_id: str, note: str = "Removed the file") -> int:
    return review_tool.main(["close", review_id, "--by", "Engineer A", "--note", note])


def test_an_item_is_closed(tools: World, capsys: pytest.CaptureFixture[str], clock: Any) -> None:
    second_kind = opened("company_not_found")
    clock.advance(seconds=1)
    review_id = opened()
    path = f"review/{review_id}.json"
    before = asyncio.run(tools.files.get("facts", path))

    assert review_tool.main(["list"]) == 0
    assert [line.split()[0] for line in capsys.readouterr().out.splitlines()] == [
        second_kind,
        review_id,
    ]
    review_tool.main(["list", "--kind", "no_text"])
    assert capsys.readouterr().out.split()[:3] == [review_id, "no_text", "RPT000123"]

    assert close(review_id) == 0
    closure = json.loads(asyncio.run(tools.files.get("facts", f"review/closed/{review_id}.json")))
    check("loading", "review_closure", closure)
    capsys.readouterr()
    review_tool.main(["list"])
    assert review_id not in capsys.readouterr().out
    assert asyncio.run(tools.files.get("facts", path)) == before


def test_an_item_is_closed_twice(tools: World) -> None:
    review_id = opened()
    assert close(review_id) == 0
    held = dict(tools.files._files)
    assert close(review_id, "Another note") == 1
    assert tools.files._files == held


@pytest.mark.parametrize("review_id", [f"rv_{'0' * 32}", "../runs/x"])
def test_an_unknown_identifier(tools: World, review_id: str) -> None:
    held = dict(tools.files._files)
    assert close(review_id) == 1
    assert tools.files._files == held


def test_a_note_that_is_too_long(tools: World) -> None:
    held_id = opened()
    held = dict(tools.files._files)
    assert close(held_id, "x" * 501) == 1
    assert tools.files._files == held
