"""The sentences that code writes: path F, and the first line of an answer (decision D-14).

No sentence holds a rating word or a value: each comes in as the label of a fact.
"""

from collections.abc import Sequence

from app.facts.values import day

MY_NAMES_EMPTY = 'Your list "My names" is empty. Add companies to it on the coverage screen.'

NO_COVERAGE_LIST = (
    "No list of ratings is loaded. Ratings and price targets come from the reports: "
    "ask about one company."
)

LISTS = {
    "me": "your list",
    "named_analyst": "the list of {analyst}",
    "firm": "the coverage list",
}


def filtered(listed: str, words: Sequence[str]) -> str:
    """`the coverage list (Railways, Hold)`: the list with the filters of the question."""
    return f"{listed} ({', '.join(words)})" if words else listed


def no_company(listed: str) -> str:
    return f"No company of {listed} can be shown."


def unknown_filter(known: Sequence[str]) -> str:
    return (
        "The coverage list has no such sector, industry or rating. "
        f"It can be filtered by: {', '.join(known)}."
    )


def _and(items: Sequence[str]) -> str:
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


def _reports(count: int) -> str:
    return "1 report" if count == 1 else f"{count} reports"


# --- The first line ------------------------------------------------------------


def searched(subjects: Sequence[str], reports: int) -> str:
    """`subjects`: the companies or the sectors of the question."""
    about = f" on {_and(subjects)}" if subjects else ""
    return f"Searched the published research{about}. Found {_reports(reports)}."


def looked_up(companies: Sequence[str]) -> str:
    about = f" for {_and(companies)}" if companies else ""
    return f"Looked up the ratings and price targets{about}."


def read_report(*published_at: str) -> str:
    count = "one report" if len(published_at) == 1 else _reports(len(published_at))
    return f"Read {count}, published {_and([day(one) for one in published_at])}."


# --- Coverage facts -----------------------------------------------------------


def current(company: str, rating: str | None, target: str | None, as_of: str) -> str:
    values = [f"rating on {company} is {rating}"] if rating else []
    if target:
        values.append(f"price target {'' if values else f'on {company} '}is {target}")
    return f"The {' and the '.join(values)}, as of {day(as_of)}."


def horizon(words: str) -> str:
    return f"The horizon is {words}."


def upside(value: str, target: str, price: str, price_day: str) -> str:
    return (
        f"The upside to the price target is {value}, calculated from the target of {target} and "
        f"the price of {price} on {day(price_day)}."
    )


def replaced(kind: str, value: str, as_of: str) -> str:
    return f"The {kind} before was {value}, as the report of {day(as_of)} states."


def premise(right: bool, sentence: str) -> str:
    return f"{'Yes' if right else 'No'}. {sentence}"


def stated_in(value: str, days: Sequence[str]) -> str:
    reports = "report" if len(days) == 1 else "reports"
    return f"The value {value} was stated in the {reports} of {_and([day(d) for d in days])}."


def stated(company: str, rating: str | None, target: str | None, report_day: str) -> str:
    values = [f"the rating {rating}"] if rating else []
    if target:
        values.append(f"a price target of {target}")
    return f"The report of {day(report_day)} on {company} states {' and '.join(values)}."


def view_question(company: str) -> str:
    """What the writer is asked on "why this rating?", when code has given the rating. It asks for
    no cause: a writer then links a rating to a point that its report does not link to it."""
    return (
        f"Which ratings of {company} do the reports state, and what do the reports say for and "
        f"against {company}?"
    )


def gap(first_day: str, second_day: str) -> str:
    return (
        f"The rating in the report of {day(second_day)} differs from that of {day(first_day)}. "
        "The date of the change is not in the loaded reports."
    )


def gap_to_now(report_day: str, list_day: str) -> str:
    return (
        f"The values of the coverage list of {day(list_day)} differ from those of the report of "
        f"{day(report_day)}. The dates of the changes are not in the loaded reports."
    )


def row(company: str, rating: str, target: str | None) -> str:
    return f"{company}: {rating}" + (f", price target {target}." if target else ".")


def list_date(owner: str, count: int, as_of: str) -> str:
    return f"Companies shown from {owner}: {count}, as of {day(as_of)}."


def counts(owner: str, total: str, per_rating: Sequence[tuple[str, str]], as_of: str) -> str:
    listed = ", ".join(f"{name} {count}" for name, count in per_rating)
    return f"Total rated on {owner}: {total}, as of {day(as_of)}. By rating: {listed}."


def views_question(question: str) -> str:
    """What the writer is asked on how a view changed between reports."""
    return (
        f"{question} Say first, in one sentence for each report, which rating and which price "
        "target it states, with the date of the report and with nothing else. Then give at most "
        "four points that the last of these reports makes for or against the company, each as a "
        "plain statement: no comparison, and no cause for a change of the target."
    )


def _of_each_report(one_day: bool) -> str:
    # The writer corrects a wrong letter of a title and puts the title in quotation marks, which is
    # then a false quote. So it names a report by its date, when the date tells the reports apart.
    name = (
        "the title of its report"
        if one_day
        else "the words The report of and the date of its report, and never write its title"
    )
    return (
        f"Begin each sentence with {name}. "
        "Use no quotation marks. "
        "Write each number, unit, currency sign and month as the passage prints it. Each sentence "
        "is a plain statement on this report: no comparison, and no cause for a change of the "
        "target."
    )


def compare_question(*, one_day: bool = False) -> str:
    """What the writer is asked when a question compares reports and names no topic. `one_day`:
    two of the reports have one date."""
    return (
        "What does the report say? Give first the rating and the price target that it states, and "
        "cite each passage that gives one of them. Then give its main points, at most four. "
        f"{_of_each_report(one_day)}"
    )


def compare_on_topic(topic: str, *, one_day: bool = False) -> str:
    """What the writer is asked on each report when a question compares them on a topic."""
    return f"What does the report say on this topic: {topic}? {_of_each_report(one_day)}"


def authors_question(company: str, *, one_day: bool = False) -> str:
    """What the writer is asked on how the view differs between the authors of the reports."""
    return (
        f"What view on {company} does the report state? Say first, in one sentence, which rating "
        "and which price target or fair value it states, and cite each passage that gives one of "
        "them. Then give at most two reasons of the report for its view. "
        f"{_of_each_report(one_day)}"
    )


def not_rated(per_rating: Sequence[tuple[str, str]]) -> str:
    return f"Not in that total: {', '.join(f'{name} {count}' for name, count in per_rating)}."


# The words "restricted, not counted" and the ticker, and nothing else (contracts.md, Q103).
def left_out(tickers: Sequence[str], *, counted: bool) -> str:
    return f"{_and(tickers)}: restricted, not {'counted' if counted else 'shown'}."


def _calculated(target: str, price: str, on: str) -> str:
    return f"calculated from the target of {target} and the price of {price} on {day(on)}."


def highest_upside(
    owner: str, company: str, value: str, target: str, price: str, on: str, *, lowest: bool
) -> str:
    end = "lowest" if lowest else "highest"
    return f"The {end} upside on {owner} is that of {company}: {value}, " + _calculated(
        target, price, on
    )


def upsides(owner: str, count: int, *, lowest: bool) -> str:
    end = "lowest" if lowest else "highest"
    return f"Companies with the {end} upside on {owner}: {count}."


def over_target(owner: str, count: int) -> str:
    return f"Companies with a price above the price target on {owner}: {count}."


# A restricted company may be on the list, and nothing is said about its target.
def none_over_target(owner: str) -> str:
    return f"No company that can be shown from {owner} has a price above its price target."


def upside_row(company: str, value: str, target: str, price: str, on: str) -> str:
    return f"{company}: {value}, {_calculated(target, price, on)}"


# --- Estimates and model scores -----------------------------------------------


def estimate(metric: str, company: str, period: str, value: str, as_of: str) -> str:
    return f"The {metric} estimate for {company} for {period} is {value}, as of {day(as_of)}."


def estimate_before(value: str, as_of: str | None) -> str:
    return f"The estimate before was {value}{f', as of {day(as_of)}' if as_of else ''}."


def no_estimate(company: str) -> str:
    return f"The estimates list holds no such estimate for {company}."


def model_score(company: str, value: str, as_of: str) -> str:
    return f"The model score of {company} is {value}, as of {day(as_of)}."


def model_factors(factors: Sequence[tuple[str, str]]) -> str:
    return f"By factor: {', '.join(f'{name} {score}' for name, score in factors)}."


def model_changes(changes: Sequence[tuple[str, str]]) -> str:
    return f"The change of the score is {_and([f'{by} over {months}' for months, by in changes])}."


def no_model_score(company: str) -> str:
    return f"The model scores list has no score for {company}."


# --- The glossary ---------------------------------------------------------------


def definition(term: str, text: str, alone: bool) -> str:
    """As stored. With other definitions beside it, the term stands before it."""
    return text if alone else f"{term}: {text}"
