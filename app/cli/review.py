"""The review tool: list the open review items, and close one when its cause is dealt with.

    uv run python -m app.cli.review list [--kind duplicate_content]
    uv run python -m app.cli.review close <review_id> --by "Engineer A" --note "Removed the copy"

Rules: docs/specs/04-loading.md, "A review item is closed with a tool". The environment variable
AIA_STORE_ROOT names another store.

shortcut: the name after --by is typed and not verified; it ends with the admin application.
"""

import argparse
import asyncio
import sys
from typing import get_args

from app import __version__, prompts
from app.loading import review
from app.log import configure, log
from app.main import and_close, build_ports
from app.models.loading import ReviewItem
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import PortError


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli.review", description="Review items.")
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("list", help="show the open items, oldest first")
    show.add_argument("--kind", choices=get_args(ReviewItem.model_fields["kind"].annotation))
    close = commands.add_parser("close", help="close one item")
    close.add_argument("review_id")
    close.add_argument("--by", required=True, help="the person who dealt with the cause")
    close.add_argument(
        "--note",
        required=True,
        help="at most 500 characters; no rating, target or opinion on a restricted company",
    )
    return parser.parse_args(argv)


async def _run(arguments: argparse.Namespace) -> None:
    if arguments.command == "close":
        await review.close_item(arguments.review_id, arguments.by, arguments.note)
        print(f"Closed: {arguments.review_id}")
        return
    for item in await review.open_items():
        if arguments.kind in (None, item.kind):
            print(f"{item.review_id}  {item.kind}  {item.document_id or '-'}  {item.opened_at}")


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
    except review.ReviewError as error:
        print(f"Nothing was written. {error}", file=sys.stderr)
        return 1
    except PortError as error:
        print(f"The file store failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
