"""The loader: from the report files in `raw` to live passages in the index.

    uv run python -m app.cli.load                         # every report of the store
    uv run python -m app.cli.load --store <folder>        # a store outside the repository
    uv run python -m app.cli.load --force RPT000123       # load one report again
    uv run python -m app.cli.load --rebuild-index         # fill the index from the passage files
    uv run python -m app.cli.load --tag-again             # after a change of the company list
    uv run python -m app.cli.load --add-summaries         # for the live reports that have none
    uv run python -m app.cli.load --read-pages            # their type, analysts, targets, dates
    uv run python -m app.cli.load --read-results          # of the quarterly reports not read yet
    uv run python -m app.cli.load --read-results RPT000123  # of this report, also a second time

Rules: docs/specs/04-loading.md. It prints counts, and no title, company or file content. Exit
code: 0 when no file failed, 1 when one failed or the run could not do its work, 3 when another
run was open. The job file `records/loads/<load_job_id>.json` holds the outcome of each file.
"""

import argparse
import asyncio
import sys
from pathlib import Path

from app import __version__, prompts
from app.loading import load, review
from app.loading.lists import CannotLoad
from app.log import configure, log
from app.main import and_close, build_ports
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import PortError


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.cli.load", description="The loader.")
    parser.add_argument("--store", type=Path, help="the folder of the store, one folder per area")
    what = parser.add_mutually_exclusive_group()
    what.add_argument("--force", action="append", default=[], metavar="DOCUMENT_ID")
    what.add_argument("--rebuild-index", action="store_true")
    what.add_argument("--tag-again", action="store_true")
    what.add_argument("--add-summaries", action="store_true")
    what.add_argument("--read-pages", action="store_true")
    what.add_argument("--read-results", nargs="*", metavar="DOCUMENT_ID")
    return parser.parse_args(argv)


async def _run(arguments: argparse.Namespace) -> int:
    job = await load.run(
        force=arguments.force,
        rebuild_index=arguments.rebuild_index,
        tag_again=arguments.tag_again,
        add_summaries=arguments.add_summaries,
        read_pages=arguments.read_pages,
        read_results=arguments.read_results,
    )
    if job.error:
        print(f"{job.load_job_id}: another run is open. Nothing was done.", file=sys.stderr)
        return 3
    print(f"{job.load_job_id}: " + ", ".join(f"{n} {name}" for name, n in job.counts.items()))
    print(f"Open review items: {len(await review.open_items())}")
    return 1 if job.counts["failed"] else 0


def main(argv: list[str] | None = None) -> int:
    arguments = _arguments(argv)
    configure()
    if arguments.store:
        settings.store_root = arguments.store
    set_ports(build_ports())
    log(
        "start",
        app=__version__,
        loader=settings.loader_version,
        prompts=prompts.versions(),
        adapters=dict(ports().adapters),
    )
    try:
        return asyncio.run(and_close(_run(arguments)))
    except CannotLoad as error:
        print(f"The run stopped. {error}", file=sys.stderr)
    except PortError as error:
        print(f"The run stopped: a service failed ({type(error).__name__}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
