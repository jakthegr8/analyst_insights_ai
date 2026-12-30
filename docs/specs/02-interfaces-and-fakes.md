# Specification 02: the five interfaces and their fakes

The interfaces: [ports.py](../../contracts/ports.py). Session: S1. The fixture set and the clock
are made by S0.

The fakes are not throw-away code. Every test of the core runs on them, and the QA engineer checks
the screens on them. A fake must be deterministic: the same input gives the same output on every
run and every machine.

## Requirements

### Requirement: The core depends on the interfaces only

No module of `app/` except `app/main.py` and the modules in `app/adapters/` SHALL import an
adapter or a client library of a storage, parsing, search or model service.

#### Scenario: A core module imports an adapter

- **WHEN** a module in `app/answer/` imports `app.adapters.fake_search`
- **THEN** the import rule test fails and names the module

#### Scenario: The adapters are chosen in one place

- **WHEN** the setting `adapters` names `fake` for search and `local` for files
- **THEN** `app/main.py` builds those two and passes them to the core
- **AND** no other module reads that setting

### Requirement: Every adapter passes one conformance test set

`tests/ports/` SHALL hold one test set per interface. The set takes any adapter and checks the
behaviour of this specification. A later local or Azure adapter is done only when it passes the
same set.

#### Scenario: The set runs on two file stores

- **WHEN** the test run starts
- **THEN** the file store set runs once on the in-memory store and once on the local folder store

### Requirement: A file store writes once when asked to

`FileStore.put` with `overwrite=False` SHALL fail with `FileExists` when the path exists. The
check and the write are one atomic step.

`FileStore.put` with `overwrite=True` and `if_match` SHALL fail with `FileChanged` when the path
does not exist or its `etag` is another one. This is also one atomic step, between processes too.

#### Scenario: Two writers replace one version of a file

- **WHEN** several calls replace the same file at the same time with the same `if_match`
- **THEN** exactly one call succeeds and the others raise `FileChanged`

#### Scenario: A record is written twice

- **WHEN** two calls write the same path in `records` at the same time with `overwrite=False`
- **THEN** exactly one call succeeds and the other raises `FileExists`
- **AND** the stored content is that of the call that succeeded

#### Scenario: A path that leaves its area

- **WHEN** a path holds `..`, a leading slash or a backslash
- **THEN** the store raises `ValueError` and reads or writes nothing

#### Scenario: A changed file has a new entity tag

- **WHEN** a file is replaced with other content
- **THEN** `stat` returns another `etag` than before
- **AND** `stat` of an unchanged file returns the same `etag`

### Requirement: The local folder store maps areas to folders

The local folder store SHALL keep each area in one folder under a root folder that the settings
name. It SHALL write a file through a temporary file and a rename.

#### Scenario: A running application on fixtures

- **WHEN** the application starts with the local folder store on a copy of `fixtures/store/`
- **THEN** it finds the sample lists in `facts/` and the sample reports in `raw/reports/`

### Requirement: The fake parser returns stored elements

The fake parser SHALL return the parsed elements of `fixtures/parsed/<sha256 of the PDF>.json`.
It SHALL raise `Unavailable` for a PDF that has no such file.

#### Scenario: A sample report is parsed

- **WHEN** the loader parses a sample PDF
- **THEN** the fake returns its elements in reading order with page numbers, with every table
  whole

### Requirement: The fake search ranks by keyword and by vector

The fake search SHALL hold passages in memory. For a query it SHALL score keywords by the share
of query terms found in the text fields, score vectors by cosine similarity, fuse both lists by
reciprocal rank fusion, and give a ranker score from 0 to 4 as four times the share of query terms
found in `text`. It SHALL apply every filter clause exactly.

#### Scenario: A filter excludes a company

- **WHEN** a query has the clause `company_keys none_in ["ZZBK:XZZA"]`
- **THEN** no hit has that company key, whatever its score

#### Scenario: The ranker is switched off for a test

- **WHEN** the fake is built with `ranker_fails=True`
- **THEN** `query` returns hits in fused order with `ranker_score=None`

#### Scenario: The index is switched off for a test

- **WHEN** the fake is built with `available=False`
- **THEN** every call raises `Unavailable`

#### Scenario: The count is exact

- **WHEN** 11 passages of one document version are in the index
- **THEN** `count` with clauses on that `document_id` and `version` returns 11

### Requirement: Speech can be left out

The interface `Speech` SHALL be optional: with the adapter `none`, or with no name for it, the
application has no speech service and the browser reads and listens. The fake returns one second of
silence for every text, and one fixed question for every recording.

### Requirement: The fake models answer by rule

The fake models SHALL first look for a canned reply: a row of `fixtures/models/<role>.jsonl`
whose `match` text is part of the user prompt. Without one, each call follows its rule:

| Call | Rule |
|---|---|
| `embed` | Each word is hashed to one of 1,024 positions; the vector is the normalised count |
| `count_tokens` | The number of words times 1.3, rounded up |
| `structured`, router | Type `report_question`; the companies that code found with a strong match; the question as `standalone_question` |
| `structured`, planner | One search step per company of the question |
| `structured`, describer | "Table with R rows and C columns:" and the header cells; for a chart, its caption; for the first pages of a report, nothing |
| `structured`, summariser | The first sentences of the document, up to 500 tokens |
| `structured`, suggester | One candidate per kind, from four fixed sentence forms filled with the first company |
| `stream_items`, writer | One claim per passage, best first: the first sentence of the passage's `answer_text`, with that passage as its evidence, and the view of the passage (`firm` for a passage with the view `mixed`) |
| `support` | 1.0 when the claim is part of a passage; else the share of the claim's words found in the passages |
| `shield` | An attack when the text holds a phrase of `fixtures/models/attack_phrases.txt` |
| `personal_data` | One span per finding, in text order: the category `card_number` for 13 to 19 digits that pass the check-digit test, with the spaces, hyphens and dots between the digits; `government_id` and `bank_account` for the patterns in `fixtures/models/personal_patterns.txt` |

#### Scenario: An answer on the fakes passes the real checks

- **WHEN** a question is asked about a sample report with the fake models
- **THEN** the writer's sentences are sentences of the report
- **AND** the citation check, the number check and the support check pass them

#### Scenario: A canned reply makes a check fail

- **WHEN** `fixtures/models/writer.jsonl` holds a reply whose claim states a number that no
  passage has
- **THEN** the number check drops that sentence
- **AND** the tests of the failed-sentence rule use this reply

#### Scenario: A card number in a text

- **WHEN** `personal_data` gets a text with a card number written in four groups
- **THEN** the result holds one span from the first digit to the last, with the category
  `card_number`
- **AND** a text with no finding gives an empty tuple of spans

#### Scenario: A model is switched off for a test

- **WHEN** the fake is built with `unavailable={"writer"}`
- **THEN** `stream_items` for the writer raises `Unavailable` and every other call works

### Requirement: Time comes from one clock

Every module of `app/` SHALL read the time through `now()` of `app/clock.py`, which gives UTC.
Tests SHALL set the clock with a fixture of `tests/conftest.py`. No test waits for time to pass.

#### Scenario: A module reads the system clock

- **WHEN** a module of `app/` other than `app/clock.py` calls `datetime.now`, `datetime.utcnow`,
  `time.time` or `time.monotonic`
- **THEN** the import rule test fails and names the module

#### Scenario: A test of a period

- **WHEN** a test moves the clock forward by 8 hours
- **THEN** the next request of an open session gets 401, and the test runs in under a second

### Requirement: The fixtures are one fixed, invented set

`fixtures/` SHALL hold the set below and nothing with a real name. S0 writes it once; a later
session asks the lead for a change. The PDFs are built from invented text by a script that is
kept in `fixtures/`.

| Report | About | Built to show |
|---|---|---|
| `RPT000123` | Sample Rail Co., `ZZRL:XZZA` | A first-page box with every field, a web page that agrees, an analyst summary, a table under a "$ millions" header |
| `RPT000124` | Sample Rail Co. | A newer report with another price target: the newer-report note and the label `stale_number`. No analyst summary, so one is generated. A web page whose price target differs |
| `RPT000125` | Sample Rail Co. | A section with the words of management, a passage with two speakers, a chart, a table over the cap |
| `RPT000201` | Sample Pipelines Co., `ZZPL:XZZA` | A second company for a comparison. A report date over 12 months before the fixed clock of the tests |
| `RPT000202` | Sample Pipelines Co. | A paragraph that `RPT000123` also holds, word for word |
| `RPT000301` | Sample Bank Co., `ZZBK:XZZA` | The report of a restricted company |
| `RPT000401` | Sample Zinc Co., `ZZ:XZZA` | A ticker of two letters. A PDF only: no web page, no publishing record |
| `RPT000501` | A sector note with no single company | Passages that name Sample Rail Co. and passages that name Sample Bank Co.; legal pages and disclosure parts |
| `RPT000601` | An economics note with no company | No first-page box, no ticker and no sector. A table of growth, inflation and rate forecasts with a title and three header rows: a row "Unemployment rate (%)", and a row "Policy rate" with no unit. A sentence with the range `3.50 - 3.75%` |
| `RPT000602` | A FICC note with no single company | A rate forecast, values in percent and in `bp`, a recommendation that uses a rating word, a passage that names Sample Rail Co. Two tables side by side with the same row labels, one for each of two regions |

| Path under `fixtures/` | Content |
|---|---|
| `store/raw/reports/` | The ten PDFs and the web pages, one of them as `.mhtml` |
| `store/raw/metadata/publishing.jsonl` | A row for each report but `RPT000401` |
| `store/facts/companies.jsonl` | The four companies above and Sample Rail Holdings Co., `ZZRH:XZZA`. Both rail companies have the alias "Sample Rail", for the clarification |
| `store/facts/analysts.jsonl` | Analyst A and Analyst B |
| `store/facts/coverage.jsonl` | A row for each of the five companies, with a price for three of them |
| `store/facts/restricted.jsonl` | Sample Bank Co. with no end, and Sample Pipelines Co. with a start one day after the fixed clock of the tests |
| `store/facts/entitlements.jsonl` | `analyst`: every research area. `sales`: `equity` only. No row for any other role |
| `store/facts/estimates.jsonl` | Six estimates on four companies, four of them with the value before. One of the companies is Sample Bank Co. |
| `store/facts/model_scores.jsonl` | A row for each company but Sample Zinc Co., each with six factor scores. The score of Sample Pipelines Co. did not change over one month |
| `store/facts/ref/rating_scale.json` | Buy, Hold, Sell, and Not rated with `rated` false |
| `store/facts/ref/templates.json` | Four templates for the ask screen, and two each for the report and the coverage screen, with every trigger used at least once |
| `store/facts/ref/glossary.json` | Four terms, each with an alias: Upside, Price target, Horizon and Model score |
| `store/facts/identity/accounts.json` | `p01`: sell side, linked to Analyst A. `p02`: buy side, no analyst. `p03`: sell side, no analyst. `p04`: the role `sales`, no side, no analyst. Each with the hash of a random password that nobody keeps |
| `parsed/<sha256 of the PDF>.json` | The parsed elements of each PDF |
| `models/<role>.jsonl`, `models/attack_phrases.txt`, `models/personal_patterns.txt` | The canned replies and the pattern files of the fake models |
| `bad/` | One file for each rejection of [04-loading.md](04-loading.md): a text file with the ending of a PDF, an encrypted PDF; and a restricted list with an invalid row |

#### Scenario: The fixtures hold no real name

- **WHEN** the tests run
- **THEN** a test reads every file under `fixtures/` and fails on a company name that does not
  start with "Sample" or a ticker that does not start with "ZZ"

#### Scenario: A test signs in with a password

- **WHEN** a test needs a sign-in with a password
- **THEN** it creates its own account with the account tool in a store of its own
- **AND** no password is written in a fixture or a test

### Requirement: An adapter reports usage

Every model call SHALL return the model name, its version and the input and output tokens. The
fake returns the name `fake`, the version `1` and its own token counts.

A model call SHALL also return its cached input tokens: the part of the input tokens that the
model service read from its prompt cache. The number is 0 when the service reports none. The
fake reports none.

#### Scenario: Usage reaches the record

- **WHEN** a turn ends
- **THEN** the turn record holds the tokens of each role and the model names that the adapter
  reported

#### Scenario: Cached input tokens reach the record

- **WHEN** an adapter reports 1,356 input tokens for a call, and 1,152 of them as cached
- **THEN** the turn record holds `input` 1,356 and `cached` 1,152 for the role of the call
- **AND** a turn on the fakes holds `cached` 0 for each role
