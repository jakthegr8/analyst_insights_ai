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
        file = self.parsed_dir / f"{hashlib.sha256(pdf).hexdigest()}.json"
        try:
            stored = json.loads(await asyncio.to_thread(file.read_bytes))
        except FileNotFoundError as fault:
            raise Unavailable(f"No parsed elements are stored: {file.name}") from fault
        elements = tuple(
            ParsedElement(**{**element, "rows": rows and tuple(tuple(row) for row in rows)})
            for element in stored["elements"]
            for rows in [element["rows"]]
        )
        return ParsedDocument(**{**stored, "elements": elements})
