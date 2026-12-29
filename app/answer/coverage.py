"""Path F: coverage facts, answered by code with the sentences of `templates.py`."""

import re
from collections.abc import Sequence
from typing import Any

from app import clock, texts
from app.answer import templates
from app.answer.numbers import find_numbers
from app.answer.reader import Passage
from app.answer.state import Answer, Declined, declined
from app.answer.words import phrase
from app.facts import lookups, values
from app.models.answer import Fact, RouterOutput
from app.models.loading import CatalogDocument
from app.policy import snapshot as policy


def analyst(router: RouterOutput) -> tuple[str, str]:
    """The key and the name of the one analyst that the question names."""
    wanted = (router.analyst_ref or "").strip().casefold()
    found = [
        (one.analyst_key, one.name)
        for one in policy.current_lists().analysts
        if wanted in (one.name.casefold(), one.analyst_key.casefold())
    ]
    if len(found) != 1:
        raise declined("needs_clarification")
    return found[0]


_NAMES_ASKED = re.compile(
    r"\b(?:which|(?:what|who) are|(?:name|list) (?:them|the)"
    r"|(?:show|give) me (?!how many|the (?:number|count)))\b",
    re.IGNORECASE,
)


def _ratings_to_name(a: Answer, router: RouterOutput) -> list[str]:
    """For a count, the ratings whose companies the question also asks to name: those after its
    first "which", else all of the router. The router does not tell a rating to count from one
    to name. None when the question asks for a number only."""
    asked = _NAMES_ASKED.search(a.question)
    if not asked:
        return []
    rest = a.question[asked.end() :]
    named = [
        one.name
        for one in policy.current_lists().ratings
        if any(phrase(name).search(rest) for name in (one.name, *one.aliases))
    ]
    return named or router.ratings


_WORDS = ("two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
_NUMBERS = {word: number for number, word in enumerate(_WORDS, 2)} | {"fifteen": 15, "twenty": 20}
# "top 5", "ten covered companies", "the 5 highest". Not "the highest 12-month upside".
_NUMBER = rf"([1-9]\d{{0,2}}|{'|'.join(_NUMBERS)})(?![\w%-]|[.,]\d|\s*(?:%|per\s?cent|month|year))"
_END = r"(?:top|first|highest|largest|biggest|greatest|best|bottom|lowest|smallest|worst)"
_COMPANIES = r"(?:companies|names|stocks)"
_HOW_MANY = re.compile(
    rf"\b{_END}[\s-]+{_NUMBER}|\b{_NUMBER}\s+(?:[a-z]+\s+){{0,2}}(?:{_COMPANIES}|{_END})\b",
    re.IGNORECASE,
)
SEVERAL = re.compile(rf"\b(?:{_COMPANIES}|upsides|rank)\b", re.IGNORECASE)
_HAS = re.compile(r"\bhas\b", re.IGNORECASE)  # "which of my names has": one company
_LOWEST = re.compile(
    r"\b(?:lowest|(?<!at )least|smallest|worst|bottom)\b(?!\s+(?:downside|risk))", re.IGNORECASE
)
_OVER_TARGET = re.compile(
    r"(?<!upside )\b(?:above|over|beyond|exceed\w*|higher than)"
    r"(?:\s+(?:the|their|its|our|my|current|price|\w+['\u2019]s))*\s+targets?\b"
    r"|\btargets?(?:\s+(?:is|are|that|which))*\s+(?:below|under|lower than|less than)"
    r"(?:\s+(?:the|their|its|current|share|stock|market))*\s+price\b"
    r"|\bnegative upside\b|^(?!.*\bupside\b).*\bdownside\b",
    re.IGNORECASE,
)
_RANKED = 10  # for "which companies have the highest upside", with no number


def asks_over_target(question: str) -> bool:
    """ "Which companies trade above their price target?" """
    return bool(_OVER_TARGET.search(question))


def _ranking(question: str) -> dict[str, Any]:
    """Which rows of a ranking on the upside the question asks for. The router does not say it."""
    over = asks_over_target(question)
    count: int | None = 1
    if found := _HOW_MANY.search(question):
        number = (found[1] or found[2]).casefold()
        count = _NUMBERS.get(number) or int(number)
    elif over:
        count = None
    elif SEVERAL.search(question) and not _HAS.search(question):
        count = _RANKED
    return {"count": count, "lowest": over or bool(_LOWEST.search(question)), "over_target": over}


def _filters(a: Answer, router: RouterOutput) -> tuple[list[str], list[str]]:
    """The sectors or industries and the rating codes that the question names, as the lists write
    them. Declines on a name that is on neither: an answer without it would be another answer."""
    groups = {name.casefold(): name for name in lookups.coverage_groups(a.reader.snapshot)}
    scale = policy.current_lists().ratings
    codes = {
        name.casefold(): one.code for one in scale for name in (one.code, *one.aliases, one.name)
    }
    try:
        return (
            [groups[name.strip().casefold()] for name in router.sectors],
            [codes[name.strip().casefold()] for name in router.ratings],
        )
    except KeyError:
        known = [*groups.values(), *(one.name for one in scale)]
        raise Declined("needs_clarification", templates.unknown_filter(known)) from None


async def _list_facts(a: Answer, lookup: str, router: RouterOutput) -> tuple[list[Fact], Any, str]:
    """The facts of a lookup on a list, what was left out of it, and the name of the list."""
    if not policy.current_lists().coverage:
        # Not a search in place of it: the reports found would read as all that there are.
        raise Declined("no_evidence", templates.NO_COVERAGE_LIST)
    owner = router.list_owner or "firm"
    key, name = analyst(router) if owner == "named_analyst" else (None, "")
    snapshot, user = a.reader.snapshot, a.user
    if owner == "me" and not lookups.follows_coverage(user):
        if not await lookups.my_company_keys(snapshot, user.role, user):
            raise Declined("needs_clarification", templates.MY_NAMES_EMPTY)
    groups, ratings = _filters(a, router)
    listed = templates.LISTS[owner].format(analyst=name)
    if lookup == "count_by_rating":  # it counts every rating, so a rating is no filter of it
        found = await lookups.count_by_rating(
            snapshot, user.role, user, list_owner=owner, analyst_key=key, groups=groups
        )
        return a.card.add(found.facts), found.left_out, templates.filtered(listed, groups)
    listed = templates.filtered(
        listed, [*groups, *(a.reader.rating_name(code) or "" for code in ratings)]
    )
    if lookup == "highest_upside":
        found = await lookups.highest_upside(
            snapshot,
            user.role,
            user,
            list_owner=owner,
            analyst_key=key,
            groups=groups,
            ratings=ratings,
            **_ranking(a.question),
        )
        return a.card.add(found.facts), [], listed

    coverage = await lookups.coverage_rows(
        snapshot,
        user.role,
        user,
        analyst=key,
        mine=owner == "me",
        groups=groups,
        ratings=ratings,
    )
    facts: list[Fact] = []
    for row in coverage.rows:
        if row.restricted:
            continue
        money = {"unit": "per_share", "currency": row.currency}
        for type_, value, label, unit in (
            ("rating", row.rating_code, row.rating_name, {}),
            (
                "price_target",
                row.price_target,
                None if row.price_target is None else values.money(row.price_target, row.currency),
                money,
            ),
        ):
            if value is not None:
                facts.append(
                    Fact.model_validate(
                        {
                            "fact_id": f"f{len(facts) + 1}",
                            "type": type_,
                            "company_key": row.company_key,
                            "value": value,
                            "unit": None,
                            "currency": None,
                            "period": None,
                            "as_of": coverage.as_of,
                            "label": label,
                            "source": {
                                "kind": "coverage_list",
                                "document_id": None,
                                "page": None,
                                "input_fact_ids": [],
                            },
                            **unit,
                        }
                    )
                )
    return a.card.add(facts), [row.ticker for row in coverage.rows if row.restricted], listed


# The lookups on one company. Every other lookup is on a list.
_ON_A_COMPANY = ("current_rating", "price_target", "rating_history", "estimate", "model_score")
_YEAR = re.compile(r"(?<!\d)\d{4}(?!\d)")


async def _company_facts(
    a: Answer, lookup: str, key: str, asked: RouterOutput | None = None
) -> list[Fact]:
    """The facts of a lookup on one company, on the facts card.

    `asked`: the router output of a question for an estimate. Its metric and the year of its
    period choose the rows. A step of a plan gets every row: its question may name the metric
    and the period of another step.
    """
    if lookup == "model_score":
        await _in_force(a, key)  # the rating and the target stand first, also on the facts card
    rows = _rows_asked(lookup, asked)
    found = await getattr(lookups, lookup)(a.reader.snapshot, a.user.role, key, **rows)
    return a.card.add(found.facts)


def _rows_asked(lookup: str, asked: RouterOutput | None) -> dict[str, Any]:
    """The metric and the year that a question for an estimate names."""
    if lookup != "estimate" or not asked:
        return {}
    year = _YEAR.search(asked.period.label) if asked.period else None
    return {"metric": asked.metric, "year": year and year[0]}


async def without_values(
    a: Answer, lookup: str, company_keys: Sequence[str], asked: RouterOutput | None = None
) -> list[str]:
    """The companies for which this lookup has no value: the company list has them and the
    coverage list, or the estimates list, does not. A report may state the values.
    `asked`: as for `_company_facts`."""
    if not a.reader.reads_equity():
        return []
    find, rows = getattr(lookups, lookup), _rows_asked(lookup, asked)
    return [
        k for k in company_keys if not (await find(a.reader.snapshot, a.user.role, k, **rows)).facts
    ]


async def step_facts(
    a: Answer, lookup: str, company_keys: Sequence[str], router: RouterOutput
) -> None:
    """A lookup step of a plan: its facts go on the facts card."""
    if not a.reader.reads_equity():
        return
    if lookup in _ON_A_COMPANY:
        for key in company_keys:
            await _company_facts(a, lookup, key)
        return
    facts, _, listed = await _list_facts(a, lookup, router)
    # The support check reads this: no fact says which list it is of, or its place in a ranking.
    places: dict[str, str] = {}
    if lookup == "highest_upside":
        asked, keys = _ranking(a.question), list(_by_company(facts))
        end = "lowest" if asked["lowest"] else "highest"
        for place, key in enumerate(keys, 1):
            places[key] = f"number {place} of the {len(keys)} companies with the {end} upside on "
            if place == 1:
                places[key] = f"the company with the {end} upside on "
            if asked["over_target"]:
                places[key] = "a company with a price above its price target on "
    for fact in facts:
        of = places.get(fact.company_key or "", "")
        a.list_notes.setdefault(fact.fact_id, []).append(f"This is a value of {of}{listed}.")
    if lookup == "count_by_rating" and (ratings := _ratings_to_name(a, router)):
        only = router.model_copy(update={"ratings": ratings})
        await step_facts(a, "coverage_list", company_keys, only)


async def answer(a: Answer, router: RouterOutput) -> None:
    if not a.reader.reads_equity():
        raise declined("no_evidence")
    lookup = router.lookup
    await a.status("lookup")
    with a.timed("lookup"):
        if lookup in _ON_A_COMPANY:
            if not a.company_keys:
                raise declined("needs_clarification")
            without = []
            for key in a.company_keys:
                facts = await _company_facts(a, lookup, key, router)
                if lookup == "rating_history":
                    await _history(a, key, facts)
                elif lookup == "estimate":
                    await _estimates(a, key, facts)
                    if not facts:
                        without.append(a.reader.company_name(key))
                elif lookup == "model_score":
                    await _model_score(a, key, facts)
                else:
                    await _current(a, key, facts)
            for name in without:
                await a.code_sentence(templates.no_estimate(name))
        else:
            facts, left_out, listed = await _list_facts(a, str(lookup), router)
            over = lookup == "highest_upside" and asks_over_target(a.question)
            if not facts and not over and (router.sectors or router.ratings):
                raise Declined("no_evidence", templates.no_company(listed))
            if lookup == "count_by_rating":
                await _counts(a, facts, left_out, listed)
                if ratings := _ratings_to_name(a, router):
                    only = router.model_copy(update={"ratings": ratings})
                    await _rows(a, *await _list_facts(a, "coverage_list", only))
            elif lookup == "highest_upside":
                await _highest(a, facts, listed)
            else:
                await _rows(a, facts, left_out, listed)
    if not a.released:
        raise declined("no_evidence")


def _by_type(facts: Sequence[Fact]) -> dict[str, Fact]:
    return {fact.type: fact for fact in facts}


async def _estimates(a: Answer, key: str, facts: Sequence[Fact]) -> None:
    """One sentence for each row, and one after it for the value that the row replaced."""
    company = a.reader.company(key)
    name = company.name if company else key.partition(":")[0]  # as the specification writes it
    row: Fact | None = None
    for fact in facts:
        if fact.type == "estimate":
            row = fact
            sentence = templates.estimate(
                fact.metric or "", name, fact.period or "", fact.label, fact.as_of
            )
        else:
            # The lookup dates a value before with its row when the row gives it no date.
            dated = row is None or fact.as_of != row.as_of
            sentence = templates.estimate_before(fact.label, fact.as_of if dated else None)
        await a.code_sentence(sentence, [fact])


async def _model_score(a: Answer, key: str, facts: Sequence[Fact]) -> None:
    """The rating and the target, then the score with its factors and its changes: two published
    values side by side. No sentence here compares them, or says what follows from them."""
    name = a.reader.company_name(key)
    await _say_in_force(a, name, await _in_force(a, key))
    score = _by_type(facts).get("model_score")
    if score is None:
        await a.code_sentence(templates.no_model_score(name))
        return
    await a.code_sentence(templates.model_score(name, score.label, score.as_of), [score])
    factors = [fact for fact in facts if fact.type == "model_factor"]
    if factors:
        named = [(fact.metric or "", fact.label) for fact in factors]
        await a.code_sentence(templates.model_factors(named), factors)
    changes = [fact for fact in facts if fact.type == "model_change"]
    if changes:
        over = [(fact.period or "", fact.label) for fact in changes]
        await a.code_sentence(templates.model_changes(over), changes)


async def _current(a: Answer, key: str, facts: Sequence[Fact]) -> None:
    """The values in force, whether the question had them right, and what they replaced."""
    by_type = _by_type(facts)
    rating, target = by_type.get("rating"), by_type.get("price_target")
    newest = rating or target
    if newest is None:
        return
    first = templates.current(
        a.reader.company_name(key),
        rating.label if rating else None,
        target.label if target else None,
        newest.as_of,
    )
    asked = _premise(a, rating, target)
    if asked:
        first = templates.premise(all(right for right, _, _ in asked), first)
    await a.code_sentence(first, [fact for fact in (rating, target) if fact])
    if asked:
        await _stated_where(a, key, [(type_, value) for right, type_, value in asked if not right])

    await _horizon_and_upside(a, by_type)
    for type_, kind in (("previous_rating", "rating"), ("previous_price_target", "price target")):
        if before := by_type.get(type_):
            sentence = templates.replaced(kind, before.label, before.as_of)
            await a.code_sentence(sentence, [before])


async def _horizon_and_upside(
    a: Answer, by_type: dict[str, Fact], *, stale_target: bool = False
) -> None:
    """Of the coverage list, or of the box of one report: each only when its facts are there."""
    if horizon := by_type.get("horizon"):
        await a.code_sentence(templates.horizon(horizon.label), [horizon])
    upside, target, price = (by_type.get(name) for name in ("upside", "price_target", "price"))
    if target and price and upside:
        await a.code_sentence(
            templates.upside(upside.label, target.label, price.label, price.as_of),
            [upside, target, price],
            labels=["calculated", "stale_number"] if stale_target else ["calculated"],
        )


def _premise(
    a: Answer, rating: Fact | None, target: Fact | None
) -> list[tuple[bool, str, str | float]]:
    """The rating and the amount that the question states: right or not, the type, the value.

    A rating counts as written in the rating scale or in capitals. In small letters it may be a
    plain verb, and the answer then says neither "Yes" nor "No".
    """
    # In the words of the user as well: the router may leave the premise out of its wording.
    question = f"{a.request.question or ''}\n{a.question}"
    codes = {
        one.code
        for one in policy.current_lists().ratings
        for name in (one.name, *one.aliases)
        for form in (name, name.upper())
        if phrase(form, ignore_case=False).search(question)
    }
    currency = target.currency if target else None
    amounts = {
        number.value
        for number in find_numbers(question)
        if number.unit is not None and number.unit in ("$", currency)
    }
    stated: list[tuple[bool, str, str | float]] = []
    if len(codes) == 1:
        (code,) = codes
        stated.append((rating is not None and rating.value == code, "rating", code))
    if len(amounts) == 1:
        amount = float(*amounts)
        stated.append((target is not None and target.value == amount, "price_target", amount))
    return stated


async def _stated_where(a: Answer, key: str, wrong: Sequence[tuple[str, str | float]]) -> None:
    """In which loaded reports each wrong value was stated."""
    if not wrong:
        return
    history = await lookups.rating_history(a.reader.snapshot, a.user.role, key)
    for type_, value in wrong:
        found = [fact for fact in history.facts if fact.type == type_ and fact.value == value]
        if found:
            found = a.card.add(found)
            sentence = templates.stated_in(found[0].label, [fact.as_of for fact in found])
            await a.code_sentence(sentence, found)


async def _history(a: Answer, key: str, facts: Sequence[Fact]) -> None:
    """One sentence for each report, and one for each change whose date no report gives. Then
    the values in force now, when the newest report does not state them."""
    reports: dict[str | None, list[Fact]] = {}
    for fact in sorted(facts, key=lambda fact: fact.as_of):
        reports.setdefault(fact.source.document_id, []).append(fact)
    before: Fact | None = None
    by_type: dict[str, Fact] = {}
    for stated in reports.values():
        by_type = _by_type(stated)
        rating, target = by_type.get("rating"), by_type.get("price_target")
        await a.code_sentence(
            templates.stated(
                a.reader.company_name(key),
                rating.label if rating else None,
                target.label if target else None,
                stated[0].as_of,
            ),
            stated,
        )
        if before and rating and before.value != rating.value:
            await a.code_sentence(templates.gap(before.as_of, rating.as_of), [before, rating])
        before = rating or before
    if not reports:
        return
    now = await _in_force(a, key)
    newest = [by_type[name] for name in now if name in by_type]
    if [fact.value for fact in newest] != [fact.value for fact in now.values()]:
        await _say_in_force(a, a.reader.company_name(key), now)
        if newest:
            sentence = templates.gap_to_now(newest[0].as_of, next(iter(now.values())).as_of)
            await a.code_sentence(sentence, [*newest, *now.values()])


async def _in_force(a: Answer, key: str) -> dict[str, Fact]:
    """The rating and the price target of the coverage list, on the facts card."""
    found = await lookups.current_rating(a.reader.snapshot, a.user.role, key)
    facts = _by_type(a.card.add([f for f in found.facts if f.type in ("rating", "price_target")]))
    return {name: facts[name] for name in ("rating", "price_target") if name in facts}


OURS = re.compile(r"\b(?:we|ours?)\b", re.IGNORECASE)


async def lead_with_current(a: Answer, router: RouterOutput) -> bool:
    """The first sentences of an answer from the reports to a question on the rating or the target
    in force now: a report may state an older one, and the reader must see which one counts. The
    horizon and the upside follow, as on path F: the router sends one question to either path.
    False when the question does not ask for it, as one that asks for the view of a publisher."""
    if a.asks_outside_view:
        return False
    asked = f"{router.metric or ''}\n{a.question}".casefold()
    if router.time_intent != "current" or not a.reader.reads_equity() or "risk" in asked:
        return False
    metric = asked.partition("\n")[0]
    if "upside" in asked or "rating" in metric or "target" in metric:
        for key in a.company_keys:
            await _say_in_force(a, a.reader.company_name(key), await _in_force(a, key))
            found = await lookups.price_target(a.reader.snapshot, a.user.role, key)
            wanted = ("horizon", "upside", "price_target", "price")
            facts = a.card.add([fact for fact in found.facts if fact.type in wanted])
            await _horizon_and_upside(a, _by_type(facts))
    return bool(a.released)


async def say_no_reason(a: Answer, key: str, passages: Sequence[Passage]) -> bool:
    """For "why this rating?" when the reports explain another one: say so, and give what the
    newest report states. Without it, an old reason reads as that of the rating in force. False
    when the newest report has the rating in force, or a passage names it: they may explain it."""
    now = await a.reader.current(key)
    if now is None or now.rating_name is None:
        return False
    history = (await lookups.rating_history(a.reader.snapshot, a.user.role, key)).facts
    newest = [f for f in history if f.source.document_id == history[-1].source.document_id]
    if any(fact.type == "rating" and fact.label == now.rating_name for fact in newest):
        return False
    scale = [one for one in policy.current_lists().ratings if one.name == now.rating_name]
    names = [
        form for one in scale for name in (one.name, *one.aliases) for form in (name, name.upper())
    ]
    text = "\n".join(passage["answer_text"] for passage in passages)
    if any(phrase(name, ignore_case=False).search(text) for name in names):
        return False
    await a.release("notice", texts.text("reply.no_reason", company=a.reader.company_name(key)))
    if newest:
        await _say_stated(a, None, a.card.add(newest))
    return True


async def say_what_report_stated(
    a: Answer, row: CatalogDocument, *, only_if_old: bool = True
) -> None:
    """The rating and the target of the box of a report. `only_if_old`: when they are no longer in
    force."""
    by_type = _by_type(a.card.add_box(row))
    stated = [by_type[name] for name in ("rating", "price_target") if name in by_type]
    if stated and (not only_if_old or stated[0].company_key in a.company_keys):
        await _say_stated(a, row, stated, only_if_old=only_if_old)


async def _say_stated(
    a: Answer, row: CatalogDocument | None, stated: Sequence[Fact], *, only_if_old: bool = False
) -> bool:
    """One sentence on what the box states. True when the coverage list has other values now."""
    by_type = _by_type(stated)
    rating, target = by_type.get("rating"), by_type.get("price_target")
    key = stated[0].company_key
    company = a.reader.company_name(key) if key else row.title if row else ""
    now = await a.reader.current(key)
    differs = now is not None and (
        (rating.label if rating else None, target.value if target else None)
        != (now.rating_name, now.price_target)
    )
    if differs or not only_if_old:
        await a.code_sentence(
            templates.stated(
                company,
                rating.label if rating else None,
                target.label if target else None,
                stated[0].as_of,
            ),
            stated,
            labels=["stale_number"] if differs else [],
        )
    return differs


async def _say_in_force(a: Answer, company: str, now: dict[str, Fact]) -> None:
    rating, target = now.get("rating"), now.get("price_target")
    if now:
        sentence = templates.current(
            company,
            rating.label if rating else None,
            target.label if target else None,
            next(iter(now.values())).as_of,
        )
        await a.code_sentence(sentence, list(now.values()))


async def _counts(a: Answer, facts: Sequence[Fact], left_out: Sequence[str], listed: str) -> None:
    total = _by_type(facts).get("total_rated")
    if total is None:
        return
    rated = {rating.code: rating.rated for rating in policy.current_lists().ratings}
    counted = [
        (rated.get(fact.rating_code or ""), a.reader.rating_name(fact.rating_code) or "", fact)
        for fact in facts
        if fact.type == "count"
    ]
    inside = [(name, fact) for is_rated, name, fact in counted if is_rated]
    outside = [(name, fact) for is_rated, name, fact in counted if not is_rated and fact.value]
    sentence = templates.counts(
        listed, total.label, [(name, fact.label) for name, fact in inside], total.as_of
    )
    await a.code_sentence(sentence, [total, *(fact for _, fact in inside)])
    if outside:
        await a.code_sentence(
            templates.not_rated([(name, fact.label) for name, fact in outside]),
            [fact for _, fact in outside],
        )
    await _left_out(a, left_out, total, counted=True)


async def _left_out(a: Answer, tickers: Sequence[str], cited: Fact, *, counted: bool) -> None:
    if tickers:
        sentence = templates.left_out(tickers, counted=counted)
        await a.code_sentence(sentence, [cited], restricted_tickers=sentence.partition(":")[0])


def _by_company(facts: Sequence[Fact]) -> dict[str, dict[str, Fact]]:
    rows: dict[str, dict[str, Fact]] = {}
    for fact in facts:
        rows.setdefault(fact.company_key or "", {})[fact.type] = fact
    return rows


async def _highest(a: Answer, facts: Sequence[Fact], listed: str) -> None:
    """One sentence for one company. For more, their number and one sentence for each."""
    asked = _ranking(a.question)
    lowest, over = asked["lowest"], asked["over_target"]
    rows = _by_company(facts)
    if over and not rows:
        await a.code_sentence(templates.none_over_target(listed))
    if over and rows:
        await a.code_sentence(templates.over_target(listed, len(rows)), facts[:1])
    elif len(rows) > 1:
        await a.code_sentence(templates.upsides(listed, len(rows), lowest=lowest), facts[:1])
    for key, row in rows.items():
        cited = [row["upside"], row["price_target"], row["price"]]
        values = (a.reader.company_name(key), *(fact.label for fact in cited), row["price"].as_of)
        sentence = (
            templates.upside_row(*values)
            if over or len(rows) > 1
            else templates.highest_upside(listed, *values, lowest=lowest)
        )
        await a.code_sentence(sentence, cited, labels=["calculated"])


async def _rows(a: Answer, facts: Sequence[Fact], left_out: Sequence[str], listed: str) -> None:
    """One sentence for each company of the list."""
    rows = {key: row for key, row in _by_company(facts).items() if "rating" in row}
    if not rows:
        return
    first = next(iter(rows.values()))["rating"]
    await a.code_sentence(templates.list_date(listed, len(rows), first.as_of), [first])
    for key, row in rows.items():
        target = row.get("price_target")
        await a.code_sentence(
            templates.row(
                a.reader.company_name(key), row["rating"].label, target.label if target else None
            ),
            [fact for fact in (row["rating"], target) if fact],
        )
    await _left_out(a, left_out, first, counted=False)


async def answer_in_report(a: Answer, row: CatalogDocument, *, with_current: bool) -> bool:
    """A question on the rating or the target inside one report: what the report states, with its
    horizon and upside. False when the report states neither.

    `with_current`: the question asks for the view in force now, so a further sentence gives the
    values of the coverage list when they differ. A question on what the report stated gets the
    label `stale_number` alone: the answer does not put a newer value beside the one asked for.
    """
    by_type = _by_type(a.card.add_box(row))
    rating, target = by_type.get("rating"), by_type.get("price_target")
    stated = [fact for fact in (rating, target) if fact]
    if not stated:
        return False
    differs = await _say_stated(a, row, stated)
    key = stated[0].company_key
    now = await a.reader.current(key)
    stale_target = now is not None and target is not None and target.value != now.price_target
    await _horizon_and_upside(a, by_type, stale_target=stale_target)
    if differs and key and with_current:
        await _say_in_force(a, a.reader.company_name(key), await _in_force(a, key))
    return bool(a.released)


def report_period(router: RouterOutput | None) -> dict[str, Any]:
    """The period of the question as the two date filters of the list of reports."""
    period = router.period if router else None
    return {
        name: clock.from_text(f"{text}T00:00:00Z").date()
        for name, text in (
            ("published_from", period and period.from_),
            ("published_to", period and period.to),
        )
        if text
    }
