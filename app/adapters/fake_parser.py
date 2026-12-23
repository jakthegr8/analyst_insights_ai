"""The fake parser. Stub: S1 builds it.

It returns the stored elements of `<parsed_dir>/<sha256 of the PDF>.json`.
Rules: docs/specs/02-interfaces-and-fakes.md.
"""

from pathlib import Path

from contracts.ports import ParsedDocument


class FakeParser:
    def __init__(self, parsed_dir: Path) -> None:
        self.parsed_dir = parsed_dir

    async def parse(self, pdf: bytes) -> ParsedDocument:
        raise NotImplementedError("S1 builds the fake parser")
