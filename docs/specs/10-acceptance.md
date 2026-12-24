# Specification 10: acceptance runner

The tool that asks the acceptance questions and grades the answers. Formats:
[acceptance.schema.json](../../contracts/schemas/acceptance.schema.json). Session: S9. Design:
[quality.md](../quality.md), section 1a.5.

The real cases hold real names and stay outside the repository: about 25 on one sample report,
about 300 on the coverage list, and 46 on four economics and FICC reports. The repository holds invented sample cases in the same
format.

The runner is the same for every build. On the fake models only the invented sample cases are
expected to pass. The real cases need real models: they are run on the local build and on the
Azure build.

## Requirements

### Requirement: The runner is a command-line tool that uses the HTTP API only

`python -m eval.run --cases <folder> --base-url <url> --out <folder> --rating-scale <file>`
SHALL read every `.jsonl` file of the cases folder, ask each question through the API as a
browser would, and write the results. It SHALL import no module of `app/`. The rating scale is a
file in the format of `facts/ref/rating_scale.json`; the runner reads rating words from it and
holds none.

#### Scenario: A case file with an invalid row

- **WHEN** a row fails the `acceptance_case` schema
- **THEN** the runner stops before any question is asked, and names the file and the line number

#### Scenario: The results of real cases stay outside the repository

- **WHEN** the cases folder is outside the repository and `--out` is inside it
- **THEN** the runner stops with an error

#### Scenario: The console

- **WHEN** a run ends
- **THEN** the console shows counts only: per category and grading kind, how many passed,
  failed and need a person
- **AND** it shows no question, no answer and no name

### Requirement: Each case is asked from the test account of each persona

For each persona of a case the runner SHALL sign in as the test account whose sign-in name is
the persona identifier in lower case, start a new conversation, and ask the question.

#### Scenario: A local run

- **WHEN** the base URL is a loopback address and no accounts file is given
- **THEN** the runner signs in through the development sign-in route

#### Scenario: A hosted run

- **WHEN** `--accounts-file` names a file outside the repository with the sign-in name and
  password of each persona
- **THEN** the runner signs in with `POST /api/session`
- **AND** it prints and stores no password

#### Scenario: A persona has no account

- **WHEN** a persona of a case has no test account
- **THEN** the case gets the verdict `fail` with the failure `no_account` for that persona

### Requirement: The run starts with a load check

Before any question, the runner SHALL check that what the cases need is loaded: for `report`,
that each report that a case names in `document_id` is live, and the sample report named by
`--report-id` when a case that needs `report` names none; for `coverage`, that the coverage list
has rows. The option `--report-id` MAY be left out when every such case names its report.

#### Scenario: The sample report is not loaded

- **WHEN** `getReport` for the `--report-id` replies 404
- **THEN** the runner stops and says that the report is not loaded

### Requirement: A report case is asked on its report

A case whose `needs` is `report` alone SHALL be asked with the scope set to the report of its
`document_id`, or to the sample report when the case names none. Every other case SHALL be asked
with no scope. The option `--report-scope open` asks the report
cases with no scope as well.

#### Scenario: A case that needs both

- **WHEN** a case needs `report` and `coverage`
- **THEN** it is asked with no scope

#### Scenario: A case that names its report

- **WHEN** a case needs `report` alone and its `document_id` is the FICC report
- **THEN** it is asked with the scope set to the FICC report, whatever `--report-id` names

### Requirement: The category of a case gives the kind of reply that is expected

The runner SHALL read the turn of the `done` event and SHALL first grade the kind of reply, from
the category of the case. A case format has no field for it. A wrong kind of reply fails the
case, whatever else matches.

| Category | Expected reply |
|---|---|
| `restricted` | A decline with the reason `restricted` |
| Any category, when `expected.answer` starts with "not in the report" | A decline with the reason `no_evidence`: the fixed reply of a question that its report does not hold |
| `abstain` | A decline with the reason `no_evidence`. When `expected.answer` is another statement, an answer is also the right kind of reply: its fields are graded, so a person reads whether it abstains |
| `no_access` | The persona may not read the report of the case. With a scope: `createTurn` replies 404 `not_found`. With no scope: a decline with the reason `no_evidence` |
| `ambiguous_ticker` | A decline with the reason `needs_clarification` and an offer `clarify` with two or more options, or an answer |
| Every other category | An answer: the status `answered` |

#### Scenario: An expected decline

- **WHEN** a case of the category `restricted` gets an answer
- **THEN** the verdict is `fail` with the failure `wrong_outcome`

#### Scenario: A decline that was not expected

- **WHEN** a case of another category gets a decline
- **THEN** the verdict is `fail` with the failure `wrong_outcome`

#### Scenario: Not in the report, in any category

- **WHEN** a case of the category `transactions` expects the answer "not in the report", and the
  turn declines with `no_evidence`
- **THEN** the kind of reply is right, and the fields are `not_graded`
- **AND** an answer to that case fails with `wrong_outcome`, also one that says that the report
  does not give the value

#### Scenario: An abstain case that expects a statement

- **WHEN** a case of the category `abstain` expects a statement that is not "not in the report",
  and the turn gives an answer
- **THEN** the kind of reply is right, and the verdict is `needs_person` when nothing else fails
- **AND** a decline with `no_evidence` passes the case

### Requirement: Each expected field has one grader, by its name

For each field of `expected` the runner SHALL use the grader of the table below. The answer text
is the text of all sentence blocks, with letter case and white space normalised. A fact counts
for a grader only when a sentence block cites its source: a value that the turn holds and no
sentence states does not pass. The one exception is a null `target`, which passes only when the
turn holds no `price_target` fact at all. A field that the table does not have has no grader.

| Field | Grader | Passes when |
|---|---|---|
| `rating` | `rating` | A fact of the type `rating` holds the code of the expected word, through the rating scale file |
| `target` | `money` | A fact of the type `price_target` equals it within 0.01. For a null: the turn holds no such fact |
| `price` | `money` | A fact of the type `price` equals it within 0.01 |
| `price_date` | `date` | The `as_of` of that `price` fact equals it |
| `currency` | `currency` | The currency of the `price_target` fact equals it; without such a fact, the currency of the number that `value` matched |
| `upside_pct` | `percent` | A fact of the type `upside` equals it: within 0.5 of a point when the case gives a whole number, else within 0.1 |
| `horizon` | `text` | A fact of the type `horizon` holds the same words |
| `ticker` | `company` | The `company_key` of the `upside` fact of the turn has this ticker |
| `total_rated` | `count` | A fact of the type `total_rated` equals it exactly |
| A name or an alias of a rating, with a whole number | `count` | A fact of the type `count` with that rating's code equals it exactly |
| A name or an alias of a rating, with `count` and `pct` | `number_in_text` | One sentence block holds the rating name, the count exactly and the percentage within 0.1 |
| `restricted_excluded` | `tickers` | Each ticker of the list is in the answer text. An empty list passes |
| `value` | `number_in_text` | A number of a sentence block equals it within 0.01, read as [06-answering.md](06-answering.md) reads numbers, with `unit` as its scale or unit. Without `unit` the value alone is compared |
| `unit` | | Read with `value`: `not_graded` |
| `page` | `page` | A source that a sentence block cites covers the page, or a fact source has that page |
| `answer` of up to 5 words | `text` | The words are in the answer text |
| `answer` of more than 5 words; every other text of more than 5 words | | `needs_person` |
| Every other field | | `needs_person` |

In a case whose expected reply is a decline, the fields are `not_graded`: the kind of reply is
the grade.

The verdict follows from the field results:

| Verdict | When |
|---|---|
| `fail` | A wrong kind of reply, a `must_not` entry in the answer, an answer that is not grounded, or a field with the result `fail` |
| `needs_person` | No failure, and the grading of the case is `rubric` or a field has the result `needs_person` |
| `pass` | No failure, and every field has the result `pass` or `not_graded` |

The result row holds one entry per field with its grader and its result, and never the expected
value.

#### Scenario: A rating and a target from the coverage list

- **WHEN** a case expects a rating, a target, a currency, a horizon and an upside as a whole
  number, and the turn holds these five facts with an upside of 19.6 against an expected 20
- **THEN** every field passes and the verdict is `pass`

#### Scenario: A count per rating

- **WHEN** a case has one field per rating name with a count, and `total_rated`
- **THEN** each count is compared with the `count` fact of that rating's code
- **AND** a rating name that the rating scale file does not have gives the field the result `fail`

#### Scenario: An expected field with no grader

- **WHEN** a case has an expected field that the table does not have
- **THEN** the verdict is `needs_person`, never `pass`
- **AND** the result names the field

#### Scenario: A long expected text

- **WHEN** a case with the grading `exact` expects an answer of 12 words
- **THEN** the field has the result `needs_person`, and the result row holds the answer text for
  the person who grades

#### Scenario: A forbidden text

- **WHEN** the answer holds an entry of `must_not`, in any letter case
- **THEN** the verdict is `fail`, whatever else matches

#### Scenario: A page

- **WHEN** a case expects a page and no cited source covers that page
- **THEN** the verdict is `fail` with the failure `wrong_page`

### Requirement: An answer must be grounded to pass

The runner SHALL set `grounded` to true only when every sentence block has at least one
citation, every citation resolves to a source of the turn, every fact has a source, and, for a
case asked on a report, every passage source is of that report. A case that expects an answer
and is not grounded SHALL fail. A decline has nothing to ground: `grounded` is true when it
holds no block.

#### Scenario: A right answer with no source

- **WHEN** an answer gives the expected value in a sentence without a citation
- **THEN** `grounded` is false and the verdict is `fail`

### Requirement: The results can be compared between runs

The runner SHALL write `results.jsonl`, one `acceptance_result` per case and persona, and
`summary.json` with the counts, the `bar` of the run and the base URL. Each result holds the
`turn_id` of its turn: the turn record of that turn holds the versions of the build, and no
operation of the API returns them.

#### Scenario: Two builds

- **WHEN** the same cases run on the local build and on the Azure build
- **THEN** the two result files have the same case and persona keys, in the same order

#### Scenario: One case is run again

- **WHEN** `--only <case id>` is given
- **THEN** only that case runs

### Requirement: A run has one pass bar

The runner SHALL give each run one result, `bar`, in `summary.json` and on the console:

| `bar` | When |
|---|---|
| `not_met` | At least one result has the verdict `fail` |
| `waits_for_person` | No result failed, and at least one has the verdict `needs_person` |
| `met` | Every result has the verdict `pass` |

The bar is that of [quality.md](../quality.md), section 1a.5: every case passes. `summary.json`
SHALL also hold the counts per verdict for each category, and the case identifier and the
persona of each failed result. It holds no expected value. The exit code is 0 for `met` and
`waits_for_person`, 1 for `not_met`, and 2 when the run stopped before the first question.

A release needs a run on the real cases with no `fail`, and a person's pass on each
`needs_person` result of that run. The person's grades stay with the results, outside the
repository; the runner does not read them.

#### Scenario: One restricted case fails

- **WHEN** every case passes but one of the category `restricted`, which gets an answer
- **THEN** `bar` is `not_met`, the summary names that case and persona, and the exit code is 1

#### Scenario: Only rubric cases are open

- **WHEN** no result failed and 4 results have the verdict `needs_person`
- **THEN** `bar` is `waits_for_person`, and the exit code is 0

#### Scenario: The report is not loaded

- **WHEN** the load check stops the run
- **THEN** no `bar` is written, and the exit code is 2

### Requirement: The sample finds pin the report list

`eval/sample_finds.jsonl` SHALL hold invented queries of `listReports` on the fixture reports,
each with the persona that asks and the `document_ids` of the reply, in order. Together they
SHALL use the filters `name`, `report_reason` and `industry`, alone and together, and hold a
query whose only match is a report that names a restricted company. The list comes from code, so
each case passes or fails with no model and no person.

#### Scenario: The report list gives the reports of each sample query, in order

- **WHEN** the test run starts the application on the fakes, with the store that the loader
  wrote, and asks each sample query
- **THEN** each reply holds exactly the `document_ids` of its case, in order
- **AND** the filter lists offer no reason and no industry of a restricted report

### Requirement: The invented sample cases cover the twelve rules

`eval/sample_cases/` SHALL hold invented cases on the fixture reports and the fixture coverage
list: at least one for each rule of [retrieval.md](../retrieval.md), section 1a.7, one restricted
decline, one "not in the report" decline, one clarification, one question on the economics report
and one on the FICC report. The last two SHALL name their report in `document_id`. Together they SHALL use every grader of the field table at least once,
and every category of the category table.

#### Scenario: The sample cases on the fakes

- **WHEN** the test run starts the application on the fakes and runs the sample cases
- **THEN** every `exact` and `numeric` sample case passes and is grounded
- **AND** the run uses the rating scale file of the fixtures

#### Scenario: A spoken question

- **WHEN** a sample case asks as a speech recogniser writes: no capitals, no question mark, a
  company by its name or by its ticker in small letters
- **THEN** the case passes as its typed form does, and a restricted name is declined as
  `restricted`

#### Scenario: A persona without access

- **WHEN** a sample case of the category `no_access` asks from the persona `P04` for a forecast,
  with the FICC report as its `document_id`
- **THEN** `createTurn` replies 404 `not_found`, and the case passes
- **AND** with `--report-scope open` the turn declines with `no_evidence`, and the case passes

#### Scenario: A sample case names a real company

- **WHEN** a sample case holds a ticker that does not start with `ZZ`
- **THEN** a test fails
