"""The account tool and its admin events (docs/specs/03-accounts-and-sessions.md)."""

import asyncio
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from argon2 import PasswordHasher

from app.auth import accounts
from app.cli.accounts import main
from app.settings import settings
from tests.auth.conftest import Browser, Store
from tests.conftest import TestClock
from tests.contract.schemas import check

BY = ("--by", "Engineer A")


def _temporary_password(output: str) -> str:
    found = re.findall(r"^Temporary password, shown once: (\S+)$", output, re.M)
    assert len(found) == 1
    return str(found[0])


def test_an_account_is_created(store: Store, capsys: pytest.CaptureFixture[str]) -> None:
    command = ["create", "P05", *BY, "--role", "analyst", "--side", "buy", "--analyst-key", "an_01"]
    assert main(command) == 0
    password = _temporary_password(capsys.readouterr().out)
    account = store.account("p05")
    check("input", "account", account)
    assert len(password) == 20
    assert account["must_change_password"] is True
    assert (account["role"], account["side"], account["analyst_key"]) == ("analyst", "buy", "an_01")
    assert PasswordHasher().verify(account["password_hash"], password)
    assert not any(password.encode() in data for data in store.files.values())

    ((path, event),) = store.events()
    check("records", "admin_event", event)
    assert path == f"admin/2025/09/26/{event['event_id']}.json"
    assert (event["action"], event["user_key"]) == ("account_create", account["user_key"])
    after = {"role": "analyst", "side": "buy", "analyst_key": "an_01"}
    assert event["detail"] == {"before": None, "after": after}


def test_several_people_create_accounts_at_the_same_time(tmp_path: Path) -> None:
    """Scenario: Two people run the account tool at the same time."""
    names = [f"p{number}" for number in range(10, 18)]
    environment = {**os.environ, "AIA_STORE_ROOT": str(tmp_path)}
    options = ["--by", "Engineer A", "--role", "sales"]
    tools = [
        subprocess.Popen(
            [sys.executable, "-m", "app.cli.accounts", "create", name, *options],
            env=environment,
            stdout=subprocess.DEVNULL,
        )
        for name in names
    ]
    assert [tool.wait(60) for tool in tools] == [0] * len(names)
    held = json.loads((tmp_path / "facts" / accounts.ACCOUNTS_PATH).read_bytes())["accounts"]
    assert sorted(account["sign_in_name"] for account in held) == names
    events = [json.loads(file.read_bytes()) for file in tmp_path.glob("records/admin/**/*.json")]
    assert sorted(event["user_key"] for event in events) == sorted(a["user_key"] for a in held)


def test_a_change_of_another_process_stays(
    p01: Store, password_hash: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file changes between the read and the write: both changes hold, with one event."""
    plain_put = p01.put
    others = ["p08", "p09"]

    async def put(area: Any, path: str, data: bytes, **options: Any) -> Any:
        if path == accounts.ACCOUNTS_PATH and others:
            p01.add(others.pop(), password_hash)
        return await plain_put(area, path, data, **options)

    monkeypatch.setattr(p01, "put", put)
    assert main(["lock", "p01", *BY]) == 0
    assert p01.account("p01")["status"] == "locked"
    assert {row["sign_in_name"] for row in p01.accounts()} == {"p01", "p08", "p09"}
    assert len(p01.events()) == 1


def test_a_sign_in_name_is_taken(p01: Store) -> None:
    before = dict(p01.files)
    assert main(["create", "P01", *BY, "--role", "sales"]) == 1
    assert p01.files == before


@pytest.mark.parametrize(
    "values",
    [
        ("p05", "--role", "sales", "--side", "buy"),
        ("p05", "--role", "analyst"),
        ("p 5", "--role", "sales"),
    ],
)
def test_values_that_the_rules_refuse(store: Store, values: tuple[str, ...]) -> None:
    before = dict(store.files)
    assert main(["create", *values, *BY]) == 1
    assert store.files == before


@pytest.mark.parametrize(
    ("analysts", "reason"),
    [
        (b'{"analyst_key": "an_01", "name": "Analyst A"}\n', "no analyst with the key 'an_99'"),
        (None, "cannot be read (FileMissing)"),
        (b"{not json}\n", "is not valid"),
    ],
)
def test_an_analyst_key_that_the_list_lacks(
    p01: Store, capsys: pytest.CaptureFixture[str], analysts: bytes | None, reason: str
) -> None:
    if analysts is None:
        del p01.files["facts", "analysts.jsonl"]
    else:
        p01.files["facts", "analysts.jsonl"] = analysts
    before = dict(p01.files)
    values = [*BY, "--role", "analyst", "--side", "sell"]
    for command in (["create", "p05"], ["set-role", "p01"]):
        assert main([*command, *values, "--analyst-key", "an_99"]) == 1
        refused = capsys.readouterr().err
        assert refused.startswith("Nothing was changed. ") and reason in refused
        assert p01.files == before
    # Without a key the list is not needed.
    assert main(["create", "p05", *values]) == 0


def test_an_analyst_key_of_the_list_is_accepted(p01: Store) -> None:
    values = [*BY, "--role", "analyst", "--side", "sell", "--analyst-key", "an_01"]
    assert main(["create", "p05", *values]) == 0
    assert main(["set-role", "p05", *values]) == 0
    assert p01.account("p05")["analyst_key"] == "an_01"


def test_an_account_is_removed(
    p01: Store, browser: Browser, password: str, clock: TestClock
) -> None:
    assert browser.sign_in("p01", password).status_code == 200
    assert browser.get("/api/session").status_code == 200  # reads the accounts file
    assert main(["remove", "p01", *BY]) == 0
    assert p01.account("p01")["status"] == "removed"
    clock.advance(seconds=10)
    assert browser.get("/api/session").status_code == 401
    # A removed account stays removed.
    before = dict(p01.files)
    for command in ("unlock", "lock", "reset"):
        assert main([command, "p01", *BY]) == 1
    assert p01.files == before


@pytest.mark.parametrize("command", ["lock", "reset"])
def test_an_account_is_locked_or_reset(
    p01: Store,
    new_browser: Callable[[], Browser],
    password: str,
    command: str,
    clock: TestClock,
    capsys: pytest.CaptureFixture[str],
    log_lines: list[dict[str, Any]],
) -> None:
    """Scenario: An account is locked or reset."""
    browsers = [new_browser(), new_browser()]
    for browser in browsers:
        assert browser.sign_in("p01", password).status_code == 200
        assert browser.get("/api/session").status_code == 200  # reads the accounts file
    capsys.readouterr()
    assert main([command, "p01", *BY]) == 0
    clock.advance(seconds=10)
    assert [browser.get("/api/session").status_code for browser in browsers] == [401, 401]
    ended = [line for line in log_lines if line["event"] == "session_end"]
    assert [line["cause"] for line in ended] == ["lock", "lock"]
    account = p01.account("p01")
    if command == "lock":
        assert browsers[0].sign_in("p01", password).status_code == 401
        assert main(["unlock", "p01", *BY]) == 0
        assert browsers[0].sign_in("p01", password).status_code == 200
    else:
        assert account["must_change_password"] is True
        assert browsers[0].sign_in("p01", password).status_code == 401
        new = _temporary_password(capsys.readouterr().out)
        assert browsers[0].sign_in("p01", new).json()["must_change_password"] is True


def test_a_sign_in_after_a_reset_is_not_ended(
    p01: Store,
    new_browser: Callable[[], Browser],
    password: str,
    clock: TestClock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A row of the read before the reset would end the new session: no row is kept."""
    old, new = new_browser(), new_browser()
    assert old.sign_in("p01", password).status_code == 200
    assert old.get("/api/session").status_code == 200  # reads the accounts file
    capsys.readouterr()
    assert main(["reset", "p01", *BY]) == 0
    assert new.sign_in("p01", _temporary_password(capsys.readouterr().out)).status_code == 200
    assert new.get("/api/session").status_code == 200
    clock.advance(seconds=10)
    assert [each.get("/api/session").status_code for each in (old, new)] == [401, 200]


def test_an_account_may_save_notes(p01: Store) -> None:
    """Scenario: An administrator lets an account save."""
    before = p01.account("p01")
    assert main(["set-notes", "p01", *BY, "own"]) == 0
    assert p01.account("p01") == {**before, "notes": "own"}
    ((_, event),) = p01.events()
    check("records", "admin_event", event)
    assert event["action"] == "account_set_notes"
    assert event["detail"] == {"before": before.get("notes", "samples"), "after": "own"}


def test_a_person_changes_role(
    p01: Store, browser: Browser, password: str, clock: TestClock
) -> None:
    before = p01.account("p01")
    assert browser.sign_in("p01", password).status_code == 200
    assert browser.get("/api/session").status_code == 200  # reads the accounts file
    assert main(["set-role", "p01", *BY, "--role", "sales"]) == 0
    changed = {"role": "sales", "side": "none", "analyst_key": None}
    after = p01.account("p01")
    assert after["user_key"] == before["user_key"]
    assert {name: after[name] for name in changed} == changed
    clock.advance(seconds=10)
    assert browser.get("/api/session").status_code == 401


def test_a_role_is_changed(p01: Store, log_lines: list[dict[str, Any]]) -> None:
    assert main(["set-role", "p01", *BY, "--role", "sales"]) == 0
    ((_, event),) = p01.events()
    check("records", "admin_event", event)
    assert (event["action"], event["by"]) == ("account_set_role", "Engineer A")
    assert event["detail"] == {
        "before": {"role": "analyst", "side": "sell", "analyst_key": "an_01"},
        "after": {"role": "sales", "side": "none", "analyst_key": None},
    }
    (line,) = [line for line in log_lines if line["event"] == "admin"]
    assert (line["event_id"], line["action"]) == (event["event_id"], "account_set_role")
    assert "Engineer A" not in str(log_lines)


def test_the_name_is_left_out(p01: Store) -> None:
    before = dict(p01.files)
    with pytest.raises(SystemExit) as stopped:
        main(["lock", "p01"])
    assert stopped.value.code != 0
    assert main(["lock", "p01", "--by", " "]) == 1
    assert p01.files == before


def test_a_reset(p01: Store, capsys: pytest.CaptureFixture[str]) -> None:
    """Scenario: A reset."""
    assert main(["reset", "p01", *BY]) == 0
    password = _temporary_password(capsys.readouterr().out)
    ((_, event),) = p01.events()
    check("records", "admin_event", event)
    assert (event["action"], event["detail"]) == ("account_reset", {})
    assert password not in str(event) and "argon2" not in str(event)


def test_no_change_without_its_event(p01: Store) -> None:
    p01.fail = "records"
    before = dict(p01.files)
    for command in ("lock", "remove", "reset"):
        assert main([command, "p01", *BY]) == 1
    assert main(["create", "p05", *BY, "--role", "sales"]) == 1
    assert p01.files == before


def test_list_shows_no_hash_and_writes_nothing(
    p01: Store, capsys: pytest.CaptureFixture[str]
) -> None:
    before = dict(p01.files)
    assert main(["list"]) == 0
    output = capsys.readouterr().out
    assert "sign_in_name=p01" in output and "argon2" not in output
    assert p01.files == before


# --- The tokens of agents ---------------------------------------------------------------


def _agent_token(output: str) -> str:
    found = re.findall(r"^Agent token, shown once, ends \S+: (\S+)$", output, re.M)
    assert len(found) == 1
    return str(found[0])


def _person(token: str) -> str | None:
    account = asyncio.run(accounts.by_agent_token(token))
    return account.sign_in_name if account else None


def test_an_agent_token_is_created(p01: Store, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["agent-token", "P01", *BY]) == 0
    token = _agent_token(capsys.readouterr().out)
    assert _person(token) == "p01"
    (row,) = json.loads(p01.files["facts", accounts.AGENT_TOKENS_PATH])["tokens"]
    check("input", "agent_token", row)
    ((_, event),) = p01.events()
    check("records", "admin_event", event)
    assert event["action"] == "agent_token_create"
    assert not any(token.encode() in data for data in p01.files.values())


def test_an_agent_token_ends(
    p01: Store, capsys: pytest.CaptureFixture[str], clock: TestClock
) -> None:
    assert main(["agent-token", "p01", *BY]) == 0
    token = _agent_token(capsys.readouterr().out)
    clock.advance(days=settings.agent_token_days, seconds=-1)
    assert _person(token) == "p01"
    clock.advance(seconds=1)
    assert _person(token) is None


@pytest.mark.parametrize("command", ["agent-token-revoke", "reset", "lock", "remove"])
def test_a_change_that_ends_an_agent_token(
    p01: Store, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    assert main(["agent-token", "p01", *BY]) == 0
    token = _agent_token(capsys.readouterr().out)
    assert main([command, "p01", *BY]) == 0
    assert _person(token) is None


def test_no_agent_token_for_an_account_that_is_not_active(p01: Store) -> None:
    assert main(["lock", "p01", *BY]) == 0
    before = dict(p01.files)
    assert main(["agent-token", "p01", *BY]) == 1
    assert main(["agent-token", "nobody", *BY]) == 1
    assert p01.files == before
