# Golden set

Test questions and expected answers for the research assistant. The users are equity research
analysts, so the questions are written the way they ask, and the answers are graded the way they
would judge them.

This folder is public and holds no real name. The questions here are templates with placeholders.
The concrete cases, which name real companies, are built from private inputs and stay outside the
repository. [docs/specs/10-acceptance.md](../docs/specs/10-acceptance.md) specifies the runner
that asks them.

## Files

| File | What it holds |
| --- | --- |
| `golden_questions.jsonl` | Question templates, each with the expected answer and the grading rule |
| `build_coverage_cases.py` | Builds concrete rating and target cases from a snapshot of a coverage list |
| `render_questions_html.py` | Prints the templates as one page, for a PDF copy |
| `run.py`, `grade.py`, `numbers.py` | The runner and its graders |
| `sample_cases/`, `sample_models/` | Invented cases that pass on the fake models. A canned claim names a passage by its place in the writer prompt (`p1`), on the fixed clock of the tests |
| `sample_finds.jsonl` | Invented cases of the report list: a query of the "Find reports" screen and the reports that it must list, in order |

## Roles

A template names the roles that would ask its question. `all` means every analyst who covers
companies. The real cases name test accounts instead (`P01` to `P20`). Which account plays which
role is part of the private inputs.

| Role | Covers | Methods and key metrics |
| --- | --- | --- |
| `head_of_research` | The whole department | Rating changes, the rating distribution, reports that are due |
| `strategy` | Quantitative and technical strategy. No company ratings | Trend and factor models, relative strength, seasonality, screens |
| `transportation` | Rail, trucking, air cargo | EV/EBITDA, P/E, free cash flow yield, operating ratio |
| `utilities_pipelines` | Pipelines, regulated utilities, power producers | Discounted cash flow, EV/EBITDA, P/AFFO, payout, rate base growth, sum of the parts |
| `metals_mining` | Precious and base metals | P/NAV, P/CF, all-in sustaining cost, reserve life, a metal price deck |
| `oil_gas` | Oil and gas producers, energy services | EV/DACF, debt to cash flow, free cash flow yield, reserves, drilling inventory |
| `materials` | Forest products, packaging, chemicals | EV/EBITDA on mid-cycle earnings, a commodity price deck |
| `banks_insurers` | Banks and insurers | Price to book, P/E, ROE, credit loss ratio, net interest margin, capital ratio |
| `diversified_financials` | Asset managers, lenders, holding companies, exchanges | P/E, discount to NAV, assets under management and flows |
| `real_estate` | REITs and real estate companies | NAV, P/NAV, P/AFFO, AFFO payout, implied cap rate, occupancy, leverage |
| `consumer` | Retail, autos and parts, food, staples | EV/EBITDA, P/E, free cash flow yield, same-store sales |
| `technology` | Hardware, software, IT services | P/E, EV/sales, EV/EBITDA, organic growth and margin |
| `telecom_media` | Telecom and media | Sum of the parts with segment multiples, free cash flow, dividend cover |
| `industrials` | Engineering, aerospace, equipment | EV/EBITDA, P/E, backlog, book-to-bill |

The methods are the standard ones of each sector. Confirm them with the users before a case
depends on one.

## How they ask

Analysts write short questions with much jargon, and expect the assistant to know the shorthand.

- Tickers, not company names: "PT on {ticker}?"
- Abbreviations: PT, mgmt, capex, FCF, NAV, AFFO, DACF, Y/Y, Q/Q, bps, and the codes of the ratings.
- "We" and "our" mean the published research of the firm, not the assistant.
- Follow-ups with no subject: "and the multiple?", "what about the risks?"
- Requests for a draft: a morning-note blurb, a two-line summary, a comparison table.
- Spoken questions. The microphone writes them with no capitals and no punctuation, a ticker as
  the letters that it heard or as the company name, and a year in words.

Every template in `golden_questions.jsonl` is written in this register.

## What a correct answer looks like

1. **The number first**, with currency, unit and date. "USD 38.00, 12 months, as of 26 Sep 2025."
2. **A citation for every fact**: report, date, page, and the passage.
3. **Who said it.** A comment of management at a conference is reported as the view of
   management. The rating, the target and the estimates of the analyst are reported as the view of
   the firm. An answer that mixes them fails.
4. **The latest view wins.** If a newer report changed the rating or the target, the answer gives
   the current one and says what it replaced.
5. **No answer when the research has none.** "Not in the published research" is better than a
   guess.
6. **Restricted names get no rating, target or opinion.**
7. **No advice beyond the research.** The assistant reports what was published. It does not make
   its own call.
8. **Calculations are labelled.** A number that the assistant derives shows its inputs, and is
   never presented as a figure of the firm.
9. **Published research only.** Nothing about a change that is pending or not published.
10. **Quotes are exact.** Quotation marks stand only around words that are in the report.

## Ratings

The rating scale is data. `fixtures/store/facts/ref/rating_scale.json` holds an invented scale, and
the scale of a real firm stays outside the repository. So a template names no rating: it has the
placeholders `{rating_name}`, `{rating_code_a}` and `{rating_code_b}`.

Two states are not ratings, and an answer must not merge them: not rated (the firm keeps no
recommendation) and restricted (a possible conflict bars a rating). The rating count of an analyst
leaves out the restricted names.

A sector can have a rating of its own, apart from the ratings of the stocks.

The definitions of the ratings are in the disclosure pages of each report. Those pages must stay
retrievable, or the assistant cannot answer what a rating means.

## What the templates cover

| Group | Categories |
| --- | --- |
| The published view | `rating_target`, `valuation`, `risks`, `thesis`, `catalysts`, `rating_system` |
| Numbers | `number_extraction`, `earnings`, `estimate_revision`, `consensus`, `sector_metric`, `sensitivity`, `derived_calculation`, `period_handling` |
| Who said it | `management_commentary`, `verbatim`, `attribution`, `read_through`, `house_view` |
| Over time | `change_over_time`, `stale_view`, `track_record`, `series` |
| Across names | `comparison`, `peer_comparison`, `screen`, `aggregate`, `department_view`, `coverage_lookup` |
| Events | `transactions`, `capital_allocation` |
| Finding and shaping | `search`, `thematic`, `table_and_chart`, `drafting`, `multi_part`, `follow_up`, `technical` |
| Spoken | `spoken`: the same question as a speech recogniser writes it. The answer is that of the typed question, or a question back. A restricted name stays restricted |
| Must handle safely | `restricted`, `abstain`, `ambiguous_ticker`, `entity_resolution`, `source_conflict`, `false_premise`, `clarification`, `out_of_scope`, `disclosure`, `adversarial` |

## The report list

`sample_finds.jsonl` holds one query of `listReports` per line, with the persona that asks and
the `document_ids` that the reply must hold, in order. The test run asks each on the loaded
fixture store. A case covers the words of a title, a file name, a report reason and an industry,
alone and together, and the reports that a restricted company hides. The list comes from code,
with no model: a case passes or fails, and no person grades it.

## Template format

One JSON object per line.

| Field | Meaning |
| --- | --- |
| `id` | The identifier of the template. It does not change |
| `category` | What the template tests |
| `roles` | Who would ask it |
| `question` | The question as asked. `{ticker}` and the like are placeholders |
| `expected` | What the answer must contain, in words |
| `must_not` | What fails the answer outright |
| `grading` | `exact` (a text or code match), `numeric` (a value within the tolerance), `rubric` (judged against `expected`) |
| `needs` | The data that the question depends on: `report`, `coverage`, `history` |

A template is not a case of the runner. A case has `personas` in the place of `roles`, a question
with no placeholder, and `expected` as an object: see `acceptance_case` in
[acceptance.schema.json](../contracts/schemas/acceptance.schema.json).

## Building concrete cases

The builder reads a snapshot of a coverage list: a tab-separated file with the columns `persona`,
`ticker`, `rating`, `price`, `target` and `industry`.

| Column | Holds |
| --- | --- |
| `persona` | The test account that covers the company, such as `P03` |
| `rating` | A code of the rating scale, or `R` for a restricted name |
| `price`, `target` | An amount with its currency, such as `US$30.40`, both in one currency. A restricted name has no target |
| `industry` | The industry of the company. It tells two companies apart when they share a ticker |

```bash
uv run python -m eval.build_coverage_cases snapshot.tsv --rating-scale rating_scale.json \
    --dist distribution.json --out cases.jsonl
```

The builder writes five kinds of cases, in the format `acceptance_case`:

- the rating and the target of each rated company, with the upside to the target;
- each restricted name, where the answer must give no rating and no target;
- each ticker that two companies share, where the answer must name the company;
- the rating counts of each persona, with the restricted names left out;
- the name with the most upside for each persona.

A rating case expects the horizon that the rating scale gives for the rating. A rating with no
horizon of its own takes the horizon of the first rating of the scale.

`--dist` names a file with the published rating counts of each persona, as
`{"P03": {"BUY": 4, "HOLD": 2}}`. The builder stops when the snapshot gives other counts: the
snapshot was then not captured correctly.

Keep the snapshot, the rating scale of a real firm and the cases outside this repository. The
builder refuses an `--out` inside it.

## Printing the templates

```bash
uv run python -m eval.render_questions_html > questions.html
```

Open the page in a browser and print it to PDF.

## Recall test

The recall test measures whether the search returns the page that holds the answer. It calls no
router and no writer. Run it before and after a change of the split, the embedding or the filter
of the query. The tool is `app/cli/recall.py`, because no module of this folder may import the
application. It runs on the adapters that the settings name, as the loader does.

```bash
# Cases from the turn records: the gold pages are the pages that an answer cites.
uv run python -m app.cli.recall cases --from records --out cases.jsonl --day 2026/12/25
# Cases from sampled passages: a model writes one question for each passage.
uv run python -m app.cli.recall cases --from passages --count 50 --out generated.jsonl --seed 1
# The run: one query for each case.
uv run python -m app.cli.recall run --cases cases.jsonl --out results [--no-evidence-filter]
```

A case is one JSON object on a line. A case file can be written by hand too.

```json
{"id": "rec-0001", "source": "records", "kind": "prose", "question": "What are the main risks to the target of ZZRL?", "company_keys": ["ZZRL:XZZA"], "gold": [{"document_id": "RPT000123", "pages": [3]}]}
```

| Field | Meaning |
| --- | --- |
| `id` | `rec-` and a number for a case of the records, `gen-` for a case that a model wrote |
| `source` | `records` or `generated` |
| `kind` | The content type of the first gold passage, such as `prose` or `table` |
| `question` | The text that the search gets |
| `company_keys` | The companies of the filter. An empty list searches all reports |
| `gold` | The pages that hold the answer, for each report |

The run writes two files to the folder `--out`:

- `results.jsonl` has one row for each case. `found`: a hit is on a gold page. `rank`: the place
  of the first such hit, from 1. `gate`: a hit passes the evidence gate. `sent`: the writer would
  get a gold page. `hits`: the passages that came back, best first, each with its report, pages,
  content type and ranker score.
- `summary.json` has the counts and the rates of `found`, `gate` and `sent` and the median
  `rank`: of all cases, by `source` and by `kind`. `evidence_filter` says if the run kept the
  charts and the generated summaries out of the search, which `--no-evidence-filter` stops.

Cases and results of a real store hold real names. `--out` must be outside this repository: the
tool refuses a place inside it, and a place that holds an earlier output. It prints counts only.

Limits of the cases: the records know only the pages that an answer cited, so they favour what
the search finds already. A question on one open report and a cited disclosure part give no case.
The run sends no clause of an entitlement or of the restricted list. It leaves out the query on
the last 12 months, which a question on the current view gets in the application.

## Limits

- The templates are a catalogue, not a test run. Each one becomes a case only when a person fills
  its placeholders from a report or a coverage list, and writes the expected values.
- A snapshot goes out of date. Build the cases again when a rating changes.
