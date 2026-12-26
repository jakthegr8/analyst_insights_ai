"""The tool `app.cli.check_lists` (docs/specs/01-input.md)."""

import json
import shutil
from pathlib import Path

import pytest

from app.cli import check_lists

Capture = pytest.CaptureFixture[str]


@pytest.fixture
def folder(tmp_path: Path, fixtures_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(check_lists, "configure", lambda: None)
    shutil.copytree(fixtures_dir / "store/facts", tmp_path / "lists")
    shutil.copy(fixtures_dir / "store/raw/metadata/publishing.jsonl", tmp_path / "lists")
    return tmp_path / "lists"


def failures(folder: Path, capsys: Capture) -> list[str]:
    before = {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}
    result = check_lists.main([str(folder)])
    assert before == {file: file.read_bytes() for file in folder.rglob("*") if file.is_file()}
    lines = [line for line in capsys.readouterr().out.splitlines() if ": line " in line]
    assert result == (1 if lines else 0)
    return lines


def test_the_fixtures_are_valid(folder: Path, capsys: Capture) -> None:
    assert failures(folder, capsys) == []


def test_a_restricted_list_with_an_invalid_row(
    folder: Path, fixtures_dir: Path, capsys: Capture
) -> None:
    shutil.copy(fixtures_dir / "bad/restricted_invalid_row.jsonl", folder / "restricted.jsonl")
    assert failures(folder, capsys) == [
        "restricted.jsonl: line 2: effective_from: string_pattern_mismatch"
    ]


def test_a_row_that_names_an_unknown_company(folder: Path, capsys: Capture) -> None:
    for name in ("coverage.jsonl", "restricted.jsonl", "estimates.jsonl", "model_scores.jsonl"):
        file = folder / name
        file.write_text(file.read_text().replace("ZZBK:XZZA", "ZZNO:XZZA"))
    assert failures(folder, capsys) == [
        "coverage.jsonl: line 4: company_key: not_in_the_company_list",
        "restricted.jsonl: line 1: company_key: not_in_the_company_list",
        "estimates.jsonl: line 6: company_key: not_in_the_company_list",
        "model_scores.jsonl: line 4: company_key: not_in_the_company_list",
    ]
    (folder / "companies.jsonl").unlink()
    assert len(failures(folder, capsys)) == 4


def test_a_restricted_list_with_no_row(folder: Path, capsys: Capture) -> None:
    (folder / "restricted.jsonl").write_text("\n")
    assert failures(folder, capsys) == ["restricted.jsonl: line 1: no_row"]


def test_two_rows_for_one_role(folder: Path, capsys: Capture) -> None:
    file = folder / "entitlements.jsonl"
    file.write_text(
        file.read_text() + '{"role":"sales","research_areas":["ficc"],"doc_kinds":null}'
    )
    assert failures(folder, capsys) == ["entitlements.jsonl: line 3: role: more_than_one_row"]


def test_each_kind_of_failure_has_its_line_and_no_content(folder: Path, capsys: Capture) -> None:
    row = {"company_key": "ZZPL:XZZA", "effective_from": "2025-02-30T00:00:00Z"}
    lines = [json.dumps(row | {"effective_to": None}), "", "{private", '{"private": 1}', "[]"]
    (folder / "restricted.jsonl").write_text("\n".join(lines))
    (folder / "analysts.jsonl").write_bytes(b'{"analyst_key": "an_01", "name": "A"}\n\xff')
    scale = json.loads((folder / "ref/rating_scale.json").read_text())
    scale[1]["order"] = "2"
    (folder / "ref/rating_scale.json").write_text(json.dumps(scale, indent=2))
    (folder / "ref/templates.json").write_text("{}")
    found = failures(folder, capsys)
    assert "analysts.jsonl: line 2: not_utf_8" in found
    assert "restricted.jsonl: line 1: effective_from: not_a_date" in found
    assert "restricted.jsonl: line 3: json_invalid" in found
    assert "restricted.jsonl: line 4: company_key: missing" in found
    assert "ref/rating_scale.json: line 12: order: int_type" in found
    assert "ref/templates.json: line 1: json_invalid" in found
    assert "private" not in "".join(found)


def test_a_folder_with_no_list(folder: Path, tmp_path: Path) -> None:
    (tmp_path / "empty").mkdir()
    assert check_lists.main([str(tmp_path / "empty")]) == 1


def test_a_restricted_company_with_only_a_ticker(folder: Path, capsys: Capture) -> None:
    """No text would be found to name it. An alias is enough."""
    file = folder / "companies.jsonl"
    rows = [json.loads(line) for line in file.read_text().splitlines()]
    bank = next(row for row in rows if row["company_key"] == "ZZBK:XZZA")
    for aliases, faults in (([], 1), (["Sample Bank"], 0)):
        bank |= {"name": "ZZBK (XZZA)", "aliases": aliases}
        file.write_text("".join(json.dumps(row) + "\n" for row in rows))
        assert len(failures(folder, capsys)) == faults
