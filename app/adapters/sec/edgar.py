"""The calls to EDGAR, the public filing service of the SEC. All of them read.

Rules: docs/specs/18-releases.md. Every request is a GET to one of two hosts of the SEC, follows
no redirect, and is read up to a limit. A part of an address is a number, or a file name that
passed a pattern. The SEC asks for a contact in each request and for 10 requests a second at
most: the tool sends the contact of the environment, and about 5 requests a second.
"""

import asyncio
import contextlib
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass

import aiohttp
from pydantic import BaseModel, Field, ValidationError

from app.adapters._azure import fault, unavailable
from app.loading.release_page import read_page

FILES = "https://www.sec.gov"
DATA = "https://data.sec.gov"
_SERVICE = "SEC"
_WAIT_S = 0.2
_TRIES = 3
_BUSY = (429, 503)
_BUSY_S = 10
_MAX_BYTES = 20 * 1024 * 1024
_FILE = re.compile(r"[A-Za-z0-9_\-][A-Za-z0-9_.\-]{0,150}\.html?")
_ACCESSION = r"^[0-9]{10}-[0-9]{2}-[0-9]{6}$"
# 2.02 is the results of a quarter. Some companies file their release under 7.01 or 8.01.
_ITEMS = {"2.02", "7.01", "8.01"}

# The way to the network: the address and the headers give the status and the body.
Get = Callable[[str, Mapping[str, str]], Awaitable[tuple[int, bytes]]]


@dataclass(frozen=True)
class Listed:
    """A company as the SEC names it."""

    cik: int
    name: str
    ticker: str


@dataclass(frozen=True)
class Found:
    """A filing that can hold a release."""

    cik: int
    accession: str
    accepted_at: str

    @property
    def folder(self) -> str:
        return f"{FILES}/Archives/edgar/data/{self.cik}/{self.accession.replace('-', '')}/"


class _Names(BaseModel):
    data: list[tuple[int, str, str | None, str | None]]


class _Filings(BaseModel):
    """Columns: each list has one entry for each filing."""

    form: list[str]
    filingDate: list[str]
    acceptanceDateTime: list[str]
    items: list[str]
    accessionNumber: list[str]


class _Older(BaseModel):
    name: str = Field(pattern=r"^CIK[0-9]{10}-submissions-[0-9]{3}\.json$")
    filingTo: str


class _Both(BaseModel):
    recent: _Filings
    files: list[_Older] = []


class _Submissions(BaseModel):
    filings: _Both


class Edgar:
    def __init__(self, get: Get, contact: str) -> None:
        self._get = get
        self._headers = {"User-Agent": f"Analyst Insights AI {contact}"}

    async def _read(self, url: str) -> bytes:
        for left in reversed(range(_TRIES)):
            await asyncio.sleep(_WAIT_S)
            status, body = await self._get(url, self._headers)
            if status == 200:
                return body
            if status not in _BUSY or not left:
                break
            await asyncio.sleep(_BUSY_S)
        raise fault(_SERVICE, f"SEC replied {status}", status=status)

    async def _json[Shape: BaseModel](self, url: str, shape: type[Shape]) -> Shape:
        try:
            return shape.model_validate_json(await self._read(url))
        except ValidationError as error:
            raise unavailable(_SERVICE, error) from None

    async def names(self) -> list[Listed]:
        """Every company with a ticker."""
        found = await self._json(f"{FILES}/files/company_tickers_exchange.json", _Names)
        return [Listed(cik, name, ticker) for cik, name, ticker, _ in found.data if ticker]

    async def filings(self, cik: int, since: str) -> list[Found]:
        """The filings since a day that can hold a release, the newest first."""
        found = (await self._json(f"{DATA}/submissions/CIK{cik:010d}.json", _Submissions)).filings
        lists = [found.recent]
        # A bank files so much that the first list may cover a few weeks only.
        if min(found.recent.filingDate, default="") > since:
            for older in found.files:
                if older.filingTo >= since:
                    lists.append(await self._json(f"{DATA}/submissions/{older.name}", _Filings))
        rows = [row for one in lists for row in _rows(one, cik, since)]
        return sorted(rows, key=lambda row: row.accepted_at, reverse=True)

    async def exhibits(self, filing: Found) -> list[str]:
        """The addresses of the exhibits of a filing that are press releases by their type."""
        page = await self._read(f"{filing.folder}{filing.accession}-index.htm")
        found = []
        for element in read_page(page.decode(errors="replace")).elements:
            for cells in element.rows or ():
                if any(re.fullmatch(r"(?i)EX-99(?:\.\w+)?", cell.strip()) for cell in cells):
                    names = (name for cell in cells if (name := _FILE.search(cell)))
                    found += [f"{filing.folder}{name[0]}" for name in list(names)[:1]]
        return found

    async def text(self, url: str) -> str:
        return (await self._read(url)).decode(errors="replace")


def _rows(one: _Filings, cik: int, since: str) -> Iterator[Found]:
    columns = zip(
        one.form,
        one.filingDate,
        one.acceptanceDateTime,
        one.items,
        one.accessionNumber,
        strict=False,
    )
    for form, day, accepted, items, accession in columns:
        fits = form == "6-K" or (form == "8-K" and not _ITEMS.isdisjoint(items.split(",")))
        # The time comes as `2025-10-29T20:05:11.000Z`.
        moment = re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", accepted)
        if fits and day >= since and moment and re.match(_ACCESSION, accession):
            yield Found(cik, accession, f"{moment[0]}Z")


@contextlib.asynccontextmanager
async def connect(contact: str) -> AsyncIterator[Edgar]:
    timeout = aiohttp.ClientTimeout(total=120, sock_connect=10, sock_read=30)
    async with aiohttp.ClientSession(timeout=timeout) as session:

        async def get(url: str, headers: Mapping[str, str]) -> tuple[int, bytes]:
            try:
                async with session.get(url, headers=headers, allow_redirects=False) as reply:
                    body = bytearray()
                    async for chunk in reply.content.iter_chunked(1 << 16):
                        body += chunk
                        if len(body) > _MAX_BYTES:
                            raise fault(_SERVICE, "SEC sent a file over the limit")
                    return reply.status, bytes(body)
            except (aiohttp.ClientError, TimeoutError) as error:
                raise unavailable(_SERVICE, error) from None

        yield Edgar(get, contact)
