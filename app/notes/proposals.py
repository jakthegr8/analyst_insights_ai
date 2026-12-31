"""Values for the inputs of a model, from the notes of its owner. The owner approves each one.

A model of language only points at a statement. Code keeps it when the passage prints the number,
with its unit, for that input. Rules: docs/specs/19-notes-and-drafts.md.
"""

import asyncio
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Annotated, Any

from pydantic import Field, StringConstraints

from app import clock
from app.facts import companies as matching
from app.models.base import Model
from app.models.notes import (
    InputName,
    ModelInput,
    NavModel,
    NoteQuote,
    Proposal,
    RefusedValue,
)
from app.notes import index, nav, store
from app.notes.places import nearest, place
from app.notes.store import Shelf
from app.policy import snapshot as policy
from app.ports import ports
from app.prompts import system_prompt
from app.settings import settings
from contracts.ports import SearchHit, Usage

# What the search looks for, and what the prompt says of each input.
_MEANING: dict[InputName, str] = {
    "output": "payable output or production of the mine in each year",
    "price": "price of the metal for one unit",
    "unit_cost": "operating cost or cash cost for one unit of the metal",
    "capital_spending": "capital spending, capex, sustaining capital in each year",
    "tax_rate": "tax rate on profit",
    "discount_rate": "discount rate for the cash flows",
    "net_debt": "net debt or net cash of the company",
    "shares": "number of diluted shares of the company",
}
# Words of which the passage has one, so that a number of something else is not taken.
_WORDS: dict[InputName, re.Pattern[str]] = {
    "output": re.compile(r"\b(?:output|produc\w+|payable)\b", re.I),
    "price": re.compile(r"\bprices?\b", re.I),
    "unit_cost": re.compile(r"\bcosts?\b", re.I),
    "capital_spending": re.compile(r"\b(?:capital|capex|spend\w*|invest\w*)\b", re.I),
    "tax_rate": re.compile(r"\btax\w*\b", re.I),
    "discount_rate": re.compile(r"\bdiscount\w*\b", re.I),
    "net_debt": re.compile(r"\b(?:debt|cash)\b", re.I),
    "shares": re.compile(r"\bshares?\b", re.I),
}


class _Amount(Model):
    number: Annotated[str, StringConstraints(max_length=30)]
    year: int | None


class _Found(Model):
    input: InputName
    passage_id: str
    quote: Annotated[str, StringConstraints(max_length=600)]
    amounts: list[_Amount] = Field(max_length=40)


class _Reply(Model):
    found: list[_Found] = Field(max_length=60)


# --- What a passage prints ---------------------------------------------------------------

_SCALES = {
    "thousand": 1e-3, "k": 1e-3,
    "million": 1.0, "millions": 1.0, "mn": 1.0, "mm": 1.0, "m": 1.0,
    "billion": 1e3, "billions": 1e3, "bn": 1e3, "b": 1e3,
}  # fmt: skip
_CURRENCIES = {
    "us$": "USD", "usd": "USD", "c$": "CAD", "cad": "CAD", "a$": "AUD", "aud": "AUD",
    "£": "GBP", "gbp": "GBP", "€": "EUR", "eur": "EUR",
    "$": "$", "dollar": "$", "dollars": "$",
}  # fmt: skip
_DOLLARS = {"USD", "CAD", "AUD"}
_UNITS = {
    **dict.fromkeys(("lb", "lbs", "pound", "pounds", "mlb", "mlbs"), "lb"),
    **dict.fromkeys(("oz", "ounce", "ounces", "koz", "moz"), "oz"),
    **dict.fromkeys(("t", "tonne", "tonnes", "ton", "tons", "kt", "mt"), "t"),
    **dict.fromkeys(("kg", "kilogram", "kilograms", "kilo", "kilos"), "kg"),
    **dict.fromkeys(("g", "gram", "grams"), "g"),
}
_UNIT_SCALES = {"mlb": 1.0, "mlbs": 1.0, "moz": 1.0, "mt": 1.0, "koz": 1e-3, "kt": 1e-3}
_BEFORE = re.compile(r"(US\$|C\$|A\$|USD|CAD|AUD|GBP|EUR|\$|£|€)\s?-?\(?$", re.I)
_AFTER = re.compile(r"\s?-?([A-Za-z%¢]+)")
_PER = re.compile(r"\s?(?:/|per\b|an?\b|for (?:each|one)\b)\s?([A-Za-z]+)", re.I)
_PERCENT = re.compile(r"\s?(?:%|per ?cent\b|percent\b)", re.I)
_EACH_YEAR = re.compile(r"\b(?:an?|per|each|every) year\b|\b(?:annual|yearly)", re.I)
_CENTS = re.compile(r"\s?(?:¢|cents?\b)", re.I)


@dataclass(frozen=True)
class Printed:
    """A number of a quote with what stands beside it."""

    value: float
    scale: float | None  # to millions. None: no scale is printed
    currency: str | None  # `$` for a dollar of no named country
    unit: str | None  # the unit of the metal after the number, or after "per"
    percent: bool
    cents: bool


def printed(quote: str, number: str) -> Printed | None:
    """The number as the quote prints it, or None when the quote does not print it."""
    number = number.strip().lstrip("-(").rstrip(")")
    if not re.fullmatch(r"\d[\d,]*(?:\.\d+)?|\.\d+", number):
        return None
    found = re.search(rf"(?<![\d.,]){re.escape(number)}(?![\d]|[.,]\d)", quote)
    if not found:
        return None
    before, after = quote[: found.start()], quote[found.end() :]
    currency = _BEFORE.search(before)
    code = _CURRENCIES[currency[1].lower()] if currency else None
    percent, cents = bool(_PERCENT.match(after)), bool(_CENTS.match(after))
    scale, unit = None, None
    for _ in range(4):  # a scale, a currency, "payable" or the unit, in any order
        word = _AFTER.match(after)
        if not word:
            break
        one = word[1].lower()
        if one in _SCALES and scale is None:
            scale = _SCALES[one]
        elif one in _CURRENCIES and code is None:
            code = _CURRENCIES[one]
        elif one in _UNITS:
            unit = _UNITS[one]
            scale = _UNIT_SCALES.get(one, scale)
            break
        elif one not in ("payable", "of", "diluted", "cents", "cent"):
            break
        after = after[word.end() :]
    if (per := _PER.match(after)) and per[1].lower() in _UNITS:
        unit = _UNITS[per[1].lower()]
    return Printed(float(number.replace(",", "")), scale, code, unit, percent, cents)


def _cells(row: str) -> list[str]:
    return [cell.strip() for cell in row.split("|")]


def _of_label(label: str) -> Printed:
    """What the first cell of a row says about its numbers: `Payable copper, million pounds`."""
    words = [word.lower() for word in re.findall(r"(?:US|C|A)\$|[$£€%]|[A-Za-z]+", label)]
    units = [word for word in words if word in _UNITS]
    scales = [_SCALES[word] for word in words if word in _SCALES]
    scales += [_UNIT_SCALES[word] for word in units if word in _UNIT_SCALES]
    return Printed(
        value=0,
        scale=scales[0] if scales else None,
        currency=next((_CURRENCIES[word] for word in words if word in _CURRENCIES), None),
        unit=_UNITS[units[0]] if units else None,
        percent="%" in words or "percent" in words,
        cents=False,
    )


def _is_in_column(text: str, cells: list[str], amount: _Amount) -> bool:
    """Whether the number of a row stands under its year in the header of the table."""
    for line in text.splitlines():
        heads = _cells(line)
        if len(heads) == len(cells):
            for head, cell in zip(heads, cells, strict=True):
                if head.startswith(str(amount.year)):
                    return amount.number in cell
    return False


def _currency_fits(code: str, model: NavModel) -> bool:
    # A bare `$` is the dollar of the model: a note of a Canadian company seldom writes C$.
    return code == model.currency or (code == "$" and model.currency in _DOLLARS)


def _value(name: InputName, one: Printed, quote: str, model: NavModel) -> float | str | None:
    """The value in the unit of the input, the reason of a refusal, or None: not for this input."""
    if name in ("tax_rate", "discount_rate"):
        return one.value if one.percent else None
    if one.percent:
        return None
    if name == "output":
        if one.unit is None or one.currency:
            return None
        if one.unit != model.unit:
            return "unit"
        # With no scale the number counts single units.
        return one.value * (1e-6 if one.scale is None else one.scale)
    if name == "shares":
        if one.currency or one.unit:
            return None
        return one.value * (1e-6 if one.scale is None else one.scale)
    if one.cents and one.unit:
        return "unit"  # cents are not converted either
    if one.currency is None:
        return None
    if name in ("price", "unit_cost"):
        if one.unit is None or one.scale is not None:
            return None
        if not _currency_fits(one.currency, model):
            return "currency"
        return one.value if one.unit == model.unit else "unit"
    if one.unit:  # a cost for one unit is no capital spending and no debt
        return None
    if not _currency_fits(one.currency, model):
        return "currency"
    value = one.value * (1e-6 if one.scale is None else one.scale)
    is_cash = name == "net_debt" and re.search(r"\bnet cash\b", quote, re.I)
    return -value if is_cash else value


def _plain(text: str) -> str:
    return " ".join(text.split())


def _statement(quote: str) -> str:
    """The words that state the value. The model often gives a row together with the header of its
    table: then the row alone, and the header is read from the passage."""
    lines = [line for line in quote.splitlines() if line.strip()]
    if len(lines) == 2 and all("|" in line for line in lines):
        return _plain(lines[1])
    return _plain(quote)


def read_statement(
    found: _Found, text: str, model: NavModel
) -> list[float | None] | str | None:
    """The values of a statement, the reason why it is refused, or None when it does not hold."""
    quote = _statement(found.quote)
    if not quote or quote not in _plain(text) or not _WORDS[found.input].search(text):
        return None
    cells = _cells(quote)
    label = _of_label(cells[0]) if len(cells) > 1 else None
    years: dict[int, float] = {}
    rest: float | None = None
    spread: float | None = None
    for amount in found.amounts:
        number = printed(quote, amount.number)
        if number and label:
            number = replace(
                number,
                scale=label.scale if number.scale is None else number.scale,
                currency=number.currency or label.currency,
                unit=number.unit or label.unit,
                percent=number.percent or label.percent,
            )
            if amount.year is not None and not _is_in_column(text, cells, amount):
                return None
        value = _value(found.input, number, quote, model) if number else None
        if value is None or isinstance(value, str):
            return value
        value = round(value, 9)  # 0.1 thousand is no 0.00010000000000000002 million
        if amount.year is None:
            if rest is not None and rest != value:
                return None  # two values for the same years
            rest = value
        elif model.first_year <= amount.year < model.first_year + model.years:
            # The year stands in the text too: the header of a table, or the sentence. Or the
            # model wrote out "$45 million a year" for each year: then that is one value.
            if str(amount.year) not in text:
                if label or not _EACH_YEAR.search(quote) or spread not in (None, value):
                    return None
                spread = value
            years[amount.year] = value
    values: list[float | None] | None
    if not years:
        values = None if rest is None else [rest]
    elif found.input not in nav.BY_YEAR:
        return None
    else:
        values = [years.get(model.first_year + n, rest) for n in range(model.years)]
    if values is None or not nav.is_valid(found.input, values, model.years):
        return None
    return values


# --- The run -------------------------------------------------------------------------------


async def _passages(held: Shelf, model: NavModel) -> list[SearchHit]:
    """The best passages for each input, on the company of the model, each once."""
    asked = [f"{meaning} {model.metal}" for meaning in _MEANING.values()]
    vectors = await ports().models.embed(asked)
    key = model.company.company_key
    results = await asyncio.gather(
        *(
            index.query(held.owner, text, vector, company_key=key)[0]
            for text, vector in zip(asked, vectors, strict=True)
        )
    )
    # shortcut: the best passages for each input and no gate: code checks every number after it.
    kept: dict[str, SearchHit] = {}
    for hits in results:
        for hit in hits[: settings.notes_passages_for_inputs]:
            passage = hit.passage
            note = held.notes.get(passage["document_id"])
            if note is None or note.deleted_at or note.version != passage["version"]:
                continue
            words = f"{passage['title']}\n{passage['answer_text']}"
            if matching.names_restricted(policy.current_snapshot(), words):
                continue
            kept.setdefault(passage["passage_id"], hit)
    return list(kept.values())


def _prompt(model: NavModel, names: dict[str, SearchHit]) -> str:
    return json.dumps(
        {
            "model": {
                "company": model.company.name,
                "metal": model.metal,
                "unit": model.unit,
                "currency": model.currency,
                "first_year": model.first_year,
                "last_year": model.first_year + model.years - 1,
            },
            "inputs": [{"name": name, "meaning": text} for name, text in _MEANING.items()],
            "passages": [
                {
                    "passage_id": name,
                    "note": hit.passage["title"],
                    "text": hit.passage["answer_text"],
                }
                for name, hit in names.items()
            ],
        },
        ensure_ascii=False,
    )


async def look(
    held: Shelf, model: NavModel
) -> tuple[list[ModelInput], list[RefusedValue], Usage | None]:
    """The inputs of the model with what the notes give. Nothing is approved, and an input that
    the owner approved or typed stays as it is."""
    hits = await _passages(held, model)
    proposals: dict[InputName, list[Proposal]] = {name: [] for name in nav.INPUTS}
    refused: list[RefusedValue] = []
    usage = None
    if hits:
        names = {f"p{number}": hit for number, hit in enumerate(hits, start=1)}
        _, system = system_prompt("inputs")
        reply = await ports().models.structured(
            "summariser", system, _prompt(model, names), _Reply.model_json_schema()
        )
        usage = reply.usage
        for found in _Reply.model_validate(reply.data).found if reply.data else []:
            hit = names.get(found.passage_id)
            if hit is None:
                continue
            values = read_statement(found, _text(hit.passage), model)
            if values is None:
                continue
            source = _source(held, hit.passage, found.quote)
            if isinstance(values, str):
                reason: Any = values
                one = RefusedValue(name=found.input, reason=reason, source=source)
                if one not in refused:
                    refused.append(one)
            elif all(
                (p.values, p.source.note_id) != (values, source.note_id)
                for p in proposals[found.input]
            ):
                proposals[found.input].append(Proposal(values=values, source=source))
    inputs = [_with(one, proposals[one.name]) for one in model.inputs]
    waiting = {one.name for one in inputs if one.state not in ("approved", "typed")}
    return inputs, [one for one in refused if one.name in waiting], usage


def _text(passage: Any) -> str:
    """The words of the passage with its heading: the unit of a table often stands there."""
    return f"{passage['text']}\n{passage['answer_text']}"


def _source(held: Shelf, passage: Any, quote: str) -> NoteQuote:
    note = held.notes[passage["document_id"]]
    page_from, page_to = passage["page_from"], passage["page_to"]
    if line := nearest(note, page_from, page_to, quote):
        page_from = page_to = line[0]
    return NoteQuote(
        note_id=note.note_id,
        title=note.title,
        event_date=note.event_date,
        place=place(note, page_from, page_to),
        quote=_statement(quote),
    )


def _with(one: ModelInput, found: Sequence[Proposal]) -> ModelInput:
    if one.state in ("approved", "typed"):
        return one
    newest = sorted(found, key=lambda proposal: proposal.source.event_date, reverse=True)
    state = "proposed" if newest else "blank"
    return one.model_copy(
        update={"state": state, "proposals": newest, "values": [None], "source": None}
    )


async def update(held: Shelf, model_id: str) -> tuple[NavModel | None, Usage | None]:
    """Look in the notes, and store what they give. None: the model is gone since."""
    model = held.models[model_id]
    looked, refused, usage = await look(held, model)
    async with held.lock:
        now = held.models.get(model_id)
        if now is None:
            return None, usage
        by_name = {one.name: one for one in looked}
        alive = {key for key, note in held.notes.items() if not note.deleted_at}
        inputs = []
        for one in now.inputs:
            # The owner may have typed a value or deleted a note while the notes were read.
            if one.state not in ("approved", "typed"):
                kept = [p for p in by_name[one.name].proposals if p.source.note_id in alive]
                one = _with(one, kept)
            inputs.append(one)
        changed = now.model_copy(
            update={
                "version": now.version + 1,
                "inputs": inputs,
                "refused": [one for one in refused if one.source.note_id in alive],
                "changed_at": clock.to_text(clock.now()),
            }
        )
        await store.save_model(held, changed)
        return changed, usage
