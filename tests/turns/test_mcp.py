"""The tools for AI agents (`app/mcp_server.py`), called over HTTP as an MCP client calls them."""

import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

import app.main
from app import mcp_server, texts
from app.answer.templates import left_out
from app.api.dev_login import HOSTING_VARIABLES
from app.models.answer import Source, Turn
from app.ports import Ports, set_ports
from app.settings import settings
from tests.turns.support import RunTurn, answers, block, declines, records

NOTHING = texts.TEXTS["decline.no_evidence"]
Put = Callable[[RunTurn], None]


class Agent(TestClient):
    def rpc(self, method: str, person: str = "p01", **params: Any) -> Any:
        return self.post(
            f"/mcp?as={person}",
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            headers={"Accept": "application/json, text/event-stream"},
        )

    def result(self, method: str, person: str = "p01", **params: Any) -> Any:
        reply = self.rpc(method, person, **params)
        assert reply.status_code == 200, reply.text
        data = [line[6:] for line in reply.text.splitlines() if line.startswith("data: {")]
        return json.loads(data[-1])["result"]

    def call(self, tool: str, person: str = "p01", **arguments: Any) -> Any:
        return self.result("tools/call", person, name=tool, arguments=arguments)

    def ask(self, question: str = "What does the report say?") -> Any:
        return self.call("ask_research", question=question)["structuredContent"]


@pytest.fixture
def agent(loaded: Any, ports: Ports, monkeypatch: pytest.MonkeyPatch) -> Iterator[Agent]:
    for name in HOSTING_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(app.main, "build_ports", lambda: ports)
    monkeypatch.setattr(app.main, "configure", lambda *_: None)
    application = mcp_server.create_app()
    with Agent(application, "http://127.0.0.1:8000", client=("127.0.0.1", 50000)) as client:
        yield client
    set_ports(ports)


def _source(no: int, document_id: str) -> Source:
    fields = dict.fromkeys(Source.model_fields)
    fields |= {"no": no, "kind": "passage", "document_id": document_id, "version": 1}
    fields |= {"title": f"Title of {document_id}", "quote": "Words of the file.", "page_from": 2}
    return Source.model_validate({**fields, "can_open": True, "whole_report": False})


def test_four_tools_and_each_only_reads(agent: Agent) -> None:
    tools = agent.result("tools/list")["tools"]
    assert {tool["name"] for tool in tools} == {
        "find_company",
        "list_reports",
        "get_report_summary",
        "ask_research",
    }
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)


def test_the_site_still_answers(agent: Agent) -> None:
    assert agent.get("/healthz").status_code == 200
    assert agent.get("/api/reports").status_code == 401


# --- Who may connect --------------------------------------------------------------------


@pytest.mark.parametrize("person", ["", "nobody"])
def test_no_sample_account_no_tools(agent: Agent, person: str) -> None:
    assert agent.rpc("tools/list", person).status_code == 404


def test_a_request_of_another_machine_is_refused(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    for header in ({"X-Forwarded-For": "127.0.0.1"}, {"Host": "app.invalid"}):
        assert agent.post("/mcp?as=p01", json=body, headers=header).status_code == 404
    monkeypatch.setenv(HOSTING_VARIABLES[0], "x")
    assert agent.rpc("tools/list").status_code == 404


def test_the_deployed_application_has_no_tools(agent: Agent) -> None:
    routes = {getattr(route, "path", None) for route in app.main.create_app().routes}
    assert mcp_server.PATH not in routes


def test_the_role_decides_what_is_listed(agent: Agent) -> None:
    def listed(person: str) -> set[str]:
        reply = agent.call("list_reports", person)["structuredContent"]
        return {item["document_id"] for item in reply["items"]}

    # p04 may read equity research only. RPT000301 is on a restricted company.
    assert listed("p01") == {"RPT000123", "RPT000202", "RPT000601"}
    assert listed("p04") == {"RPT000123", "RPT000202"}


# --- Reports and companies ----------------------------------------------------------------


def test_a_report_has_its_link(agent: Agent) -> None:
    report = agent.call("get_report_summary", document_id="RPT000123")["structuredContent"]
    assert report["link"] == "http://127.0.0.1:8000/#/reports/RPT000123"


def test_a_restricted_company_looks_like_an_unknown_one(agent: Agent) -> None:
    restricted = agent.call("get_report_summary", document_id="RPT000301")
    assert restricted["isError"]
    assert restricted == agent.call("get_report_summary", document_id="RPT999999")
    for text, count in (("Sample Bank", 0), ("No such company", 0), ("Sample Rail Co", 1)):
        items = agent.call("find_company", text=text)["structuredContent"]["items"]
        assert len(items) == count, text


# --- Questions ------------------------------------------------------------------------------


def test_an_answer_has_its_sources_and_no_words_of_the_file(
    agent: Agent, run_as: Put, loaded: Any
) -> None:
    def cite(shown: Turn) -> None:
        shown.sources = [_source(1, "RPT000123"), _source(2, "RPT000202")]
        shown.blocks[0].citations = [1]

    run_as(answers("Volumes recovered.", change=cite))
    reply = agent.ask()
    assert reply["status"] == "answered"
    assert reply["parts"] == [{"text": "Volumes recovered.", "citations": [1], "labels": []}]
    (source,) = reply["sources"]
    assert source["link"].endswith("/#/reports/RPT000123")
    assert "Words of the file" not in json.dumps(reply)
    assert len(records(loaded, "turns")) == 1


def test_a_restricted_decline_reads_as_no_evidence(agent: Agent, run_as: Put) -> None:
    run_as(declines("restricted", texts.text("decline.restricted", tickers="ZZBK")))
    restricted = agent.ask()
    run_as(declines("no_evidence", texts.TEXTS["decline.no_evidence_named"]))
    assert restricted == agent.ask()
    assert restricted["parts"][0]["text"] == NOTHING


@pytest.mark.parametrize("counted", [True, False])
def test_the_sentence_on_restricted_companies_is_left_out(
    agent: Agent, run_as: Put, counted: bool
) -> None:
    def on_a_list(shown: Turn) -> None:
        shown.path = "F"

    said = left_out(["ZZBK", "QQQQ"], counted=counted)
    run_as(answers("The list has 3 companies.", said, change=on_a_list))
    assert [part["text"] for part in agent.ask()["parts"]] == ["The list has 3 companies."]
    run_as(answers(said, change=on_a_list))
    assert agent.ask()["parts"][0]["text"] == NOTHING


def test_passages_are_not_given_when_no_answer_was_written(agent: Agent, run_as: Put) -> None:
    def passages(shown: Turn) -> None:
        shown.blocks = [
            block(1, "These match.", kind="notice", notice_kind="passage_only"),
            block(2, "Words of the file.", kind="passage"),
        ]

    run_as(answers(change=passages))
    reply = agent.ask()
    assert reply["status"] == "declined"
    assert reply["parts"][0]["text"] == texts.TEXTS["decline.service_problem"]


def test_the_limit_of_questions_holds(
    agent: Agent, run_as: Put, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "turns_per_minute", 1)
    run_as(answers())
    agent.ask()
    refused = agent.call("ask_research", question="And now?")
    assert refused["isError"]
    assert "Try again in 60 seconds" in refused["content"][0]["text"]


@pytest.mark.parametrize("question", ["", "   ", "x" * 2001])
def test_a_question_that_is_not_valid_starts_no_turn(
    agent: Agent, loaded: Any, question: str
) -> None:
    assert agent.call("ask_research", question=question)["isError"]
    assert not records(loaded, "turns")
