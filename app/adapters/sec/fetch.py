"""The release tool: reads the results releases that our companies filed with the SEC.

    uv run python -m app.adapters.sec.fetch --match companies.jsonl
    uv run python -m app.adapters.sec.fetch --companies companies.jsonl --since 2026-10-01
    uv run python -m app.adapters.sec.fetch --companies companies.jsonl --only ZZRL --dry-run

`--match` writes a list of our companies with the company of the SEC that each one seems to be.
An engineer checks each line and deletes the wrong ones: two companies can have one name. The
second command reads the releases of that list and calls the model once for each new one. With
`--dry-run` it only counts them. `SEC_CONTACT` holds the contact that the SEC asks for.
Rules: docs/specs/18-releases.md.

It prints counts, and no company. Exit code: 0 when nothing failed, 1 when a release failed or the
file store stopped the run, 2 when the SEC could not be read or a setting is missing, 3 when
another run was open.
"""

import argparse
import asyncio
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Sequence
from datetime import timedelta
from pathlib import Path
from typing import Literal, get_args

from pydantic import ValidationError

from app import __version__, clock, prompts
from app.adapters.sec.edgar import Edgar, Found, Listed, connect
from app.facts.companies import strong_keys
from app.facts.lookups import names_restricted
from app.loading import releases
from app.loading.lists import CannotLoad, read_rows
from app.loading.release_page import read_page
from app.loading.results import page_texts
from app.loading.runs import claim_run, keep_seen, open_runs
from app.log import configure, log
from app.main import and_close, build_ports
from app.models.base import CompanyKey, Model
from app.models.loading import CatalogDocument, FetchedFile, FetchJob, Filing, Release, RunStart
from app.policy import snapshot
from app.policy.lists import LOADER_FILES
from app.ports import ports, set_ports
from app.settings import settings
from contracts.ports import PortError, Unavailable

_DAYS = 100  # a quarter, and the days until the next release
_COMMON = frozenset(
    "inc corp corporation ltd limited co company the plc trust lp class a b common shares stock "
    "ordinary holdings group units unit subordinate voting reit of and partners".split()
)


class Matched(Model):
    """One company of ours, and the company of the SEC that it is."""

    cik: int
    company_key: CompanyKey | None
    company_name: str
    ticker: str | None
    sec_name: str  # beside ours, so that a person can compare the two
    sec_ticker: str


def _name(text: str) -> tuple[str, ...]:
    words = re.sub(r"[^a-z0-9 ]", " ", text.lower().replace("'", "")).split()
    return tuple(word for word in words if word not in _COMMON)


def _match(
    ours: Iterable[tuple[str | None, str, str | None]], listed: Sequence[Listed]
) -> list[Matched]:
    """By the whole name, or by the ticker and the first word of the name."""
    names, tickers = defaultdict[tuple[str, ...], list[Listed]](list), dict[str, Listed]()
    for one in listed:
        names[_name(one.name)].append(one)
        tickers.setdefault(one.ticker.upper(), one)
    found = []
    for key, name, ticker in ours:
        words = _name(name)
        same = tickers.get((ticker or "").upper())
        if words and not (same and words[0] in _name(same.name)):
            same = next(iter(names.get(words, ())), None)
        if words and same:
            found.append(
                Matched(
                    cik=same.cik,
                    company_key=key,
                    company_name=name,
                    ticker=ticker,
                    sec_name=same.name,
                    sec_ticker=same.ticker,
                )
            )
    # `Sample Rail Holdings` has the name of `Sample Rail` too: the one with its ticker is right.
    sure = {one.cik for one in found if one.ticker == one.sec_ticker}
    return [one for one in found if one.ticker == one.sec_ticker or one.cik not in sure]


def _is_restricted(key: str | None, name: str, ticker: str | None) -> bool:
    restricted = snapshot.current_snapshot().restricted_keys()
    keys = [*([key] if key else []), *strong_keys(name)]
    return names_restricted(restricted, keys, [ticker] if ticker else [])


async def _our_companies() -> list[tuple[str | None, str, str | None]]:
    """The company list, and each company outside it that a live report is on."""
    ours: list[tuple[str | None, str, str | None]] = [
        (one.company_key, one.name, one.ticker) for one in snapshot.current_lists().companies
    ]
    file = LOADER_FILES["catalogue"]
    named = dict[str, str | None]()
    for row, _ in await read_rows(file.area, file.path, CatalogDocument, optional=True):
        said = row.first_pages
        if row.status == "live" and not row.company_keys and said and said.company_name:
            named.setdefault(said.company_name, said.ticker)
    ours += [(None, name, ticker) for name, ticker in named.items()]
    return [one for one in ours if not _is_restricted(*one)]


async def _write_match(edgar: Edgar, path: Path) -> int:
    ours = await _our_companies()
    found = _match(ours, await edgar.names())
    path.write_text("".join(f"{one.model_dump_json()}\n" for one in found))
    print(f"{len(ours)} companies, {len(found)} with a match. Check each line of the file.")
    return 0


def _read_match(path: Path, only: Collection[str]) -> list[Matched]:
    try:
        rows = [Matched.model_validate_json(line) for line in path.read_text().splitlines() if line]
    except (OSError, ValidationError) as error:
        raise CannotLoad(f"The list of companies is not valid: {type(error).__name__}.") from None
    if unknown := set(only) - {row.ticker for row in rows}:
        raise CannotLoad(f"{len(unknown)} of the tickers of --only are not in the list.")
    # The restricted list can change after the match.
    return [
        row
        for row in rows
        if (not only or row.ticker in only)
        and not _is_restricted(row.company_key, row.company_name, row.ticker)
    ]


async def _release_of(edgar: Edgar, found: Found) -> tuple[str, str] | None:
    """The address and the page of the release in a filing."""
    for url in await edgar.exhibits(found):
        page = await edgar.text(url)
        if releases.is_release(read_page(page)):
            return url, page
    return None


async def _company(
    edgar: Edgar,
    company: Matched,
    since: str,
    held: dict[str, Release],
    files: list[FetchedFile],
    *,
    dry_run: bool,
) -> None:
    def add(name: str, outcome: str, reason: str | None = None, size: int | None = None) -> None:
        entry = {"name": name, "outcome": outcome, "reason": reason, "size": size}
        files.append(FetchedFile.model_validate(entry))

    # shortcut: a filing with no release is opened again in each run, at one to three requests.
    # Store its number when a run over all companies takes too long.
    for found in await edgar.filings(company.cik, since):
        name = f"SEC-{found.accession}"
        if releases.is_read(held.get(name)):
            add(name, "unchanged")
            continue
        try:
            release = await _release_of(edgar, found)
        except Unavailable:
            add(name, "failed", "download_failed")
            continue
        if release is None:
            continue
        url, page = release
        size = len(page.encode())
        if dry_run:
            add(name, "skipped", size=size)
            continue
        filing = Filing(
            document_id=name,
            version=1,
            published_at=found.accepted_at,
            title=f"{company.company_name}: results release",
            url=url,
            company_key=company.company_key,
            company_name=company.company_name,
            ticker=company.ticker,
        )
        text = "\n".join(page_texts(read_page(page)).values())
        try:
            held[name] = await releases.read_release(
                filing, page, list(dict.fromkeys(strong_keys(text)))
            )
        except PortError:  # the next run reads it
            add(name, "failed", "read_failed", size)
            continue
        await releases.store(held)
        add(name, "copied", size=size)


async def _end(
    run: RunStart,
    files: list[FetchedFile],
    error: Literal["source_unavailable", "already_running"] | None = None,
) -> FetchJob:
    counts = Counter(file.outcome for file in files)
    outcomes = get_args(FetchedFile.model_fields["outcome"].annotation)
    job = FetchJob(
        fetch_job_id=run.job_id,
        started_at=run.started_at,
        ended_at=clock.to_text(clock.now()),
        folder="SEC",
        error=error,
        counts={name: counts[name] for name in outcomes},
        files=files,
    )
    path = f"fetches/{job.fetch_job_id}.json"
    await ports().files.put("records", path, job.model_dump_json().encode(), overwrite=False)
    log("fetch", fetch_job_id=job.fetch_job_id, counts=job.counts)
    return job


async def _fetch(edgar: Edgar, companies: list[Matched], since: str, *, dry_run: bool) -> FetchJob:
    started = await claim_run("fetch")
    if any(other.job_id != started.job_id for other in await open_runs()):
        return await _end(started, [], "already_running")
    files: list[FetchedFile] = []
    async with keep_seen(started):
        try:
            held = await releases.stored()
            for company in companies:
                await _company(edgar, company, since, held, files, dry_run=dry_run)
        except Unavailable:
            return await _end(started, files, "source_unavailable")
        except BaseException:
            await _end(started, files)  # a run that cannot go on still ends
            raise
        return await _end(started, files)


async def _run(arguments: argparse.Namespace, edgar: Edgar) -> int:
    await snapshot.startup()
    try:
        snapshot.current_snapshot()  # no valid lists: `SnapshotStale`, and nothing is read
        if arguments.match:
            return await _write_match(edgar, arguments.match)
        companies = _read_match(arguments.companies, arguments.only)
        since = arguments.since or f"{clock.now() - timedelta(days=_DAYS):%Y-%m-%d}"
        job = await _fetch(edgar, companies, since, dry_run=arguments.dry_run)
    finally:
        await snapshot.shutdown()
    print(f"{job.fetch_job_id}: " + ", ".join(f"{n} {name}" for name, n in job.counts.items()))
    if job.error == "already_running":
        print(f"{job.fetch_job_id}: another run is open. Nothing was done.", file=sys.stderr)
        return 3
    if job.error:
        return 2
    return 1 if job.counts["failed"] else 0


async def _connected(arguments: argparse.Namespace, contact: str) -> int:
    async with connect(contact) as edgar:
        return await _run(arguments, edgar)


def _day(text: str) -> str:
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", text):
        raise argparse.ArgumentTypeError("a day such as 2026-10-01")
    return text


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.adapters.sec.fetch",
        description="Reads the results releases that companies filed with the SEC.",
    )
    parser.add_argument("--store", type=Path, help="the folder of the store, one folder per area")
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--match", type=Path, metavar="FILE", help="write the list to check")
    what.add_argument("--companies", type=Path, metavar="FILE", help="the checked list")
    parser.add_argument("--since", type=_day, help=f"a day; {_DAYS} days ago when not given")
    parser.add_argument("--only", nargs="+", default=[], metavar="TICKER")
    parser.add_argument("--dry-run", action="store_true", help="count, and call no model")
    arguments = parser.parse_args(argv)
    configure()
    if not (contact := os.environ.get("SEC_CONTACT", "")):
        print("SEC_CONTACT must hold a contact, such as an e-mail address.", file=sys.stderr)
        return 2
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
        return asyncio.run(and_close(_connected(arguments, contact)))
    except CannotLoad as error:
        print(f"The run stopped. {error}", file=sys.stderr)
    except Unavailable as error:
        print(f"The run stopped: {error}.", file=sys.stderr)
        return 2
    except PortError as error:
        print(f"The run stopped: a service failed ({type(error).__name__}).", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
