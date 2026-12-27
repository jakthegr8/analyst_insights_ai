"""The texts that a model writes at load: descriptions and one summary. Code checks each.

Rules: docs/specs/04-loading.md, "Model-written text is checked before it is stored".
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from app import prompts
from app.answer.numbers import number_fault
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


async def summarise(
    title: str, passages: Mapping[str, Mapping[str, Any]]
) -> tuple[str | None, str]:
    """A summary and "", or None and why: `unavailable`, `number` or `support`.

    `passages`: what it is written from and checked against, each with its `section`, as
    `number_fault` reads them.
    """
    evidence = [passage["answer_text"] for passage in passages.values()]
    data: dict[str, Any] = {"title": title, "text": "\n".join(evidence)}
    try:
        for _ in range(2):
            written = sentences(
                await _write("summariser", data, settings.generated_summary_max_tokens)
            )
            if not written:
                return None, "unavailable"
            faults = [number_fault(sentence, passages, []) for sentence in written]
            if not (unknown := [fault for fault in faults if fault]):
                break
            # The second try names the numbers and the periods that the text does not hold.
            data = {**data, "not_in_text": unknown}
        # What the second try still states wrongly goes, sentence by sentence. A summary that
        # loses more than a third is none.
        if 3 * len(unknown) > len(written):
            return None, "number"
        summary = " ".join(s for s, fault in zip(written, faults, strict=True) if not fault)
        # One call for the whole summary: a call for each sentence would send the text of the
        # report to the model that many times.
        if await ports().models.support(summary, evidence) < settings.support_pass:
            return None, "support"
        return summary, ""
    except Unavailable:
        return None, "unavailable"
