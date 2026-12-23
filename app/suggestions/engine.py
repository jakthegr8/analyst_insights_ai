"""Follow-up suggestions and starters (docs/specs/07-suggestions.md).

Neither function ever raises: no suggestion is better than a late or a weak one.
"""

import asyncio
import hashlib
import json
import math
import re
from collections.abc import Sequence
from datetime import timedelta
from itertools import chain, zip_longest
from typing import Literal, get_args

from app import clock
from app.answer.pipeline import TurnContext, TurnOutcome
from app.facts import lookups
from app.facts.companies import find_companies
from app.models.answer import Fact, Suggestion, SuggestionCandidate, SuggestionKind
from app.models.api import CompanyOption, User
from app.models.base import Model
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


async def suggest(context: TurnContext, turn: TurnOutcome) -> list[Suggestion]:
    """Up to 3 follow-up questions for an answered turn. Empty for any other turn."""
    shown = context.turn.shown
    if (
        shown.status != "answered"
        or shown.path == "H"  # small talk rests on no passage: nothing to follow up
        or not any(block.kind == "sentence" for block in shown.blocks)
        or any(block.notice_kind == "passage_only" for block in shown.blocks)
    ):
        return []
    try:
        async with asyncio.timeout(settings.suggestion_wait_s):
            return await _follow_ups(context, turn)
    except (TimeoutError, Unavailable, SnapshotStale):
        return []
    except Exception as fault:
        store.log_fault(fault, shown.turn_id)
        return []


async def _follow_ups(context: TurnContext, turn: TurnOutcome) -> list[Suggestion]:
    shown, user = context.turn.shown, context.user
    snapshot = current_snapshot()
    entitlement = snapshot.entitlement(user.role)
    # Every fact of a lookup comes from equity research.
    fact_types = _FACT_TYPES if entitlement and "equity" in entitlement.research_areas else ()

    sentences = [block.text for block in shown.blocks if block.kind == "sentence"]
    keys = list(turn.router.companies) if turn.router else []
    for mention in find_companies("\n".join([shown.question or "", *sentences])):
        # A name that two companies share does not say which one the turn is about.
        if mention.strength == "strong" and len(mention.company_keys) == 1:
            keys += mention.company_keys
    version, system = system_prompt("suggester")
    prompt = {
        "question": shown.question,
        "answer": sentences,
        "companies": [
            {"name": company.name}
            for company in lookups.company_options(dict.fromkeys(keys))
            if not snapshot.is_restricted(company.company_key)
        ],
        "passages": [
            {
                "passage_id": passage["passage_id"],
                "title": passage.get("title"),
                "report_date": passage.get("report_date"),
                "answer_text": passage.get("answer_text"),
            }
            for passage in turn.passages
        ],
        "fact_types": fact_types,
    }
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
    turn.tokens["suggester"] = {"input": usage.input_tokens, "output": usage.output_tokens}

    # Filters 1 to 3.
    own_view = _own_view()
    passage_ids = {passage["passage_id"] for passage in turn.passages}
    left = []
    for candidate in _Reply.model_validate(reply.data).candidates[
        : settings.suggestion_candidates_max
    ]:
        text = candidate.text
        one_question = text.count("?") == 1 and text.endswith("?")
        if own_view.search(text) or len(text) > MAX_CHARS or not one_question:
            continue
        if _names_restricted(text, snapshot):
            if "passages" not in turn.control.restricted_hits:
                turn.control.restricted_hits.append("passages")
            continue
        if passage_ids.isdisjoint(candidate.passage_ids) and set(fact_types).isdisjoint(
            candidate.fact_types
        ):
            continue
        left.append(candidate)

    left = await _without_duplicates(left, shown.conversation_id, shown.question)
    first_of_kind: dict[str, SuggestionCandidate] = {}
    for candidate in left:
        first_of_kind.setdefault(candidate.kind, candidate)
    if not first_of_kind:
        return []
    mine = set(await lookups.my_company_keys(snapshot, user.role, user))
    order = sorted(
        first_of_kind.values(),
        key=lambda c: (mine.isdisjoint(_strong_keys(c.text)), _KINDS.index(c.kind)),
    )
    return [_suggestion(c.kind, c.text) for c in order[: settings.suggestions_shown]]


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
) -> list[SuggestionCandidate]:
    """Filter 4: against the question, every earlier question and every candidate kept so far."""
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
            kept.append(candidate)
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
        if template.trigger == "always" and not needs_company:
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


async def _triggered(
    template: StarterTemplate, company: CompanyOption, user: User, snapshot: Snapshot
) -> bool:
    if template.trigger == "always":
        return True
    since = clock.now() - _RECENT
    if template.trigger == "new_report_last_7_days":
        newest = await lookups.report_list(
            snapshot, user.role, company=company.company_key, page_size=1
        )
        return any(clock.from_text(item.published_at) >= since for item in newest.items)
    history = await lookups.rating_history(snapshot, user.role, company.company_key)
    # shortcut: a fact holds the date of its report and no time, so the first day counts whole.
    ratings = [fact for fact in history.facts if fact.type == "rating"]  # oldest first
    return (
        len(ratings) > 1
        and ratings[-1].as_of >= since.date().isoformat()
        and ratings[-1].value != ratings[-2].value  # the rating code
    )
