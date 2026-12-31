"""Builds the sample reports of the fixture set from invented text.

    uv run python -m fixtures.build            # writes the files below into fixtures/
    uv run python -m fixtures.build --check    # fails when a stored file differs from its build

For each report of `fixtures/reports.py` it writes

    store/raw/reports/<document_id>.pdf        the report
    store/raw/reports/<document_id>.html       its saved web page (`.mhtml` for one report)
    parsed/<sha256 of the PDF>.json            what the fake parser returns for the PDF

and `store/raw/metadata/publishing.jsonl`. The same input gives the same bytes on every
machine: no time, no random value and no compression is in a file. The lists under
`store/facts/` are written by hand, and this script only reads them.

Two files hold a random value, so they are made once and kept: the accounts file (the hash
of a random password that nobody keeps) and the encrypted PDF of `bad/` (a random password
that nobody keeps). `--secrets` makes them again.
"""

from __future__ import annotations

import base64
import hashlib
import json
import quopri
import secrets
import sys
import textwrap
from dataclasses import dataclass
from html import escape
from io import BytesIO
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).resolve().parent
STORE = FIXTURES / "store"
PUBLISHER = "Sample Research"
SITE = "https://research.invalid"  # a host that cannot exist

# ---------------------------------------------------------------------------
# What a report is made of
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class H:
    """A heading."""

    text: str
    level: int = 1


@dataclass(frozen=True)
class P:
    """A paragraph."""

    text: str


@dataclass(frozen=True)
class T:
    """A table. Its title is printed as a paragraph right before it."""

    title: str | None
    rows: tuple[tuple[str, ...], ...]
    header_rows: int = 1


@dataclass(frozen=True)
class Side:
    """Two tables side by side on the page."""

    left: T
    right: T


@dataclass(frozen=True)
class F:
    """A chart. Only its caption is text."""

    caption: str


@dataclass(frozen=True)
class Break:
    """The next part starts a new page."""


Part = H | P | T | Side | F | Break


@dataclass(frozen=True)
class Box:
    """The first-page box of a company report."""

    rating_order: int  # the `order` of a rating of the rating scale file
    price_target: str | None  # as printed: "$36.00"
    price: str
    price_date: str
    horizon: str | None = "12 months"
    currency: str = "USD"


@dataclass(frozen=True)
class Report:
    document_id: str
    title: str
    doc_kind: str
    research_area: str
    published_at: str
    analyst_key: str
    region: str
    body: tuple[Part, ...]
    company_key: str | None = None
    sector: str | None = None
    box: Box | None = None
    web: str | None = "html"  # "html", "mhtml" or None
    web_price_target: str | None = None  # a web page that states another target than the PDF
    publishing_record: bool = True
    report_reason: str | None = None  # only the publishing record states these two
    industry: str | None = None

    @property
    def report_date(self) -> str:
        return self.published_at[:10]


@dataclass
class Element:
    """One element as the fake parser returns it: `contracts.ports.ParsedElement`."""

    kind: str
    page: int
    text: str = ""
    level: int | None = None
    rows: tuple[tuple[str, ...], ...] | None = None
    header_rows: int = 0


# ---------------------------------------------------------------------------
# The lists that the reports quote
# ---------------------------------------------------------------------------


def _rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def companies() -> dict[str, dict[str, Any]]:
    return {row["company_key"]: row for row in _rows(STORE / "facts" / "companies.jsonl")}


def analysts() -> dict[str, str]:
    return {row["analyst_key"]: row["name"] for row in _rows(STORE / "facts" / "analysts.jsonl")}


def rating_scale() -> list[dict[str, Any]]:
    scale: list[dict[str, Any]] = json.loads(
        (STORE / "facts" / "ref" / "rating_scale.json").read_text()
    )
    return sorted(scale, key=lambda rating: rating["order"])


def rating_name(order: int) -> str:
    """The word of a rating, from the rating scale file. This script holds no rating word."""
    return next(str(rating["name"]) for rating in rating_scale() if rating["order"] == order)


def box_rows(report: Report, price_target: str | None = None) -> tuple[tuple[str, str], ...]:
    """The rows of the first-page box: a label and a value. A field with no value has no row."""
    box, company = report.box, companies()[report.company_key or ""]
    assert box is not None
    rows = [
        ("Rating", rating_name(box.rating_order)),
        ("Price target", price_target or box.price_target),
        ("Currency", box.currency),
        ("Horizon", box.horizon),
        ("Price", box.price),
        ("Price date", box.price_date),
        ("Ticker", company["ticker"]),
        ("Exchange", company["exchange"]),
        ("Sector", company["sector"]),
    ]
    return tuple((label, value) for label, value in rows if value is not None)


# ---------------------------------------------------------------------------
# The PDF: a small writer with three standard fonts and no compression
# ---------------------------------------------------------------------------

PAGE_WIDTH, PAGE_HEIGHT = 612, 792
LEFT, TOP, BOTTOM = 72, 724, 64
REGULAR, BOLD, MONO = "F1", "F2", "F3"


def _pdf_text(text: str) -> str:
    assert text.isascii(), f"the standard fonts take plain characters only: {text!r}"
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class Layout:
    """Places the parts of a report on pages, and notes on which page each element starts."""

    def __init__(self) -> None:
        self.pages: list[list[str]] = [[]]
        self.elements: list[Element] = []
        self.y = float(TOP)

    @property
    def page(self) -> int:
        return len(self.pages)

    def new_page(self) -> None:
        self.pages.append([])
        self.y = float(TOP)

    def room(self, height: float) -> None:
        if self.y - height < BOTTOM:
            self.new_page()

    def line(self, text: str, font: str, size: float, x: float = LEFT) -> None:
        self.pages[-1].append(
            f"BT /{font} {size:g} Tf {x:g} {self.y:g} Td ({_pdf_text(text)}) Tj ET"
        )

    def lines(self, text: str, font: str, size: float, width: int, leading: float) -> None:
        for line in textwrap.wrap(text, width):
            self.room(leading)
            self.line(line, font, size)
            self.y -= leading

    def element(self, kind: str, **values: Any) -> None:
        self.elements.append(Element(kind=kind, page=self.page, **values))

    # --- the parts -----------------------------------------------------------

    def title(self, text: str) -> None:
        self.element("title", text=text)
        self.lines(text, BOLD, 16, 56, 20)
        self.y -= 4

    def heading(self, part: H) -> None:
        self.y -= 8
        self.room(40)  # a heading is never the last line of a page
        self.element("heading", text=part.text, level=part.level)
        self.lines(part.text, BOLD, 12 if part.level == 1 else 10.5, 80, 15)
        self.y -= 2

    def paragraph(self, text: str) -> None:
        self.room(13)
        self.element("paragraph", text=text)
        self.lines(text, REGULAR, 10, 88, 13)
        self.y -= 6

    def _grid(self, rows: tuple[tuple[str, ...], ...]) -> list[str]:
        """The rows as lines of text with columns of one width each."""
        widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
        return [
            "  ".join(
                cell.ljust(width) if i == 0 else cell.rjust(width)
                for i, (cell, width) in enumerate(zip(row, widths, strict=True))
            )
            for row in rows
        ]

    def table(self, part: T) -> None:
        if part.title:
            self.room(13 + 10 * (part.header_rows + 2))
            self.paragraph(part.title)
        self.room(10 * (part.header_rows + 2))
        self.element("table", rows=part.rows, header_rows=part.header_rows)
        for number, line in enumerate(self._grid(part.rows)):
            self.room(10)  # a long table runs on to the next page, and stays one element
            self.line(line, MONO, 8)
            if number + 1 == part.header_rows:
                self.rule(self.y - 2.5, LEFT, LEFT + 4.8 * len(line))
            self.y -= 10
        self.y -= 8

    def side_by_side(self, part: Side) -> None:
        left, right = self._grid(part.left.rows), self._grid(part.right.rows)
        assert len(left) == len(right) and part.left.title and part.right.title
        offset = LEFT + 252  # the second half of the text width: clear of the left title
        self.room(13 + 10 * (len(left) + 1))
        # Reading order: the left table with its title, then the right table with its title.
        self.element("paragraph", text=part.left.title)
        self.element("table", rows=part.left.rows, header_rows=part.left.header_rows)
        self.element("paragraph", text=part.right.title)
        self.element("table", rows=part.right.rows, header_rows=part.right.header_rows)
        self.line(part.left.title, REGULAR, 9)
        self.line(part.right.title, REGULAR, 9, offset)
        self.y -= 13
        for number, (a, b) in enumerate(zip(left, right, strict=True)):
            self.line(a, MONO, 8)
            self.line(b, MONO, 8, offset)
            if number + 1 == part.left.header_rows:
                self.rule(self.y - 2.5, LEFT, LEFT + 4.8 * len(a))
                self.rule(self.y - 2.5, offset, offset + 4.8 * len(b))
            self.y -= 10
        self.y -= 8

    def figure(self, part: F) -> None:
        self.room(150)
        self.element("figure", text=part.caption)
        base = self.y - 120
        self.pages[-1].append(f"0.6 w {LEFT} {base:g} 300 120 re S")
        for bar in range(12):  # bars of a fixed, invented shape
            height = 30 + (bar * 37) % 70
            self.pages[-1].append(f"0.75 g {LEFT + 14 + bar * 23} {base:g} 15 {height} re f 0 g")
        self.y = base - 14
        self.lines(part.caption, REGULAR, 9, 96, 12)
        self.y -= 6

    def box(self, rows: tuple[tuple[str, str], ...]) -> None:
        self.element("table", rows=rows, header_rows=0)
        top = self.y + 6
        for line in self._grid(rows):
            self.line(line, MONO, 9, LEFT + 6)
            self.y -= 12
        self.pages[-1].append(f"0.6 w {LEFT} {self.y + 6:g} 220 {top - self.y - 6:g} re S")
        self.y -= 10

    def rule(self, y: float, x_from: float, x_to: float) -> None:
        self.pages[-1].append(f"0.4 w {x_from:g} {y:g} m {x_to:g} {y:g} l S")

    def part(self, part: Part) -> None:
        match part:
            case H():
                self.heading(part)
            case P():
                self.paragraph(part.text)
            case T():
                self.table(part)
            case Side():
                self.side_by_side(part)
            case F():
                self.figure(part)
            case Break():
                self.new_page()


def lay_out(report: Report) -> tuple[list[str], list[Element]]:
    """The content of each page, and the elements of the report in reading order."""
    layout = Layout()
    layout.title(report.title)
    layout.paragraph(analysts()[report.analyst_key])
    if report.box:
        layout.box(box_rows(report))
    for part in report.body:
        layout.part(part)

    count = len(layout.pages)
    header = f"{PUBLISHER} | {report.doc_kind} | {report.report_date}"
    streams, elements = [], []
    for number, operations in enumerate(layout.pages, start=1):
        footer = f"{report.document_id} | Page {number} of {count}"
        frame = [
            f"BT /{REGULAR} 8 Tf {LEFT} 756 Td ({_pdf_text(header)}) Tj ET",
            f"0.4 w {LEFT} 750 m {PAGE_WIDTH - LEFT} 750 l S",
            f"BT /{REGULAR} 8 Tf {LEFT} 40 Td ({_pdf_text(footer)}) Tj ET",
        ]
        streams.append("\n".join(frame + operations))
        elements.append(Element("page_header", number, header))
        elements += [element for element in layout.elements if element.page == number]
        elements.append(Element("page_footer", number, footer))
    return streams, elements


def pdf(report: Report, streams: list[str]) -> bytes:
    """A PDF 1.4 file with one content stream for each page."""
    fonts = {REGULAR: "Helvetica", BOLD: "Helvetica-Bold", MONO: "Courier"}
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "",  # the page tree: written when the page numbers are known
        *(
            f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>"
            for name in fonts.values()
        ),
    ]
    resources = "<< /Font << " + " ".join(f"/{key} {3 + i} 0 R" for i, key in enumerate(fonts))
    resources += " >> >>"
    kids = []
    for stream in streams:
        page_number = len(objects) + 1
        kids.append(f"{page_number} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
            f"/Resources {resources} /Contents {page_number + 1} 0 R >>"
        )
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    objects.append(
        f"<< /Title ({_pdf_text(report.title)}) /Author ({_pdf_text(PUBLISHER)}) "
        f"/Producer (fixtures/build.py) >>"
    )

    out = BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n{body}\nendobj\n".encode("ascii"))
    start = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    out.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info {len(objects)} 0 R >>\n"
        f"startxref\n{start}\n%%EOF\n".encode("ascii")
    )
    return out.getvalue()


def parsed(elements: list[Element], page_count: int) -> bytes:
    """`parsed/<sha256>.json`: the fields of `ParsedDocument`, an element without its image."""
    document = {
        "page_count": page_count,
        "parser_name": "fixture",
        "parser_version": "1",
        "elements": [
            {
                "kind": element.kind,
                "page": element.page,
                "order": order,
                "text": element.text,
                "level": element.level,
                "rows": element.rows,
                "header_rows": element.header_rows,
            }
            for order, element in enumerate(elements)
        ],
    }
    return (json.dumps(document, indent=1) + "\n").encode()


# ---------------------------------------------------------------------------
# The saved web page
# ---------------------------------------------------------------------------


def _html_table(table: T) -> list[str]:
    lines = [f'<p class="table-title">{escape(table.title)}</p>'] if table.title else []
    lines.append("<table>")
    for number, row in enumerate(table.rows):
        tag = "th" if number < table.header_rows else "td"
        lines.append("<tr>" + "".join(f"<{tag}>{escape(cell)}</{tag}>" for cell in row) + "</tr>")
    lines.append("</table>")
    return lines


def html(report: Report) -> str:
    lines = [
        "<!doctype html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{escape(report.title)}</title>",
        "</head>",
        "<body>",
        f'<article data-document-id="{report.document_id}">',
        f'<p class="meta">{escape(PUBLISHER)} | {escape(report.doc_kind)} | '
        f"{report.report_date}</p>",
        f"<h1>{escape(report.title)}</h1>",
        f'<p class="analyst">{escape(analysts()[report.analyst_key])}</p>',
    ]
    if report.box:
        lines.append('<table class="box">')
        for label, value in box_rows(report, report.web_price_target):
            lines.append(f"<tr><th>{escape(label)}</th><td>{escape(value)}</td></tr>")
        lines.append("</table>")
    for part in report.body:
        match part:
            case H():
                lines.append(f"<h{part.level + 1}>{escape(part.text)}</h{part.level + 1}>")
            case P():
                lines.append(f"<p>{escape(part.text)}</p>")
            case T():
                lines += _html_table(part)
            case Side():
                lines += _html_table(part.left) + _html_table(part.right)
            case F():
                lines.append(f"<figure><figcaption>{escape(part.caption)}</figcaption></figure>")
    lines += ["</article>", "</body>", "</html>", ""]
    return "\n".join(lines)


# A picture of one transparent point: the second part of the archive, which a reader ignores.
_POINT = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def mhtml(report: Report) -> bytes:
    """The web page saved as one archive file: the HTML part first, then a picture."""
    boundary = "----=_SamplePart_000"
    page = quopri.encodestring(html(report).encode()).decode("ascii")
    picture = "\n".join(textwrap.wrap(base64.b64encode(_POINT).decode("ascii"), 76))
    lines = [
        f"From: <Saved by {PUBLISHER}>",
        f"Subject: {report.title}",
        "MIME-Version: 1.0",
        f'Content-Type: multipart/related; type="text/html"; boundary="{boundary}"',
        "",
        f"--{boundary}",
        'Content-Type: text/html; charset="utf-8"',
        "Content-Transfer-Encoding: quoted-printable",
        f"Content-Location: {SITE}/reports/{report.document_id}",
        "",
        page,
        f"--{boundary}",
        "Content-Type: image/png",
        "Content-Transfer-Encoding: base64",
        f"Content-Location: {SITE}/point.png",
        "",
        picture,
        f"--{boundary}--",
        "",
    ]
    return "\r\n".join(line.replace("\n", "\r\n") for line in lines).encode("ascii")


# ---------------------------------------------------------------------------
# The files
# ---------------------------------------------------------------------------


def publishing_row(report: Report) -> dict[str, Any]:
    company = companies().get(report.company_key or "")
    return {
        "document_id": report.document_id,
        "published_at": report.published_at,
        "doc_kind": report.doc_kind,
        "research_area": report.research_area,
        "sector": report.sector,
        "ticker": company["ticker"] if company else None,
        "exchange": company["exchange"] if company else None,
        "lead_analyst_key": report.analyst_key,
        "title": report.title,
        "region": report.region,
        "language": "en",
        "report_reason": report.report_reason,
        "industry": report.industry,
        "withdrawn": False,
    }


def build(reports: list[Report]) -> dict[str, bytes]:
    """Path under `fixtures/` to content, for every file that this script builds."""
    files: dict[str, bytes] = {}
    records = []
    for report in reports:
        streams, elements = lay_out(report)
        document = pdf(report, streams)
        files[f"store/raw/reports/{report.document_id}.pdf"] = document
        files[f"parsed/{hashlib.sha256(document).hexdigest()}.json"] = parsed(
            elements, len(streams)
        )
        if report.web == "html":
            files[f"store/raw/reports/{report.document_id}.html"] = html(report).encode()
        elif report.web == "mhtml":
            files[f"store/raw/reports/{report.document_id}.mhtml"] = mhtml(report)
        if report.publishing_record:
            records.append(json.dumps(publishing_row(report)))
    files["store/raw/metadata/publishing.jsonl"] = ("\n".join(records) + "\n").encode()
    return files


def differences(files: dict[str, bytes]) -> list[str]:
    """What differs between the stored files and their build."""
    found = [path for path, content in files.items() if not _same(FIXTURES / path, content)]
    kept = {f"parsed/{file.name}" for file in (FIXTURES / "parsed").glob("*.json")}
    return sorted(found) + sorted(f"{path} (no report has this hash)" for path in kept - set(files))


def _same(file: Path, content: bytes) -> bool:
    return file.is_file() and file.read_bytes() == content


def write_secrets() -> None:
    """The two files with a random value. Nobody keeps the passwords."""
    from argon2 import PasswordHasher
    from pypdf import PdfReader, PdfWriter

    hasher = PasswordHasher()
    accounts = [
        # sign-in name, role, side, linked analyst
        ("p01", "analyst", "sell", "an_01"),
        ("p02", "analyst", "buy", None),
        ("p03", "analyst", "sell", None),
        ("p04", "sales", "none", None),
    ]
    document = {
        "accounts": [
            {
                "user_key": f"u_sample0{name}",
                "sign_in_name": name,
                "password_hash": hasher.hash(secrets.token_urlsafe(32)),
                "role": role,
                "side": side,
                "analyst_key": analyst,
                "status": "active",
                "must_change_password": False,
                "failed_sign_ins": 0,
                "locked_until": None,
                "creator_id": "fixture",
                "created_at": "2025-09-01T00:00:00Z",
                "last_sign_in_at": None,
                "notes": "own" if name == "p01" else "samples",
            }
            for name, role, side, analyst in accounts
        ]
    }
    target = STORE / "facts" / "identity" / "accounts.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(document, indent=2) + "\n")

    writer = PdfWriter()
    for page in PdfReader(STORE / "raw" / "reports" / "RPT000401.pdf").pages:
        writer.add_page(page)
    writer.encrypt(secrets.token_urlsafe(32))
    with (FIXTURES / "bad" / "encrypted.pdf").open("wb") as out:
        writer.write(out)


def main(arguments: list[str]) -> int:
    from fixtures.reports import REPORTS

    files = build(REPORTS)
    if "--check" in arguments:
        found = differences(files)
        print("\n".join(found) or "The stored files are those of the build.")
        return 1 if found else 0
    for stale in (FIXTURES / "parsed").glob("*.json"):
        stale.unlink()
    for path, content in files.items():
        target = FIXTURES / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    made_once = [STORE / "facts" / "identity" / "accounts.json", FIXTURES / "bad" / "encrypted.pdf"]
    if "--secrets" in arguments or not all(file.is_file() for file in made_once):
        write_secrets()
    print(f"{len(files)} files written")
    return 0


if __name__ == "__main__":
    # Run the module under its own name: `fixtures.reports` imports the classes from there.
    from fixtures.build import main as run

    sys.exit(run(sys.argv[1:]))
