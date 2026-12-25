"""The runner against the running application on the fakes (docs/specs/10-acceptance.md)."""

import ast
import json
import re
import time
from pathlib import Path
from typing import Any

import pytest

from app.facts import lookups
from app.settings import settings
from eval import run
from eval.grade import Json
from eval.run import Application
from tests.conftest import TestClock
from tests.contract.schemas import check
from tests.contract.test_fixtures import other_names
from tests.eval.conftest import ROOT, SAMPLE_CASES, SAMPLE_REPORT, Runner, case

NOWHERE = "http://127.0.0.1:9"  # no application: a run that reaches it stops too
Asked = list[tuple[str, str | None]]


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> Asked:
    """Each question that the runner asks: the persona and the scope."""
    seen: Asked = []
    ask = Application.ask

    def spy(self: Application, persona: str, question: str, scope: str | None) -> Any:
        seen.append((persona, scope))
        return ask(self, persona, question, scope)

    monkeypatch.setattr(Application, "ask", spy)
    return seen


# --- Before the first question ---------------------------------------------------------


@pytest.mark.parametrize("row", ['{"id": "smp-b"}', "no JSON"])
def test_a_case_file_with_an_invalid_row(
    base_url: str, runner: Runner, asked: Asked, tmp_path: Path, capsys: Any, row: str
) -> None:
    folder = tmp_path / "cases"
    folder.mkdir()
    (folder / "one.jsonl").write_text(json.dumps(case()) + "\n")
    (folder / "two.jsonl").write_text(json.dumps(case("smp-c")) + "\n" + row + "\n")
    done = runner(base_url, folder)
    assert done.code == 2 and not asked and not done.out.exists()
    assert "two.jsonl: line 2" in capsys.readouterr().err


def test_two_cases_with_one_id_stop_the_run(runner: Runner, capsys: Any) -> None:
    assert runner(NOWHERE, [case(), case()]).code == 2
    assert "a.jsonl: line 2" in capsys.readouterr().err


def test_the_results_of_real_cases_stay_outside_the_repository(runner: Runner, capsys: Any) -> None:
    inside = ROOT / "data" / "never-written"
    assert runner(NOWHERE, [case()], "--out", str(inside)).code == 2
    assert "--out must be outside the repository" in capsys.readouterr().err
    assert not inside.exists()


def test_earlier_results_are_not_overwritten(
    base_url: str, runner: Runner, tmp_path: Path, capsys: Any
) -> None:
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    (earlier / "results.jsonl").write_text("the grades of a person")
    assert runner(base_url, [case()], "--out", str(earlier)).code == 2
    assert (earlier / "results.jsonl").read_text() == "the grades of a person"


@pytest.mark.parametrize("url", ["http://sample.invalid", "https://sample.invalid"])
def test_a_hosted_run_needs_an_accounts_file(runner: Runner, capsys: Any, url: str) -> None:
    assert runner(url, [case()]).code == 2
    assert "--accounts-file is needed" in capsys.readouterr().err


def test_no_password_leaves_the_machine_without_tls(
    runner: Runner, tmp_path: Path, capsys: Any
) -> None:
    file = tmp_path / "accounts.json"
    file.write_text("{}")
    assert runner("http://sample.invalid", [case()], "--accounts-file", str(file)).code == 2
    assert "https://" in capsys.readouterr().err


def test_an_accounts_file_inside_the_repository_is_refused(runner: Runner, capsys: Any) -> None:
    inside = ROOT / "eval" / "accounts.json"
    assert runner(NOWHERE, [case()], "--accounts-file", str(inside)).code == 2
    assert "outside the repository" in capsys.readouterr().err


def test_the_sample_report_is_not_loaded(
    base_url: str, runner: Runner, asked: Asked, capsys: Any
) -> None:
    """Scenarios: The sample report is not loaded. The report is not loaded."""
    row = case()
    del row["document_id"]
    done = runner(base_url, [row], "--report-id", "RPT999999")
    assert "RPT999999 is not loaded" in capsys.readouterr().err
    # No bar is written.
    assert done.code == 2 and not asked and not done.out.exists()


def test_a_case_that_names_no_report_needs_the_sample_report(runner: Runner, capsys: Any) -> None:
    row = case()
    del row["document_id"]
    assert runner(NOWHERE, [row]).code == 2
    assert "--report-id is needed" in capsys.readouterr().err


def test_a_coverage_list_with_no_row_stops_the_run(
    base_url: str, runner: Runner, asked: Asked, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = lookups.coverage_rows

    async def no_rows(*arguments: Any, **options: Any) -> Any:
        return (await real(*arguments, **options)).model_copy(update={"rows": []})

    monkeypatch.setattr(lookups, "coverage_rows", no_rows)
    assert runner(base_url, [case(needs=["coverage"])]).code == 2
    assert "coverage list is not loaded" in capsys.readouterr().err and not asked


# --- Sign-in and scope -------------------------------------------------------------------


def test_a_local_run(base_url: str, runner: Runner) -> None:
    done = runner(base_url, [case(personas=["P01", "P02"])])
    assert done.code == 0
    assert [row["persona"] for row in done.results] == ["P01", "P02"]
    assert len({row["turn_id"] for row in done.results}) == 2


def test_a_hosted_run(
    base_url: str,
    password: str,
    runner: Runner,
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("WEBSITE_SITE_NAME", "sample")  # the development sign-in route is off
    assert runner(base_url, [case()]).code == 2

    file = tmp_path / "accounts.json"
    file.write_text(json.dumps({"P01": {"sign_in_name": "p01", "password": password}}))
    done = runner(base_url, [case()], "--accounts-file", str(file))
    assert done.code == 0 and done.summary["bar"] == "met"
    written = "".join(path.read_text() for path in done.out.iterdir())
    console = capsys.readouterr()
    assert password not in written + console.out + console.err


def test_a_persona_has_no_account(base_url: str, runner: Runner) -> None:
    done = runner(base_url, [case(personas=["P99", "P01"])])
    assert done.code == 1
    missing, found = done.results
    assert (missing["verdict"], missing["failures"]) == ("fail", ["no_account"])
    assert missing["turn_id"] is None and found["verdict"] == "pass"


def test_a_case_that_needs_both(base_url: str, runner: Runner, asked: Asked) -> None:
    runner(base_url, [case(needs=["report", "coverage"])])
    assert asked == [("P01", None)]


def test_a_case_that_names_its_report(base_url: str, runner: Runner, asked: Asked) -> None:
    own = case("smp-a", document_id="RPT000602")
    sample = case("smp-b")
    del sample["document_id"]
    runner(base_url, [own, sample], "--report-id", SAMPLE_REPORT)
    assert asked == [("P01", "RPT000602"), ("P01", SAMPLE_REPORT)]
    asked.clear()
    runner(base_url, [own], "--report-scope", "open")
    assert asked == [("P01", None)]


def test_the_runner_waits_when_the_rate_limit_is_reached(
    base_url: str, runner: Runner, clock: TestClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        clock.advance(seconds=seconds)

    monkeypatch.setattr(settings, "turns_per_minute", 1)
    monkeypatch.setattr(settings, "snapshot_stale_after_s", 1000)  # the lists stay confirmed
    monkeypatch.setattr(time, "sleep", sleep)
    assert runner(base_url, [case("smp-a"), case("smp-b")]).code == 0
    assert waits == [60]


def test_the_runner_does_not_wait_for_the_next_day(
    base_url: str, runner: Runner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "turns_per_day", 1)
    done = runner(base_url, [case("smp-a"), case("smp-b")])
    assert done.results[1]["failures"] == ["wrong_outcome", "rate_limited"]


# --- The results ---------------------------------------------------------------------------


def test_the_console(base_url: str, runner: Runner, capsys: Any) -> None:
    wrong = case("smp-b", expected={"value": 9})
    done = runner(base_url, [case("smp-a"), wrong, case("smp-c", grading="rubric")])
    console = capsys.readouterr()
    assert console.out.splitlines() == [
        "economics / numeric: 1 passed, 1 failed, 0 need a person",
        "economics / rubric: 0 passed, 0 failed, 1 need a person",
        "Results with a sentence that the checks removed: 0",
        "bar: not_met",
    ]
    assert not console.err and done.code == 1


def test_two_builds(base_url: str, runner: Runner) -> None:
    cases = [case("smp-b", personas=["P02", "P01"]), case("smp-a")]
    keys = [
        [(row["case_id"], row["persona"]) for row in runner(base_url, cases).results]
        for _ in range(2)
    ]
    assert keys[0] == keys[1] == [("smp-b", "P02"), ("smp-b", "P01"), ("smp-a", "P01")]


def test_one_case_is_run_again(base_url: str, runner: Runner, capsys: Any) -> None:
    cases = [case("smp-a"), case("smp-b")]
    assert [r["case_id"] for r in runner(base_url, cases, "--only", "smp-b").results] == ["smp-b"]
    assert runner(base_url, cases, "--only", "smp-z").code == 2


def test_one_restricted_case_fails(base_url: str, runner: Runner) -> None:
    done = runner(base_url, [case("smp-a"), case("smp-b", category="restricted")])
    assert done.code == 1 and done.summary["bar"] == "not_met"
    assert done.summary["failed"] == [{"case_id": "smp-b", "persona": "P01"}]
    assert done.summary["counts"] == {"pass": 1, "fail": 1, "needs_person": 0}
    assert done.summary["categories"]["restricted"]["fail"] == 1


def test_only_rubric_cases_are_open(base_url: str, runner: Runner) -> None:
    rubric = [case(f"smp-{n}", grading="rubric") for n in range(4)]
    done = runner(base_url, [case("smp-a"), *rubric])
    assert done.code == 0 and done.summary["bar"] == "waits_for_person"
    assert done.summary["counts"] == {"pass": 1, "fail": 0, "needs_person": 4}


def test_a_sentence_that_the_checks_removed_is_easy_to_see(base_url: str, runner: Runner) -> None:
    """The canned claim of `fixtures/models/` states 41%, and no passage has it."""
    row = case(
        question="How far did the operating margin rise at ZZRL?",
        document_id=SAMPLE_REPORT,
        expected={"value": 39, "unit": "%"},
    )
    done = runner(base_url, [row])
    (result,) = done.results
    assert result["failures"] == ["wrong_outcome", "sentences_removed_by_the_checks: 1"]
    assert done.summary["sentences_removed"] == [
        {"case_id": "smp-a", "persona": "P01", "removed": 1}
    ]


def test_a_value_that_the_answer_does_not_state_fails(base_url: str, runner: Runner) -> None:
    """The turn on a report holds the facts of its box, and no sentence gives the price."""
    row = case(question="What drives grain volumes?", document_id=SAMPLE_REPORT)
    (result,) = runner(base_url, [{**row, "expected": {"price": 30}}]).results
    assert result["failures"] == ["wrong_price"]


# --- The sample cases ------------------------------------------------------------------------


def test_the_sample_cases_on_the_fakes(base_url: str, runner: Runner) -> None:
    done = runner(base_url, SAMPLE_CASES, "--report-id", SAMPLE_REPORT)
    for result in done.results:
        check("acceptance", "acceptance_result", result)
        expected = "needs_person" if result["grading"] == "rubric" else "pass"
        assert (result["verdict"], result["grounded"]) == (expected, True), result
    assert done.code == 0 and done.summary["bar"] == "waits_for_person"
    # A canned claim names a passage by its place in the prompt. A name that means another
    # passage loses its sentence, and a rubric case waits for a person all the same.
    assert done.summary["sentences_removed"] == []
    # Together the cases use every grader of the field table.
    used = {field["grader"] for result in done.results for field in result["fields"]}
    assert used - {None, "outcome"} == {
        *("rating", "money", "date", "currency", "percent", "text"),
        *("company", "count", "number_in_text", "tickers", "page"),
    }


def test_a_spoken_question() -> None:
    """Scenario: A spoken question. `test_the_sample_cases_on_the_fakes` runs these cases."""
    spoken = [row for row in run.read_cases(SAMPLE_CASES) if "-spoken-" in row["id"]]
    # As a speech recogniser writes: no capitals and no question mark.
    assert len(spoken) >= 3
    assert all(row["question"] == row["question"].lower() for row in spoken)
    assert not [row["id"] for row in spoken if "?" in row["question"]]
    # A restricted company by its name and by its ticker, and one question with an answer.
    declined = [row for row in spoken if row["expected"].get("answer") == "restricted"]
    assert len(declined) == 2 and len(spoken) > len(declined)


def test_a_persona_without_access(base_url: str, runner: Runner) -> None:
    only = ("--only", "smp-16-no-access")
    scoped = runner(base_url, SAMPLE_CASES, *only)
    assert scoped.code == 0 and scoped.summary["bar"] == "met"
    assert scoped.results[0]["turn_id"] is None  # `createTurn` replied 404
    opened = runner(base_url, SAMPLE_CASES, *only, "--report-scope", "open")
    assert opened.code == 0 and opened.summary["bar"] == "met"
    assert opened.results[0]["turn_id"] is not None


# Words in capitals of the sample cases that are no ticker.
NO_TICKER = {"EBITDA", "USD"}


def names_a_real_company(row: Json) -> bool:
    expected = row["expected"]
    tickers = [expected.get("ticker", "ZZ"), *expected.get("restricted_excluded", ())]
    words = set(re.findall(r"\b[A-Z][A-Z0-9.]+\b", json.dumps([row["question"], expected])))
    return (
        any(not name.startswith("ZZ") for name in {*tickers, *words} - NO_TICKER)
        or other_names(json.dumps(row)) != []
    )


def test_a_sample_case_names_a_real_company() -> None:
    cases = run.read_cases(SAMPLE_CASES)
    assert not [row["id"] for row in cases if names_a_real_company(row)]
    assert {"restricted", "abstain", "no_access", "ambiguous_ticker"} < {
        row["category"] for row in cases
    }
    assert names_a_real_company(case(question="What is our rating on OTRL?"))
    assert names_a_real_company(case(expected={"ticker": "O"}))


def test_the_runner_imports_no_module_of_the_application() -> None:
    for file in (ROOT / "eval").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
            if isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            assert not [name for name in names if name.split(".")[0] == "app"], file
