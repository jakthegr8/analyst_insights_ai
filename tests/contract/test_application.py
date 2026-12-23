"""The skeleton: the application starts on the fakes and replies as the contract says."""

import logging
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import texts
from app.auth.guards import require_user
from app.main import build_ports, create_app
from app.ports import ports
from app.settings import settings
from tests.contract.schemas import check_api


def test_the_health_check_replies_without_a_sign_in(client: TestClient) -> None:
    reply = client.get("/healthz")
    assert reply.status_code == 200
    # The store of this client is empty. With no list files the snapshot is stale.
    assert reply.json() == {"status": "degraded"}


def test_the_access_log_of_the_server_is_off() -> None:
    create_app()
    assert logging.getLogger("uvicorn.access").disabled


def test_every_reply_carries_the_safe_headers(client: TestClient) -> None:
    for path in ("/healthz", "/api/no-such-path", "/api/session"):
        reply = client.get(path)
        assert reply.headers["x-content-type-options"] == "nosniff", path
        assert reply.headers["referrer-policy"] == "no-referrer", path
        assert reply.headers["content-security-policy"] == settings.content_security_policy, path
        assert reply.headers["cache-control"] == "no-store", path
        assert len(reply.headers["x-request-id"]) == 32, path


def test_an_inline_script() -> None:
    """Scenario: An inline script: the policy lets the browser run none."""
    script = next(
        part for part in settings.content_security_policy.split(";") if "script-src" in part
    )
    assert "'unsafe-inline'" not in script
    assert "'unsafe-eval'" not in script


def test_an_unknown_path_replies_not_found(client: TestClient) -> None:
    for method, path in (("GET", "/api/no-such-path"), ("PATCH", "/healthz")):
        reply = client.request(method, path)
        assert reply.status_code == 404, path
        check_api("Error", reply.json())
        assert reply.json()["error"] == {
            "code": "not_found",
            "message": texts.ERROR_MESSAGES["not_found"],
        }


def test_a_request_that_is_not_valid_names_nothing_where_the_contract_has_no_422(
    client: TestClient,
) -> None:
    # `devLogin` has no 422 in the contract: without `as` the reply is as for an unknown path.
    reply = client.get("/dev/login")
    assert reply.status_code == 404
    assert reply.json()["error"]["code"] == "not_found"


def test_a_request_that_is_not_valid_replies_invalid_request(client: TestClient) -> None:
    reply = client.post("/api/session", json={"sign_in_name": "", "password": "x", "more": 1})
    assert reply.status_code == 422
    check_api("Error", reply.json())
    assert reply.json()["error"] == {
        "code": "invalid_request",
        "message": texts.ERROR_MESSAGES["invalid_request"],
    }


def test_a_body_that_is_too_large(client: TestClient) -> None:
    """Scenario: A body that is too large (docs/specs/03-accounts-and-sessions.md)."""
    json_body = {"content-type": "application/json"}
    reply = client.post("/api/turns", content=b"x" * (1024 * 1024), headers=json_body)
    assert reply.status_code == 413
    check_api("Error", reply.json())
    assert reply.json()["error"]["code"] == "invalid_request"

    # A body with no declared length is counted as it arrives.
    pieces = (b"x" * 40_000 for _ in range(2))
    assert client.post("/api/turns", content=pieces, headers=json_body).status_code == 413
    # A body under the limit reaches its route.
    small = client.post("/api/session", json={"sign_in_name": "", "password": "x", "more": 1})
    assert small.status_code == 422


def test_an_unexpected_fault(client: TestClient, log_lines: list[dict[str, Any]]) -> None:
    """Scenario: An unexpected fault (docs/specs/03-accounts-and-sessions.md)."""

    def fault() -> None:
        raise RuntimeError("private words of a fault")

    # The guard is replaced by code that raises an error that no code handles.
    application = client.app
    assert isinstance(application, FastAPI)
    application.dependency_overrides[require_user] = fault
    reply = client.get("/api/companies", params={"q": "private words of a question"})
    assert reply.status_code == 500
    check_api("Error", reply.json())
    assert reply.json()["error"] == {
        "code": "service_problem",
        "message": texts.ERROR_MESSAGES["service_problem"],
    }
    assert reply.headers["cache-control"] == "no-store"
    (error,) = [line for line in log_lines if line["event"] == "error"]
    assert error["request_id"] == reply.headers["x-request-id"]
    assert error["error"] == "RuntimeError"
    assert error["stack"][-1].startswith("tests/contract/test_application.py:")
    assert not any(place.startswith("/") for place in error["stack"])
    assert "private words" not in str(log_lines)


def test_the_request_line_holds_the_route_and_no_query(
    client: TestClient, log_lines: list[dict[str, Any]]
) -> None:
    reply = client.get("/api/reports/RPT000123", params={"q": "private words"})
    (line,) = [line for line in log_lines if line["event"] == "request"]
    assert line == {
        "level": "info",
        "event": "request",
        "request_id": reply.headers["x-request-id"],
        "method": "GET",
        "route": "/api/reports/{document_id}",
        "status": 401,
        "duration_ms": 0,
        "user_key": None,
    }


def test_the_adapters_are_chosen_in_one_place(
    log_lines: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario: The adapters are chosen in one place. The `start` line names them."""
    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "fake"})
    with TestClient(create_app()):
        assert ports().adapters == settings.adapters
    (line,) = [line for line in log_lines if line["event"] == "start"]
    assert set(line) == {"level", "event", "app", "loader", "prompts", "adapters"}
    assert line["adapters"] == {
        "files": "fake",
        "parser": "fake",
        "search": "fake",
        "models": "fake",
    }


def test_an_adapter_that_does_not_exist_stops_the_start(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "search": "no-such-adapter"})
    with pytest.raises(RuntimeError, match="no-such-adapter"):
        build_ports()


def test_the_application_serves_the_build_of_the_front_end(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><title>shell</title>")
    monkeypatch.setattr(settings, "web_dist", tmp_path)
    monkeypatch.setattr(settings, "adapters", {**settings.adapters, "files": "fake"})
    application: FastAPI = create_app()
    with TestClient(application) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "shell" in page.text
        assert page.headers["content-security-policy"] == settings.content_security_policy
        assert "cache-control" not in page.headers or page.headers["cache-control"] != "no-store"
        assert client.get("/healthz").status_code == 200
        missing = client.get("/no-such-file.js")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"
