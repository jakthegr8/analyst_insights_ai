"""The texts that a model writes at load: descriptions and one summary. Code checks each.

Rules: docs/specs/04-loading.md, "Model-written text is checked before it is stored".
"""

import json
import re
from collections.abc import Sequence
from typing import Any, Literal

from app import prompts
from app.loading.split import sentences
from app.ports import ports
from app.settings import settings
from contracts.ports import ParsedElement, Unavailable

_REPLY = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text"],
    "properties": {"text": {"type": "string"}},
}

# A number with the letters, the currency sign and the unit that stand at it.
_NUMBER = re.compile(
    r"(?:US)?[$€£]?\w*\d(?:\w|[.,](?=\d))*"
    r"(?:\s?(?:%|(?:percentage points?|percent|per cent|points?|pp|bps?|basis[ -]points?"
    r"|million|billion|mn|bn|m|x)\b))?",
    re.I,
)


async def _write(
    role: Literal["describer", "summariser"],
    data: dict[str, Any],
    limit: int,
    images: Sequence[bytes] = (),
) -> str:
    """The reply of the model, cut at a sentence end to the limit of tokens."""
    _, system = prompts.system_prompt(role)
    user = json.dumps(data, ensure_ascii=False)
    models = ports().models
    reply = await models.structured(role, system, user, _REPLY, images=images)
    kept = ""
    for sentence in sentences(reply.data["text"]):
        longer = f"{kept} {sentence}".strip()
        if await models.count_tokens(longer) > limit:
            break
        kept = longer
    return kept


async def describe(element: ParsedElement, caption: str) -> str | None:
    """The description of a table or a chart. None when the describer gives none."""
    if element.rows:
        data: dict[str, Any] = {
            "title": caption,
            "rows": element.rows,
            "header_rows": element.header_rows,
        }
    else:
        data = {"caption": caption}
    images = (element.image,) if element.image else ()
    try:
        # The limit is that of a chart. The specification gives none for a table.
        limit = settings.chart_description_max_tokens
        return await _write("describer", data, limit, images) or None
    except Unavailable:
        return None


def _numbers(text: str) -> set[str]:
    """`$1,240 million` as `$1240million`; an estimate year `2026E` as `2026`."""
    found = (re.sub(r"[\s,]", "", match[0]).lower() for match in _NUMBER.finditer(text))
    return {re.sub(r"^(\d{4})e$", r"\1", number) for number in found}


async def summarise(title: str, text: str, evidence: Sequence[str]) -> tuple[str | None, str]:
    """A summary and "", or None and why: `unavailable`, `number` or `support`.

    shortcut: a number passes only as the report writes it, with its unit. A summary that changes
    a scale is rejected. Use the number check of the answer path when it can be shared.
    """
    try:
        limit = settings.generated_summary_max_tokens
        data: dict[str, Any] = {"title": title, "text": text}
        known = {number for held in evidence for number in _numbers(held)}
        for _ in range(2):
            summary = await _write("summariser", data, limit)
            if not summary:
                return None, "unavailable"
            if not (unknown := _numbers(summary) - known):
                break
            # A model writes a period or a unit in its own form (`Q4` for `4Q25`): the second
            # try names the forms that the text does not hold.
            data = {**data, "not_in_text": sorted(unknown)}
        else:
            return None, "number"
        # One call for the whole summary: a call for each sentence would send the text of the
        # report to the model that many times.
        if await ports().models.support(summary, evidence) < settings.support_pass:
            return None, "support"
        return summary, ""
    except Unavailable:
        return None, "unavailable"
