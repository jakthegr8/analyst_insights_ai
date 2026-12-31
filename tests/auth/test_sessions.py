"""Sign-in, sessions and guards (docs/specs/03-accounts-and-sessions.md)."""

import asyncio
import re
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest
from argon2 import PasswordHasher
from fastapi import Response
from fastapi.routing import iter_route_contexts

from app import texts
from app.auth import accounts, sessions
from app.auth.guards import _round_s, _watch, start_session
from app.main import create_app
from app.models.api import ReportList
from app.models.input import Account
from app.policy.snapshot import SnapshotStale
from app.settings import settings
from tests.auth.conftest import Browser, Store
from tests.conftest import TestClock
from tests.contract.schemas import check_api

WRONG = "not the password"


def _code(reply: Any) -> tuple[int, str]:
    check_api("Error", reply.json())
    return reply.status_code, reply.json()["error"]["code"]


# --- Sign-in ----------------------------------------------------------------


def test_a_correct_sign_in(
    p01: Store, browser: Browser, password: str, log_lines: list[dict[str, Any]]
) -> None:
    browser.sign_in("p01", WRONG)
    reply = browser.sign_in("P01", password)
    assert reply.status_code == 200
    state = reply.json()
    check_api("SessionState", state)
    account = p01.account("p01")
    assert state == {
        "user": {
            "user_key": account["user_key"],
            "display_name": "Analyst A",
            "role": "analyst",
            "side": "sell",
            "analyst_key": "an_01",
            "notes": "off",
        },
        "must_change_password": False,
        "expires_at": "2025-09-26T17:00:00Z",
        "report_count": 0,
        "speech": False,
    }
    session, xsrf = reply.headers.get_list("set-cookie")
    assert re.fullmatch(
        r"aia_session=[\w-]{43}; HttpOnly; Path=/; SameSite=strict; Secure", session
    )
    assert re.fullmatch(r"XSRF-TOKEN=[\w-]{43}; Path=/; SameSite=strict; Secure", xsrf)
    assert (account["failed_sign_ins"], account["last_sign_in_at"]) == (0, "2025-09-26T09:00:00Z")
    assert browser.get("/api/session").json() == state
    token = browser.cookies["aia_session"]
    assert token not in str(sessions._sessions)

    tries = [line for line in log_lines if line["event"] == "sign_in"]
    assert [line["result"] for line in tries] == ["sign_in_failed", "ok"]
    assert {line["user_key"] for line in tries} == {account["user_key"]}
    requests = [line for line in log_lines if line["event"] == "request"]
    assert requests[-1]["user_key"] == account["user_key"]


def test_the_report_count_is_that_of_the_role(
    p01: Store, browser: Browser, password: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def report_list(snapshot: Any, role: str, **_: Any) -> ReportList:
        return ReportList(total={"analyst": 9}[role], page=1, page_size=1, items=[])

    def stale() -> None:
        raise SnapshotStale

    monkeypatch.setattr("app.api.session.current_snapshot", lambda: None)
    monkeypatch.setattr("app.facts.lookups.report_list", report_list)
    assert browser.sign_in("p01", password).json()["report_count"] == 9
    monkeypatch.setattr("app.api.session.current_snapshot", stale)
    assert browser.get("/api/session").json()["report_count"] == 0


def test_a_password_hash_never_leaves_the_module(
    p01: Store, browser: Browser, password: str, log_lines: list[dict[str, Any]]
) -> None:
    replies = [
        browser.sign_in("p01", WRONG),
        browser.sign_in("p01", password),
        browser.get("/api/session"),
    ]
    shown = "".join(reply.text + str(reply.headers) for reply in replies) + str(log_lines)
    assert "password_hash" not in shown and "argon2" not in shown and password not in shown


def test_the_parameters_of_an_old_hash_are_outdated(
    store: Store, browser: Browser, password: str
) -> None:
    old = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(password)
    store.add("p01", old)
    assert browser.sign_in("p01", password).status_code == 200
    new = store.account("p01")["password_hash"]
    assert new != old
    assert PasswordHasher().verify(new, password)
    assert not PasswordHasher().check_needs_rehash(new)
    assert browser.get("/api/session").status_code == 200


def test_the_fifth_failure_locks_the_account(
    p01: Store,
    browser: Browser,
    password: str,
    clock: TestClock,
    log_lines: list[dict[str, Any]],
) -> None:
    for _ in range(5):
        assert _code(browser.sign_in("p01", WRONG)) == (401, "sign_in_failed")
    assert p01.account("p01")["locked_until"] == "2025-09-26T09:15:00Z"
    clock.advance(minutes=14, seconds=59)
    assert _code(browser.sign_in("p01", password)) == (401, "sign_in_failed")
    results = [line["result"] for line in log_lines if line["event"] == "sign_in"]
    assert results == ["sign_in_failed"] * 4 + ["locked"] * 2
    clock.advance(seconds=1)
    # A new count starts after the lock: one failure does not lock again.
    assert browser.sign_in("p01", WRONG).status_code == 401
    assert browser.sign_in("p01", password).status_code == 200
    assert p01.account("p01")["locked_until"] is None


def test_an_unknown_name(
    p01: Store,
    browser: Browser,
    password: str,
    password_hash: str,
    monkeypatch: pytest.MonkeyPatch,
    log_lines: list[dict[str, Any]],
) -> None:
    p01.add("p02", password_hash, status="removed")
    p01.add("p03", password_hash, status="locked")
    verified = []
    matches = accounts._matches

    def counted(stored: str, tried: str) -> bool:
        verified.append(stored)
        return matches(stored, tried)

    monkeypatch.setattr(accounts, "_matches", counted)
    wrong = browser.sign_in("p01", WRONG)
    for name, tried in (("nobody", WRONG), ("p02", password), ("p03", password)):
        reply = browser.sign_in(name, tried)
        assert (reply.status_code, reply.json()) == (401, wrong.json()), name
        assert "set-cookie" not in reply.headers
    assert len(verified) == 4
    line = [line for line in log_lines if line["event"] == "sign_in"][1]
    assert line == {"level": "info", "event": "sign_in", "result": "sign_in_failed"}
    assert "nobody" not in str(log_lines)


def test_the_eleventh_try_in_a_minute(
    p01: Store, browser: Browser, password: str, clock: TestClock
) -> None:
    for _ in range(10):
        assert browser.sign_in("nobody", WRONG).status_code == 401
    clock.advance(seconds=20)
    reply = browser.sign_in("p01", WRONG)
    assert _code(reply) == (429, "rate_limited")
    assert reply.headers["retry-after"] == "40"
    assert p01.account("p01")["failed_sign_ins"] == 0
    clock.advance(seconds=40)
    assert browser.sign_in("p01", password).status_code == 200


async def test_many_sign_ins_at_once(
    p01: Store, password: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    running, most = 0, 0
    guard = threading.Lock()
    matches = accounts._matches

    def counted(stored: str, tried: str) -> bool:
        nonlocal running, most
        with guard:
            running += 1
            most = max(most, running)
        time.sleep(0.02)
        try:
            return matches(stored, tried)
        finally:
            with guard:
                running -= 1

    monkeypatch.setattr(accounts, "_matches", counted)
    account = await accounts.by_name("p01")
    replies = await asyncio.gather(
        *(accounts.check_password(account, password, signs_in=True) for _ in range(10))
    )
    assert [result for result, _ in replies] == ["ok"] * 10
    assert most == settings.password_checks_at_once == 2


async def test_wrong_tries_of_one_moment_all_count(p01: Store, password: str) -> None:
    account = await accounts.by_name("p01")
    tries = [WRONG] * 8 + [password]
    replies = await asyncio.gather(
        *(accounts.check_password(account, tried, signs_in=True) for tried in tries)
    )
    assert p01.account("p01")["failed_sign_ins"] == 5
    assert replies[-1][0] == "locked"


# --- The password change ------------------------------------------------------


def _change(browser: Browser, current: str, new: str) -> Any:
    return browser.post(
        "/api/session/password",
        json={"current_password": current, "new_password": new},
        headers=browser.send_xsrf(),
    )


def test_first_sign_in(store: Store, browser: Browser, password: str, password_hash: str) -> None:
    store.add("p05", password_hash, must_change_password=True)
    assert browser.sign_in("p05", password).json()["must_change_password"] is True
    question = browser.post(
        "/api/turns", json={"origin": "ask", "question": "x"}, headers=browser.send_xsrf()
    )
    assert _code(question) == (403, "password_change_required")
    assert _code(browser.get("/api/coverage")) == (403, "password_change_required")
    assert browser.get("/api/session").status_code == 200


def test_the_password_is_changed(
    store: Store,
    new_browser: Callable[[], Browser],
    password: str,
    password_hash: str,
    clock: TestClock,
) -> None:
    store.add("p05", password_hash, must_change_password=True)
    browser, other = new_browser(), new_browser()
    for each in (browser, other):
        assert each.sign_in("p05", password).status_code == 200
    new = password[::-1] + "x"
    assert _change(browser, password, new).status_code == 204
    assert browser.get("/api/session").json()["must_change_password"] is False
    assert other.get("/api/session").status_code == 401
    assert other.sign_in("p05", password).status_code == 401
    assert other.sign_in("p05", new).status_code == 200
    # The next read of the accounts file ends neither session: both hold the new hash.
    reads = store.account_reads
    clock.advance(seconds=10)
    assert [each.get("/api/session").status_code for each in (browser, other)] == [200, 200]
    assert store.account_reads == reads + 1


def test_a_weak_new_password(p01: Store, browser: Browser, password: str) -> None:
    assert browser.sign_in("p01", password).status_code == 200
    before = dict(p01.files)
    for new in ("x" * 11, password, "x" * 257):
        assert _code(_change(browser, password, new)) == (422, "invalid_request")
    assert p01.files == before


def test_the_current_password_cannot_be_guessed(
    p01: Store, browser: Browser, password: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert browser.sign_in("p01", password).status_code == 200
    before = p01.account("p01")["password_hash"]
    for _ in range(5):
        assert _code(_change(browser, WRONG, "x" * 12)) == (422, "invalid_request")
    # Locked now: the right password changes nothing, and nothing is hashed or verified.
    hashed: list[str] = []
    monkeypatch.setattr(accounts, "_matches", lambda stored, tried: hashed.append(tried))
    monkeypatch.setattr(accounts, "hash_password", hashed.append)
    assert _code(_change(browser, password, "x" * 12)) == (422, "invalid_request")
    assert not hashed
    assert p01.account("p01")["password_hash"] == before


# --- The life of a session ------------------------------------------------------


def test_a_session_ends_after_8_hours(
    p01: Store,
    browser: Browser,
    password: str,
    clock: TestClock,
    log_lines: list[dict[str, Any]],
) -> None:
    browser.sign_in("p01", password)
    for _ in range(23):
        clock.advance(minutes=20)
        assert browser.get("/api/session").status_code == 200
    clock.advance(minutes=20)
    assert _code(browser.get("/api/session")) == (401, "not_signed_in")
    (line,) = [line for line in log_lines if line["event"] == "session_end"]
    assert (line["cause"], line["user_key"]) == ("time", p01.account("p01")["user_key"])


def test_a_session_ends_after_30_minutes_without_a_request(
    p01: Store, browser: Browser, password: str, clock: TestClock
) -> None:
    browser.sign_in("p01", password)
    clock.advance(minutes=29, seconds=59)
    assert browser.get("/api/session").status_code == 200
    clock.advance(minutes=30)
    assert _code(browser.get("/api/session")) == (401, "not_signed_in")


def test_a_test_of_a_period(p01: Store, browser: Browser, password: str, clock: TestClock) -> None:
    """Scenario: A test of a period (docs/specs/02-interfaces-and-fakes.md)."""
    started = time.perf_counter()
    browser.sign_in("p01", password)
    assert browser.get("/api/session").status_code == 200
    clock.advance(hours=8)
    assert _code(browser.get("/api/session")) == (401, "not_signed_in")
    assert time.perf_counter() - started < 1  # the clock moved: nobody waited


def test_sign_out(p01: Store, browser: Browser, password: str) -> None:
    browser.sign_in("p01", password)
    old = dict(browser.cookies)
    reply = browser.delete("/api/session", headers=browser.send_xsrf())
    assert reply.status_code == 204
    session, xsrf = reply.headers.get_list("set-cookie")
    assert session.startswith('aia_session="";') and "Max-Age=0" in session
    assert "aia_session" not in browser.cookies
    assert xsrf.startswith("XSRF-TOKEN=") and browser.cookies["XSRF-TOKEN"] != old["XSRF-TOKEN"]
    browser.cookies.set("aia_session", old["aia_session"], domain="testserver.local")
    assert browser.get("/api/session").status_code == 401


def test_a_restart(p01: Store, password: str, log_lines: list[dict[str, Any]]) -> None:
    with Browser(create_app(), "https://testserver") as browser:
        browser.sign_in("p01", password)
        cookies = dict(browser.cookies)
    with Browser(create_app(), "https://testserver", cookies=cookies) as browser:
        assert browser.get("/api/session").status_code == 401
    (line,) = [line for line in log_lines if line["event"] == "session_end"]
    assert line["cause"] == "restart"


def test_a_session_ends_with_no_request(
    p01: Store,
    monkeypatch: pytest.MonkeyPatch,
    password: str,
    clock: TestClock,
    log_lines: list[dict[str, Any]],
) -> None:
    """The check in the background ends a session whose time is over."""
    monkeypatch.setattr(settings, "snapshot_check_every_s", 0)
    with Browser(create_app(), "https://testserver") as browser:
        browser.sign_in("p01", password)
        clock.advance(minutes=30)
        for _ in range(200):
            if any(line["event"] == "session_end" for line in log_lines):
                break
            time.sleep(0.01)
        assert not sessions._sessions


# --- The reads of the accounts file ------------------------------------------------


def test_many_requests_at_one_moment(p01: Store, browser: Browser, password: str) -> None:
    browser.sign_in("p01", password)
    reads = p01.account_reads
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads + 1  # no sweep has read the file before
    for _ in range(20):
        assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads + 1


def test_a_request_after_a_sign_in(p01: Store, browser: Browser, password: str) -> None:
    """A sweep that read while the sign-in ran did not hold the new session."""
    browser.sign_in("p01", password)
    assert browser.get("/api/session").status_code == 200
    reads = p01.account_reads
    browser.sign_in("p01", password)
    after_sign_in = p01.account_reads  # the sign-in reads the account itself
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == after_sign_in + 1 > reads
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == after_sign_in + 1


def test_a_long_check_period(
    p01: Store,
    browser: Browser,
    password: str,
    clock: TestClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The 10 seconds of the account rules do not grow with the check period of the snapshot."""
    monkeypatch.setattr(settings, "snapshot_check_every_s", 60)
    assert _round_s() == 5
    browser.sign_in("p01", password)
    assert browser.get("/api/session").status_code == 200
    reads = p01.account_reads
    clock.advance(seconds=7.4)
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads
    clock.advance(seconds=0.1)
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads + 1


def test_a_clock_that_went_back(
    p01: Store, browser: Browser, password: str, clock: TestClock
) -> None:
    """The last read is then of a later moment, and says nothing: the request reads again."""
    browser.sign_in("p01", password)
    assert browser.get("/api/session").status_code == 200
    reads = p01.account_reads
    clock.advance(seconds=-1)
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads + 1


def test_the_accounts_file_cannot_be_read(
    p01: Store,
    browser: Browser,
    password: str,
    clock: TestClock,
    log_lines: list[dict[str, Any]],
) -> None:
    """No request is answered on a read that is too old, and a failed read does not count."""
    browser.sign_in("p01", password)
    assert browser.get("/api/session").status_code == 200
    p01.down = True
    reads = p01.account_reads
    clock.advance(seconds=7.4)
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads
    clock.advance(seconds=0.1)
    for tries in (1, 2):
        assert _code(browser.get("/api/session")) == (500, "service_problem")
        assert p01.account_reads == reads + tries
    assert [line["error"] for line in log_lines if line["event"] == "error"] == ["Unavailable"] * 2
    p01.down = False
    assert browser.get("/api/session").status_code == 200
    assert not [line for line in log_lines if line["event"] == "session_end"]
    # The time limits need no read: they end the session also while the file cannot be read.
    p01.down = True
    clock.advance(minutes=30)
    assert _code(browser.get("/api/session")) == (401, "not_signed_in")
    assert [line["cause"] for line in log_lines if line["event"] == "session_end"] == ["time"]


def test_the_time_limits_hold_while_the_file_cannot_be_read(
    p01: Store,
    new_browser: Callable[[], Browser],
    password: str,
    password_hash: str,
    clock: TestClock,
    log_lines: list[dict[str, Any]],
) -> None:
    """A session over its time gets 401, and another session of that moment needs the read."""
    p01.add("p02", password_hash)
    idle, active = new_browser(), new_browser()
    assert idle.sign_in("p01", password).status_code == 200
    clock.advance(minutes=29)
    assert active.sign_in("p02", password).status_code == 200
    clock.advance(minutes=1)
    p01.down = True
    assert _code(idle.get("/api/session")) == (401, "not_signed_in")
    assert _code(active.get("/api/session")) == (500, "service_problem")
    assert [line["cause"] for line in log_lines if line["event"] == "session_end"] == ["time"]


def test_the_time_of_a_read_is_the_moment_before_it(
    p01: Store,
    browser: Browser,
    password: str,
    clock: TestClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A change that a slow read missed is then never older than the time that is kept."""
    read = accounts.read

    async def slow() -> list[Account]:
        rows = await read()
        clock.advance(seconds=5)
        return rows

    browser.sign_in("p01", password)
    monkeypatch.setattr(accounts, "read", slow)
    assert browser.get("/api/session").status_code == 200  # reads for 5 seconds
    monkeypatch.setattr(accounts, "read", read)
    reads = p01.account_reads
    clock.advance(seconds=2.4)
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads
    clock.advance(seconds=0.1)  # 7.5 seconds after the read began, 2.5 after it ended
    assert browser.get("/api/session").status_code == 200
    assert p01.account_reads == reads + 1


async def test_the_time_limits_need_no_read(
    p01: Store, clock: TestClock, log_lines: list[dict[str, Any]]
) -> None:
    account = Account.model_validate(p01.account("p01"))
    await start_session(Response(), account, must_change_password=False)
    await sessions.sweep()
    assert (len(sessions._sessions), p01.account_reads) == (1, 1)
    p01.down = True
    clock.advance(minutes=30)
    await sessions.sweep(max_age_s=24 * 60 * 60)
    assert (len(sessions._sessions), p01.account_reads) == (0, 1)
    assert [line["cause"] for line in log_lines if line["event"] == "session_end"] == ["time"]


async def test_the_watcher_reads_on_each_round(p01: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also when no time passes between two rounds: the watcher accepts no earlier read."""
    account = Account.model_validate(p01.account("p01"))
    await start_session(Response(), account, must_change_password=False)
    reads: list[int] = []
    done = asyncio.Event()
    sweep, sleep = sessions.sweep, asyncio.sleep

    async def counted(max_age_s: float = 0) -> None:
        await sweep(max_age_s)
        reads.append(p01.account_reads)
        if len(reads) == 3:
            done.set()

    monkeypatch.setattr(sessions, "sweep", counted)
    # The check period keeps its value, and no round waits for it.
    monkeypatch.setattr(asyncio, "sleep", lambda delay: sleep(0))
    watcher = asyncio.create_task(_watch())
    try:
        await asyncio.wait_for(done.wait(), timeout=5)
    finally:
        watcher.cancel()
        await asyncio.wait([watcher])
    assert reads[:3] == [1, 2, 3]


# --- The XSRF token ---------------------------------------------------------------


def test_a_request_without_the_header(p01: Store, browser: Browser, password: str) -> None:
    browser.sign_in("p01", password)
    reply = browser.post("/api/turns", json={"origin": "ask", "question": "x"})
    assert _code(reply) == (403, "xsrf_failed")


def test_a_sign_in_without_the_header(
    p01: Store, browser: Browser, password: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(accounts, "check_password", None)  # a call of it would raise
    body = {"sign_in_name": "p01", "password": password}
    assert _code(browser.post("/api/session", json=body)) == (403, "xsrf_failed")
    first = browser.get("/api/session")
    assert _code(first) == (401, "not_signed_in")
    assert first.headers["set-cookie"].startswith("XSRF-TOKEN=")
    for headers in ({}, {"X-XSRF-TOKEN": ""}, {"X-XSRF-TOKEN": "x"}):
        assert _code(browser.post("/api/session", json=body, headers=headers)) == (
            403,
            "xsrf_failed",
        )


def test_the_token_changes_at_sign_in(p01: Store, browser: Browser, password: str) -> None:
    browser.get("/api/session")
    old = browser.cookies["XSRF-TOKEN"]
    browser.sign_in("p01", password)
    new = browser.cookies["XSRF-TOKEN"]
    assert new != old
    assert _code(browser.delete("/api/session", headers={"X-XSRF-TOKEN": old})) == (
        403,
        "xsrf_failed",
    )
    # Also when the cookie holds the old value: the session stores the new one.
    browser.cookies.delete("XSRF-TOKEN")
    browser.cookies.set("XSRF-TOKEN", old, domain="testserver.local", path="/")
    assert _code(browser.delete("/api/session", headers={"X-XSRF-TOKEN": old})) == (
        403,
        "xsrf_failed",
    )
    assert browser.get("/api/session").cookies["XSRF-TOKEN"] == new


# --- Every route --------------------------------------------------------------------

EXCEPTIONS = {("GET", "/healthz"), ("POST", "/api/session"), ("GET", "/dev/login")}


def test_every_route_is_guarded(store: Store, browser: Browser) -> None:
    walked = set()
    for route in iter_route_contexts(create_app().routes):
        if route.path in (None, "", "/"):  # the static files of the front end
            continue
        for method in route.methods or ():
            walked.add((method, route.path))
            if (method, route.path) in EXCEPTIONS:
                continue
            path = re.sub(r"\{\w*turn_id\}|\{conversation_id\}", "0" * 36, route.path or "")
            path = re.sub(r"\{\w+\}", "RPT000123", path)
            for cookies in ({}, {"Cookie": "aia_session=unknown"}):
                reply = browser.request(method, path, headers=cookies)
                assert reply.status_code == 401, (method, path)
                assert reply.json()["error"]["message"] == texts.ERROR_MESSAGES["not_signed_in"]
    assert EXCEPTIONS < walked and len(walked) > 15


def test_a_report_file_without_a_session(store: Store, browser: Browser) -> None:
    store.files["raw", "reports/RPT000123.pdf"] = b"%PDF-bytes"
    reply = browser.get("/api/reports/RPT000123/file")
    assert _code(reply) == (401, "not_signed_in")
    assert b"%PDF" not in reply.content
