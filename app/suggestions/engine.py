"""Follow-up suggestions and starters (docs/specs/07-suggestions.md).

Neither function ever raises: no suggestion is better than a late or a weak one.
"""

import asyncio
import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from itertools import chain, zip_longest
from typing import Any, Literal, get_args

from app import clock, texts
from app.answer.pipeline import TurnContext, TurnOutcome
from app.facts import lookups
from app.facts.companies import find_companies
from app.models.answer import Fact, Suggestion, SuggestionCandidate, SuggestionKind, Turn
from app.models.api import CompanyOption, User
from app.models.base import Model, Role
from app.models.input import StarterTemplate
from app.models.records import FromSuggestion
from app.policy.snapshot import Snapshot, SnapshotStale, current_lists, current_snapshot
from app.ports import ports
from app.prompts import system_prompt
from app.records import store
from app.settings import OWN_VIEW_PATTERNS, OWN_VIEW_RATING_FORMS, settings
from contracts.ports import Unavailable

MAX_CHARS = 160  # filter 1 of the specification
_KINDS: tuple[SuggestionKind, ...] = get_args(SuggestionKind)
_FACT_TYPES: tuple[str, ...] = get_args(Fact.model_fields["type"].annotation)
_RECENT = timedelta(days=7)  # the triggers `..._last_7_days`
_FAR, _PASSAGE, _MY_NAME = 0.5, 0.25, 0.25  # the shares of `score`


class _Reply(Model):
    candidates: list[SuggestionCandidate]


# --- The identifier of a suggestion -----------------------------------------------


def _suggestion(kind: str, text: str, template_id: str | None = None) -> Suggestion:
    # The identifier holds the kind, the template and a hash of the text. A click can then be
    # checked against the text with nothing kept in memory, also after a restart.
    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    name = "-".join(filter(None, (kind, template_id, digest)))
    return Suggestion.model_validate({"suggestion_id": name, "text": text, "kind": kind})


def from_click(suggestion_id: str | None, text: str | None) -> FromSuggestion | None:
    """The suggestion that a turn comes from. None when the text is not that of the suggestion."""
    if not suggestion_id or not text:
        return None
    kind, *template, _ = suggestion_id.split("-") if "-" in suggestion_id else ("", "")
    template_id = template[0] if template else None
    if kind not in (*_KINDS, "starter") or (kind == "starter") != (len(template) == 1):
        return None
    if _suggestion(kind, text, template_id).suggestion_id != suggestion_id:
        return None
    return FromSuggestion(suggestion_id=suggestion_id, kind=kind, template_id=template_id)


# --- Shared ------------------------------------------------------------------------


def _strong_keys(text: str) -> list[str]:
    return [k for m in find_companies(text) if m.strength == "strong" for k in m.company_keys]


def _names_restricted(text: str, snapshot: Snapshot) -> bool:
    return any(snapshot.is_restricted(key) for key in _strong_keys(text))


# --- Follow-ups --------------------------------------------------------------------


@dataclass(frozen=True)
class Ranked:
    """A candidate that passed the filters, with what the ranking reads of it."""

    candidate: SuggestionCandidate
    by_model: bool  # the suggester wrote it. Otherwise code made it by rule
    score: float


def score(*, my_name: bool, passage: bool, nearest: float) -> float:
    """How strong a candidate is: from 0, which is weak, to 1.

    Three parts add up.

    - Up to 0.5 for the distance from the question. `nearest` is the highest similarity of the
      candidate to the question and to an earlier question of the conversation. The part is 0.5
      at a similarity of 0 and falls in a straight line to 0 at the duplicate limit.
    - 0.25 when the candidate names a passage of this turn. A fact type alone is less sure.
    - 0.25 when it names a company of the user's "my names".

    Code does not embed a candidate that it made by rule: its `nearest` is 0.
    """
    far = 1 - nearest / settings.suggestion_duplicate_similarity
    return _FAR * min(max(far, 0.0), 1.0) + _PASSAGE * passage + _MY_NAME * my_name


def best(pool: Sequence[Ranked]) -> list[Ranked]:
    """The candidates to show, the best first.

    A candidate with a score under the floor is weak and is left out. The candidates of the
    model come before those that code made by rule, and in each group the higher score comes
    first. One of each kind is taken in that order, so that the shown ones differ in kind. The
    next ones then fill the places that are left.
    """
    order = sorted(
        (one for one in pool if one.score >= settings.suggestion_score_floor),
        key=lambda one: (not one.by_model, -one.score, _KINDS.index(one.candidate.kind)),
    )
    first_of_kind: list[Ranked] = []
    others: list[Ranked] = []
    kinds: set[str] = set()
    for one in order:
        (others if one.candidate.kind in kinds else first_of_kind).append(one)
        kinds.add(one.candidate.kind)
    taken = [*first_of_kind, *others][: settings.suggestions_shown]
    return [one for one in order if any(one is other for other in taken)]


async def suggest(context: TurnContext, turn: TurnOutcome) -> list[Suggestion]:
    """Up to 3 questions to ask next for an answered turn, the best first. Empty for any other."""
    shown, request = context.turn.shown, context.request
    if shown.status != "answered":
        return []
    try:
        if shown.path == "H":  # small talk rests on no passage: the starters of the screen show
            document_id = request.scope.document_id if request.scope else None
            screen = request.origin if request.origin in ("report", "coverage") else "ask"
            found = await starters(context.user, screen, document_id)
        else:
            found = await _follow_ups(context, turn)
        return found if request.scope else await _filled(found, context, turn)
    except (Unavailable, SnapshotStale):
        return []
    except Exception as fault:
        store.log_fault(fault, shown.turn_id)
        return []


async def _filled(
    found: list[Suggestion], context: TurnContext, turn: TurnOutcome
) -> list[Suggestion]:
    """`found`, and after it the key points of the newest reports up to `suggestions_least`.

    Not for a question on one report: the next question has that report as its scope.
    """
    if len(found) >= settings.suggestions_least:
        return found
    snapshot, role, shown = current_snapshot(), context.user.role, context.turn.shown
    passes = _wording_filter(snapshot, turn, shown)
    earlier = [entry.question for entry in store.conversation(shown.conversation_id)]
    known = {_plain(text) for text in (shown.question, *earlier, *(s.text for s in found)) if text}
    filled = list(found)
    for report in (await lookups.report_list(snapshot, role, page_size=10)).items:
        if len(filled) >= settings.suggestions_least:
            break
        if title := _only_title(snapshot, role, report.document_id):
            text = texts.text("follow_up.report_points", report=title)
            if _plain(text) not in known and passes(text):
                filled.append(_suggestion("deepen", text))
    return filled


async def _follow_ups(context: TurnContext, turn: TurnOutcome) -> list[Suggestion]:
    shown, user = context.turn.shown, context.user
    snapshot = current_snapshot()
    cited = _cited(turn, shown)
    sentences = [block.text for block in shown.blocks if block.kind == "sentence"]
    keys = list(turn.router.companies) if turn.router else []
    for mention in find_companies("\n".join([shown.question or "", *sentences])):
        # A name that two companies share does not say which one the turn is about.
        if mention.strength == "strong" and len(mention.company_keys) == 1:
            keys += mention.company_keys
    if not keys:  # nothing names a company: the one company of the cited reports, if any
        of_reports = dict.fromkeys(k for passage in cited for k in passage.get("company_keys", ()))
        keys = list(of_reports) if len(of_reports) == 1 else []
    companies = [
        company
        for company in lookups.company_options(dict.fromkeys(keys))
        if not snapshot.is_restricted(company.company_key)
    ]
    passes = _wording_filter(snapshot, turn, shown)
    # The reply names passages, and the length of the reply is most of the time of the call. So
    # the prompt gives each passage a short name in the place of its key.
    names = {f"p{number}": passage["passage_id"] for number, passage in enumerate(cited, start=1)}
    prompt = {
        "question": shown.question,
        "answer": sentences,
        "companies": [{"name": company.name} for company in companies],
        # Not every passage of the turn: a small prompt gets its reply inside the wait.
        "passages": [
            {
                "passage_id": name,
                "title": passage.get("title"),
                "report_date": passage.get("report_date"),
                "answer_text": (passage.get("answer_text") or "")[
                    : settings.suggestion_passage_chars
                ],
            }
            for name, passage in zip(names, cited, strict=True)
        ],
        "fact_types": _fact_types(snapshot, user.role),
    }

    # The model writes on the sentences and their passages. A list of reports and a passage-only
    # answer have no sentence of a model, and a lookup has no passage: a call with nothing to
    # read makes a question up.
    passage_only = any(block.notice_kind == "passage_only" for block in shown.blocks)
    mine: set[str] = set()
    written: list[tuple[SuggestionCandidate, float]] = []
    try:
        async with asyncio.timeout(settings.suggestion_wait_s):
            # The list of the user first: the ranking needs it also when the model is late.
            mine = set(await lookups.my_company_keys(snapshot, user.role, user))
            if sentences and cited and not passage_only:
                written = await _by_model(turn, shown, prompt, names, passes)
    except (TimeoutError, Unavailable):
        pass  # late or not there: the turn ends in time with the questions that code makes
    except SnapshotStale:
        raise  # lists that are too old give no suggestion at all
    except Exception as fault:  # for example a reply that is no list of candidates
        store.log_fault(fault, shown.turn_id)

    def ranked(candidate: SuggestionCandidate, by_model: bool, nearest: float) -> Ranked:
        my_name = not mine.isdisjoint(_strong_keys(candidate.text))
        strength = score(my_name=my_name, passage=bool(candidate.passage_ids), nearest=nearest)
        return Ranked(candidate, by_model, strength)

    pool = [ranked(candidate, True, nearest) for candidate, nearest in written]
    earlier = [entry.question for entry in store.conversation(shown.conversation_id)]
    asked = [_plain(text) for text in (shown.question, *earlier) if text]
    known = {*asked, *(_plain(candidate.text) for candidate, _ in written)}
    for candidate in await _by_rule(turn, shown, snapshot, user.role, companies, cited, asked):
        # Code drops a rule-made question that repeats a question or a candidate of the model.
        if passes(candidate.text) and _plain(candidate.text) not in known:
            pool.append(ranked(candidate, False, 0.0))
    return [_suggestion(one.candidate.kind, one.candidate.text) for one in best(pool)]


def _cited(turn: TurnOutcome, shown: Turn) -> list[Mapping[str, Any]]:
    """The passages that the released sentences cite. When they cite none: the first ones."""
    numbers = {no for block in shown.blocks if block.kind == "sentence" for no in block.citations}
    ids = {source.passage_id for source in shown.sources if source.no in numbers}
    cited = [passage for passage in turn.passages if passage["passage_id"] in ids]
    return cited or list(turn.passages[: settings.suggestion_passages_uncited])


def _plain(text: str) -> str:
    """A question with letter case and spaces left out of the comparison."""
    return " ".join(text.split()).casefold()


def _asks_the_missing_reason(shown: Turn) -> Callable[[str], bool]:
    """When the answer said that no report gives the reason for the rating in force: whether a
    question is on that rating. One on how it changed is not: the rating history answers it."""
    said = texts.TEXTS["reply.no_reason"].partition("{")[0]
    if not any(block.kind == "notice" and block.text.startswith(said) for block in shown.blocks):
        return lambda text: False
    names = [re.escape(fact.label) for fact in shown.facts if fact.type == "rating"]
    words = "|".join(["ratings?", "rated", *names])
    on_rating = re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    return lambda text: bool(on_rating.search(text)) and "change" not in text.casefold()


def _wording_filter(snapshot: Snapshot, turn: TurnOutcome, shown: Turn) -> Callable[[str], bool]:
    """Filters 1 and 2: the wording, the length, one question, and no restricted company. Then no
    question that the answer has just said to be open."""
    own_view, is_open = _own_view(), _asks_the_missing_reason(shown)

    def passes(text: str) -> bool:
        one_question = text.count("?") == 1 and text.endswith("?")
        if own_view.search(text) or len(text) > MAX_CHARS or not one_question or is_open(text):
            return False
        if _names_restricted(text, snapshot):
            if "passages" not in turn.control.restricted_hits:
                turn.control.restricted_hits.append("passages")
            return False
        return True

    return passes


def _fact_types(snapshot: Snapshot, role: Role) -> tuple[str, ...]:
    """The fact types that a lookup gives to the role. Every one comes from equity research."""
    entitlement = snapshot.entitlement(role)
    return _FACT_TYPES if entitlement and "equity" in entitlement.research_areas else ()


async def _by_model(
    turn: TurnOutcome,
    shown: Turn,
    prompt: Mapping[str, Any],
    names: Mapping[str, str],
    passes: Callable[[str], bool],
) -> list[tuple[SuggestionCandidate, float]]:
    """The candidates of the suggester that pass the four filters.

    `names` gives the key of a passage for the short name that the prompt holds. Each candidate
    comes with its highest similarity to the question and to an earlier question.
    """
    version, system = system_prompt("suggester")
    schema = _Reply.model_json_schema()
    schema["properties"]["candidates"] |= {
        "minItems": settings.suggestion_candidates_min,
        "maxItems": settings.suggestion_candidates_max,
    }
    turn.prompts["suggester"] = version
    reply = await ports().models.structured(
        "suggester", system, json.dumps(prompt, ensure_ascii=False), schema
    )
    usage = reply.usage
    turn.models["suggester"] = f"{usage.model} {usage.model_version}"
    turn.tokens["suggester"] = {
        "input": usage.input_tokens,
        "output": usage.output_tokens,
        "cached": usage.cached_input_tokens,
    }

    left = []
    for candidate in _Reply.model_validate(reply.data).candidates[
        : settings.suggestion_candidates_max
    ]:
        if not passes(candidate.text):
            continue
        # Filter 3. The ranking reads `passage_ids`: keep only those of this turn, by their key.
        candidate.passage_ids = [names[one] for one in candidate.passage_ids if one in names]
        if not candidate.passage_ids and set(prompt["fact_types"]).isdisjoint(candidate.fact_types):
            continue
        left.append(candidate)
    return await _without_duplicates(left, shown.conversation_id, shown.question)


async def _by_rule(
    turn: TurnOutcome,
    shown: Turn,
    snapshot: Snapshot,
    role: Role,
    companies: Sequence[CompanyOption],
    cited: Sequence[Mapping[str, Any]],
    asked: Sequence[str],
) -> list[SuggestionCandidate]:
    """The candidates that code makes with no model call and no embedding call.

    Fixed questions (`follow_up.*` of `app/texts.py`) on the first company of the turn and on the
    reports that the answer cites or lists. A question is made only when the lists hold what it
    asks for: the fact, a report on the company, or a title that names one report. So a click on
    it does not end in a decline for a fact or a report that is not there. A turn with no
    company and no such report gets none.

    `asked` holds the questions of the conversation in lower case. `unless` is a word of them
    that says that the user asked about the topic already.
    """
    made: list[SuggestionCandidate] = []

    def ask(
        kind: SuggestionKind,
        name: str,
        passages: Sequence[Mapping[str, Any]] = (),
        facts: Sequence[str] = (),
        unless: str = "",
        **slots: str,
    ) -> None:
        text = texts.text(f"follow_up.{name}", **slots)
        if unless and any(unless in question for question in asked):
            return
        if len(text) <= MAX_CHARS:  # the model of a candidate takes no longer text
            ids = [passage["passage_id"] for passage in passages]
            made.append(
                SuggestionCandidate(kind=kind, text=text, passage_ids=ids, fact_types=list(facts))
            )

    if shown.path not in ("D", "E"):  # the turn was not itself the summary of a report
        # A question for each report, the cited ones first: one place for each shown suggestion.
        listed = [block.report_hit.document_id for block in shown.blocks if block.report_hit]
        for document_id in dict.fromkeys([*(p.get("document_id") for p in cited), *listed]):
            if len(made) == settings.suggestions_shown:
                break
            if title := _only_title(snapshot, role, document_id):
                same = [p for p in cited if p.get("document_id") == document_id]
                ask("deepen", "report_points", same, report=title)
    if not companies:
        return made

    async def has_reports(company: CompanyOption) -> bool:
        found = await lookups.report_list(snapshot, role, company=company.company_key, page_size=1)
        return found.total > 0

    first = companies[0]
    about = [passage for passage in cited if first.company_key in passage.get("company_keys", ())]
    reports = await has_reports(first)
    if reports and not cited:  # the answer came from a lookup: it rests on no passage
        ask("deepen", "latest_reports", company=first.name)
    held = {
        fact.type
        for fact in (await lookups.current_rating(snapshot, role, first.company_key)).facts
    }
    stated = {fact.type for fact in shown.facts}  # the values that the answer just showed
    if reports and "price_target" in held & stated:  # the answer showed the target: why
        ask("deepen", "target_basis", about, unless="based on", company=first.name)
    if len(companies) > 1 and reports and await has_reports(companies[1]):
        other = companies[1].name
        ask("compare", "two_companies", about, unless="compar", company=first.name, other=other)
    history = await lookups.rating_history(snapshot, role, first.company_key)
    looked_up = turn.router.lookup if turn.router else None
    if sum(fact.type == "rating" for fact in history.facts) > 1 and looked_up != "rating_history":
        ask("compare", "rating_history", facts=["rating"], company=first.name)
    for fact_type in sorted(held & {"price_target", "rating"} - stated):
        ask("quantify", fact_type, facts=[fact_type], company=first.name)
    if reports:
        ask("challenge", "risks", about, unless="risk", company=first.name)
    return made


def _only_title(snapshot: Snapshot, role: Role, document_id: str | None) -> str | None:
    """The title of a report that the role may read, when no other such report has that title.

    Only then does a question that names the report by its title find it (path D and path E).
    """
    if not document_id:
        return None
    try:
        row = lookups.readable_report(snapshot, role, document_id)
    except (lookups.ReportNotFound, lookups.ReportRestricted):
        return None
    same = [
        other
        for other in current_lists().catalogue
        if other.title.casefold() == row.title.casefold()
        and snapshot.is_live(other.document_id, other.version)
        and snapshot.may_read(role, other.research_area, other.doc_kind)
    ]
    return row.title if len(same) == 1 else None


def _own_view() -> re.Pattern[str]:
    """`OWN_VIEW_PATTERNS` with the forms of each rating: whole words, letter case ignored."""
    wordings = [
        *OWN_VIEW_PATTERNS,
        *(
            form.format(name=name)
            for rating in current_lists().ratings
            for name in (rating.name, *rating.aliases)
            for form in OWN_VIEW_RATING_FORMS
        ),
    ]
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, wordings))})(?!\w)", re.IGNORECASE)


def _similarity(a: Sequence[float], b: Sequence[float]) -> float:
    size = math.hypot(*a) * math.hypot(*b)
    return math.sumprod(a, b) / size if size else 0.0


async def _without_duplicates(
    candidates: list[SuggestionCandidate], conversation_id: str, question: str | None
) -> list[tuple[SuggestionCandidate, float]]:
    """Filter 4: against the question, every earlier question and every candidate kept so far.

    Each candidate that is kept comes with its highest similarity to a question, for the score.
    """
    if not candidates:
        return []
    asked = [entry.question for entry in store.conversation(conversation_id)]
    questions = [text for text in (question, *asked) if text]
    vectors = await ports().models.embed([*questions, *(c.text for c in candidates)])
    known = vectors[: len(questions)]
    kept = []
    for candidate, vector in zip(candidates, vectors[len(questions) :], strict=True):
        limit = settings.suggestion_duplicate_similarity
        if all(_similarity(vector, other) < limit for other in known):
            nearest = max(
                (_similarity(vector, other) for other in known[: len(questions)]), default=0.0
            )
            kept.append((candidate, nearest))
            known.append(vector)
    return kept


# --- Starters -----------------------------------------------------------------------


async def starters(
    user: User, screen: Literal["ask", "report", "coverage"], document_id: str | None
) -> list[Suggestion]:
    """Up to 3 starter questions for a screen, filled from the templates."""
    try:
        return await _starters(user, screen, document_id)
    except (lookups.ReportNotFound, lookups.ReportRestricted, SnapshotStale, Unavailable):
        return []
    except Exception as fault:
        store.log_fault(fault)
        return []


async def _starters(user: User, screen: str, document_id: str | None) -> list[Suggestion]:
    snapshot = current_snapshot()
    if screen == "report":
        if document_id is None:
            return []
        keys = lookups.readable_report(snapshot, user.role, document_id).company_keys[:1]
    else:
        keys = await lookups.my_company_keys(snapshot, user.role, user)
    companies = lookups.company_options(k for k in keys if not snapshot.is_restricted(k))

    filled: list[list[Suggestion]] = []  # for each template, its questions
    for template in current_lists().templates:
        if template.screen != screen:
            continue
        needs_company = "{company}" in template.text or "{ticker}" in template.text
        questions: list[Suggestion] = []
        if template.trigger in _HOLDS:
            # A starter that would end in "no evidence" is not shown.
            if not needs_company and await _HOLDS[template.trigger](user, snapshot):
                questions.append(_suggestion("starter", template.text, template.template_id))
        elif template.trigger == "always" and not needs_company:
            questions.append(_suggestion("starter", template.text, template.template_id))
        else:
            for company in companies:
                if not await _triggered(template, company, user, snapshot):
                    continue
                text = template.text.format(company=company.name, ticker=company.ticker)
                if not _names_restricted(text, snapshot):
                    questions.append(_suggestion("starter", text, template.template_id))
                if len(questions) == (settings.suggestions_shown if needs_company else 1):
                    break
        filled.append(questions)
    # One question of each template first, then the second of each.
    mixed = [s for s in chain.from_iterable(zip_longest(*filled)) if s is not None]
    return mixed[: settings.suggestions_shown]


async def _list_has_upside(user: User, snapshot: Snapshot) -> bool:
    """The coverage list holds a price and a target for a company of the list of the user."""
    answer = await lookups.highest_upside(snapshot, user.role, user, list_owner="me")
    return bool(answer.facts)


# The trigger of a text with no slot: the lists hold what the question asks for.
_HOLDS = {"my_list_has_upside": _list_has_upside}


async def _triggered(
    template: StarterTemplate, company: CompanyOption, user: User, snapshot: Snapshot
) -> bool:
    if template.trigger == "always":
        return True
    since = clock.now() - _RECENT
    if template.trigger in ("new_report_last_7_days", "company_has_report"):
        newest = await lookups.report_list(
            snapshot, user.role, company=company.company_key, page_size=1
        )
        if template.trigger == "company_has_report":
            # A question on the reports of a company with no report would end in "no evidence".
            return newest.total > 0
        return any(clock.from_text(item.published_at) >= since for item in newest.items)
    history = await lookups.rating_history(snapshot, user.role, company.company_key)
    # shortcut: a fact holds the date of its report and no time, so the first day counts whole.
    ratings = [fact for fact in history.facts if fact.type == "rating"]  # oldest first
    return (
        len(ratings) > 1
        and ratings[-1].as_of >= since.date().isoformat()
        and ratings[-1].value != ratings[-2].value  # the rating code
    )
