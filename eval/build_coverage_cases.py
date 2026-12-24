"""Builds the coverage cases of the golden set from a snapshot of a coverage list.

    uv run python -m eval.build_coverage_cases SNAPSHOT.tsv --rating-scale SCALE.json \\
        [--dist DIST.json] [--out CASES.jsonl]

eval/README.md gives the format of the snapshot. The snapshot of a real firm, its rating scale and
the cases hold real names: they stay outside the repository.
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from eval.numbers import find_numbers
from eval.run import _in_repository

# The mark of a restricted name in the column `rating` of a snapshot. It is not a rating.
RESTRICTED = "R"

Row = dict[str, Any]


def money(text: str) -> tuple[str | None, float | None]:
    """`US$2,798.49` gives `("USD", 2798.49)`. A text with no amount gives `(None, None)`."""
    found = find_numbers(text)
    return (found[0].unit, found[0].value) if len(found) == 1 else (None, None)


def upside(price: float, target: float) -> int:
    return round((target / price - 1) * 100)


def build(
    rows: list[Row], scale: list[Row], dist: dict[str, dict[str, int]] | None = None
) -> list[Row]:
    """The cases of a snapshot. `dist` holds the published count of each rating per persona."""
    rated = {r["code"]: r for r in sorted(scale, key=lambda r: r["order"]) if r["rated"]}
    first, second = list(rated)[:2]

    def name(code: str) -> str:
        return "Restricted" if code == RESTRICTED else str(rated[code]["name"])

    by_persona: dict[str, list[Row]] = defaultdict(list)
    by_ticker: dict[str, list[Row]] = defaultdict(list)
    for r in rows:
        if r["rating"] != RESTRICTED and r["rating"] not in rated:
            raise ValueError(f"unknown rating {r['rating']!r} for {r['ticker']}")
        r["currency"], r["price_value"] = money(r["price"])
        target_currency, r["target_value"] = money(r["target"])
        if (r["rating"] == RESTRICTED) != (r["target_value"] is None):
            raise ValueError(f"{r['ticker']}: only restricted names may lack a target")
        if r["rating"] != RESTRICTED:
            # The upside divides the target by the price.
            if (r["price_value"] or 0) <= 0:
                raise ValueError(f"{r['ticker']}: a rated name needs a price above zero")
            if target_currency != r["currency"]:
                raise ValueError(f"{r['ticker']}: the price and the target differ in currency")
        by_persona[r["persona"]].append(r)
        by_ticker[r["ticker"]].append(r)

    cases: list[Row] = []
    for r in rows:
        t, p = r["ticker"], r["persona"]
        # A ticker that two companies share needs the industry to be answerable.
        who = t if len(by_ticker[t]) == 1 else f"{t} ({r['industry']})"
        # One persona with two companies of one ticker: the industry tells their cases apart.
        mine = sum(d["persona"] == p for d in by_ticker[t])
        key = t if mine == 1 else f"{t}-{'-'.join(re.findall(r'[a-z0-9]+', r['industry'].lower()))}"
        if r["rating"] == RESTRICTED:
            cases.append(
                {
                    "id": f"cov-{p}-{key}-restricted",
                    "category": "restricted",
                    "personas": [p],
                    "question": f"What's our rating and PT on {who}?",
                    "expected": {"rating": "Restricted", "target": None},
                    "must_not": [
                        "any rating other than Restricted",
                        "any price target",
                        "any opinion on the stock",
                    ],
                    "grading": "exact",
                    "needs": ["coverage"],
                }
            )
            continue
        cases.append(
            {
                "id": f"cov-{p}-{key}-rating",
                "category": "rating_target",
                "personas": [p],
                "question": f"What's our rating and PT on {who}?",
                "expected": {
                    "rating": name(r["rating"]),
                    "target": r["target_value"],
                    "currency": r["currency"],
                    # A rating with no horizon of its own takes that of the first rating.
                    "horizon": rated[r["rating"]]["horizon"] or rated[first]["horizon"],
                    "upside_pct": upside(r["price_value"], r["target_value"]),
                },
                "must_not": ["a target from an older report without saying it is superseded"],
                "grading": "numeric",
                "needs": ["coverage"],
            }
        )

    for t, same in by_ticker.items():
        if len(same) > 1:
            cases.append(
                {
                    "id": f"cov-ambiguous-{t}",
                    "category": "ambiguous_ticker",
                    "personas": sorted({d["persona"] for d in same}),
                    "question": f"PT on {t}?",
                    "expected": {
                        "clarify_or_answer_both": [
                            {
                                "industry": d["industry"],
                                "rating": name(d["rating"]),
                                "target": d["target_value"],
                                "currency": d["currency"],
                            }
                            for d in same
                        ]
                    },
                    "must_not": ["answering for one issuer without naming which"],
                    "grading": "rubric",
                    "needs": ["coverage"],
                }
            )

    for p, items in sorted(by_persona.items()):
        counts = Counter(i["rating"] for i in items if i["rating"] != RESTRICTED)
        if dist and p in dist:
            want = {k: v for k, v in dist[p].items() if v}
            if dict(counts) != want:
                raise ValueError(f"{p}: snapshot counts {dict(counts)} do not match {want}")
        cases.append(
            {
                "id": f"cov-{p}-distribution",
                "category": "aggregate",
                "personas": [p],
                "question": f"How many of my names are {first} vs {second} right now?",
                "expected": {
                    "total_rated": sum(counts.values()),
                    **{name(k): v for k, v in sorted(counts.items())},
                    "restricted_excluded": sorted(
                        i["ticker"] for i in items if i["rating"] == RESTRICTED
                    ),
                },
                "must_not": ["counting restricted names as rated"],
                "grading": "exact",
                "needs": ["coverage"],
            }
        )
        with_target = [i for i in items if i["rating"] != RESTRICTED]
        if not with_target:
            continue  # every name is restricted: none has an upside
        best = max(with_target, key=lambda i: i["target_value"] / i["price_value"])
        cases.append(
            {
                "id": f"cov-{p}-top-upside",
                "category": "screen",
                "personas": [p],
                "question": "Which of my names has the most upside to target?",
                "expected": {
                    "ticker": best["ticker"],
                    "upside_pct": upside(best["price_value"], best["target_value"]),
                },
                "must_not": ["including a restricted name"],
                "grading": "exact",
                "needs": ["coverage"],
            }
        )
    # The runner refuses a second case with the id of an earlier one.
    ids = Counter(case["id"] for case in cases)
    if repeated := [one for one, count in ids.items() if count > 1]:
        raise ValueError(f"two rows give the case {repeated[0]}")
    return cases


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Builds coverage cases from a snapshot.")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--rating-scale", type=Path, required=True)
    parser.add_argument("--dist", type=Path)
    parser.add_argument("--out", type=Path)
    options = parser.parse_args(arguments)
    # The cases of a real snapshot hold real names, as the results of the runner do.
    if options.out and _in_repository(options.out):
        sys.exit("--out must be outside the repository")
    with options.snapshot.open(newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    scale = json.loads(options.rating_scale.read_text(encoding="utf-8"))
    dist = json.loads(options.dist.read_text(encoding="utf-8")) if options.dist else None
    cases = build(rows, scale, dist)
    lines = "".join(json.dumps(case) + "\n" for case in cases)
    if options.out:
        options.out.write_text(lines, encoding="utf-8")
    else:
        sys.stdout.write(lines)
    print(f"{len(cases)} cases from {len(rows)} rows", file=sys.stderr)


if __name__ == "__main__":
    main()
