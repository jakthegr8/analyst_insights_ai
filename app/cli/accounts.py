"""The account tool of an administrator.

    uv run python -m app.cli.accounts create --by "Engineer A" p05 --role analyst --side sell
    uv run python -m app.cli.accounts agent-token --by "Engineer A" p05
    uv run python -m app.cli.accounts list

Rules: docs/specs/03-accounts-and-sessions.md. Every command but `list` needs
`--by` and writes an admin event before it changes the account.
"""

import argparse
import asyncio
import sys
from typing import get_args

from app import __version__, prompts
from app.auth import accounts
from app.log import configure, log
from app.main import and_close, build_ports
from app.models.base import Role, Side
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import PortError


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli.accounts", description="Accounts.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show every account")
    for name in (
        *("create", "lock", "unlock", "remove", "reset", "set-role"),
        *("set-notes", "agent-token", "agent-token-revoke"),
    ):
        command = commands.add_parser(name)
        command.add_argument("sign_in_name")
        command.add_argument("--by", required=True, help="the person who asked for the change")
        if name in ("create", "set-role"):
            command.add_argument("--role", required=True, choices=get_args(Role))
            command.add_argument(
                "--side", default="none", choices=get_args(Side), help="buy or sell for an analyst"
            )
            command.add_argument("--analyst-key", help="the analyst that 'my names' follows")
        if name == "set-notes":
            command.add_argument(
                "notes", choices=("samples", "own"), help="own: the account may save private notes"
            )
    return parser.parse_args(argv)


async def _run(arguments: argparse.Namespace) -> None:
    command = arguments.command
    if command == "list":
        for account in await accounts.read():
            shown = account.model_dump(exclude={"password_hash"})
            print("  ".join(f"{name}={value}" for name, value in shown.items()))
        return

    by, name = arguments.by, arguments.sign_in_name
    password = None
    token = None
    if command == "create":
        _, password = await accounts.create(
            by, name, arguments.role, arguments.side, arguments.analyst_key
        )
    elif command == "set-role":
        await accounts.set_role(by, name, arguments.role, arguments.side, arguments.analyst_key)
    elif command == "set-notes":
        await accounts.set_notes(by, name, arguments.notes)
    elif command == "reset":
        password = await accounts.reset(by, name)
    elif command == "agent-token":
        token = await accounts.create_agent_token(by, name)
    elif command == "agent-token-revoke":
        await accounts.revoke_agent_token(by, name)
    elif command == "lock":
        await accounts.lock(by, name)
    elif command == "unlock":
        await accounts.unlock(by, name)
    else:
        await accounts.remove(by, name)
    print(f"Done: {command} {name.lower()}")
    if password:
        print(f"Temporary password, shown once: {password}")
    if token:
        print(f"Agent token, shown once, ends {token[1]}: {token[0]}")


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments(argv)
    configure()
    set_ports(build_ports())
    log(
        "start",
        app=__version__,
        loader=settings.loader_version,
        prompts=prompts.versions(),
        adapters=dict(ports().adapters),
    )
    try:
        asyncio.run(and_close(_run(arguments)))
    except accounts.AccountError as error:
        print(f"Nothing was changed. {error}", file=sys.stderr)
        return 1
    except PortError as error:
        print(
            f"The file store failed ({type(error).__name__}). Check the account with `list`.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
