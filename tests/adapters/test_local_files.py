"""The local folder store: folders, temporary files, and the application on it."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.local_files import LocalFolderFileStore
from app.main import create_app
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import FileExists, Unavailable


def test_a_running_application_on_fixtures(
    tmp_path: Path, fixtures_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: A running application on fixtures."""
    root = tmp_path / "store"
    shutil.copytree(fixtures_dir / "store", root)
    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "local"})
    monkeypatch.setattr(settings, "store_root", root)
    with TestClient(create_app()) as client:
        assert client.portal is not None
        files = ports().files
        facts = {info.path for info in client.portal.call(files.list, "facts")}
        reports = {info.path for info in client.portal.call(files.list, "raw", "reports/")}
        companies = client.portal.call(files.get, "facts", "companies.jsonl")
    set_ports(None)
    assert {"companies.jsonl", "restricted.jsonl", "ref/rating_scale.json"} <= facts
    assert {"reports/RPT000123.pdf", "reports/RPT000401.pdf"} <= reports
    assert companies == (fixtures_dir / "store" / "facts" / "companies.jsonl").read_bytes()


async def test_an_area_is_a_folder_and_no_temporary_file_stays(tmp_path: Path) -> None:
    store = LocalFolderFileStore(tmp_path)
    await store.put("records", "turns/a.json", b"first")
    with pytest.raises(FileExists):
        await store.put("records", "turns/a.json", b"second")
    await store.put("facts", "b.json", b"1", overwrite=True)
    files = {
        file.relative_to(tmp_path).as_posix() for file in tmp_path.rglob("*") if file.is_file()
    }
    assert files == {"records/turns/a.json", "facts/b.json"}


async def test_an_edit_by_hand_changes_the_entity_tag(tmp_path: Path) -> None:
    store = LocalFolderFileStore(tmp_path)
    before = await store.put("facts", "restricted.jsonl", b"one")
    (tmp_path / "facts" / "restricted.jsonl").write_bytes(b"two")
    after = await store.stat("facts", "restricted.jsonl")
    assert after is not None and after.etag != before.etag


async def test_a_fault_of_the_disk_is_unavailable(tmp_path: Path) -> None:
    (tmp_path / "facts").write_bytes(b"a file in the place of the folder")
    with pytest.raises(Unavailable):
        await LocalFolderFileStore(tmp_path).put("facts", "a.json", b"x")
