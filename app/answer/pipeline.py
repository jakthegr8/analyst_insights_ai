"""The answer pipeline (docs/specs/06-answering.md).

`run_turn` runs one turn to its end. It sets the parts of `context.turn.shown`
that it decides (status, path, source line, sources, facts, decline, checks),
releases every block through `release_block`, and calls `emit` for every other
event of the stream. The suggestions, the record and the event `done` follow
in `app/turns/`.
"""

import asyncio
import json
import re
from collections.abc import Collection, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from weakref import WeakKeyDictionary

from pydantic import ValidationError

from app import clock, texts
from app.answer import coverage, notes, small_talk, templates
from app.answer.numbers import Period, periods, with_column_names, without_periods
from app.answer.reader import Passage
from app.answer.search import NAME, RankerDown, evidence, gate, query
from app.answer.state import Answer, Declined, Finished, declined, is_generated
from app.answer.words import best_sentence, sentences
from app.answer.writing import Task, no_evidence, write
from app.facts import companies as matching
from app.facts import lookups, values
from app.log import log_fault
from app.models.answer import (
    Checks,
    Decline,
    DeclineReason,
    Fact,
    Offer,
    OfferOption,
    PathName,
    Plan,
    ReportHit,
    RouterOutput,
    SentenceCounts,
    Snippet,
    Turn,
)
from app.models.api import TurnRequest, User
from app.models.loading import CatalogDocument, PassageEntry, PassageFile
from app.models.records import ClaimResult, ClauseModel, Control, FromSuggestion, Retrieved
from app.policy import snapshot as policy
from app.ports import ports
from app.prompts import system_prompt
from app.settings import settings
from app.turns.release import Emit, LiveTurn
from contracts.ports import FileStore, SearchHit, ShieldResult, StructuredReply, Unavailable

# The router type to the path (docs/specs/06-answering.md, "Paths").
_PATHS: dict[str, PathName] = {
    "report_question": "A",
    "definition": "A",  # path G when the question names a term of the glossary
    "rating_scale": "A",
    "disclosure": "A",
    "multi_step": "B",
    "find_by_attributes": "C1",
    "find_by_topic": "C2",
    "summary_stored": "D",
    "summary_custom": "E",
    "coverage_fact": "F",
    "small_talk": "H",
    "sensitive": "H",
}
_REPORTS_LISTED = 10
_OF_A_COMPANY = ("current_rating", "price_target", "rating_history")
# The lookups on one company whose values a report may state when no list has them.
_IN_REPORTS = (*_OF_A_COMPANY, "estimate")
# A word with a capital that does not start the question.
_NAME = re.compile(r"(?<=[\w,;:] )[\"“'(]?[A-Z]")
# "The main risks": a report lists its risks and calls none of them a main one.
_RANKED = re.compile(r"\b(?:main|key|major|biggest|principal)\s+(?=\w+s\b)", re.IGNORECASE)
_ON_THE_LIST = ("coverage_list", "count_by_rating", "highest_upside")
_REASON = re.compile(
    r"\b(?:why|reasons?|because|caus\w+|driv\w+|drove|behind|explain\w*|justif\w+|deriv\w+)\b",
    re.IGNORECASE,
)
_RATING_OR_TARGET = re.compile(r"\b(?:ratings?|targets?)\b", re.IGNORECASE)
_CHANGED = re.compile(
    r"\b(?:chang(?:e|es|ed)|evolved|moved|raised?|lowered|cut|upgraded|downgraded|over time)\b",
    re.IGNORECASE,
)
# "The newest report", "the latest drill note". Not "the latest reports", "last year's report" or
# "the latest target in the first report". The second form counts beside a report that is named:
# "the previous and the latest report", "the previous report and the newest one". "New" counts
# beside "report" only, as the suggested questions write it: "new volumes" are no place.
_WORDS_TO = (
    r"\s+(?!(?:year|quarter|month|week)\b)"
    r"(?:(?!(?:in|of|on|from|since|and|or|the|to|for|by)\b)[\w.&'\u2019-]+\s+){0,5}?"
)
_OR_SHORT = r"\s+(?:one|and|with|to|versus|vs)\b"
_NEW, _OLD = r"\b(?:newest|latest|most recent|last)", r"\b(?:previous|prior|preceding)"
_NEWEST = re.compile(rf"(?:{_NEW}{_WORDS_TO}|\bnew\s+)(?:report|note)\b", re.IGNORECASE)
_NEWEST_SHORT = re.compile(rf"{_NEW}{_OR_SHORT}", re.IGNORECASE)
_BEFORE = re.compile(rf"{_OLD}{_WORDS_TO}(?:report|note)\b", re.IGNORECASE)
_BEFORE_SHORT = re.compile(rf"{_OLD}{_OR_SHORT}", re.IGNORECASE)
_LAST_TWO = re.compile(rf"{_NEW}\s+(?:two|2){_WORDS_TO}(?:reports|notes)\b", re.IGNORECASE)
_INITIATION = re.compile(r"\b(?:re-?)?initiation\b", re.IGNORECASE)
# A question on more than one edition of a report that it names.
_EDITIONS = re.compile(r"\b(?:editions|reports|notes|across|since)\b", re.IGNORECASE)
# "How do the ratings on X differ across the analysts?"
_AUTHORS = re.compile(r"\b(?:analysts|authors|brokers|publishers)\b", re.IGNORECASE)
_DIFFER = re.compile(
    r"\b(?:across|among|between|compar\w+|differ\w*|(?:dis)?agree\w*|versus|vs)\b", re.IGNORECASE
)
# The words of a question that asks to compare reports and names no topic.
_BARE = frozenset(
    "a across against among analysts and are between can changed compare compared comparison did "
    "differ difference differences different do does each from give has have how i in is it me "
    "note notes of on other please report reports show tell that the their these to two versus "
    "view views vs we what which with you".split()
)
_NO_TITLE_WORD = frozenset(
    "a an and at by dated for from in its last latest most new newest note of on our published "
    "recent report research s the this".split()
)
_VIEW = re.compile(r"\b(?:views?|stance|opinion|thesis|ratings?|targets?)\b", re.IGNORECASE)
_RANKING = re.compile(
    r"\b(?:highest|largest|biggest|greatest|most|best|top|maximum|rank\w*|which|who)\b",
    re.IGNORECASE,
)


@dataclass
class TurnContext:
    """What a turn starts with."""

    turn: LiveTurn  # `shown` has the status `running`
    user: User
    request: TurnRequest
    # The earlier turns of the conversation as shown, oldest first: the last 3 at most.
    history: list[Turn] = field(default_factory=list)
    from_suggestion: FromSuggestion | None = None


@dataclass
class TurnOutcome:
    """The data of the turn record that only the pipeline knows."""

    decline_reason: DeclineReason | None
    control: Control
    router: RouterOutput | None = None
    plan: Plan | None = None
    filters: list[list[ClauseModel]] = field(default_factory=list)
    retrieved: list[Retrieved] = field(default_factory=list)
    claims: list[ClaimResult] = field(default_factory=list)
    # The passages that went to the writer, as the search returned them: for the suggester.
    passages: list[Mapping[str, Any]] = field(default_factory=list)
    prompts: dict[str, str] = field(default_factory=dict)  # prompt name to prompt version
    models: dict[str, str] = field(default_factory=dict)  # role to model name and version
    timings_ms: dict[str, float] = field(default_factory=dict)  # step name to milliseconds
    tokens: dict[str, dict[str, int]] = field(default_factory=dict)  # role to input, output, cached
    fault: str | None = None  # the class of an unexpected fault, and no message of it


async def run_turn(context: TurnContext, emit: Emit) -> TurnOutcome:
    """Run one turn to its end. Never raises: a fault ends the turn with "Service problem"."""
    now = clock.now()
    # The times of a snapshot that is stale are not known: it is at least this old.
    age = timedelta(seconds=settings.snapshot_stale_after_s)
    outcome = TurnOutcome(
        decline_reason=None,
        control=Control(
            snapshot_at=clock.to_text(now - age),
            snapshot_age_s=age.total_seconds(),
            restricted_hits=[],
            degraded=[],
        ),
    )
    shown = context.turn.shown
    decline: Decline | None = None
    a: Answer | None = None
    try:
        a = Answer(context, emit, outcome)
        await a.status("checks")
        built_at = a.reader.snapshot.built_at
        outcome.control.snapshot_at = clock.to_text(built_at)
        outcome.control.snapshot_age_s = max((now - built_at).total_seconds(), 0)
        await _answer(a, context.history)
    except Finished:
        pass
    except Declined as end:
        decline = end.decline
    except policy.SnapshotStale:
        decline = declined("service_problem").decline
    except Exception as fault:
        outcome.fault = type(fault).__name__
        log_fault(fault, turn_id=shown.turn_id)
        decline = declined("service_problem").decline
    finally:
        if a and a.read_ahead:
            a.read_ahead[1].cancel()  # no read outlives its turn; one that ended stays kept
    if decline:
        await _end_declined(shown, outcome, decline, emit)
    else:
        shown.status = "answered"
    _drop_restricted_facts(shown)
    return outcome


def _drop_restricted_facts(shown: Turn) -> None:
    """Take out the facts of a company that became restricted during the turn, and the sources
    that only they used. With a stale snapshot nobody knows, so every company counts."""
    try:
        restricted = policy.current_snapshot().restricted_keys()
    except policy.SnapshotStale:
        restricted = frozenset(fact.company_key for fact in shown.facts if fact.company_key)
    cited = {no for block in shown.blocks for no in block.citations}
    # On B and F a released sentence may be the only trace of its company, and `records/history.py`
    # finds that company by its fact. Without the fact, a restricted answer would show again later.
    needed = {source.fact_id for source in shown.sources if source.no in cited}
    if shown.path not in ("B", "F"):
        needed = set()
    shown.facts = [
        fact for fact in shown.facts if fact.company_key not in restricted or fact.fact_id in needed
    ]
    left = {fact.fact_id for fact in shown.facts}
    shown.sources = [
        source
        for source in shown.sources
        if source.no in cited or source.fact_id is None or source.fact_id in left
    ]


async def _end_declined(shown: Turn, outcome: TurnOutcome, decline: Decline, emit: Emit) -> None:
    shown.status = "declined"
    shown.decline = decline
    outcome.decline_reason = decline.reason
    if not any(block.kind == "sentence" for block in shown.blocks):
        shown.facts = []  # what no sentence states is not shown
    with suppress(Exception):  # a stream that cannot be written changes no record
        await emit("decline", decline.as_json())


# --- The question ----------------------------------------------------------------


async def _answer(a: Answer, history: Sequence[Turn]) -> None:
    request = a.request
    a.checks = a.shown.checks = Checks(
        # A check that did not run on a question never reads as passed.
        prompt_attack="unavailable" if request.question else "passed",
        personal_data="unavailable" if request.question else "passed",
        restricted_list="clear",
        evidence_gate=None,
        sentences=SentenceCounts(released=0, removed=0),
    )
    router = None
    if request.question:
        await _check_personal_data(a)
        if request.action == "topic_search" and not request.scope:
            # The screen has set the path, so the router is not asked. That is no fault: the
            # turn is not degraded, and the question is used as written. With a scope the turn
            # is a question on one report: the router types it, as it types any question.
            await _check_prompt_attack(a)
        elif not request.action and (
            fixed := small_talk.reply(request.question, a.user.display_name)
        ):
            await _check_prompt_attack(a)
            a.shown.path = "H"
            _check_path_is_on(a)
            await a.release("notice", fixed)
            return
        else:
            _read_ahead(a)
            router = await _ask_router(a, history)
    a.question = router.standalone_question if router else request.question or ""
    unclear = _find_companies(a, router)

    if router and router.type == "sensitive":
        a.shown.path = "H"
        raise declined("out_of_scope")
    # Code has answered the greetings. With the switch on the notes, what the router still takes for
    # small talk ("Summarise the call with management") asks about a note.
    if router and router.type == "small_talk" and request.sources == "reports":
        a.shown.path = "H"
        _check_path_is_on(a)
        await a.release("notice", texts.text("reply.small_talk"))
        return

    if request.sources != "reports":
        a.shown.path = "J"
        _check_path_is_on(a)
        await notes.answer(a)
        return
    if request.scope:
        await _answer_on_report(a, router, request.scope.document_id)
        return
    if unclear:
        raise _which_company(a, unclear, history)
    # A definition is that of the glossary when the question names a term of it.
    terms = lookups.definitions(a.question) if router and router.type == "definition" else []
    await _choose_path(a, router, bool(terms))
    _check_path_is_on(a)
    await _answer_on_path(a, router, terms)


async def _choose_path(a: Answer, router: RouterOutput | None, in_glossary: bool) -> None:
    """Set the path of a question on all reports, and correct the lookup of the router."""
    if a.request.action == "topic_search":
        a.shown.path = "C2"
    elif in_glossary:
        a.shown.path = "G"
    else:
        a.shown.path = _PATHS[router.type] if router else "A"
        if router and _asks_history(a, router):
            router.lookup = "rating_history"
            a.shown.path = "F"
        if router and a.shown.path == "F":
            await _correct_lookup(a, router)
            if router.lookup is None:
                a.shown.path = "A"


async def _correct_lookup(a: Answer, router: RouterOutput) -> None:
    """The lookup that the words of the question ask for. None: a report may answer it."""
    # The router takes "the upside on X" for a ranking, which would answer on another
    # company. For an X that code does not know, a report may give the target.
    over = not a.company_keys and coverage.asks_over_target(a.question)
    if over and router.lookup in ("coverage_list", "count_by_rating"):
        router.lookup = "highest_upside"  # "which Buy names trade above their target"
    ranks = _RANKING.search(a.question) or (over and coverage.SEVERAL.search(a.question))
    # "Which has the highest upside, X or Y?" is on these two, and not on the list.
    if router.lookup == "highest_upside" and (not ranks or len(a.company_keys) > 1):
        router.lookup = "price_target" if a.company_keys else None
    # A company that no list has: the router then takes its sector, and a report may cover it.
    if router.lookup in _ON_THE_LIST and not a.company_keys and _names_unlisted(a):
        router.lookup = None
        return
    # "EPS" and "FY2026" of such a question name no company.
    name = NAME if router.lookup == "estimate" else _NAME
    if router.lookup in _IN_REPORTS and not a.company_keys and name.search(a.question):
        router.lookup = None  # a name that no list has: a report may cover it
    elif router.lookup in _IN_REPORTS and a.company_keys:
        missing = await coverage.without_values(a, router.lookup, a.company_keys, router)
        if len(missing) == len(a.company_keys):
            router.lookup = None


def _names_unlisted(a: Answer) -> bool:
    """The question compares the analysts on a name that is no sector and no rating."""
    if not _compares_authors(a.question):
        return False
    names = lookups.sector_names(a.reader.snapshot, a.user.role)
    names += [form for one in policy.current_lists().ratings for form in (one.name, *one.aliases)]
    known = _words(" ".join(names)) | {"i"}
    return any(
        not _words(found[0]) <= known for found in re.finditer(r"(?<=[\w,;:] )[A-Z]\w*", a.question)
    )


async def _answer_on_path(a: Answer, router: RouterOutput | None, terms: Sequence[Fact]) -> None:
    publishers = _publishers_named(a)
    a.asks_outside_view = bool(publishers) and not coverage.OURS.search(a.question)
    if a.shown.path in ("A", "B", "D", "E", "F") and (compared := _reports_compared(a, router)):
        a.shown.path = "A"
        _check_path_is_on(a)
        await _compare(a, router, *compared)
        return
    edition = _edition_named(a, router)
    meant = edition or _reports_meant(a, publishers)
    if publishers and a.shown.path in ("A", "F") and _asks_value(a, router):
        edition = meant = meant or _reports_by(a, router, publishers)
    if edition and a.shown.path in ("B", "F"):  # the values of that report, and of no list
        a.shown.path = "A"
        _check_path_is_on(a)
    match a.shown.path:
        case "A" if meant:
            await _on_reports(a, router, meant)
        case "B" if len(meant) > 1:
            a.shown.path = "A"
            await _on_reports(a, router, meant)
        case "A" | "B":
            try:
                await (_path_a if a.shown.path == "A" else _path_b)(a, router)
            except Declined as none:
                # The gate passed on the last months, and the writer found no answer in them.
                if not a.in_window or none.decline.text != texts.text("decline.no_evidence"):
                    raise
                await _path_a(a, router, older_only=True)
        case "C1":
            await _path_c1(a, router)
        case "C2":
            await _path_c2(a)
        case "D" | "E":
            named = meant[0].document_id if len(meant) == 1 else _named_report(a, router)
            await _answer_on_report(a, router, named)
        case "F":
            assert router
            if publishers:  # else our values read as those of the publisher
                names = " and ".join(publishers.values())
                company = a.reader.company_name(a.company_keys[0])
                await a.release(
                    "notice", texts.text("reply.no_report_by", publisher=names, company=company)
                )
            await coverage.answer(a, router)
        case "G":
            await a.status("lookup")
            for term in a.card.add(terms):
                # The definition as stored: no model rewords it.
                text = templates.definition(str(term.value), term.label, len(terms) == 1)
                await a.code_sentence(text, [term])


def _asks_history(a: Answer, router: RouterOutput) -> bool:
    """ "How has the target on X changed?" The router gives such a question one type or lookup in
    one turn and another in the next, so the words of the question decide."""
    if router.type not in ("report_question", "coverage_fact"):
        return False
    if not a.company_keys or not a.reader.reads_equity() or _REASON.search(a.question):
        return False
    return router.lookup == "rating_history" or bool(
        (router.lookup in _OF_A_COMPANY or _RATING_OR_TARGET.search(router.metric or ""))
        and _RATING_OR_TARGET.search(a.question)
        and _CHANGED.search(a.question)
    )


def _check_path_is_on(a: Answer) -> None:
    if a.shown.path in settings.paths_off:
        a.degrade("path_off")
        raise declined("service_problem")


async def _check_personal_data(a: Answer) -> None:
    """Replace each finding. The question of the browser is not used or kept after this."""
    assert a.checks
    question = a.request.question or ""
    with a.timed("checks"):
        try:
            found = await ports().models.personal_data(question)
        except Unavailable:
            # Nothing has looked at the question, so no record may hold it.
            a.request.question = a.shown.question = "[removed]"
            raise declined("service_problem") from None
    question = texts.without_spans(question, found.spans)
    a.request.question = a.shown.question = question[: settings.question_max_chars]
    a.checks.personal_data = "blocked" if found.spans else "passed"
    if found.spans:
        raise Declined("out_of_scope", texts.text("decline.personal_data"))


def _read_shield(a: Answer, shield: ShieldResult | BaseException) -> None:
    """Set the prompt attack check. Declines on an attack, and when the check did not run."""
    assert a.checks
    if isinstance(shield, Unavailable):
        raise declined("service_problem")
    if isinstance(shield, BaseException):
        raise shield
    a.checks.prompt_attack = "blocked" if shield.attack_in_question else "passed"
    if shield.attack_in_question:
        raise declined("out_of_scope")


async def _check_prompt_attack(a: Answer) -> None:
    """The prompt attack check alone, for a turn that asks no router.

    The status and the timing have the names of the step with the router, so that the stream
    and the record keep their shape.
    """
    await a.status("routing")
    shield: ShieldResult | Unavailable
    with a.timed("routing"):
        try:
            shield = await ports().models.shield(a.request.question or "")
        except Unavailable as down:
            shield = down  # `_read_shield` declines on it, as it does beside the router
    _read_shield(a, shield)


async def _ask_router(a: Answer, history: Sequence[Turn]) -> RouterOutput | None:
    """The prompt attack check and the router, in parallel. The check is read first."""
    await a.status("routing")
    question = a.request.question or ""
    matches: dict[str, str] = {}
    for mention in matching.find_companies(question):
        for key in mention.company_keys:
            if matches.get(key) != "strong":
                matches[key] = mention.strength
    earlier = [
        {
            "question": turn.question,
            "answer": " ".join(b.text for b in turn.blocks if b.kind == "sentence")
            if turn.decline is None or turn.decline.reason != "restricted"
            else "",
        }
        for turn in history[-settings.router_history_turns :]
    ]
    version, system = system_prompt("router")
    a.outcome.prompts["router"] = version
    if a.request.scope:  # else "this report" reads as a question about the assistant
        a.outcome.prompts["router_report"], on_report = system_prompt("router_report")
        system = f"{system}\n\n{on_report}"
    asked = {
        "question": question,
        "companies": [
            {"company_key": key, "name": a.reader.company_name(key), "match": match}
            for key, match in matches.items()
        ],
    }
    turns = {"history": earlier}
    if earlier:  # "What about Sample Bank?" is read after the turns that it goes on from
        a.outcome.prompts["router_followup"], on_followup = system_prompt("router_followup")
        system = f"{system}\n\n{on_followup}"
    # A first question stays in front: behind anything else, the model sorts it otherwise.
    user = json.dumps(
        {
            **(turns | asked if earlier else asked | turns),
            "today": clock.now().date().isoformat(),
            "sectors": lookups.sector_names(a.reader.snapshot, a.user.role),
            "ratings": [
                name for one in policy.current_lists().ratings for name in (one.name, *one.aliases)
            ],
        },
        ensure_ascii=False,
    )
    # The model makes up a key for a company that only an earlier turn names, and code drops it
    # below. So the form of a key is told and not checked: a made-up one would cost the reply.
    schema = RouterOutput.model_json_schema()
    key_schema = schema["properties"]["companies"]["items"]
    form = {"pattern": key_schema.pop("pattern")}
    key_schema["description"] = f"Limits: {json.dumps(form)}"
    models = ports().models
    results: tuple[ShieldResult | BaseException, StructuredReply | BaseException]
    with a.timed("routing"):
        results = await asyncio.gather(
            models.shield(question),
            models.structured("router", system, user, schema),
            return_exceptions=True,
        )
    shield, reply = results
    if isinstance(reply, StructuredReply):
        a.used("router", reply.usage)
    _read_shield(a, shield)
    if isinstance(reply, Unavailable):
        a.degrade("router_unavailable")
        return None
    if isinstance(reply, BaseException):
        raise reply
    data = dict(reply.data)
    if data.get("type") not in _PATHS:
        data["type"] = "report_question"
    try:
        data["companies"] = [key for key in data["companies"] if key in matches]
        router = RouterOutput.model_validate(data)
        coverage.report_period(router)  # a period that is no date is invalid output as well
    except (KeyError, ValidationError, ValueError):
        return None
    a.outcome.router = router
    return router


_RISK_PASSAGES = 3
_IN_BRACKETS = re.compile(r"\s*\(([^()]{2,60})\)")


def _named_in_brackets(text: str, end: int, keys: tuple[str, ...]) -> tuple[str, ...]:
    """The companies of one mention that the words in brackets after it pick out.

    "ZZRL (Railways)": the industry of the coverage list, or the sector, the exchange or the
    region of the company list. The words count when they fit one of the companies only.
    """
    found = _IN_BRACKETS.match(text, end)
    if not found:
        return keys
    said = " ".join(found[1].split()).casefold()
    lists = policy.current_lists()
    words: dict[str, set[str]] = {key: set() for key in keys}
    for company in lists.companies:
        if company.company_key in words:
            words[company.company_key] |= {company.sector, company.exchange, company.region}
    for row in lists.coverage:
        if row.company_key in words:
            words[row.company_key].add(row.industry)
    named = tuple(key for key in keys if said in {word.casefold() for word in words[key]})
    return named if len(named) == 1 else keys


def _find_companies(a: Answer, router: RouterOutput | None) -> list[tuple[str, ...]]:
    """Set the companies of the turn. Declines on a restricted one, before any other step.

    Gives the mentions that match more than one company and that nothing makes clear.
    """
    chosen = a.request.company_key
    listed = router.companies if router else []
    found: list[str] = [chosen] if chosen else []
    unclear: list[tuple[str, ...]] = []
    restricted: list[str] = []
    asked = a.request.question or ""
    for point, text in (("question", asked), ("router_output", a.question)):
        for mention in matching.find_companies(text):
            keys = mention.company_keys
            if mention.strength == "weak":
                keys = tuple(key for key in keys if key in listed)
            if chosen in keys:
                keys = (str(chosen),)
            if len(keys) > 1:
                keys = _named_in_brackets(text, mention.end, keys)
            for key in keys:
                if key not in restricted and a.reader.any_restricted([key]):
                    restricted.append(key)
                    a.hit("question" if point == "question" else "router_output")
            if len(keys) == 1:
                found.append(keys[0])
            elif keys:
                unclear.append(keys)
    if chosen and a.reader.any_restricted([chosen]):
        restricted.append(chosen)
        a.hit("question")
    if restricted:
        assert a.checks
        a.checks.restricted_list = "blocked"
        tickers = dict.fromkeys(key.partition(":")[0] for key in restricted)
        raise Declined("restricted", texts.text("decline.restricted", tickers=", ".join(tickers)))
    # "Sample Rail (ZZRL)": the ticker makes the name clear.
    unclear = [keys for keys in unclear if not set(keys) & set(found)]
    a.company_keys = list(dict.fromkeys([*found, *(key for keys in unclear for key in keys)]))
    return [] if chosen else unclear


def _which_company(
    a: Answer, unclear: Sequence[tuple[str, ...]], history: Sequence[Turn]
) -> Declined:
    last = history[-1].decline if history else None
    if last and last.reason == "needs_clarification":
        return declined("needs_clarification")
    options = []
    for key in dict.fromkeys(key for keys in unclear for key in keys):
        company = a.reader.company(key)
        if company:
            label = f"{company.name} ({company.ticker}, {company.exchange})"
            options.append(OfferOption(label=label, company_key=key))
    return Declined(
        "needs_clarification",
        texts.text("decline.which_company"),
        Offer(kind="clarify", options=options[:10]),
    )


# --- Paths A, B and C: all reports ---------------------------------------------------


def _companies(a: Answer) -> list[str]:
    return [a.reader.company_name(key) for key in a.company_keys]


async def _source_line(a: Answer, passages: Sequence[Passage]) -> None:
    reports = {passage["document_id"] for passage in passages}
    if reports:
        await a.source_line(templates.searched(_companies(a), len(reports)))
    else:
        await a.source_line(templates.looked_up(_companies(a)))


async def _path_a(a: Answer, router: RouterOutput | None, *, older_only: bool = False) -> None:
    # Before the search: a notice that the reports are older is not said of the coverage list.
    led = router is not None and await coverage.lead_with_current(a, router)
    question = a.question
    if _UPSIDE.search(question):  # a report often gives only the two values that it rests on
        question += " Price target and share price."
    try:
        passages = await evidence(
            a,
            question,
            a.company_keys,
            settings.writer_passages_report_question,
            current=router is not None and router.time_intent == "current",
            # The rating scale of a report is a disclosure part as well.
            disclosure=router is not None and router.type in ("disclosure", "rating_scale"),
            older_only=older_only,
        )
    except RankerDown as down:
        if older_only:
            a.shown.source_line = None
        await _source_line(a, down.passages[:5])
        await a.show_passages(down.passages)
        return
    if not passages and not led:
        raise declined("no_evidence")
    # "What is the rating on X and why?": code has given the rating, so only the reason is open.
    why = led and len(a.company_keys) == 1 and _asks_why_rated(a, router)
    if passages:
        passages = await _with_risks(a, a.question, passages)
    if older_only:  # the line on the last months gives the number of their reports
        a.shown.source_line = None
    await _source_line(a, passages)
    unexplained = why and await coverage.say_no_reason(a, a.company_keys[0], passages)
    if not passages:
        return
    if led and not unexplained and (row := a.reader.live_report(passages[0]["document_id"])):
        await coverage.say_what_report_stated(a, row)
    reasons = templates.view_question(_companies(a)[0]) if why else None
    if not await write(a, "answer", passages, only=reasons):
        await a.show_passages(passages)


def _asks_why_rated(a: Answer, router: RouterOutput | None) -> bool:
    asked = f"{router.metric if router else ''}\n{a.question}".casefold()
    return "rating" in asked and bool(_REASON.search(a.question))


_UPSIDE = re.compile(r"\b(?:up|down)side\b", re.IGNORECASE)
_RISK = re.compile(r"\brisks?\b", re.IGNORECASE)


async def _with_risks(a: Answer, question: str, passages: list[Passage]) -> list[Passage]:
    """For a question on risks, also what the best report says under its heading on risks.

    Such a part is often short and names no company, so the search ranks it low or not at all,
    and the writer would take another sentence of the report for its key risk.
    """
    row = a.reader.live_report(passages[0]["document_id"]) if passages else None
    if row is None or not _RISK.search(question):
        return passages
    entries = await _load(a, row)
    known = {passage["passage_id"] for passage in passages}
    risks = [
        _as_found(entry)
        for entry in _of_the_report(entries)
        if entry.section_path
        and _RISK.search(entry.section_path[-1])
        and entry.index_doc.content_type != "disclosure"
        and entry.index_doc.passage_id not in known
    ]
    return [*passages, *risks[:_RISK_PASSAGES]]


async def _path_b(a: Answer, router: RouterOutput | None) -> None:
    assert router
    if a.reader.snapshot.entitlement(a.user.role) is None:
        raise declined("no_evidence")
    plan = await _plan(a)
    passages: dict[str, Passage] = {}
    for step in plan.steps:
        # A plan names no company that the question does not name.
        keys = [key for key in step.companies if key in a.company_keys]
        questions = [step.question or a.question]
        if step.kind == "lookup" and step.lookup:
            of_company = step.lookup in _IN_REPORTS
            named = step.companies
            if not of_company or keys or (a.company_keys and not step.companies):
                await a.status("lookup")
                asked = keys or a.company_keys
                await coverage.step_facts(a, step.lookup, asked, router)
                keys = await coverage.without_values(a, step.lookup, asked) if of_company else []
                if not keys:
                    continue
                named = [a.reader.company_name(key) for key in keys]
            # The list has none of these companies, and a report may state the values.
            named = named[: settings.plan_max_steps]
            values = "Estimates" if step.lookup == "estimate" else "Rating and price target"
            questions = [f"{values} of {name}" for name in named] or questions
        for question in questions:
            try:
                found = await evidence(
                    a,
                    question,
                    keys,
                    settings.writer_passages_plan_step,
                    current=router.time_intent == "current",
                )
            except RankerDown as down:
                await _source_line(a, down.passages[:5])
                await a.show_passages(down.passages)
                return
            for passage in await _with_risks(a, question, found):
                passages.setdefault(passage["passage_id"], passage)
    if not passages and not a.shown.facts:
        raise declined("no_evidence")
    await _source_line(a, list(passages.values()))
    if not await write(a, "answer", list(passages.values())):
        if not passages:
            raise declined("service_problem")
        await a.show_passages(list(passages.values()))


async def _plan(a: Answer) -> Plan:
    """The plan, with the first 4 steps. A planner that is not there or an invalid plan is a
    fault: the turn ends with "Service problem"."""
    version, system = system_prompt("planner")
    a.outcome.prompts["planner"] = version
    companies = [{"company_key": key, "name": a.reader.company_name(key)} for key in a.company_keys]
    user = json.dumps({"question": a.question, "companies": companies}, ensure_ascii=False)
    with a.timed("planning"):
        reply = await ports().models.structured("planner", system, user, Plan.model_json_schema())
    a.used("planner", reply.usage)
    plan = Plan.model_validate(
        {**reply.data, "steps": reply.data["steps"][: settings.plan_max_steps]}
    )
    earlier: set[str] = set()
    for step in plan.steps:
        if step.step_id in earlier or not earlier.issuperset(step.depends_on):
            raise ValueError("A step of the plan does not follow from an earlier one")
        earlier.add(step.step_id)
    a.outcome.plan = plan
    return plan


async def _in_sectors(a: Answer, sectors: Sequence[str]) -> dict[str, SearchHit | None]:
    """The reports on these sectors or industries, each with the hit that found it.

    What the lists say of a report decides. They say nothing of most reports (257 of 258 had no
    sector on 2026-12-27), and then its words decide: a hit that passes the gate.
    """
    # shortcut: the search reads summaries, and 86 of 293 live reports had none on 2026-12-27; it
    # also gives 50 places, of which mining filled 44. A report that it misses is not on the list.
    # The body text is no way out: it lists a restaurant chain under banks. Give the reports their
    # industry in the publishing records, and the lists decide.
    # Not the words of the question: "recent report in the energy sector" also finds the letters of
    # funds that touch on energy (13 of 20 hits on the live store, and 3 of 8 with this text).
    text = f"Report on a company in the sector {' or '.join(sectors)}"
    hits, found = await query(a, text, [], content_types=("key_points", "doc_summary"))
    best: dict[str, SearchHit] = {}
    for hit in gate(a, hits, found, drop_under=settings.gate_pass):
        best.setdefault(hit.passage["document_id"], hit)
    # The router writes the word of the question when no list and no report has a name for it: the
    # sector of a report then does not say that the report is on another one.
    known = lookups.sector_names(a.reader.snapshot, a.user.role)
    names = {name.casefold() for name in known}
    asked = {name.strip().casefold() for name in sectors}
    within: dict[str, SearchHit | None] = {}
    for document_id, groups in lookups.report_groups(a.reader.live_reports()).items():
        own = {name.casefold() for name in groups}
        on_another = own and asked <= names
        if own & asked or (document_id in best and not on_another):
            within[document_id] = best.get(document_id)
    return within


async def _path_c1(a: Answer, router: RouterOutput | None) -> None:
    """Find reports by attributes: from the catalogue, newest first."""
    await a.status("lookup")
    sectors = router.sectors if router and not a.company_keys else []
    try:
        within = await _in_sectors(a, sectors) if sectors else None
    except RankerDown as down:
        await _source_line(a, down.passages[:5])
        await a.show_passages(down.passages)
        return
    found = {}
    total = 0
    analyst = coverage.analyst(router)[0] if router and router.analyst_ref else None
    companies: list[str | None] = [*a.company_keys]
    for key in companies or [None]:
        listed = await lookups.report_list(
            a.reader.snapshot,
            a.user.role,
            document_ids=within,
            company=key,
            analyst=analyst,
            page_size=_REPORTS_LISTED,
            **coverage.report_period(router),
        )
        # A report on two of the companies is counted once when both lists show it.
        total += listed.total - sum(item.document_id in found for item in listed.items)
        found.update({item.document_id: item for item in listed.items})
    if not found:
        raise declined("no_evidence")
    await a.source_line(templates.searched(_companies(a) or sectors, total))
    newest = sorted(found.values(), key=lambda item: item.published_at, reverse=True)
    for item in newest[:_REPORTS_LISTED]:
        hit = within.get(item.document_id) if within else None
        await _release_hit(
            a,
            ReportHit(
                document_id=item.document_id,
                title=item.title,
                doc_kind=item.doc_kind,
                published_at=item.published_at,
                company_names=item.company_names,
                page_count=item.page_count,
                page=hit.passage["page_from"] if hit else None,
                snippet=_snippet(hit.passage["answer_text"], a.question) if hit else None,
                ranker_score=hit.ranker_score if hit else None,
            ),
        )
    _check_a_hit_was_sent(a)


async def _path_c2(a: Answer) -> None:
    """Find reports by topic: the best passage of each report."""
    try:
        hits, found = await query(
            a, a.question, a.company_keys, content_types=("key_points", "doc_summary")
        )
    except RankerDown as down:
        await _source_line(a, down.passages[:5])
        await a.show_passages(down.passages)
        return
    best: dict[str, tuple[CatalogDocument, Passage, float | None]] = {}
    for hit in gate(a, hits, found, drop_under=settings.gate_pass):
        row = a.reader.live_report(hit.passage["document_id"])
        # A report that names a restricted company is not listed (docs/specs/11-lookups.md).
        if row and a.reader.can_open(row.document_id):
            best.setdefault(row.document_id, (row, hit.passage, hit.ranker_score))
    if not best:
        raise declined("no_evidence")
    await _source_line(a, [passage for _, passage, _ in best.values()])
    for row, passage, score in best.values():
        await _release_hit(
            a,
            ReportHit(
                document_id=row.document_id,
                title=row.title,
                doc_kind=row.doc_kind,
                published_at=row.published_at,
                company_names=[c.name for key in row.company_keys if (c := a.reader.company(key))],
                page_count=row.page_count,
                page=passage["page_from"],
                snippet=_snippet(passage["answer_text"], a.question),
                ranker_score=score,
            ),
        )
    _check_a_hit_was_sent(a)


def _snippet(text: str, question: str) -> Snippet | None:
    """The sentence that fits the question best, and its neighbours."""
    places = sentences(text)
    if not places:
        return None
    at = best_sentence(text, question)
    start, end = places[at]
    first = places[at - 1][0] if at else start
    last = places[at + 1][1] if at + 1 < len(places) else end
    return Snippet(pre=text[first:start], hit=text[start:end], post=text[end:last])


async def _release_hit(a: Answer, hit: ReportHit) -> None:
    """The checks 6 and 8, then the block. A hit that fails is left out."""
    snippet = hit.snippet
    text = f"{snippet.pre}{snippet.hit}{snippet.post}" if snippet else ""
    if a.reader.can_open(hit.document_id) and a.screened(f"{hit.title}\n{text}"):
        await a.release("report_hit", hit.title, report_hit=hit)


def _check_a_hit_was_sent(a: Answer) -> None:
    if not a.shown.blocks:
        raise declined("no_evidence")


# --- Paths D, E and I: one report ------------------------------------------------------


def _publishers_named(a: Answer) -> dict[str, str]:
    """The outside publishers that a question on one company names, as key and name.

    The list of analysts holds the analysts of the firm and the publishers of outside reports. One
    that covers a company is of the firm: its view is the coverage list. With no such list, the
    authors of the reports with a rating of the firm's scale are. A name in the name of the company
    or beside it in brackets, "Sample Bank (SB)", means the company.
    """
    if len(a.company_keys) != 1:
        return {}
    lists = policy.current_lists()
    of_the_firm = {row.analyst_key for row in lists.coverage} or lookups.authors_with_ratings()
    companies = [(found.start, found.end) for found in matching.find_companies(a.question)]
    named = {}
    for one in lists.analysts:
        # A list may hold a period in the place of a name: "2025 Q1" names no publisher.
        if one.analyst_key in of_the_firm or without_periods(one.name) != one.name:
            continue
        name = rf"(?<![\w(]){re.escape(one.name)}(?!\w|\s*\()"
        for found in re.finditer(name, a.question, re.IGNORECASE):
            if not any(start <= found.start() and found.end() <= end for start, end in companies):
                named[one.analyst_key] = one.name
    return named


def _asks_value(a: Answer, router: RouterOutput | None) -> bool:
    """The question asks for a value that the coverage list holds as well."""
    return router is not None and (
        a.shown.path == "F"
        or router.type == "coverage_fact"
        or bool(_RATING_OR_TARGET.search(router.metric or ""))
    )


def _on_the_company(a: Answer, publishers: Collection[str]) -> list[CatalogDocument]:
    """The live reports on the one company of the question, of these publishers when it names any.
    The order of the lists, turned round: of two reports of one time, both take the same."""
    (key,) = a.company_keys
    rows = a.reader.live_reports()[::-1]
    if not publishers:
        return [row for row in rows if key in row.company_keys]
    rows = [row for row in rows if any(author in publishers for author in row.author_ids)]
    # An outside report often comes with no company, and its title names it.
    on_it = [row for row in rows if key in (row.company_keys or matching.title_keys(row.title))]
    # One on a sector gives its view of the company as well.
    return on_it or [row for row in rows if key in row.named_company_keys]


def _reports_by(
    a: Answer, router: RouterOutput | None, publishers: Collection[str]
) -> list[CatalogDocument]:
    """The newest report of each publisher on the company. All of them when the question names a
    period or asks how a value changed: the newest one may not hold it.

    shortcut: no limit on the number, set one when a publisher has more than a few on a company."""
    # A term sheet of an issuer holds no view on the company.
    rows = [r for r in _on_the_company(a, publishers) if r.doc_kind != "Offering document"]
    # Not by the lookup alone: it is taken away for a company that is not on the coverage list.
    history = router is not None and router.lookup == "rating_history"
    if history or periods(a.question) or _CHANGED.search(a.question):
        return rows
    return list({row.author_ids[0]: row for row in rows}.values())


def _is_initiation(row: CatalogDocument) -> bool:
    return row.report_reason == "Initiating Coverage" or bool(_INITIATION.search(row.title))


def _reports_meant(a: Answer, publishers: Collection[str]) -> list[CatalogDocument]:
    """The reports on the one company of the question that it names by their place: its initiation,
    the report before the newest, the newest. In this order, and none when one is not loaded.

    No search finds them: it ranks by the words, and "newest" is no word of a report."""
    first, before, newest, two = (
        bool(pattern.search(a.question)) for pattern in (_INITIATION, _BEFORE, _NEWEST, _LAST_TWO)
    )
    if len(a.company_keys) != 1 or not (first or before or newest or two):
        return []
    before = before or two or bool(_BEFORE_SHORT.search(a.question))
    rows = _on_the_company(a, publishers)
    if a.shown.path in ("D", "E"):  # a closed report has no summary: the newest one that opens
        rows = [row for row in rows if a.reader.can_open(row.document_id)] or rows
    wanted = []
    if first:  # the report type says it, or the title
        wanted.append([row for row in rows if _is_initiation(row)][:1])
    if before:
        wanted.append(rows[-2:-1])
    # "What has changed since the initiation?" is up to the newest report.
    if newest or two or _NEWEST_SHORT.search(a.question) or _CHANGED.search(a.question):
        wanted.append(rows[-1:])
    if not all(wanted):
        return []
    return list({row.document_id: row for (row,) in wanted}.values())


def _reports_compared(
    a: Answer, router: RouterOutput | None
) -> tuple[list[CatalogDocument], str, str | None] | None:
    """The reports that a question compares, the oldest first, what the writer is asked on each of
    them, and the topic of the question. No topic: it is on the view of each report. None when it
    names no two titles and does not compare the analysts."""
    if len(titles := _titles_named(a)) > 1:
        rows = list(titles.values())
        if a.reader.any_restricted([key for row in rows for key in row.company_keys]):
            raise Declined("restricted", texts.text("decline.restricted_report"))
        topic = _topic(a, list(titles))
        view = templates.compare_question(one_day=_one_day(rows))
    elif len(a.company_keys) == 1 and _compares_authors(a.question):
        authors = {author for row in a.reader.live_reports() for author in row.author_ids}
        rows = _reports_by(a, router, authors)
        found = matching.find_companies(a.question)
        topic = "" if _VIEW.search(a.question) else _topic(a, [_spaced(one.text) for one in found])
        view = templates.authors_question(_companies(a)[0], one_day=_one_day(rows))
    else:
        return None
    if not rows:
        return None
    ask = templates.compare_on_topic(topic, one_day=_one_day(rows)) if topic else view
    return sorted(rows, key=lambda row: row.published_at), ask, topic or None


def _topic(a: Answer, names: Sequence[str]) -> str:
    """What is left of the question without these titles or companies: "on gold production"."""
    # The router may have corrected a title: then the question as typed has it.
    asked = [a.question, a.request.question or ""]
    text = next((t for t in asked if all(f" {n} " in f" {_spaced(t)} " for n in names)), asked[0])
    for name in sorted(names, key=len, reverse=True):
        words = r"\W+".join(map(re.escape, name.split()))
        text = re.sub(rf"(?<!\w){words}(?!\w)", " ", text, flags=re.IGNORECASE)
    left = [word.strip("\"'\u201c\u201d\u2018\u2019,;:.?!()") for word in text.split()]
    known = _BARE | {"authors", "brokers", "publishers"}
    return _RANKED.sub("", " ".join(word for word in left if word and not _words(word) <= known))


def _one_day(rows: Sequence[CatalogDocument]) -> bool:
    return len({row.report_date for row in rows}) < len(rows)


def _compares_authors(question: str) -> bool:
    return bool(_AUTHORS.search(question) and _DIFFER.search(question))


def _titles_named(a: Answer) -> dict[str, CatalogDocument]:
    """The report of each whole title that stands in the question, by the words of the title. The
    router has room for one title only, and a search ranks by the words of the passages.

    Of the editions with one title, the one of a date in the question counts, else the newest.
    None at all when a title is that of several companies and the question names none of them:
    one report less would be another comparison.
    """
    # The router may correct a word of a title: the question as typed counts as well.
    asked = [f" {_spaced(text)} " for text in (a.request.question or "", a.question)]
    titles: dict[str, list[CatalogDocument]] = {}
    for row in a.reader.live_reports():
        title = _spaced(row.title)
        if " " in title and any(f" {title} " in text for text in asked):
            titles.setdefault(title, []).append(row)
    dates = periods(a.question)
    named = {}
    for title, rows in titles.items():
        # "Sample: Rail" inside "Sample: Rail Monitor" is no title of its own.
        longer = [other for other in titles if other != title and f" {title} " in f" {other} "]
        alone = asked
        for other in longer:
            alone = [text.replace(f" {other} ", " | ") for text in alone]
        if not any(f" {title} " in text for text in alone):
            continue
        if len({tuple(row.company_keys) for row in rows}) > 1:
            rows = [row for row in rows if set(row.company_keys) & set(a.company_keys)]
            if len({tuple(row.company_keys) for row in rows}) != 1:
                return {}
        named[title] = next((row for row in rows if _is_of(row, dates)), rows[0])
    return named


def _spaced(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def _words(text: str) -> set[str]:
    return set(_spaced(text).split())


def _title_words(text: str) -> set[str]:
    return _words(text) - _NO_TITLE_WORD


def _is_of(row: CatalogDocument, asked: Sequence[Period]) -> bool:
    year, month, day = map(int, row.report_date.split("-"))
    return ("date", year, month, day) in asked or ("month", year, month) in asked


def _edition_named(a: Answer, router: RouterOutput | None) -> list[CatalogDocument]:
    """The one report that the question names by words of its title: "the <title> report of July
    2025", or its newest edition when the question gives no date. Else none.

    Two editions of a report have one title and hold the same tables. A search takes passages of
    both, and the answer then had a value of the older one. The words must fit one title only, so
    the name of a company or of a publisher alone names no report.
    """
    named = (router.document_ref if router else None) or ""
    words = _title_words(without_periods(named))
    if words <= _title_words(" ".join(_companies(a))):
        return []
    if any(p.search(a.question) for p in (_EDITIONS, _BEFORE, _BEFORE_SHORT)):
        return []
    rows = [
        row
        for row in a.reader.live_reports()
        if words <= _title_words(row.title)
        and (
            not row.company_keys
            or not a.company_keys
            or set(row.company_keys) & set(a.company_keys)
        )
    ]

    if dated := periods(named):
        rows = [row for row in rows if _is_of(row, dated)]
    if len({(row.title, *row.company_keys) for row in rows}) != 1:
        return []
    # The date of an older edition, which the router may have left out of the title.
    if any(_is_of(row, periods(a.question)) for row in rows[1:]):
        return []
    return rows[:1]


def _named_report(a: Answer, router: RouterOutput | None) -> str:
    """The one report that the question names: by its identifier, else by its title."""
    wanted = (router.document_ref if router else None) or ""
    readable = a.reader.live_reports()
    found = [row for row in readable if row.document_id == wanted.strip()] or [
        row for row in readable if row.title.casefold() == wanted.strip().casefold()
    ]
    if len(found) != 1:
        raise declined("needs_clarification")
    return found[0].document_id


async def _answer_on_report(a: Answer, router: RouterOutput | None, document_id: str) -> None:
    not_available = texts.text("decline.restricted_report")
    try:
        row = lookups.readable_report(a.reader.snapshot, a.user.role, document_id)
    except lookups.ReportNotFound:  # withdrawn since the turn was created
        raise Declined("no_evidence", not_available) from None
    except lookups.ReportRestricted:
        assert a.checks
        a.checks.restricted_list = "blocked"
        a.hit("question")
        raise Declined("restricted", not_available) from None

    action, type_ = a.request.action, router.type if router else None
    if action == "summary_short" or (action is None and type_ == "summary_stored"):
        a.shown.path = "D"
        _check_path_is_on(a)
        if not await _stored_summary(a, row):
            a.shown.path = "E"
            _check_path_is_on(a)
            await _write_summary(a, row, "summary_short")
    elif action == "summary_long" or type_ == "summary_custom":
        a.shown.path = "E"
        _check_path_is_on(a)
        await _write_summary(a, row, "summary_long")
    else:
        a.shown.path = "I"
        _check_path_is_on(a)
        await _path_i(a, router, row)


# Stored text of a report, and no output of a model for a turn: not an answer cache (NFR-042).
_PASSAGE_FILES: WeakKeyDictionary[FileStore, dict[tuple[str, int, str], PassageFile]] = (
    WeakKeyDictionary()
)
# shortcut: 32 is a guess, set it from the memory of a process when the turn records show slow
# `load` steps on reports that many turns ask.
_PASSAGE_FILES_KEPT = 32
_TOKENS_OF_FIELDS = 50  # the name, the title, the date and the section of a passage in the prompt


async def _passage_file(row: CatalogDocument) -> PassageFile:
    """The passage file of a report version, read and checked once for each process.

    The key is the document, the version and the load job: the loader writes a passage file
    again only under a new version or in a new run (`_decide` and `_push` of
    app/loading/load.py). The files of a file store go with that store, so two stores, and two
    tests, never share one. A file that is missing or not valid raises, and is not kept.

    Every turn gets the same object, with every passage that the store holds and no vector. So
    a caller never changes it, and screens it for its own turn.
    """
    files = ports().files
    kept = _PASSAGE_FILES.setdefault(files, {})
    key = (row.document_id, row.version, row.load_job_id)
    file = kept.pop(key, None)  # and back in below, as the one used last
    if file is None:
        # shortcut: turns that arrive while one of them reads a file each read it, share that
        # read when the turn records show slow `load` steps of several turns at one moment.
        content = await files.get("passages", f"{row.document_id}/v{row.version}.json")
        file = PassageFile.model_validate_json(content)
        for entry in file.passages:
            passage = entry.index_doc
            passage.vector = None  # most of the memory of a file, and no turn reads it
            if passage.text_exact == passage.text:
                passage.text_exact = passage.text  # the loader writes the words twice: one copy
        if len(kept) >= _PASSAGE_FILES_KEPT:
            del kept[next(iter(kept))]  # the one used longest ago: a dict keeps its order
    kept[key] = file
    return file


def _read_ahead(a: Answer) -> None:
    """Start to read the passage file of the report of the turn, beside the router.

    The router does not choose the report of a turn with a scope, so the read does not wait for
    it. The read decides nothing and shows nothing: `_answer_on_report` applies its rules after
    the router, and `_load` screens the passages. A report that the user may not read, or a
    restricted one, is not read: the turn declines at its place.
    """
    if a.request.scope is None:
        return
    try:
        row = lookups.readable_report(a.reader.snapshot, a.user.role, a.request.scope.document_id)
    except (lookups.ReportNotFound, lookups.ReportRestricted):
        return
    read = asyncio.ensure_future(_passage_file(row))
    # A turn that ends before `_load` never asks for the fault of the read: this does.
    read.add_done_callback(lambda done: done.cancelled() or done.exception())
    a.read_ahead = row, read


async def _load(a: Answer, row: CatalogDocument) -> list[PassageEntry]:
    """The passages of a report in reading order, without those that name a restricted company."""
    with a.timed("load"):
        if a.read_ahead and a.read_ahead[0] == row:
            file = await a.read_ahead[1]  # a fault of the read is raised here, as without it
        else:
            file = await _passage_file(row)
    entries = [e for e in file.passages if not a.reader.passage_is_restricted(_as_found(e))]
    if len(entries) < len(file.passages):
        a.hit("passages")
    return sorted(entries, key=lambda entry: entry.seq)


def _of_the_report(entries: Sequence[PassageEntry]) -> list[PassageEntry]:
    return [entry for entry in entries if not is_generated(_as_found(entry))]


def _size(entries: Sequence[PassageEntry]) -> int:
    """About how many tokens the writer gets for these passages.

    The loader counted the printed text. In the prompt each value of a table has the name of its
    column before it, and that makes a report with many tables up to 70% longer. An estimate, within
    7% of the count on 81 reports: a count needs a file that the first question would fetch.
    """
    size = 0.0
    for entry in entries:
        printed = entry.index_doc.answer_text
        sent = with_column_names(printed, entry.index_doc.report_date)
        size += entry.tokens * len(sent) / max(len(printed), 1) + _TOKENS_OF_FIELDS
    return round(size)


def _as_found(entry: PassageEntry) -> Passage:
    """A passage of the file, as a search returns it."""
    return entry.index_doc.model_dump(mode="json", exclude={"vector", "text_exact"})


async def _stored_summary(a: Answer, row: CatalogDocument) -> bool:
    """Path D: the stored text, sentence by sentence. False when the report has none."""
    if row.summary_passage_id is None:
        return False
    entries = await _load(a, row)
    summary = next(
        (_as_found(e) for e in entries if e.index_doc.passage_id == row.summary_passage_id), None
    )
    if summary is None:
        return False
    await a.source_line(templates.read_report(row.published_at))
    a.outcome.passages = [summary]  # for the suggester: the stored text is the passage of the turn
    text = summary["answer_text"]
    for start, end in sentences(text):
        await a.code_sentence(text[start:end], passage=summary)
    return bool(a.released)


async def _write_summary(a: Answer, row: CatalogDocument, task: Task) -> None:
    """Path E: the writer summarises the report."""
    entries = _of_the_report(await _load(a, row))
    partial = _size(entries) > settings.whole_report_max_tokens
    if partial:
        entries = _top_of_each_section(entries, settings.whole_report_max_tokens)
        a.start_with("partial_summary")
    if not entries:
        raise no_evidence(a, in_report=True)
    a.card.add_box(row)
    await a.source_line(templates.read_report(row.published_at))
    passages = [_as_found(entry) for entry in entries]
    if not await write(a, task, passages, in_report=True, partial=partial) and not a.released:
        raise declined("service_problem")  # no question, so no passage "matches" it


def _top_of_each_section(entries: Sequence[PassageEntry], cap: int) -> list[PassageEntry]:
    """The first passage of every section, then the second, up to the cap, in reading order."""
    sections: dict[tuple[str, ...], int] = {}
    ranked = []
    for entry in entries:
        section = tuple(entry.section_path)
        sections[section] = sections.get(section, 0) + 1
        ranked.append((sections[section], entry.seq, entry))
    kept, tokens = [], 0
    for _, _, entry in sorted(ranked, key=lambda item: item[:2]):
        tokens += _size([entry])
        if tokens > cap:
            break
        kept.append(entry)
    return sorted(kept, key=lambda entry: entry.seq)


async def _path_i(a: Answer, router: RouterOutput | None, row: CatalogDocument) -> None:
    """A question on one report, answered from that report only."""
    if router and router.type == "coverage_fact":
        if router.lookup in ("current_rating", "price_target"):
            await a.status("lookup")
            with_current = router.time_intent == "current"
            if await coverage.answer_in_report(a, row, with_current=with_current):
                return
    entries = _of_the_report(await _load(a, row))
    whole = _size(entries) <= settings.report_question_max_tokens
    try:
        if whole:
            passages = [_as_found(entry) for entry in entries]
        else:
            passages = await _search_report(a, row)
        if not passages:
            raise no_evidence(a, in_report=True)
        a.card.add_box(row)
        await a.source_line(templates.read_report(row.published_at))
        if await write(a, "answer", passages, in_report=True):
            return
        # The whole report is not "the passages that match": the search finds those.
        if whole:
            passages = await _search_report(a, row)
            if not passages:
                raise no_evidence(a, in_report=True)
    except RankerDown as down:
        passages = down.passages
        await a.source_line(templates.read_report(row.published_at))
    await a.show_passages(passages)


async def _on_reports(
    a: Answer, router: RouterOutput | None, rows: Sequence[CatalogDocument]
) -> None:
    """A question on reports that it names by their place, answered from these reports only."""
    if router:
        await coverage.lead_with_current(a, router)
    read = [_of_the_report(await _load(a, row)) for row in rows]
    whole = sum(map(_size, read)) <= settings.report_question_max_tokens
    await a.source_line(templates.read_report(*(row.published_at for row in rows)))
    passages: list[Passage] = []
    try:
        for row, entries in zip(rows, read, strict=True):
            passages += (
                [_as_found(entry) for entry in entries] if whole else await _search_report(a, row)
            )
    except RankerDown as down:
        await a.show_passages(down.passages)
        return
    # Asked on the view alone, the writer gives a target with a cause that no report states.
    asks_view = len(rows) > 1 and _VIEW.search(a.question)
    only = templates.views_question(a.question) if asks_view else None
    try:
        if not passages:
            raise declined("no_evidence")
        if not await write(a, "answer", passages, only=only):
            await a.show_passages(passages)
    except Declined as none:
        if none.decline.text != texts.text("decline.no_evidence"):
            raise
        # Other reports may hold it: "the published research does not" would be wrong.
        raise Declined("no_evidence", texts.text("decline.no_evidence_named")) from None


async def _compare(
    a: Answer,
    router: RouterOutput | None,
    rows: Sequence[CatalogDocument],
    ask: str,
    topic: str | None,
) -> None:
    """A question that compares reports: `ask` goes to the writer once for each report, with the
    passages of that report. With all of them in one call it may leave a report out, and the half
    of a comparison reads as the whole. With no `topic`, code first gives the rating and the target
    of each report box, which no passage may hold in words."""
    if router:
        await coverage.lead_with_current(a, router)
    read = [_of_the_report(await _load(a, row)) for row in rows]
    whole = sum(map(_size, read)) <= settings.report_question_max_tokens
    await a.source_line(templates.read_report(*(row.published_at for row in rows)))
    for row in rows if topic is None else ():
        await coverage.say_what_report_stated(a, row, only_if_old=False)
    # Not the sentences on the other reports: two reports may name the same risk, and the writer
    # leaves out what is said.
    said = [block.text for block in a.shown.blocks if block.kind == "sentence"]
    sent: list[Passage] = []
    silent = []
    for row, entries in zip(rows, read, strict=True):
        if whole or topic is None:  # no search finds "what does it say"
            if not whole:
                cap = settings.report_question_max_tokens // len(rows)
                entries = _top_of_each_section(entries, cap)
            passages = [_as_found(entry) for entry in entries]
        else:
            # The titles of the other reports would count against each passage of this one.
            try:
                passages = await _search_report(a, row, f"{row.title}: {topic}")
            except RankerDown as down:
                await a.show_passages(down.passages)
                return
        sent += passages
        before = a.released
        stopped = texts.text("reply.report_stopped", day=values.day(row.report_date))
        if passages and not await write(
            a, "answer", passages, only=ask, said=said, stopped=stopped
        ):
            await a.show_passages(passages)
            return
        if a.released == before:
            silent.append(row)
    a.outcome.passages = sent
    if not a.released:
        removed = a.checks and a.checks.sentences.removed
        reason = "nothing_passed" if removed else "no_evidence_named"
        raise Declined("no_evidence", texts.text(f"decline.{reason}"))
    for row in silent:
        day = values.day(row.report_date)
        await a.release("notice", texts.text("reply.nothing_in_report", day=day))


async def _search_report(
    a: Answer, row: CatalogDocument, question: str | None = None
) -> list[Passage]:
    return await evidence(
        a,
        question or a.question,
        [],
        settings.writer_passages_report_question,
        disclosure=True,
        document_id=row.document_id,
    )
