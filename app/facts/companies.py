"""Company matching. Stub: S4 builds it (decision D-17).

The matching rule: docs/specs/06-answering.md. The loader, the question checks
and the sentence checks all call `find_companies`.
"""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class CompanyMention:
    start: int  # index of the first character of the mention in the text
    end: int  # index after its last character
    text: str  # the mention as written
    company_keys: tuple[str, ...]  # every company that it matches; more than one needs a choice
    strength: Literal["strong", "weak"]


def find_companies(text: str) -> list[CompanyMention]:
    """Every mention of a company of the company list in `text`, in text order."""
    raise NotImplementedError("S4 builds find_companies")
