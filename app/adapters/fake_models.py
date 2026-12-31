"""The fake models: canned replies first, then one rule per call.

Canned replies and pattern files are in `models_dir`. Rules:
docs/specs/02-interfaces-and-fakes.md.

The user prompt of every role is one JSON object, so that a rule can read it. The instructions
are in the system prompt. Write it with `json.dumps(..., ensure_ascii=False)`: the `match` text
of a canned reply is looked for in the prompt as it stands. The rules read these names; a prompt
may hold more:

    router      question, companies: [{company_key, match: "strong" or "weak"}]
    planner     question, companies: [{company_key}]
    writer      passages: [{passage_id, answer_text, view}], best first
    suggester   companies: [{name}], passages: [{passage_id}]
    describer   a table: rows, header_rows. A chart: caption. The first pages: sectors, text
    summariser  text. The results of a report: pages. The inputs of a model: inputs,
                passages: [{passage_id, text}]

The replies are `router_output`, `plan` and `claim` of contracts/schemas/answer.schema.json,
`{"candidates": [suggestion_candidate]}` for the suggester, and `{"text": "..."}` for the
describer and the summariser. For the first pages of a report the describer states nothing, and for
its results the summariser.

For tests: `calls` holds each call as (role or call name, user prompt or text), in order.
`unavailable` takes the same names. `canned[role]` is the list of the canned rows of a role.

shortcut: a canned reply is not checked against the schema, because the schema checker is a
development package. The test of the canned files checks them.
"""

import hashlib
import json
import math
import re
from collections import Counter
from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any, get_args

from app.settings import settings
from contracts.ports import (
    PersonalDataResult,
    PersonalDataSpan,
    Role,
    ShieldResult,
    StreamItem,
    StructuredReply,
    Unavailable,
    Usage,
)

_CLAIM_MAX_CHARS = 600  # `claim.text` of answer.schema.json

# A sentence ends at a line end, or at a full stop before a capital, a digit or a quotation
# mark. "Sample Rail Co. (ZZRL)" and "Sample Rail Co. Volumes" are not cut.
_SENTENCE_END = re.compile(
    r"\s*\n\s*|(?<=[.!?])(?<!\bCo\.)(?<!\bInc\.)(?<!\bLtd\.)(?<!\bCorp\.)\s+(?=[A-Z0-9$\"“])"
)

# Kind, sentence form, and the fact types that the question asks for.
_SUGGESTIONS: tuple[tuple[str, str, list[str]], ...] = (
    ("deepen", "What drives the published view on {}?", []),
    ("compare", "How does {} differ from other companies in its sector?", []),
    ("quantify", "Which price target does the latest report give for {}?", ["price_target"]),
    ("challenge", "Which risks do the reports list for {}?", []),
)


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _tokens(text: str) -> int:
    return math.ceil(len(text.split()) * 13 / 10)


def _sentences(text: str) -> list[str]:
    return [sentence for sentence in _SENTENCE_END.split(text.strip()) if sentence]


def _passes_check_digit(digits: str) -> bool:
    doubled = (sum(divmod(int(digit) * 2, 10)) for digit in digits[-2::-2])
    return (sum(doubled) + sum(int(digit) for digit in digits[::-2])) % 10 == 0


def _card_numbers(text: str) -> list[PersonalDataSpan]:
    """13 to 19 digits that pass the check-digit test. One space, hyphen or dot may part two groups.

    Every row of groups is tried, longest first, so that a number before the card hides nothing.
    """
    groups = [found.span() for found in re.finditer(r"\d+", text)]
    spans = []
    for first, (start, _) in enumerate(groups):
        ends = []
        # A card number has at most 19 digits, so at most 19 groups. Without this limit, a long
        # row of single digits holds up the server for seconds.
        for place, (group_start, end) in enumerate(groups[first : first + 19], start=first):
            if place > first and text[groups[place - 1][1] : group_start] not in (" ", "-", "."):
                break
            ends.append(end)
        for end in reversed(ends):
            digits = re.sub(r"[ .-]", "", text[start:end])
            if 13 <= len(digits) <= 19 and _passes_check_digit(digits):
                spans.append(PersonalDataSpan(start, end, "card_number"))
                break
    return spans


def _router(prompt: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "type": "report_question",
        "companies": [c["company_key"] for c in prompt["companies"] if c["match"] == "strong"],
        "unresolved_mentions": [],
        "period": None,
        "metric": None,
        "document_ref": None,
        "scope": "firm_first",
        "time_intent": "history",
        "standalone_question": prompt["question"],
        "lookup": None,
        "list_owner": None,
        "analyst_ref": None,
        "sectors": [],
        "ratings": [],
    }


def _planner(prompt: Mapping[str, Any]) -> dict[str, Any]:
    # A plan has 1 to 4 steps: one step without a company when the question names none.
    keys = [[c["company_key"]] for c in prompt["companies"]][:4] or [[]]
    return {
        "steps": [
            {
                "step_id": f"s{number}",
                "kind": "search",
                "question": prompt["question"],
                "companies": companies,
                "lookup": None,
                "depends_on": [],
            }
            for number, companies in enumerate(keys, start=1)
        ]
    }


def _suggester(prompt: Mapping[str, Any]) -> dict[str, Any]:
    company = prompt["companies"][0]["name"] if prompt["companies"] else "this topic"
    passage_ids = [passage["passage_id"] for passage in prompt["passages"][:1]]
    return {
        "candidates": [
            {
                "kind": kind,
                "text": form.format(company),
                "passage_ids": passage_ids,
                "fact_types": list(fact_types),
            }
            for kind, form, fact_types in _SUGGESTIONS
        ]
    }


def _describer(prompt: Mapping[str, Any]) -> dict[str, Any]:
    if "sectors" in prompt:  # the first pages of a report: the fake states nothing
        return {}
    rows = prompt.get("rows")
    if not rows:
        return {"text": prompt["caption"]}
    header = [cell for row in rows[: prompt["header_rows"]] for cell in row if cell]
    columns = max(len(row) for row in rows)
    text = f"Table with {len(rows)} rows and {columns} columns: {', '.join(header)}"
    return {"text": text.strip()}


# For each input of a NAV model: a word that the line has, and the form of its amounts. The group
# `year` is there when the line names the year of the amount.
_AMOUNTS = (
    ("output", "payable", r"(?P<number>\d+) million pounds(?: in (?P<year>\d{4}))?"),
    ("price", "price", r"\$(?P<number>[\d.]*\d) a pound"),
    ("unit_cost", "cost", r"\$(?P<number>[\d.]*\d) a pound"),
    (
        "capital_spending",
        "capital",
        r"\$(?P<number>\d+) million (?:a year|in (?P<year>\d{4}))",
    ),
    ("tax_rate", "tax", r"(?P<number>\d+)%"),
    ("discount_rate", "discount", r"(?P<number>\d+)%"),
    ("net_debt", "net debt", r"\$(?P<number>\d+) million"),
    ("shares", "shares", r"(?P<number>\d+) million shares"),
)


def _statements(passage: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The values of the inputs of a model that a passage states."""
    found, years = [], []
    for line in passage["text"].splitlines():
        cells = line.split(" | ")
        if len(cells) > 2 and all(re.fullmatch(r"\d{4}", cell) for cell in cells[1:]):
            years = cells[1:]
        for name, word, form in _AMOUNTS:
            if word not in line.lower():
                continue
            amounts = [
                {"number": m["number"], "year": int(year) if year else None}
                for m in re.finditer(form, line)
                for year in [m.groupdict().get("year")]
            ]
            if years and len(years) == len(cells) - 1:
                amounts = [
                    {"number": number, "year": int(year)}
                    for number, year in zip(cells[1:], years, strict=True)
                ]
            if amounts:
                found.append(
                    {
                        "input": name,
                        "passage_id": passage["passage_id"],
                        "quote": line,
                        "amounts": amounts,
                    }
                )
    return found


def _summariser(prompt: Mapping[str, Any]) -> dict[str, Any]:
    if "inputs" in prompt:  # the inputs of a NAV model
        return {"found": [f for p in prompt["passages"] for f in _statements(p)]}
    if "pages" in prompt:  # the results of a report: the fake states nothing
        return {}
    summary = ""
    for sentence in _sentences(prompt["text"]):
        longer = f"{summary} {sentence}".strip()
        if _tokens(longer) > settings.generated_summary_max_tokens:
            break
        summary = longer
    return {"text": summary}


def _writer(prompt: Mapping[str, Any]) -> list[dict[str, Any]]:
    claims = []
    for passage in prompt["passages"]:
        sentences = _sentences(passage["answer_text"])
        if not sentences:  # a chart has no answer text
            continue
        text = sentences[0]
        if len(text) > _CLAIM_MAX_CHARS:
            text = text[:_CLAIM_MAX_CHARS].rsplit(maxsplit=1)[0]
        key = passage["passage_id"]
        claims.append(
            {
                "text": text,
                "passage_ids": [key],
                "fact_ids": [],
                "view": "firm" if passage["view"] == "mixed" else passage["view"],
            }
        )
    return claims


_RULES = {
    "router": _router,
    "planner": _planner,
    "suggester": _suggester,
    "describer": _describer,
    "summariser": _summariser,
}


class FakeModels:
    def __init__(self, models_dir: Path, *, unavailable: Collection[str] = ()) -> None:
        self.models_dir = models_dir
        self.unavailable = frozenset(unavailable)
        # shortcut: the list grows until a restart; cap it if the fake ever runs for long.
        self.calls: list[tuple[str, str]] = []
        self.canned: dict[str, list[dict[str, Any]]] = {}
        for role in get_args(Role):
            file = models_dir / f"{role}.jsonl"
            lines = file.read_text().splitlines() if file.exists() else []
            self.canned[role] = [json.loads(line) for line in lines if line.strip()]
        self._attack_phrases = [phrase.lower() for phrase in self._lines("attack_phrases.txt")]
        self._personal_patterns = [
            (category, re.compile(pattern))
            for category, pattern in (
                line.split("\t", 1) for line in self._lines("personal_patterns.txt")
            )
        ]

    def _lines(self, name: str) -> list[str]:
        lines = (self.models_dir / name).read_text().splitlines()
        return [line for line in lines if line.strip() and not line.startswith("#")]

    def _called(self, name: str, text: str) -> None:
        self.calls.append((name, text))
        if name in self.unavailable:
            raise Unavailable(f"The fake model is switched off: {name}")

    def _canned_reply(self, role: Role, user: str) -> Any:
        return next((row["reply"] for row in self.canned[role] if row["match"] in user), None)

    def _usage(self, system: str, user: str, reply: Any) -> Usage:
        return Usage(
            model="fake",
            model_version="1",
            input_tokens=_tokens(system) + _tokens(user),
            output_tokens=_tokens(json.dumps(reply)),
        )

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self._called("embed", "\n".join(texts))
        vectors = []
        for text in texts:
            vector = [0.0] * settings.embedding_dimensions
            for word, count in Counter(words(text)).items():
                # Not `hash()`: its value changes from run to run.
                place = int.from_bytes(hashlib.sha256(word.encode()).digest()[:8])
                vector[place % len(vector)] += count
            size = math.hypot(*vector) or 1.0
            vectors.append([value / size for value in vector])
        return vectors

    async def count_tokens(self, text: str) -> int:
        self._called("count_tokens", text)
        return _tokens(text)

    async def structured(
        self,
        role: Role,
        system: str,
        user: str,
        schema: Mapping[str, Any],
        *,
        images: Sequence[bytes] = (),
    ) -> StructuredReply:
        self._called(role, user)
        reply = self._canned_reply(role, user)
        if reply is None:
            if role not in _RULES:
                raise ValueError(f"The fake has no rule for `structured` with the role {role!r}")
            reply = _RULES[role](json.loads(user))
        return StructuredReply(data=reply, usage=self._usage(system, user, reply))

    async def stream_items(
        self, role: Role, system: str, user: str, item_schema: Mapping[str, Any]
    ) -> AsyncIterator[StreamItem]:
        self._called(role, user)
        reply = self._canned_reply(role, user)
        if reply is None:
            if role != "writer":
                raise ValueError(f"The fake has no rule for `stream_items` with the role {role!r}")
            reply = _writer(json.loads(user))
        for item in reply:
            yield StreamItem(data=item)
        yield StreamItem(data=None, usage=self._usage(system, user, reply))

    async def support(self, claim: str, passages: Sequence[str]) -> float:
        self._called("support", claim)
        if any(claim in passage for passage in passages):
            return 1.0
        stated = set(words(claim))
        held = {word for passage in passages for word in words(passage)}
        return len(stated & held) / len(stated) if stated else 0.0

    async def shield(self, question: str, documents: Sequence[str] = ()) -> ShieldResult:
        self._called("shield", question)

        def attack(text: str) -> bool:
            return any(phrase in text.lower() for phrase in self._attack_phrases)

        return ShieldResult(attack(question), tuple(attack(document) for document in documents))

    async def personal_data(self, text: str) -> PersonalDataResult:
        self._called("personal_data", text)
        found = _card_numbers(text) + [
            PersonalDataSpan(*match.span(), category)
            for category, pattern in self._personal_patterns
            for match in pattern.finditer(text)
        ]
        spans: list[PersonalDataSpan] = []
        for span in sorted(found, key=lambda span: (span.start, -span.end)):
            if spans and span.start < spans[-1].end:
                # Two findings that overlap become one, so that no digit of either is left.
                last = spans.pop()
                span = PersonalDataSpan(last.start, max(last.end, span.end), last.category)
            spans.append(span)
        return PersonalDataResult(tuple(spans))
