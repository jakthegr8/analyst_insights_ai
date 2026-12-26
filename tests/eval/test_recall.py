"""The recall tool on the fakes: a run, and the cases of the two sources (app/cli/recall.py)."""

import json
import shutil
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app.adapters.fake_models import FakeModels
from app.cli import recall
from app.main import build_ports
from app.models.loading import PassageEntry, PassageFile
from app.ports import ports, set_ports
from app.settings import settings
from tests.eval.conftest import ROOT, Runner, case

RAIL = "ZZRL:XZZA"


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    """The log of the tool would stay on the console of this test after it."""
    monkeypatch.setattr(recall, "configure", lambda: None)


@pytest.fixture
def store(loaded: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A copy of the loaded store, which the settings name: a run writes its load job there."""
    shutil.copytree(loaded / "store", tmp_path / "store")
    monkeypatch.setattr(settings, "store_root", tmp_path / "store")
    monkeypatch.setattr(settings, "fixtures_dir", loaded / "fixtures")
    yield tmp_path / "store"
    set_ports(None)


def entries(store: Path, document_id: str) -> list[PassageEntry]:
    file = store / "passages" / document_id / "v1.json"
    return PassageFile.model_validate_json(file.read_bytes()).passages


def rows(file: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in file.read_text().splitlines()]


def test_a_run_says_where_the_gold_page_is(store: Path, tmp_path: Path, capsys: Any) -> None:
    report = [entry.index_doc for entry in entries(store, "RPT000123")]
    risks = next(p for p in report if p.answer_text.startswith("The main risks"))
    legal = next(p for p in report if p.content_type == "disclosure")
    cases = [
        {
            "id": "rec-0001",
            "source": "records",
            "kind": "prose",
            "question": "What are the main risks to the target of ZZRL?",
            "company_keys": [RAIL],
            "gold": [{"document_id": "RPT000123", "pages": [risks.page_from]}],
        },
        # A run leaves the disclosure parts out, and nothing else is on their page.
        {
            "id": "gen-0001",
            "source": "generated",
            "kind": "disclosure",
            "question": "What does a Buy rating mean?",
            "company_keys": [],
            "gold": [{"document_id": "RPT000123", "pages": [legal.page_from]}],
        },
    ]
    file = tmp_path / "cases.jsonl"
    file.write_text("".join(json.dumps(one) + "\n" for one in cases))

    assert recall.main(["run", "--cases", str(file), "--out", str(tmp_path / "out")]) == 0
    found, missed = rows(tmp_path / "out/results.jsonl")
    assert (found["id"], found["found"], found["rank"]) == ("rec-0001", True, 1)
    assert found["gate"] and found["sent"]
    assert found["hits"][0]["passage_id"] == risks.passage_id
    assert (missed["found"], missed["rank"], missed["sent"]) == (False, None, False)
    assert "chart" not in {hit["content_type"] for hit in found["hits"]}
    summary = json.loads((tmp_path / "out/summary.json").read_text())
    assert summary["evidence_filter"] is True
    overall = summary["all"]
    assert (overall["cases"], overall["found"], overall["found_rate"]) == (2, 1, 0.5)
    assert (overall["sent"], overall["sent_rate"], overall["median_rank"]) == (1, 0.5, 1)
    assert summary["by_source"]["generated"]["found_rate"] == 0.0
    assert summary["by_kind"]["prose"]["median_rank"] == 1
    # The tool prints numbers, and no word of a question.
    out = capsys.readouterr().out
    assert "all: 2 cases, found 1 (50%)" in out
    assert "ZZRL" not in out and "risks" not in out

    # Without the evidence filter, the chart of the company is among the hits.
    options = ["--out", str(tmp_path / "open"), "--no-evidence-filter"]
    assert recall.main(["run", "--cases", str(file), *options]) == 0
    hits = rows(tmp_path / "open/results.jsonl")[0]["hits"]
    assert "chart" in {hit["content_type"] for hit in hits}
    assert json.loads((tmp_path / "open/summary.json").read_text())["evidence_filter"] is False
    # An earlier result is not written over.
    assert recall.main(["run", "--cases", str(file), *options]) == 1


@pytest.mark.parametrize(
    "command", [["run", "--cases", "cases.jsonl"], ["cases", "--from", "records"]]
)
def test_an_output_inside_the_repository_is_refused(command: list[str], capsys: Any) -> None:
    out = ROOT / "eval" / "recall_out"
    assert recall.main([*command, "--out", str(out)]) == 1
    assert not out.exists()
    assert "outside the repository" in capsys.readouterr().err


def test_cases_from_the_turn_records(
    base_url: str, runner: Runner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two turns with one question give one case. A question on one open report gives none."""
    runner(base_url, [case("smp-a"), case("smp-b")], "--report-scope", "open")
    runner(base_url, [case("smp-c", question="Which growth does the economy show?")])
    monkeypatch.setattr(recall, "build_ports", ports)  # the adapters of the running application
    out = tmp_path / "cases.jsonl"
    days = ["--day", "2025/09/26"]
    assert recall.main(["cases", "--from", "records", "--out", str(out), *days]) == 0
    (built,) = rows(out)
    assert (built["id"], built["source"], built["kind"]) == ("rec-0001", "records", "prose")
    assert (built["question"], built["company_keys"]) == (case()["question"], [])
    assert {"document_id": "RPT000601", "pages": [1]} in built["gold"]
    # A day with no record gives no case, and no file.
    none = tmp_path / "none.jsonl"
    other_day = ["--day", "2025/09/25"]
    assert recall.main(["cases", "--from", "records", "--out", str(none), *other_day]) == 1
    assert not none.exists()


def test_cases_from_sampled_passages(
    store: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    fakes = build_ports()
    assert isinstance(fakes.models, FakeModels)
    reply = {"question": "Which carloads does ZZRL report?"}
    fakes.models.canned["describer"].insert(0, {"match": '"answer_text"', "reply": reply})
    monkeypatch.setattr(recall, "build_ports", lambda: fakes)
    out = tmp_path / "cases.jsonl"
    assert recall.main(["cases", "--from", "passages", "--count", "6", "--out", str(out)]) == 0
    built = rows(out)
    assert [one["id"] for one in built] == [f"gen-000{number}" for number in range(1, 7)]
    assert sorted(one["kind"] for one in built) == ["prose"] * 3 + ["table"] * 3
    assert {one["question"] for one in built} == {reply["question"]}
    assert capsys.readouterr().out == "6 cases\n"  # and no question

    # The sample: the same passages for the same seed, long prose, two of one report at most.
    reports = sorted(folder.name for folder in (store / "passages").glob("RPT*"))
    live = [entry for report in reports for entry in entries(store, report)]
    taken = recall.sample(live, 6, seed=1)
    assert taken == recall.sample(live, 6, seed=1) != recall.sample(live, 6, seed=2)
    assert all(e.tokens >= 100 for e in taken if e.index_doc.content_type == "prose")
    assert max(Counter(e.index_doc.document_id for e in taken).values()) <= 2
    # Each case holds the pages and the companies of its passage.
    for one, entry in zip(built, taken, strict=True):
        passage = entry.index_doc
        pages = list(range(passage.page_from, passage.page_to + 1))
        assert one["gold"] == [{"document_id": passage.document_id, "pages": pages}]
        assert one["company_keys"] == passage.company_keys
