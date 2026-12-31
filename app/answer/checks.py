"""The ten checks of a claim of the writer (docs/specs/06-answering.md)."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from app.answer.numbers import (
    SLOT,
    as_printed,
    calculated_upsides,
    find_numbers,
    gives_the_scale,
    number_fault,
    with_column_names,
    with_upsides,
)
from app.answer.reader import Passage, is_of_note
from app.answer.speakers import guessed_holder, named_by_the_note
from app.answer.state import Answer, Labels, headings, section
from app.answer.words import phrase, plain
from app.facts import companies as matching
from app.facts import values
from app.models.answer import Claim, Fact
from app.models.records import CheckResult
from app.policy import snapshot as policy
from app.ports import ports
from app.settings import OWN_VIEW_PATTERNS, OWN_VIEW_RATING_FORMS, settings

_CALLED_CURRENT = re.compile(
    r"\bcurrent\s+(?=(?:rating|(?:price )?target|(?:share |stock )?price)\b)", re.IGNORECASE
)
_VERDICT = re.compile(
    r", (?:which (?:could|may|might|can|poses|is a risk)|(?:potentially|possibly|thus|thereby)"
    r"|indicating|implying|suggesting|posing|making it a risk)\b[^.;]*(?:\.\d[^.;]*)*\.?$",
    re.I,
)
_QUOTED = re.compile(r"[\"“”]([^\"“”]*)(?:[\"“”]|$)")

CheckName = Literal[
    "citation",
    "number",
    "stale_number",
    "support",
    "entity",
    "restricted",
    "own_view",
    "status",
    "draft",
    "output",
]


@dataclass
class Verdict:
    text: str  # as it may be shown: plain text, with the value of each fact in its slot
    passages: list[Passage]
    facts: list[Fact]
    labels: Labels = field(default_factory=list)
    stale: set[str] = field(default_factory=set)  # passages whose source shows the current value
    results: list[CheckResult] = field(default_factory=list)

    def note(self, check: CheckName, fault: str | float | None, *, failed: bool) -> None:
        result: Literal["pass", "fail"] = "fail" if failed else "pass"
        self.results.append(CheckResult(check=check, result=result, detail=fault))

    def failed(self, *checks: CheckName) -> bool:
        return any(r.result == "fail" and (not checks or r.check in checks) for r in self.results)


def _slot_value(a: Answer, fact: Fact) -> str:
    """The label of a fact. An upside always shows the price that it rests on, with its date."""
    if fact.type == "upside":
        prices = [
            f
            for f in a.shown.facts
            if f.type == "price" and f.fact_id in fact.source.input_fact_ids
        ]
        for price in prices:
            on = values.day(price.as_of)
            return f"{fact.label} (calculated from the price of {price.label} on {on})"
    return fact.label


def _with_slots(text: str, facts: Sequence[Fact], *, ignore_case: bool) -> str:
    """The text with a slot where the writer wrote the value of a cited fact itself.

    The value is that of the fact either way. With the slot, the sentence shows the value as the
    facts card has it, and an upside shows its price.
    """
    for fact in facts:
        slot = f"[[fact:{fact.fact_id}]]"
        if slot in text:
            continue
        masked = SLOT.sub(lambda found: " " * len(found[0]), text)
        wanted = find_numbers(fact.label)
        span = None
        if len(wanted) == 1 and wanted[0].text == fact.label.strip():
            span = next(
                (
                    (number.start, number.end)
                    for number in find_numbers(masked)
                    if number.equals(wanted[0], fact.currency)
                ),
                None,
            )
        elif found := phrase(fact.label, ignore_case=ignore_case).search(masked):
            span = found.span()
        if span:
            text = text[: span[0]] + slot + text[span[1] :]
    return text


def _rating_words(text: str, *, ignore_case: bool) -> list[str]:
    """The names and aliases of a rating that stand in the text."""
    return [
        word
        for rating in policy.current_lists().ratings
        for word in (rating.name, *rating.aliases)
        if phrase(word, ignore_case=ignore_case).search(text)
    ]


def _citation_fault(text: str, unknown: Sequence[str], v: Verdict) -> str | None:
    if unknown:
        return unknown[0]
    if not v.passages and not v.facts:
        return "no citation"
    for quoted in _QUOTED.finditer(text):
        words = quoted[1].strip()
        # A sentence that names its report may put the title in quotation marks.
        if (
            not any(quoted[1] in passage["answer_text"] for passage in v.passages)
            and not any(words.rstrip(",") == passage["title"].strip() for passage in v.passages)
            and not any(words == fact.label for fact in v.facts)
        ):
            return "quotation"
    return None


def _with_sections(passages: Sequence[Passage]) -> dict[str, dict[str, Any]]:
    return {p["passage_id"]: {**p, "section": section(p)} for p in passages}


def _value_fault(text: str, v: Verdict) -> str | None:
    """Check 2. A rating is a value too: the writer gives it as a slot or from a passage."""
    if fault := number_fault(text, _with_sections(v.passages), v.facts):
        return fault
    bare = SLOT.sub("", text)
    for word in _rating_words(bare, ignore_case=not v.passages):
        if not any(phrase(word).search(passage["answer_text"]) for passage in v.passages):
            return "rating"
    return None


def _written(value: float) -> Decimal:
    """The amount as it is written: the float 36.1 is not equal to the decimal 36.10."""
    return Decimal(str(value))


async def _find_stale(a: Answer, text: str, v: Verdict) -> None:
    """Check 3: a rating or a target that a report states and that is not in force now."""
    bare = SLOT.sub("", text)
    amounts = {number.value for number in find_numbers(bare)}
    for passage in v.passages:
        found = a.reader.box(passage["document_id"], passage["version"])
        now = await a.reader.current(found.company_key) if found else None
        if found is None or now is None:
            continue
        target, rating = found.box.price_target, a.reader.rating_name(found.box.rating_code)
        if (target is not None and target != now.price_target and _written(target) in amounts) or (
            rating is not None
            and rating != now.rating_name
            and phrase(rating, ignore_case=False).search(bare)
        ):
            v.stale.add(passage["passage_id"])
    stale_fact = False
    for fact in v.facts:
        if fact.source.kind == "report_box" and (now := await a.reader.current(fact.company_key)):
            stale_fact |= (fact.type == "rating" and fact.label != now.rating_name) or (
                fact.type == "price_target" and fact.value != now.price_target
            )
    if v.stale or stale_fact:
        v.labels.append("stale_number")
    v.results.append(
        CheckResult(
            check="stale_number",
            result="label" if v.stale or stale_fact else "pass",
            detail=None,
        )
    )


# A rating, a target or an estimate that a sentence gives as that of the firm.
_OF_THE_FIRM = re.compile(
    r"\b(?:our|we|the (?:firm|bank)(?:'s|\u2019s)?)\b[^.;]*"
    r"\b(?:rat(?:e|es|ed|ing|ings)|price targets?|target prices?|estimates?|forecasts?)\b",
    re.IGNORECASE,
)
_SAYS_NOTE = re.compile(r"\b(?:notes?|handout|transcript|recording)\b", re.IGNORECASE)


def _note_fault(text: str, v: Verdict) -> str | None:
    """The rules for a sentence that cites a note: it cites no report beside it, it gives no
    rating, target or estimate as one of the firm (these come from the reports), and it guesses no
    speaker."""
    of_notes = [is_of_note(passage) for passage in v.passages]
    if not any(of_notes):
        return None
    if not all(of_notes) or v.facts:
        return "note and report"
    if _OF_THE_FIRM.search(text):
        return "value of the firm"
    guessed = guessed_holder(text, [passage["answer_text"] for passage in v.passages])
    return f"speaker: {guessed}" if guessed else None


def _from_note(v: Verdict) -> str:
    """A sentence with a number of a note says that the number comes from the note."""
    if not v.passages or not is_of_note(v.passages[0]):
        return v.text
    if not find_numbers(v.text) or _SAYS_NOTE.search(v.text):
        return v.text
    days = dict.fromkeys(values.day(passage["report_date"]) for passage in v.passages)
    return f"The note{'s' * (len(days) > 1)} of {' and '.join(days)}: {v.text}"


def _report_line(a: Answer, passage: Passage) -> str:
    """What is known of the report of a passage, as the first line of the evidence.

    The company stands here because a table often does not name the company that it is on. All
    the headings: under "Risks > Key data" the last one alone does not say that it is on risks."""
    if is_of_note(passage):
        # A note writes "the company": the owner said which one when saving it.
        on = ", ".join(map(a.reader.company_name, passage["company_keys"]))
        return (
            f'[Note "{passage["title"]}" of {values.day(passage["report_date"])}'
            + (f", on {on}]" if on else "]")
        )
    currency = passage["report_currency"]
    heading = headings(passage)
    row = a.reader.live_report(passage["document_id"])
    company = (
        a.reader.company_name(row.company_keys[0]) if row and len(row.company_keys) == 1 else ""
    )
    return (
        f'[Report "{passage["title"]}" of {values.day(passage["report_date"])}'
        + (f", on {company}" if company else "")
        + (f", report currency {currency}" if currency else "")
        + (f', section "{heading}"]' if heading else "]")
    )


def _fact_line(a: Answer, fact: Fact) -> str:
    """What the writer knows of a fact, as one sentence: a claim may state each part of it."""
    what = " ".join(filter(None, [fact.metric, fact.type.replace("_", " ")]))
    if fact.period:
        what += f" for {fact.period}"
    if fact.rating_code:
        what += f" of companies rated {a.reader.rating_name(fact.rating_code)}"
    if fact.company_key:
        what += f" of {a.reader.company_name(fact.company_key)}"
    value = fact.label + (" per share" if fact.unit == "per_share" else "")
    if fact.currency:
        value += f" in {fact.currency}"
    if fact.source.kind == "coverage_list":
        origin = "the value in force now on the coverage list"
    elif fact.source.kind == "calculation":
        origin = "calculated from the price target and the price"
    elif fact.source.kind == "estimates_list":
        origin = "a value of the estimates list"
    elif fact.source.kind == "model_scores":
        origin = "a value of the model scores list"
    else:
        row = a.reader.live_report(fact.source.document_id) if fact.source.document_id else None
        # A report may name a restricted company that this fact is not on: then without its title.
        title = f' "{row.title}"' if row and not a.reader.names_restricted(row.title) else ""
        origin = "as stated in the report" + (
            f"{title} of {values.day(row.report_date)}" if row else ""
        )
    line = f"The {what} is {value}, {origin}, as of {values.day(fact.as_of)}."
    return " ".join([line, *a.list_notes.get(fact.fact_id, [])])


async def _check_support(a: Answer, claim: Claim, v: Verdict) -> None:
    """Check 4. Raises `Unavailable` when the support model cannot answer."""
    views = {passage["view"] for passage in v.passages}
    if v.passages and all(map(is_of_note, v.passages)):
        # Code gave its view to each part of a note, and the writer often takes a note for the firm.
        # Two notes with the same words can have two views: then the sentence is no one's alone.
        told = views - {"mixed"}
        claim.view = "management" if told == {"management"} else "third_party"
        views &= {"mixed", claim.view}
    if claim.view == "third_party" and "firm" in views and views <= {"firm", "mixed"}:
        # The writer takes a report that argues against a company for a third party. The passages
        # say who speaks: the report itself.
        claim.view = "firm"
    # A claim that cites facts only has the view null, and a claim with a passage has a view.
    if (claim.view is None) != (not views) or views - {"mixed", claim.view}:
        v.note("support", "view", failed=True)
        return
    if "mixed" in views:
        v.labels.append("mixed_attribution")
    # The values that code put in are evidence as well: a passage does not have them. Nor does
    # it have the title, the date, the currency and the company of its report.
    # Facts alone are evidence too: code gave the value, and the writer the words around it.
    facts = [_fact_line(a, fact) for fact in v.facts]
    printed = [f"{_report_line(a, passage)}\n{passage['answer_text']}" for passage in v.passages]
    named = [
        f"{_report_line(a, passage)}\n"
        + with_column_names(passage["answer_text"], passage["report_date"])
        for passage in v.passages
    ]
    sums = [
        f"[Code calculated {value} as target / price - 1 from the two amounts of the claim.]"
        for value in calculated_upsides(v.text)
    ]
    if sums and v.passages:
        v.labels.append("calculated")
    score = await ports().models.support(v.text, [*named, *facts, *sums])
    if score < settings.support_pass and named != printed:
        # On a wide table the model turns a few right sentences down, and mostly other ones when it
        # reads the table as printed: a second reading decides.
        score = max(score, await ports().models.support(v.text, [*printed, *facts, *sums]))
    if score < settings.support_pass and v.passages and all(map(is_of_note, v.passages)):
        # Asked for risks, the writer ends a right sentence with a verdict of its own. What is left
        # without it has to pass the same check.
        shorter = _VERDICT.sub(".", v.text)
        if shorter != v.text:
            again = await ports().models.support(shorter, [*printed, *facts])
            if again >= settings.support_pass:
                v.text, score = shorter, again
    v.note("support", score, failed=score < settings.support_pass)


def _entity_fault(a: Answer, v: Verdict) -> str | None:
    allowed = set(a.company_keys)
    allowed.update(key for passage in v.passages for key in passage["company_keys"])
    allowed.update(fact.company_key for fact in v.facts if fact.company_key)
    for mention in matching.find_companies(v.text):
        if mention.strength == "strong" and allowed.isdisjoint(mention.company_keys):
            return mention.company_keys[0]
    return None


def _own_view_fault(v: Verdict) -> str | None:
    names = [
        word for rating in policy.current_lists().ratings for word in (rating.name, *rating.aliases)
    ]
    forms = [form.format(name=name) for form in OWN_VIEW_RATING_FORMS for name in names]
    for words in (*OWN_VIEW_PATTERNS, *forms):
        pattern = phrase(words)
        if pattern.search(v.text) and not any(
            pattern.search(passage["answer_text"]) for passage in v.passages
        ):
            return words
    return None


def _about_restricted(a: Answer, v: Verdict) -> bool:
    """Check 6, on the snapshot of this moment."""
    return a.reader.names_restricted(v.text) or any(
        a.reader.passage_is_restricted(passage) for passage in v.passages
    )


def _is_live(a: Answer, v: Verdict) -> bool:
    """Check 8, on the snapshot of this moment."""
    return all(map(a.reader.passage_is_live, v.passages)) and all(
        map(a.reader.fact_is_live, v.facts)
    )


def check_again(a: Answer, v: Verdict) -> None:
    """Apply checks 6 and 8 again, at the release of the claim.

    A claim waits for the claims before it, and the snapshot may change in that time: a company
    becomes restricted, a report is withdrawn. A check that failed stays failed: a claim that
    was restricted when its checks ran has no support verdict, so it is never released.
    """
    fails_now = {"restricted": _about_restricted(a, v), "status": not _is_live(a, v)}
    for result in v.results:
        if fails_now.get(result.check):
            result.result = "fail"


def _not_called_current(text: str, passages: Sequence[Passage]) -> str:
    """The sentence without "current" before a rating, a target or a price that a report states,
    and with the date of the report in its place when it gives none. A quotation stays."""
    new = _CALLED_CURRENT.sub("", text)
    days = {values.day(passage["report_date"]) for passage in passages}
    if new == text or len(days) != 1 or _QUOTED.search(text):
        return text
    if re.search(r"\b20\d\d\b", new):
        return new
    day = days.pop()
    if new.startswith("The report "):
        return new.replace("The report ", f"The report of {day} ", 1)
    return f"{new.rstrip('. ')}, as the report of {day} states."


async def check_claim(a: Answer, claim: Claim, sent: Mapping[str, Passage]) -> Verdict:
    """Run the checks on one claim. The caller releases it only when none failed.

    Check 10 comes first, so that the other checks read the text that would be shown. Checks 6
    and 7 run also when an earlier one failed: they stop the answer, a dropped sentence does not.
    """
    written = with_upsides(plain(claim.text))
    card = {fact.fact_id: fact for fact in a.shown.facts}
    passage_ids = list(dict.fromkeys(claim.passage_ids))
    fact_ids = list(dict.fromkeys([*SLOT.findall(written), *claim.fact_ids]))
    if not fact_ids and not any(is_of_note(sent[key]) for key in passage_ids if key in sent):
        written = _not_called_current(written, [sent[key] for key in passage_ids if key in sent])
    # A calculation rests on its inputs: the sentence cites them as well, as path F does.
    inputs = [key for one in fact_ids if one in card for key in card[one].source.input_fact_ids]
    fact_ids = list(dict.fromkeys([*fact_ids, *(key for key in inputs if key in card)]))
    text = _with_slots(
        written, [card[key] for key in fact_ids if key in card], ignore_case=not passage_ids
    )
    passages = [sent[key] for key in passage_ids if key in sent]
    scaled = gives_the_scale(text, _with_sections(passages), _with_sections(list(sent.values())))
    passages += [sent[key] for key in scaled]
    facts = [card[key] for key in fact_ids if key in card]
    if not _QUOTED.search(text):
        text = as_printed(text, _with_sections(passages), facts)
    if passages and all(map(is_of_note, passages)):
        text = named_by_the_note(text, [passage["answer_text"] for passage in passages])
    v = Verdict(
        text=SLOT.sub(
            lambda slot: _slot_value(a, card[slot[1]]) if slot[1] in card else slot[0], text
        ),
        passages=passages,
        facts=facts,
    )

    unknown = [key for key in passage_ids if key not in sent]
    unknown += [key for key in fact_ids if key not in card]
    fault = _citation_fault(v.text, unknown, v)
    fault = fault or _note_fault(v.text, v)
    v.note("citation", fault, failed=fault is not None)
    fault = _value_fault(text, v)
    v.note("number", fault, failed=fault is not None)
    await _find_stale(a, written, v)  # as written: a value that became a slot counts too

    entity = _entity_fault(a, v)
    about_restricted = _about_restricted(a, v)
    own_view = _own_view_fault(v)
    if not v.failed() and not about_restricted and own_view is None:
        await _check_support(a, claim, v)  # the one model call: not for a sentence that is lost

    v.note("entity", entity, failed=entity is not None)
    v.note("restricted", None, failed=about_restricted)
    v.note("own_view", own_view, failed=own_view is not None)
    v.note("status", None, failed=not _is_live(a, v))
    v.note("draft", None, failed=any(passage["draft"] for passage in v.passages))
    v.note("output", None, failed=not v.text or "[[" in v.text)  # a slot that code cannot fill

    v.text = _from_note(v)
    if any(fact.type == "upside" for fact in v.facts):
        v.labels.append("calculated")
    if a.older_than and any(p["published_at"] < a.older_than for p in v.passages):
        v.labels.append("older_evidence")
    return v
