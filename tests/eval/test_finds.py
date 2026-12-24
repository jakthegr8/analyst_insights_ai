"""The golden set of the report list: `eval/sample_finds.jsonl` on the loaded fixture store."""

import json
from typing import Any

import pytest

from eval.run import Application
from tests.eval.conftest import ROOT

FINDS: list[dict[str, Any]] = [
    json.loads(line) for line in (ROOT / "eval/sample_finds.jsonl").read_text().splitlines()
]


def test_each_find_case_is_whole() -> None:
    assert len({case["id"] for case in FINDS}) == len(FINDS) >= 16
    for case in FINDS:
        assert list(case) == ["id", "persona", "query", "document_ids"], case["id"]
        assert case["query"], case["id"]
    used = {name for case in FINDS for name in case["query"]}
    assert {"name", "report_reason", "industry"} <= used


@pytest.fixture
def application(base_url: str) -> Application:
    return Application(base_url, None)


def test_the_sample_finds_on_the_loaded_store(application: Application) -> None:
    """Scenario: The report list gives the reports of each sample query, in order."""
    wrong = {}
    for case in FINDS:
        browser = application.browser(case["persona"])
        assert browser is not None
        reply = browser.get("/api/reports", params=case["query"])
        assert reply.status_code == 200, case["id"]
        found = [item["document_id"] for item in reply.json()["items"]]
        if found != case["document_ids"] or reply.json()["total"] != len(found):
            wrong[case["id"]] = found
    assert not wrong


def test_the_filter_lists_of_the_loaded_store(application: Application) -> None:
    browser = application.browser("P01")
    assert browser is not None
    facets = browser.get("/api/reports/facets").json()
    # The reason and the industry of a report that names a restricted company are not offered.
    assert facets["report_reasons"] == ["Company update", "Earnings update", "Target change"]
    assert facets["industries"] == ["Metals and mining", "Pipelines", "Railways"]
