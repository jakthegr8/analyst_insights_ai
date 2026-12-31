"""Builds the handout of the sample notes: `uv run python -m fixtures.notes`.

It writes `app/notes/sample_files/` and one file of `fixtures/parsed/notes/`.
All names and values are invented.
"""

import hashlib
import json
from pathlib import Path

from fixtures.build import (
    FIXTURES,
    LEFT,
    PAGE_WIDTH,
    REGULAR,
    Break,
    Element,
    H,
    Layout,
    P,
    Part,
    Report,
    T,
    parsed,
    pdf,
)

TARGET = Path(__file__).parent.parent / "app" / "notes" / "sample_files"
YEARS = tuple(str(year) for year in range(2027, 2037))
OUTPUT = ("0", "40", "110", "120", "120", "120", "115", "110", "95", "60")
BODY: tuple[Part, ...] = (
    P("Handout for visitors of the North Pit mine."),
    P("Sample Copper Co. is building the North Pit mine. The first copper is planned for the "
      "middle of 2028."),
    Break(),
    H("The company"),
    P("The company has 210 million shares, fully diluted."),
    P("It owns all of the North Pit mine and has no partner in it."),
    Break(),
    H("Mine plan"),
    T("Payable copper by year", (("Year", *YEARS), ("Payable copper, million pounds", *OUTPUT))),
    P("Mining starts in the south of the pit and reaches the main zone in the third year."),
    Break(),
    H("Capital plan and cost"),
    P("Building the mine takes $420 million in 2027 and $180 million in 2028. After that, "
      "sustaining capital is $45 million a year, and $15 million in 2036."),
    P("We plan for a cash cost of $2.10 a pound over the life of the mine."),
    Break(),
    H("Power and water"),
    P("Power comes from the grid line that is finished in early 2028. A diesel plant of 20 "
      "megawatts stays as a reserve."),
    P("The water permit is the last one that the mine still needs."),
)  # fmt: skip


def handout() -> tuple[bytes, bytes]:
    report = Report(
        document_id="handout",
        title="North Pit mine",
        doc_kind="handout",
        research_area="",
        published_at="2026-12-12T00:00:00Z",
        analyst_key="",
        region="",
        body=BODY,
    )
    layout = Layout()
    layout.title(report.title)
    for part in report.body:
        layout.part(part)
    count = len(layout.pages)
    streams, elements = [], []
    for number, operations in enumerate(layout.pages, start=1):
        footer = f"North Pit mine | Page {number} of {count}"
        frame = [
            f"BT /{REGULAR} 8 Tf {LEFT} 40 Td ({footer}) Tj ET",
            f"0.4 w {LEFT} 750 m {PAGE_WIDTH - LEFT} 750 l S",
        ]
        streams.append("\n".join(frame + operations))
        elements += [element for element in layout.elements if element.page == number]
        elements.append(Element("page_footer", number, footer))
    document = json.loads(parsed(elements, count))
    document["elements"] = [{**one, "image": None} for one in document["elements"]]
    return pdf(report, streams), (json.dumps(document, indent=1) + "\n").encode()


def main() -> None:
    TARGET.mkdir(exist_ok=True)
    file, elements = handout()
    (TARGET / "handout.pdf").write_bytes(file)
    (TARGET / "handout.parsed.json").write_bytes(elements)
    # The same file for the fake parser, so that the handout can be added as a note of one's own.
    kept = FIXTURES / "parsed" / "notes"
    kept.mkdir(exist_ok=True)
    (kept / f"{hashlib.sha256(file).hexdigest()}.json").write_bytes(elements)


if __name__ == "__main__":
    main()
