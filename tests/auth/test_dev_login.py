"""The development sign-in route (docs/specs/03-accounts-and-sessions.md)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from app.api.dev_login import HOSTING_VARIABLES
from app.auth.accounts import ACCOUNTS_PATH
from app.cli.accounts import main
from app.main import create_app
from tests.auth.conftest import Browser, Store

ASK = "/dev/login?as=p01&next=/%23/ask"
LAPTOP = ("127.0.0.1", 50000)


@pytest.fixture(autouse=True)
def _no_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in HOSTING_VARIABLES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def application(p01: Store) -> FastAPI:
    return create_app()


def _open(
    application: FastAPI,
    path: str = ASK,
    base: str = "https://localhost:8000",
    client: tuple[str, int] = LAPTOP,
    headers: dict[str, str] | None = None,
) -> tuple[Any, Browser]:
    browser = Browser(application, base, client=client, follow_redirects=False)
    return browser.get(path, headers=headers), browser


def _refused(reply: Any) -> bool:
    return (reply.status_code, reply.json()["error"]["code"], "set-cookie" in reply.headers) == (
        404,
        "not_found",
        False,
    )


def test_qa_signs_in_on_a_laptop(
    application: FastAPI, store: Store, log_lines: list[dict[str, Any]]
) -> None:
    reply, browser = _open(application)
    assert (reply.status_code, reply.headers["location"]) == (303, "/#/ask")
    assert browser.get("/api/session").json()["user"]["display_name"] == "Analyst A"
    assert browser.delete("/api/session", headers=browser.send_xsrf()).status_code == 204
    assert [line["result"] for line in log_lines if line["event"] == "sign_in"] == ["ok"]
    # The browser keeps a `#` that is not written as `%23`.
    assert _open(application, "/dev/login?as=p01&next=/#/ask")[0].headers["location"] == "/"


def test_the_password_change_rule_does_not_hold_the_session(
    application: FastAPI, store: Store, password_hash: str
) -> None:
    store.add("p05", password_hash, must_change_password=True)
    _, browser = _open(application, "/dev/login?as=p05")
    assert browser.get("/api/session").json()["must_change_password"] is False


@pytest.mark.parametrize("base", ["https://127.0.0.1", "https://[::1]:8000", "https://localhost"])
def test_each_local_host_name_passes(application: FastAPI, base: str) -> None:
    assert _open(application, base=base)[0].status_code == 303
    assert _open(application, base=base, client=("::1", 1))[0].status_code == 303


# Scenario: Each gate is tested alone. One test for each of the six conditions.


@pytest.mark.parametrize("peer", ["10.0.0.5", "testclient", "0.0.0.0"])
def test_gate_1_the_peer_is_not_loopback(application: FastAPI, peer: str) -> None:
    reply, browser = _open(application, client=(peer, 50000))
    assert _refused(reply)
    assert reply.json() == browser.get("/no-such-path").json()


@pytest.mark.parametrize("host", ["app.invalid", "localhost.invalid", "localhost:80@x", "", "::1"])
def test_gate_2_the_host_is_another_one(application: FastAPI, host: str) -> None:
    assert _refused(_open(application, headers={"Host": host})[0])


@pytest.mark.parametrize(
    "name", ["Forwarded", "X-Forwarded-Proto", "x-forwarded-anything", "Via", "X-Real-IP"]
)
def test_gate_3_a_header_of_a_proxy(application: FastAPI, name: str) -> None:
    assert _refused(_open(application, headers={name: "x"})[0])


@pytest.mark.parametrize("name", HOSTING_VARIABLES)
def test_gate_4_a_hosting_platform(
    application: FastAPI, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    monkeypatch.setenv(name, "")
    assert _refused(_open(application)[0])


@pytest.mark.parametrize(
    "target", ["//x.invalid", "%2F%2Fx.invalid", "/%5Cx.invalid", "https://x.invalid", "ask", ""]
)
def test_gate_5_next_leaves_the_application(application: FastAPI, target: str) -> None:
    assert _refused(_open(application, f"/dev/login?as=p01&next={target}")[0])


def test_a_control_character_in_next_stays_encoded(application: FastAPI) -> None:
    reply, _ = _open(application, "/dev/login?as=p01&next=/%09/x.invalid")
    assert reply.headers["location"] == "/%09/x.invalid"


@pytest.mark.parametrize("status", [None, "locked", "removed"])
def test_gate_6_the_account_is_not_active(
    application: FastAPI, store: Store, password_hash: str, status: str | None
) -> None:
    if status:
        store.add("p05", password_hash, status=status)
    assert _refused(_open(application, "/dev/login?as=p05")[0])


def test_an_account_of_the_tool_is_refused(application: FastAPI, store: Store) -> None:
    """A proxy that adds no header passes every other gate: only sample accounts sign in."""
    assert main(["create", "p05", "--by", "Engineer A", "--role", "sales"]) == 0
    reply, browser = _open(application, "/dev/login?as=p05")
    assert _refused(reply)
    assert reply.json() == browser.get("/no-such-path").json()
    assert _open(application)[0].status_code == 303


def test_the_sample_accounts_sign_in(
    application: FastAPI, store: Store, fixtures_dir: Path
) -> None:
    sample = fixtures_dir / "store" / "facts" / ACCOUNTS_PATH
    store.files["facts", ACCOUNTS_PATH] = sample.read_bytes()
    for name in ("p01", "p02", "p03", "p04"):
        assert _open(application, f"/dev/login?as={name}")[0].status_code == 303, name


def test_the_route_behind_a_proxy(application: FastAPI) -> None:
    assert _refused(_open(application, headers={"X-Forwarded-For": "127.0.0.1"})[0])
