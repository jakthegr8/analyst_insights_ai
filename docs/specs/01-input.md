# Specification 01: input

What an engineer supplies, and how the application reads it. Formats:
[input.schema.json](../../contracts/schemas/input.schema.json). Paths:
[contracts.md](../contracts.md), section 5. Sessions: S3 (reports) and S4 (lists).

The input is the same for every build path: the same PDF files, the same saved web pages and the
same list files.

## Requirements

### Requirement: A report is a PDF with an optional web page and an optional publishing record

The loader SHALL take a report as `raw/reports/<document_id>.pdf`. It SHALL use
`raw/reports/<document_id>.html` or `.mhtml`, and the row of `raw/metadata/publishing.jsonl` with
the same `document_id`, when they exist. The `document_id` is the file name without its ending.
An engineer puts the files in place, or the fetch tool of
[12-sharepoint-intake.md](12-sharepoint-intake.md) copies them from SharePoint.

#### Scenario: A report with all three inputs

- **WHEN** the PDF, the web page and a publishing record exist for one `document_id`
- **THEN** the loader reads the publication time, report type, research area, sector, ticker and
  lead analyst from the publishing record
- **AND** it reads the text from the PDF
- **AND** it reads the first-page box from the PDF and from the web page and compares them

#### Scenario: A report with a PDF only

- **WHEN** only the PDF exists
- **THEN** the loader reads the type, sector and ticker from the first page of the PDF
- **AND** it sets the publication time to the report date at 00:00:00Z
- **AND** it sets the research area by the rule of
  [14-economics-and-ficc.md](14-economics-and-ficc.md)
- **AND** it loads the report

#### Scenario: A web page saved as one archive file

- **WHEN** the web page is an `.mhtml` file
- **THEN** the loader reads its HTML part with the standard library
- **AND** it ignores every other part of the archive

#### Scenario: A file name that is not a valid identifier

- **WHEN** a file in `raw/reports/` has a name that does not match the `document_id` pattern
- **THEN** the loader does not load it
- **AND** the load job lists it with the outcome `failed` and the reason

### Requirement: Lists are files that are validated as a whole

The application SHALL read each list file of [contracts.md](../contracts.md), section 5, through
`FileStore`. It SHALL validate every row against its schema. A list file with one invalid row is
rejected as a whole. A publishing record file that is present and not valid makes the snapshot
stale after 60 seconds, as the restricted list does, because it can hide a withdrawal. A missing
one is accepted.

A restricted list with no row, or with a `company_key` that the company list in force lacks, is
not valid either: a file that was cut or mistyped must not lift a restriction. A firm with no
restriction keeps one row that has ended.

#### Scenario: A valid list is replaced

- **WHEN** an engineer replaces `facts/coverage.jsonl` with a valid file
- **THEN** the application uses the new rows within 10 seconds
- **AND** no restart is needed

#### Scenario: An invalid list is replaced

- **WHEN** an engineer replaces `facts/restricted.jsonl` with a file that has an invalid row
- **THEN** the application keeps the rows it holds
- **AND** it logs the file, the line number and the rule that failed, and no content of the row
- **AND** after 60 seconds without a valid restricted list it declines every question with the
  reason "Service problem"
- **AND** from then on `GET /healthz` gives the status `degraded`, and the log holds one line at
  error level each minute until a valid file is read

#### Scenario: A list is missing at start

- **WHEN** the application starts and `facts/restricted.jsonl` does not exist
- **THEN** the application starts
- **AND** it declines every question with the reason "Service problem" until the file exists

### Requirement: Three lists may be missing

The estimates list `facts/estimates.jsonl`, the model scores list `facts/model_scores.jsonl` and
the glossary `facts/ref/glossary.json` SHALL be read and validated as every list file. A store
without one of them has an empty list of it, and the snapshot is not stale for that. A file that
is present and not valid is rejected as a whole, and the rows in force stay. The model scores
list holds at most one row for a company, and the glossary one entry for a term.

#### Scenario: A store has no estimates list

- **WHEN** the application starts and `facts/estimates.jsonl` does not exist
- **THEN** the application answers questions
- **AND** a question on an estimate is answered from the reports

### Requirement: A list file can be checked before it is put in place

`python -m app.cli.check_lists <folder>` SHALL check every list file of a folder with the code
that the application uses. It SHALL change nothing, print the file, the line number and the rule
of each failure and no content of a row, and exit with a non-zero code when a file fails.

#### Scenario: A restricted list with an invalid row

- **WHEN** an engineer runs the tool on a folder whose `restricted.jsonl` has an invalid row
- **THEN** the tool names the file, the line and the rule, and exits with a non-zero code
- **AND** the engineer does not put the file in place

#### Scenario: A row that names an unknown company

- **WHEN** a row of the coverage list, the restricted list, the estimates list or the model scores
  list has a company key that the company list of the same folder does not have
- **THEN** the tool reports it as a failure

### Requirement: A restricted row applies for its period

A row of the restricted list SHALL apply from `effective_from`, included, to `effective_to`, not
included. Both are UTC. A null end means no end. The application SHALL decide this with the
clock at each use, and not when it reads the file.

#### Scenario: A start in the future

- **WHEN** a row has a start of tomorrow 09:00 UTC, and the file does not change after today
- **THEN** the company is not restricted today, and is restricted from tomorrow 09:00:00 UTC

#### Scenario: A row that has ended

- **WHEN** the clock is at or after the `effective_to` of the only row of a company
- **THEN** the company is not restricted

### Requirement: The rating scale is data

The application SHALL take every rating word, its meaning, its order and whether it has a price
target from `facts/ref/rating_scale.json`. No code, prompt or test SHALL hold a rating word.

#### Scenario: A rating word in a report

- **WHEN** the first-page box of a report holds a word that is a `name` or an alias of a rating
- **THEN** the loader stores the rating's `code`

#### Scenario: An unknown rating word

- **WHEN** the box holds a word that the rating scale does not have
- **THEN** the loader stores no rating for the report
- **AND** it opens a review item

### Requirement: A restricted company has a name

The restricted screen finds a company by the words of the company list. A company of the restricted
list whose `name` is no more than its ticker, such as "ZZBK (XZZA)", and that has no alias is found
by its ticker only: a report with its name in plain words would pass. `app.cli.check_lists` SHALL
fail a restricted row on such a company.

### Requirement: The company list is the only source of company identity

The application SHALL resolve a company only through `facts/companies.jsonl`, with the matching
rule of [06-answering.md](06-answering.md). A company key is the ticker and the exchange.

A stored passage keeps the companies that the loader found with the list of that day. After a
change of the list, an engineer runs `python -m app.cli.load --tag-again`: it adds the tags that
are missing, and takes away those that no text of the report supports ([04-loading.md](04-loading.md)).

#### Scenario: A ticker listed on two exchanges

- **WHEN** a question names a ticker that two rows of the company list share
- **THEN** both company keys match, and the turn declines with `needs_clarification` and one
  option per company

#### Scenario: A report on a company that the list does not have

- **WHEN** the loader finds a ticker in a report that is not in the company list
- **THEN** it loads the report with no company key for that ticker
- **AND** it opens a review item of the kind `company_not_found`

### Requirement: Real names stay out of the repository

The repository SHALL hold only invented sample input. The real reports, lists and acceptance
cases are given to the tools as a folder path.

#### Scenario: The fixtures

- **WHEN** the tests run
- **THEN** they use only the files in `fixtures/`
- **AND** every company in them has a name that starts with "Sample" and a ticker that starts
  with "ZZ"

#### Scenario: The real data

- **WHEN** an engineer loads the real reports
- **THEN** the loader reads them from a folder outside the repository, named on the command line
- **AND** no file name, title or company of that folder is written to the repository or to the
  application log
