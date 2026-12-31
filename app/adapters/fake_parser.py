"""The fake parser.

It returns the stored elements of `<parsed_dir>/<sha256 of the PDF>.json`.
Rules: docs/specs/02-interfaces-and-fakes.md.
"""

import asyncio
import hashlib
import json
from pathlib import Path

from contracts.ports import ParsedDocument, ParsedElement, Unavailable


class FakeParser:
    def __init__(self, parsed_dir: Path) -> None:
        self.parsed_dir = parsed_dir

    async def parse(self, pdf: bytes) -> ParsedDocument:
        name = f"{hashlib.sha256(pdf).hexdigest()}.json"
        # The folder `notes` holds a file that is no report: the handout of the sample notes.
        for file in (self.parsed_dir / name, self.parsed_dir / "notes" / name):
            if file.is_file():
                stored = json.loads(await asyncio.to_thread(file.read_bytes))
                break
        else:
            raise Unavailable(f"No parsed elements are stored: {name}")
        elements = tuple(
            ParsedElement(**{**element, "rows": rows and tuple(tuple(row) for row in rows)})
            for element in stored["elements"]
            for rows in [element["rows"]]
        )
        return ParsedDocument(**{**stored, "elements": elements})
