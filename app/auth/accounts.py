"""Accounts, passwords and the tokens of agents: the only writer of `facts/identity/`.

Rules: docs/specs/03-accounts-and-sessions.md. The sign-in, the password change
and the account tool (`app/cli/accounts.py`) all call this module.
"""

import asyncio
import hashlib
import json
import random
import secrets
import string
import uuid
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any, Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import ValidationError

from app import clock
from app.log import log
from app.models.base import Role, Side
from app.models.input import Account, AccountsFile, AgentToken, AgentTokensFile
from app.models.records import AdminEvent
from app.policy.lists import LIST_FILES, read_list
from app.ports import ports
from app.settings import settings
from contracts.ports import FileChanged, FileExists, FileMissing, PortError, Unavailable

ACCOUNTS_PATH = "identity/accounts.json"  # in the area `facts`
AGENT_TOKENS_PATH = "identity/agent_tokens.json"  # in the area `facts`
TEMPORARY_PASSWORD_CHARS = 20

CheckResult = Literal["ok", "sign_in_failed", "locked"]
AccountAction = Literal[
    "account_create",
    "account_lock",
    "account_unlock",
    "account_remove",
    "account_reset",
    "account_set_role",
    "agent_token_create",
    "agent_token_revoke",
    "account_set_notes",
]

_hasher = PasswordHasher()
# Each hash takes about 64 MiB: the size of the pool is the limit, and a further one waits.
_pool = ThreadPoolExecutor(settings.password_checks_at_once, thread_name_prefix="password")
# An unknown name is verified against this hash, so that it costs the same work.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe())
# Between the tasks of this process. `_update` also holds against other processes: the account
# tool and the application write the same files.
_WRITE_TRIES = 50
_write_lock = asyncio.Lock()


class AccountError(Exception):
    """A change that the rules do not allow: nothing was changed."""


# --- The file -------------------------------------------------------------


async def read() -> list[Account]:
    try:
        content = await ports().files.get("facts", ACCOUNTS_PATH)
    except FileMissing:
        return []
    return AccountsFile.model_validate_json(content).accounts


async def _update[Row, Result](
    path: str,
    read_rows: Callable[[], Awaitable[list[Row]]],
    to_file: Callable[[list[Row]], AccountsFile | AgentTokensFile],
    change: Callable[[list[Row]], Awaitable[tuple[list[Row] | None, Result]]],
) -> Result:
    """Read the rows, change them and write them, with no other write in between.

    `change` gives the new rows, or None to write nothing, and the result. It runs again on the
    new rows when another process wrote the file meanwhile.
    """
    files = ports().files
    async with _write_lock:
        for _ in range(_WRITE_TRIES):
            # Before the read: rows that are newer than this tag only cost one more try.
            info = await files.stat("facts", path)
            rows, result = await change(await read_rows())
            if rows is None:
                return result
            content = json.dumps(to_file(rows).as_json(), indent=2).encode()
            try:
                await files.put(
                    "facts",
                    path,
                    content,
                    overwrite=info is not None,
                    if_match=info.etag if info else None,
                )
                return result
            except (FileChanged, FileExists):
                # A store that lost the reply sends the write again and meets its own file.
                if await files.get("facts", path) == content:
                    return result
            await asyncio.sleep(random.uniform(0, 0.05))
    raise Unavailable(f"Other writers kept changing facts/{path}")


async def _update_accounts[Result](
    change: Callable[[list[Account]], Awaitable[tuple[list[Account] | None, Result]]],
) -> Result:
    return await _update(ACCOUNTS_PATH, read, lambda rows: AccountsFile(accounts=rows), change)


async def by_name(sign_in_name: str) -> Account | None:
    """The account with this sign-in name, in any letter case."""
    name = sign_in_name.lower()
    return next((account for account in await read() if account.sign_in_name == name), None)


async def by_key(user_key: str) -> Account | None:
    return next((account for account in await read() if account.user_key == user_key), None)


def is_locked(account: Account) -> bool:
    """Locked by an administrator, or for a time after too many failures."""
    return account.status == "locked" or (
        account.locked_until is not None and clock.now() < clock.from_text(account.locked_until)
    )


# --- Passwords --------------------------------------------------------------


def _matches(stored: str, password: str) -> bool:
    try:
        return _hasher.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


async def hash_password(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_pool, _hasher.hash, password)


async def check_password(
    account: Account | None, password: str, *, signs_in: bool
) -> tuple[CheckResult, Account | None]:
    """Verify a password, count a failure, and give the account as it is afterwards.

    `account` is None for an unknown name: the same work is done, and the result is a failure.
    """
    stored = account.password_hash if account else _DUMMY_HASH
    good = await asyncio.get_running_loop().run_in_executor(_pool, _matches, stored, password)
    if account is None:
        return "sign_in_failed", None

    user_key = account.user_key

    async def count(
        accounts: list[Account],
    ) -> tuple[list[Account] | None, tuple[CheckResult, Account | None]]:
        # Read again: other tries of the same moment may have locked the account meanwhile.
        place = next((i for i, a in enumerate(accounts) if a.user_key == user_key), None)
        if place is None:
            return None, ("sign_in_failed", None)
        account = accounts[place]
        if is_locked(account):
            return None, ("locked", account)
        if account.status != "active" or account.password_hash != stored:
            return None, ("sign_in_failed", account)

        result: CheckResult = "ok"
        change: dict[str, Any] = {"failed_sign_ins": 0, "locked_until": None}
        if good:
            if signs_in:
                change["last_sign_in_at"] = clock.to_text(clock.now())
            if _hasher.check_needs_rehash(stored):
                change["password_hash"] = await hash_password(password)
        else:
            # A lock that has ended starts a new count.
            failures = 1 if account.locked_until else account.failed_sign_ins + 1
            change["failed_sign_ins"] = failures
            result = "sign_in_failed"
            if failures >= settings.sign_in_failures_before_lock:
                until = clock.now() + timedelta(seconds=settings.sign_in_lock_s)
                change["locked_until"] = clock.to_text(until)
                result = "locked"
        accounts[place] = account.model_copy(update=change)
        return accounts, (result, accounts[place])

    return await _update_accounts(count)


async def set_password(user_key: str, old_hash: str, new_hash: str) -> bool:
    """Store the password that a user chose. False when the old one was replaced meanwhile."""

    async def replace(accounts: list[Account]) -> tuple[list[Account] | None, bool]:
        for place, account in enumerate(accounts):
            if account.user_key == user_key and account.password_hash == old_hash:
                accounts[place] = account.model_copy(
                    update={"password_hash": new_hash, "must_change_password": False}
                )
                return accounts, True
        return None, False

    return await _update_accounts(replace)


# --- What the account tool changes --------------------------------------------


def _access(account: Account) -> dict[str, Any]:
    return account.model_dump(include={"role", "side", "analyst_key"})


def _check_side(role: Role, side: Side) -> None:
    if role == "analyst" and side == "none":
        raise AccountError("An analyst needs the side buy or sell.")
    if role != "analyst" and side != "none":
        raise AccountError(f"The role {role} has the side none.")


async def _check_analyst(analyst_key: str | None) -> None:
    """A key that names nobody would give the account an empty list that it cannot edit."""
    if analyst_key is None:
        return
    file = LIST_FILES["analysts"]
    try:
        rows, failures = read_list(file, await ports().files.get(file.area, file.path))
    except PortError as error:
        raise AccountError(
            f"The analyst list {file.name} cannot be read ({type(error).__name__})."
        ) from error
    if failures:
        raise AccountError(f"The analyst list {file.name} is not valid: run app.cli.check_lists.")
    if all(row.value.analyst_key != analyst_key for row in rows):
        raise AccountError(f"The analyst list has no analyst with the key {analyst_key!r}.")


async def _save_admin_event(
    by: str, action: AccountAction, user_key: str, detail: dict[str, Any]
) -> None:
    now = clock.now()
    try:
        event = AdminEvent(
            record_version=1,
            event_id=str(uuid.uuid4()),
            at=clock.to_text(now),
            by=by.strip(),
            action=action,
            user_key=user_key,
            turn_id=None,
            detail=detail,
        )
    except ValidationError as error:
        raise AccountError("The name after --by needs 1 to 100 characters.") from error
    path = f"admin/{now:%Y/%m/%d}/{event.event_id}.json"
    content = json.dumps(event.as_json(), indent=2).encode()
    await ports().files.put("records", path, content, overwrite=False)
    log("admin", event_id=event.event_id, action=action)


async def _temporary_password() -> tuple[str, str]:
    """A random password and its hash."""
    letters = string.ascii_letters + string.digits
    password = "".join(secrets.choice(letters) for _ in range(TEMPORARY_PASSWORD_CHARS))
    return password, await hash_password(password)


async def create(
    by: str, sign_in_name: str, role: Role, side: Side, analyst_key: str | None
) -> tuple[Account, str]:
    """Add an account. Gives it and its temporary password, which is stored nowhere."""
    _check_side(role, side)
    await _check_analyst(analyst_key)
    password, password_hash = await _temporary_password()
    try:
        account = Account(
            user_key=f"u_{secrets.token_hex(8)}",
            sign_in_name=sign_in_name.lower(),
            password_hash=password_hash,
            role=role,
            side=side,
            analyst_key=analyst_key,
            status="active",
            must_change_password=True,
            failed_sign_ins=0,
            locked_until=None,
            creator_id="cli",
            created_at=clock.to_text(clock.now()),
            last_sign_in_at=None,
        )
    except ValidationError as error:
        raise AccountError(
            "A sign-in name has 3 to 64 characters: letters, digits, dot, underscore, hyphen."
        ) from error
    detail = {"before": None, "after": _access(account)}
    recorded = False

    async def add(accounts: list[Account]) -> tuple[list[Account], None]:
        nonlocal recorded
        if any(other.sign_in_name == account.sign_in_name for other in accounts):
            raise AccountError(f"The sign-in name {account.sign_in_name} is taken.")
        if not recorded:  # one event, also when the write is tried again
            await _save_admin_event(by, "account_create", account.user_key, detail)
            recorded = True
        return [*accounts, account], None

    await _update_accounts(add)
    return account, password


async def _change(
    by: str,
    action: AccountAction,
    sign_in_name: str,
    values: dict[str, Any],
    detail: Callable[[Account, Account], dict[str, Any]] = lambda before, after: {},
) -> None:
    """Write the admin event, then the account with its new values."""
    name = sign_in_name.lower()
    recorded: dict[str, Any] | None = None

    async def put_values(accounts: list[Account]) -> tuple[list[Account], None]:
        nonlocal recorded
        place = next((i for i, a in enumerate(accounts) if a.sign_in_name == name), None)
        if place is None:
            raise AccountError(f"No account has the sign-in name {name}.")
        before = accounts[place]
        if before.status == "removed":
            raise AccountError(f"The account {name} is removed and cannot be changed.")
        after = before.model_copy(update=values)
        # Another event only when the first one no longer tells what the account was before.
        if (what := detail(before, after)) != recorded:
            await _save_admin_event(by, action, before.user_key, what)
            recorded = what
        accounts[place] = after
        return accounts, None

    await _update_accounts(put_values)


async def lock(by: str, sign_in_name: str) -> None:
    await _change(by, "account_lock", sign_in_name, {"status": "locked"})


async def unlock(by: str, sign_in_name: str) -> None:
    values = {"status": "active", "failed_sign_ins": 0, "locked_until": None}
    await _change(by, "account_unlock", sign_in_name, values)


async def remove(by: str, sign_in_name: str) -> None:
    await _change(by, "account_remove", sign_in_name, {"status": "removed"})


async def reset(by: str, sign_in_name: str) -> str:
    """Give the account a new temporary password. A lock by an administrator stays."""
    password, password_hash = await _temporary_password()
    values = {
        "password_hash": password_hash,
        "must_change_password": True,
        "failed_sign_ins": 0,
        "locked_until": None,
    }
    await _change(by, "account_reset", sign_in_name, values)
    account = await by_name(sign_in_name)
    assert account is not None  # it was changed above
    await _put_agent_token(account.user_key, None)  # whoever held the old password may hold it
    return password


async def set_role(
    by: str, sign_in_name: str, role: Role, side: Side, analyst_key: str | None
) -> None:
    _check_side(role, side)
    await _check_analyst(analyst_key)
    await _change(
        by,
        "account_set_role",
        sign_in_name,
        {"role": role, "side": side, "analyst_key": analyst_key},
        lambda before, after: {"before": _access(before), "after": _access(after)},
    )


async def set_notes(by: str, sign_in_name: str, notes: Literal["samples", "own"]) -> None:
    """Whether the account reads the sample notes or keeps notes of its own."""
    await _change(
        by,
        "account_set_notes",
        sign_in_name,
        {"notes": notes},
        lambda before, after: {"before": before.notes, "after": after.notes},
    )


# --- The tokens of agents --------------------------------------------------------


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def _agent_tokens() -> list[AgentToken]:
    try:
        content = await ports().files.get("facts", AGENT_TOKENS_PATH)
    except FileMissing:
        return []
    return AgentTokensFile.model_validate_json(content).tokens


async def _put_agent_token(user_key: str, new: AgentToken | None) -> None:
    """Replace the token of the account. None: the account has none afterwards."""

    async def replace(held: list[AgentToken]) -> tuple[list[AgentToken] | None, None]:
        tokens = [token for token in held if token.user_key != user_key]
        if new is None and len(tokens) == len(held):
            return None, None
        return tokens + ([new] if new else []), None

    await _update(
        AGENT_TOKENS_PATH, _agent_tokens, lambda rows: AgentTokensFile(tokens=rows), replace
    )


async def create_agent_token(by: str, sign_in_name: str) -> tuple[str, str]:
    """A new token for the agent of this person, and when it ends. The earlier one ends now."""
    account = await by_name(sign_in_name)
    if account is None or account.status != "active":
        raise AccountError(f"No active account has the sign-in name {sign_in_name.lower()}.")
    token = secrets.token_urlsafe(32)
    ends = clock.to_text(clock.now() + timedelta(days=settings.agent_token_days))
    new = AgentToken(user_key=account.user_key, token_hash=_token_hash(token), expires_at=ends)
    await _save_admin_event(by, "agent_token_create", account.user_key, {"expires_at": ends})
    await _put_agent_token(account.user_key, new)
    return token, ends


async def revoke_agent_token(by: str, sign_in_name: str) -> None:
    account = await by_name(sign_in_name)
    if account is None:
        raise AccountError(f"No account has the sign-in name {sign_in_name.lower()}.")
    await _save_admin_event(by, "agent_token_revoke", account.user_key, {})
    await _put_agent_token(account.user_key, None)


async def by_agent_token(token: str) -> Account | None:
    """The active account of this token. Both files are read at each call: a change holds at once.

    A lock after failed sign-ins does not count here: a stranger who types wrong passwords would
    stop the agent of that person.
    """
    given = _token_hash(token)
    held = next((row for row in await _agent_tokens() if row.token_hash == given), None)
    if held is None or clock.now() >= clock.from_text(held.expires_at):
        return None
    account = await by_key(held.user_key)
    return account if account and account.status == "active" else None
