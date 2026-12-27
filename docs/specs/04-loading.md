# Specification 04: loading

From a report file in `raw` to live passages in the index. Formats:
[loading.schema.json](../../contracts/schemas/loading.schema.json). Session: S3. Design:
[retrieval.md](../retrieval.md), sections 1a.4 to 1a.6 and 2.

The loader is a command-line tool: `python -m app.cli.load`. It is not part of the web
application. It uses the same interfaces.

## The steps

| Step | What it does | Model call |
|---|---|---|
| 1 Detect | Lists `raw/reports/` and pairs each PDF with its web page and its publishing record | No |
| 2 Queue | Hashes the PDF and its metadata and decides what it can without a parse (see "Loading a file again") | No |
| 3 Sanitise | Rejects a file that is not a PDF, is encrypted, is over 50 MB or has over 300 pages | No |
| 4 Parse | `Parser.parse`, or its stored result (see "The result of the parser is stored"). Removes page headers and footers. Stops a report with almost no text. Hashes the normalised text and decides the rest | Parser |
| 5 Tag | Company, analysts, type, research area, sector, region, dates; the first-page box; the first pages; the disclosure parts | One, small |
| 6 Split | Passages by section, tables whole, a header written by code. Each passage gets its companies and its view | No |
| 7 Enrich | A description for each table and chart; one summary where the analyst wrote none | Yes |
| 8 Embed and push | Embeds header plus search text; writes the passage file; upserts to the index | Embedding |
| 9 Verify | Counts the passages in the index; sets the version live; then removes the passages of the replaced version | No |

## Requirements

### Requirement: Loading a file again never makes a second copy

For each PDF the loader SHALL take exactly one of the outcomes below and write it to the load
job. It SHALL take the first row of the second table that fits.

| Value | Is |
|---|---|
| `file_hash` | The SHA-256 of the PDF bytes |
| `text_hash` | The SHA-256 of the parsed text after page headers and footers are removed, white space is collapsed and letters are lowered |
| `metadata_hash` | The SHA-256 of the row of the publishing record, without `report_reason` and `industry`, and of the saved web page, in that order; of an empty input when neither exists |
| `loader_version` | The setting of that name, then `+`, then the first 16 hexadecimal characters of the SHA-256 of `facts/companies.jsonl`. The lead raises the setting when a change of the loader must reach every report. A change of the company list reaches every report in the same way, so that a company that enters the list later is found in the reports that were loaded before |

| Case | Test | Decided in | Outcome | Work done |
|---|---|---|---|---|
| Withdrawn | The publishing record has `withdrawn: true` | Step 1 | `withdrawn` | The version is no longer live, its passages are deleted from the index, and its status is `withdrawn`. A report never seen is not loaded |
| Same content, other identifier | `file_hash` or `text_hash` equals that of a live version of another `document_id` | Step 2 by bytes; step 4 by text | `duplicate_content` | Not loaded. `duplicate_of` names the other report. A review item is opened |
| A report never seen | No catalogue row | Step 2 | `loaded` | Steps 3 to 9 for version 1 |
| A forced load | The option `--force <document_id>` names the report, or `loader_version` differs from that of the live version: the setting was raised, or the company list changed | Step 2 | `new_version` | Steps 3 to 9 for version n+1 |
| Same file again | `file_hash` and `metadata_hash` equal those of the live version | Step 2 | `unchanged` | None. No parse, no model call, no index write |
| Changed metadata | `metadata_hash` differs: the publishing record or the web page changed | Step 2 | `new_version` | Steps 3 to 9 for version n+1 |
| Same report, new bytes, same text | `text_hash` equals that of the live version | Step 4 | `unchanged_text` | Parse only. The catalogue row gets the new `file_hash` |
| Same report, changed text | `text_hash` differs | Step 4 | `new_version` | Steps 3 to 9 for version n+1 |
| Any step fails | | | `failed` | The live version, if any, stays as it was. When only the removal of the replaced version fails, the new version is live, and the error starts with `remove:` |

#### Scenario: The same PDF is loaded twice

- **WHEN** the loader runs twice on a folder that did not change
- **THEN** the second load job lists every file with the outcome `unchanged`
- **AND** the fake parser, the fake models and the fake search record no call in the second run
- **AND** the index holds the same passage keys as after the first run

#### Scenario: The same PDF under another file name

- **WHEN** a PDF with the bytes of a live report is added as `raw/reports/RPT000999.pdf`
- **THEN** its outcome is `duplicate_content` with `duplicate_of` set to the live report
- **AND** the index holds no passage with the document identifier `RPT000999`
- **AND** a review item of the kind `duplicate_content` exists

#### Scenario: A report is saved again without a change of text

- **WHEN** the PDF of a live report is replaced by a file with other bytes and the same text
- **THEN** the outcome is `unchanged_text`
- **AND** the version number, the passages and the vectors stay as they were
- **AND** the catalogue row holds the new `file_hash`, so the next run gives `unchanged`

#### Scenario: A corrected report replaces a live one

- **WHEN** the PDF of a live report is replaced by a file with changed text
- **THEN** the outcome is `new_version` and version 2 is loaded
- **AND** after the verify step version 2 is `live` and version 1 is `replaced`
- **AND** the index holds no passage of version 1
- **AND** until the verify step passed, every answer used version 1

#### Scenario: The publishing record changes

- **WHEN** the row of the publishing record of a live report gets another sector, and the PDF is
  the same
- **THEN** the outcome is `new_version`, and the passages of version 2 carry the new sector

#### Scenario: The loader rules change

- **WHEN** `loader_version` is raised and the loader runs on a folder that did not change
- **THEN** every live report gets the outcome `new_version`
- **AND** a second run gives `unchanged` for each

#### Scenario: One report is forced

- **WHEN** the loader runs with `--force RPT000123` on a folder that did not change
- **THEN** that report gets `new_version`, and every other report gets `unchanged`

#### Scenario: Two new files with the same content in one run

- **WHEN** one run finds two new PDFs with equal bytes and different identifiers
- **THEN** the file with the earlier publication time, or else the lower identifier, is loaded
- **AND** the other gets `duplicate_content`
- **AND** with `load_concurrency` above 1 the file that is read first is loaded, which can be
  either of the two

### Requirement: A load that stopped can be run again

Every write of the loader SHALL be safe to repeat. Passage keys follow from the document, the
version and the sequence number. A version is `live` only after the verify step.

At every point of a load that replaces a version, the index SHALL hold every passage of the
version that the catalogue gives as live. So the loader SHALL replace a version in this order:

1. The passages of the new version are in the index, and the verify step passed.
2. One write of the catalogue makes the new version `live` and the old version `loading`.
3. The loader waits for `snapshot_stale_after_s`, and loads other reports meanwhile. The web
   application answers from the old version until it reads the catalogue again. After this time
   it has read it, or it refuses to answer from an old list.
4. The passages of the old version are deleted. Then its status is `replaced`.

The status `loading` means: the version is not live, and the index can hold passages of it. When
a run finds an older version with this status, it SHALL first delete its passages and set it to
`replaced`. This needs no parse and no model call. It does the same with the last version when
the report is now a duplicate. A version that a failed withdrawal left is removed too, and the
report is loaded as the next version: nothing gets the number of a version that was live. Until then the status filter of
[06-answering.md](06-answering.md) drops these passages, but they take places in the results of a
search. A withdrawal has the same order: `loading`, then the delete, then `withdrawn`.

#### Scenario: A run stops after the push

- **WHEN** a run stops between step 8 and step 9, and the loader runs again
- **THEN** the report is loaded again as the same version with the same passage keys
- **AND** the index holds each passage once
- **AND** no answer used the version before it was live

#### Scenario: The delete of the replaced version fails

- **WHEN** version 2 passed the verify step, and the delete of the passages of version 1 raises,
  with or without an effect in the index
- **THEN** version 2 is `live` with all of its passages, version 1 is `loading`, and the outcome
  is `failed` with the error `remove: Unavailable`
- **AND** the next run deletes the passages of version 1, sets it to `replaced`, and gives the
  outcome `unchanged` with no parse and no model call

#### Scenario: A run stops while a version is replaced

- **WHEN** a run that loads version 2 stops between any two writes
- **THEN** the index holds every passage of the version that is `live`
- **AND** after the next run the index holds the passages of the live version and no other

#### Scenario: The application still reads the earlier catalogue

- **WHEN** version 2 is `live` and `snapshot_stale_after_s` has not passed since
- **THEN** the index still holds every passage of version 1
- **AND** the run loads the next report in that time

#### Scenario: A withdrawal that fails is taken back

- **WHEN** the delete of a withdrawn report raises, and the publishing record is then again as it
  was before the withdrawal
- **THEN** the next run loads the report again as the next version, and does not give `unchanged`
- **AND** when the same content is live under another identifier by then, the outcome is
  `duplicate_content`, and the index holds no passage of the report

#### Scenario: The count does not match

- **WHEN** the index holds fewer passages of a version than its passage file lists
- **THEN** the version stays `loading`, the outcome is `failed`, and a review item of the kind
  `count_mismatch` is opened
- **AND** the replaced version, if any, stays live

#### Scenario: One file fails

- **WHEN** the parser is unavailable for one file of a run
- **THEN** that file gets `failed` with the error, and the run goes on with the next file
- **AND** the tool exits with a non-zero code

### Requirement: One run works at a time

Every run of the tool, also one with `--rebuild-index`, SHALL take the identifier
`load_<yyyymmdd>_<nn>` at its start: the UTC date and the lowest number of that day that is
free. It SHALL claim the number by writing `facts/runs/<load_job_id>.json` with
`overwrite=False`. A refused write means that another run has the number: the run takes the next
one. The file is a `run_start` with the identifier, `started_at` and `seen_at`. The run SHALL
write `seen_at` again at least once a minute while it works.

A run is open while it has no job file and its `seen_at` is less than 5 minutes old. After its
claim a run SHALL list `facts/runs/`. When another run of the loader, or of the fetch tool of
[12-sharepoint-intake.md](12-sharepoint-intake.md), is open, the run SHALL write its job file
with the error `already_running` and no outcome, change nothing else, and exit with the code 3.
Two runs that start at the same moment can both exit: the engineer or the schedule starts one
again. The file store has no lock and no delete, so the rule uses write-once files only.

#### Scenario: A second run during a load

- **WHEN** a run is open and an engineer starts the loader again
- **THEN** the second run exits with the code 3, and its job file has the error
  `already_running` and no outcome
- **AND** the fake parser, the fake models and the fake search record no call of the second run

#### Scenario: A run that died

- **WHEN** a run stopped with no job file, and the test clock is 6 minutes after its `seen_at`
- **THEN** a new run goes on and loads the reports

#### Scenario: Two runs start in the same second

- **WHEN** two runs claim an identifier at the same time
- **THEN** they hold different identifiers, and at most one of them loads

### Requirement: A run loads several reports at the same time

A run SHALL load up to `load_concurrency` reports at the same time. The default is 1: one report
after the other. Whatever the number:

- The catalogue and the box file never lose a row to the write of another report.
- Of two files with the same content, one is loaded and the other gets `duplicate_content`. A
  report waits for a report with the same content that is being loaded.
- The outcomes of the load job stand in the order of the files, and the step that an error names
  is the step of its own report.

The descriptions of the tables and charts of one report are asked for at the same time, and a
run holds at most 4 times `load_concurrency` description calls open. The ceiling for the setting
is the limit of the model deployments in tokens a minute and in requests a minute: above either
the service refuses calls. A describer or summariser call is tried 6 times, because a report
that was loaded with no description is not loaded again by the next run.

#### Scenario: Several reports at the same time

- **WHEN** a run with `load_concurrency` 4 finds new reports, two of them with the same text
- **THEN** four reports are in the parser at the same time
- **AND** one of the two is loaded, and the other gets `duplicate_content`
- **AND** every loaded report has its row in the catalogue

### Requirement: A file is checked before it is parsed

In step 3 the loader SHALL open each PDF with `pypdf` and SHALL give it the outcome `failed`,
with the reason as its `error`, when a row of the table fits. The parser gets no such file.
`pypdf` is a Python library with no service behind it. It reads bytes that came through
`FileStore`, so decision D-03 holds.

| Reason | Test |
|---|---|
| `too_large` | The file has more than 50 MB |
| `not_a_pdf` | `pypdf` cannot read the file: it raises `PdfReadError` |
| `encrypted` | `is_encrypted` of the reader is true |
| `too_many_pages` | The reader counts more than 300 pages |

#### Scenario: An encrypted PDF

- **WHEN** a PDF with a password is in `raw/reports/`
- **THEN** its outcome is `failed` with the error `encrypted`
- **AND** the fake parser records no call for it

#### Scenario: A text file with the ending of a PDF

- **WHEN** a file `raw/reports/RPT000998.pdf` holds plain text
- **THEN** its outcome is `failed` with the error `not_a_pdf`, and the run goes on

### Requirement: A report with almost no text is not loaded

After step 4 the loader SHALL count the characters of the normalised text. A report with fewer
than 100 characters a page on average (a setting) SHALL get the outcome `failed` with the error
`no_text` and a review item of the kind `no_text`. No passage of it is stored or indexed, and a
replaced version stays live. Such a file is mostly a scan. This release reads no text from an
image.

#### Scenario: A scanned report

- **WHEN** the fake parser returns 12 pages with 300 characters in total
- **THEN** the outcome is `failed` with the error `no_text`, and a review item of the kind
  `no_text` is opened
- **AND** the index holds no passage of the report

#### Scenario: A report with chart pages

- **WHEN** the fake parser returns 10 pages: 6 with 2,000 characters each and 4 with none
- **THEN** the report is loaded

### Requirement: The first-page box is read by code into typed fields

The loader SHALL read rating, price target, currency, horizon, price, price date, ticker,
exchange and sector from the box on the first page of the PDF with fixed patterns. It SHALL read
the same fields from the web page where one exists. No model reads a box. An economics or FICC
report has no such box: [14-economics-and-ficc.md](14-economics-and-ficc.md).

The box is the first table of two columns on the first page with at least two rows that state a
field. The reader knows two layouts, and a row of either can stand in one box:

| Layout | A row | Read as |
|---|---|---|
| One label for each field | `Price Target` beside `US$36.00`; `Price date` beside `2026-01-23` | The field of the label |
| A label with a detail | `Current Price (1/23/26):` beside `C$36.50` | The price, and its date. A date of this form has the month first |
| A label with a detail | `Price Target (12-18 mos.):` beside `C$41.00` | The price target, and its horizon, written `12-18 months` |
| The company line | `ZZRL-XZZA, Sector: Rail and Freight` with an empty second cell | Ticker, exchange and sector |
| The heading | A heading directly before the table whose text is a name or an alias of a rating | The rating, when no row states one |

With no row for the currency, `C$` before an amount gives `CAD` and `US$` gives `USD`. A bare `$`
gives none.

#### Scenario: Both readings agree

- **WHEN** the PDF and the web page give the same values
- **THEN** `facts/report_box.jsonl` gets one row with `differences` empty

#### Scenario: The readings differ

- **WHEN** the price target of the web page differs from that of the PDF
- **THEN** the row keeps the PDF value as the box value and lists the field in `differences`
- **AND** a review item of the kind `box_difference` is opened
- **AND** the report is loaded

#### Scenario: A field is missing

- **WHEN** the box states no horizon
- **THEN** `horizon` is null in the row
- **AND** no value is invented

#### Scenario: The rating is the heading of the box

- **WHEN** a heading with the name of a rating stands directly before a table whose rows are the
  company line, `Current Price (1/23/26):` and `Price Target (12-18 mos.):`
- **THEN** the row holds the rating, the price with its date, the price target with its horizon,
  the currency of the amounts, and the ticker, exchange and sector of the company line
- **AND** a heading that is no name of a rating gives no rating

### Requirement: The first pages are read by a model and checked by code

Most publishers print their facts in no box that a pattern can read. The loader SHALL send the text
of the first three pages, with the page headers and the tables, to the small model of a load, once
for each report. The instructions are the prompt `app/prompts/first_pages.md`. The reply is
`first_pages` of [loading.schema.json](../../contracts/schemas/loading.schema.json). The parser
gets no instruction: its stored result is read again with a new prompt at no parser cost.

Code SHALL check each value and write null in the place of one that fails. The report itself is
the evidence, so no value of the model alone is stored but a name of a closed list.

| Value | Kept when |
|---|---|
| `headline`, `company_name`, `analysts`, `series` | The words stand in the text in this order. Case, line ends and marks do not count |
| `rating`, `previous_rating` | As above, and it holds a word of a rating, such as "buy", "hold" or "outperform". "Unchanged" is none |
| `ticker` | It stands in the text in capitals, and not as a part of a word |
| `report_date` | The text prints the date with its day, not only after "as at", "as of", "ended" or "ending", and it is not after today. In a letter of a fund, not the last day of a month |
| `price_target`, `previous_price_target` | The text prints the number. For the first, the word "target", "TP" or "PT" stands near it, and it is no target for several years |
| `currency` | The text prints the code or its sign, such as `C$`. A bare `$` gives none |
| `previous_rating`, `previous_price_target` | The new value is kept as well, and is another one |
| `sector` | It is a sector of the company list |
| `report_type`, `subject`, `frequency` | They are names of the closed lists of the schema |

The five report types are `Initiating Coverage`, `Industry Reports`, `Top Picks`, `Quarterly
Results` and `Flash Reports`. A report of another kind has none. The model gets a name for these
kinds too, such as `Short Report` and `Company Profile`, and code writes null for them: with no name
to choose, the small model took one of the five.

The `subject` goes before the type, because the model reads it more surely. A report whose subject
is a `Sector` is one of `Industry Reports`: the model is not asked for that type. A report on a
`Fund` or on `Economy and markets` has no type. `Top Picks` may stand with each subject but `Fund`.
A report on one of these three subjects, or of the type `Top Picks`, has no company, no ticker, no
rating and no target of its own: the model can name one holding of a fund.

The catalogue row holds all of it in `first_pages`. These fields of the row and of the passages
take a value from there only when nothing before it states one:

| Field | In this order |
|---|---|
| `report_reason` | The publishing record, `report_type` |
| `title` | The publishing record, `headline`, the first title of the parser |
| Company and ticker | The publishing record, the box, the first pages |
| `sector` | The publishing record, the box, the company list, the first pages |
| `author_ids` | The lead analyst of the record, and each analyst of the list whose name is printed |
| `report_date` | The page header, the first pages, the publishing record |

The company of the first pages is the one of the company list that `company_name` names, or the
one with the `ticker` that the text of the report names as well: two companies of two countries
can share a ticker. A company that is not on the list gives the report its ticker and no key.

A record whose `published_at` is at midnight states a day and no time. When the report prints
another day, `published_at` takes that day, and a review item of the kind `date_difference` is
opened. A record with a time of the day keeps its time.

A rating or a target of `first_pages` SHALL never reach `facts/report_box.jsonl`: that file is the
history of the view of the firm, and an outside publisher has its own rating words.

`shortcut: the check proves that a value is printed, not that it is the right one: a model can take
the share price for the target. Compare a sample with the reports after a change of the prompt.`

#### Scenario: Every value is printed

- **WHEN** the first pages print each value of the reply
- **THEN** the row holds them all, with the first page that prints the target

#### Scenario: A value that the pages do not print

- **WHEN** the reply holds a headline, an analyst, a ticker, a date or a number that is not in the
  text
- **THEN** that value is left out, and the others are kept

#### Scenario: The end of a period

- **WHEN** the reply gives June 30 as the date, and the text prints it only in "As at June 30, 2025"
- **THEN** `report_date` is null, and the report keeps the date of its record

#### Scenario: A letter of a fund that tells about one of its holdings

- **WHEN** the reply gives the subject `Fund`, and a company with its ticker
- **THEN** `first_pages` holds no company and no ticker

#### Scenario: The type does not fit the subject

- **WHEN** the reply gives the subject `Sector` and the type `Quarterly Results`
- **THEN** the type is `Industry Reports`
- **AND** with the subject `Fund` there is no type

#### Scenario: A fair value

- **WHEN** the text prints the number of the reply as the middle of a range, and no word for a target
- **THEN** `price_target` is null

#### Scenario: The publishing record states the value

- **WHEN** the publishing record states a reason, a sector and a title
- **THEN** the row holds those of the record, and `first_pages` holds what the report prints

#### Scenario: The company of the first pages is on the company list

- **WHEN** the record and the box name no company, and the first pages name one of the list
- **THEN** the row and every passage hold its key and its ticker, and the header of a passage its
  name

#### Scenario: The company of the first pages is not on the company list

- **WHEN** the first pages name a company that the list does not have
- **THEN** the row holds its ticker and no company key, and no review item is opened

#### Scenario: The record states another day than the report

- **WHEN** the record states a day at midnight, and the report prints another day
- **THEN** `report_date` and `published_at` hold the day of the report
- **AND** a review item of the kind `date_difference` is opened

#### Scenario: No model can read the first pages

- **WHEN** the model is unavailable
- **THEN** the report is loaded with `first_pages` null, and the outcome says `first_pages_missing`

`python -m app.cli.load --read-pages` SHALL read the first pages of each live version that no model
read, or that another version of the prompt read. It takes the stored result of the parser and
writes the row, and in each passage the shared fields, the companies and the header. A passage
whose header changed is embedded again. It calls no parser, and it writes no description and no
summary. The version and the loader version stay the same, so the next load run finds the report
`unchanged`. A report with no stored result of the parser, or with no reply of the model, stays as
it is and is counted as failed.

#### Scenario: The fields are added after the load

- **WHEN** a live report has no `first_pages`, and an engineer runs `--read-pages`
- **THEN** its row and its passages are as a new load writes them, under the same version
- **AND** a second run has nothing to do

### Requirement: Passages follow the structure of the report

The loader SHALL split by section, then by paragraph groups, into passages of 400 to 800 tokens
with a cap of 1,024. A section at the first level that is under 400 tokens is one passage: it is
not merged with another first-level section. An overlap of 12% applies only where a section is
cut. Tokens are counted with `Models.count_tokens`.

Prose sections below one first-level heading that are each under 400 tokens SHALL be joined, in
reading order, until a passage has 400 tokens or more. A rest under 400 tokens goes on the passage
before it when the two have 800 tokens or less. Only sections with the same `view` are joined:
a join of the words of management with those of the firm would mark both as `mixed`. In the
`answer_text` of a joined passage each part stands under its heading, and under each wider heading
that starts between the part before it and this part. Its section path is the part of the path that all parts share, and then
the headings of the parts, joined by ` / `. A table or a chart between two such sections ends no
run, and stays a passage of its own.

On the first 275 real reports, sections under headings at every level gave prose passages of 140
tokens at the median, and 4 in 10 had under 100 tokens. With the join the median is about 430.

#### Scenario: Small sections below one heading

- **WHEN** a first-level section "Outlook" holds the sections "Grain" and "Coal" of one sentence
  each, and the next first-level section "Risks" holds one sentence
- **THEN** the loader writes two prose passages
- **AND** the first has the section path `Outlook`, `Grain / Coal`, and its `answer_text` is the
  heading "Grain", its sentence, the heading "Coal" and its sentence, each on a line
- **AND** the second is the section "Risks" alone

#### Scenario: Small sections on several companies

- **WHEN** small sections "Risks" stand under the headings "Sample Rail" and "Sample Pipelines" of
  one first-level section, with no text between the name and the heading "Risks"
- **THEN** the `answer_text` of the joined passage holds "Sample Pipelines" over the second "Risks",
  so that a reader of the passage does not take these risks for those of the first company

#### Scenario: A change of speaker

- **WHEN** of three small sections of one heading the second states what management said
- **THEN** the three are three passages, and the first and the third keep the view `firm`

#### Scenario: A section of the usual size among small ones

- **WHEN** a section of 400 tokens or more stands between two small sections of one heading
- **THEN** the three are three passages

#### Scenario: A table

- **WHEN** a report holds a table under the cap
- **THEN** the table is one passage of the type `table`
- **AND** its `answer_text` is the table as text: the title of the table first, when the report
  prints one, then one line per row, the cells joined by ` | `, the header rows first, each cell
  with the characters of the report
- **AND** its `text` is the description, the caption, the header cells and the row labels: the
  first cell of each row of the passage that holds a letter, each label once, joined by ` | `. A
  question that names a row then finds the table, although no search field holds the rows

#### Scenario: A table over the cap

- **WHEN** a table has more than 1,024 tokens
- **THEN** it is split into pieces of up to 1,024 tokens, and each piece repeats the title and
  the header rows

#### Scenario: A long table with no marked header

- **WHEN** the parser marks no header row in a table over the cap
- **THEN** the rows before the first row of values are its header, up to 5 of them, and each piece
  repeats them. Without them a later piece would hold values with no year and no unit
- **AND** a last row of these with a first cell alone, such as "Key drivers", is no header: it names
  the rows under it

#### Scenario: Two tables side by side

- **WHEN** a page holds two tables side by side with the same row labels, each under its own title
- **THEN** the loader writes two passages of the type `table`
- **AND** each holds its own title, and no line holds cells of both tables

#### Scenario: The header of a passage

- **WHEN** a passage is built
- **THEN** code puts a header before its search text: company, ticker, title, date, type, section
  path and page
- **AND** the embedded text is that header plus the search text

#### Scenario: Legal pages

- **WHEN** the report ends with legal pages
- **THEN** they are stored in the passage file as stored parts, and are not embedded or indexed
- **AND** the disclosure parts of [retrieval.md](../retrieval.md), section 1a.6, are passages of
  the type `disclosure`

### Requirement: The result of the parser is stored

The loader SHALL write the result of `Parser.parse` to `parsed/<file_hash>.json` of the area
`passages`, with the picture of a figure in base64. For a file whose result is stored, it SHALL
read that file and call no parser. A load after a change of the split or of the company list
then costs no parser call. A stored result is used whatever the version of the parser is: an
engineer removes the files under `parsed/` to read the reports with a new parser.

#### Scenario: A file is parsed once

- **WHEN** `loader_version` is raised and the loader runs on a folder that did not change
- **THEN** every report is loaded as a new version
- **AND** the fake parser records no call of that run

### Requirement: Each passage is tagged with its companies and its view

After the split, the loader SHALL set two fields of every passage by code. No model sets them.

`company_keys` holds the companies of the report, from the publishing record, the first-page box
or the first pages, and every company that `find_companies` finds with a strong match in the `title` and the
`answer_text` of the passage, in its section headings and, for a table or a chart, in its title,
its caption, its cells and its description. The catalogue row holds the companies of the report in
`company_keys`. Its `named_company_keys` holds every company that `find_companies` finds in any
parsed text of the report: headings, paragraphs, tables, captions, page headers and footers, and
the parts that are stored and not indexed. A report that names a restricted company anywhere is
a restricted report.

A change of the company list makes the next run load every report again, with its model calls. `python -m app.cli.load --tag-again` SHALL do the part of that work that the change needs:
for every live version of the current loader setting, it finds the companies again in the title,
the section headings, the texts and the stored parts of the passage file, and writes the index, the
passage file and the catalogue row, with the new `loader_version` and the run as the `load_job_id`.
It calls no parser and no model. It adds the tags that are missing. It takes a tag away only when no
text of the report names the company now, and it reads the stored result of the parser for that,
which also holds the page headers and footers. A report with no such result keeps every tag. The
version stays the same.

`shortcut: page headers and footers are in no passage file, so the tool misses a company that enters
the list and that only they name. Load such a report again with --force.` Until that run, the screen by ticker of
[11-lookups.md](11-lookups.md) covers the company of a report, and the screen of an answer reads the
words of each passage. A report that only names a company in its text can still be opened until then.

#### Scenario: A name enters the company list after the load

- **WHEN** a company gets an alias that a stored passage holds, and an engineer runs `--tag-again`
- **THEN** the passage, the index and the catalogue row hold the key of the company
- **AND** no parser and no model is called, and the next load run finds the report `unchanged`

#### Scenario: A tag that nothing in the report supports

- **WHEN** a report has the key of a company from an earlier matching rule, no text of the report
  names that company now, and an engineer runs `--tag-again`
- **THEN** the passages, the index and the catalogue row lose the key and its ticker
- **AND** a report that names the company only in a page footer keeps the key

`view` follows from the sentences of the `answer_text` and the two term lists of
[contracts.md](../contracts.md), section 7. A table and a chart take the rule on their caption
and header cells.

| View | Rule |
|---|---|
| `management` | Every sentence holds a term of `MANAGEMENT_TERMS`, and none holds a term of `THIRD_PARTY_TERMS` |
| `third_party` | Every sentence holds a term of `THIRD_PARTY_TERMS`, and none holds a term of `MANAGEMENT_TERMS` |
| `firm` | No sentence holds a term of either list |
| `mixed` | Every other case |

#### Scenario: A passage names a second company

- **WHEN** a passage of a report on Sample Rail Co. names Sample Pipelines Co.
- **THEN** its `company_keys` hold both company keys
- **AND** while Sample Pipelines Co. is restricted, no query returns the passage

#### Scenario: The words of management

- **WHEN** every sentence of a passage holds "management" or "the CFO"
- **THEN** its view is `management`

#### Scenario: The analyst comments on guidance

- **WHEN** a passage holds one sentence on the guidance of the company and two sentences with no
  term of either list
- **THEN** its view is `mixed`

### Requirement: A review item is one file

The loader and the answer checks SHALL write each review item to
`facts/review/<review_id>.json` with `overwrite=False`. The identifier is `rv_` and 32 random
hexadecimal characters. No code changes or deletes an item.

#### Scenario: Two writers at the same time

- **WHEN** a load run and the application each open a review item in the same second
- **THEN** both items exist, each in its own file

### Requirement: A review item is closed with a tool

`python -m app.cli.review list` SHALL print the open items, oldest first: the identifier, the
kind, the `document_id` and `opened_at`. The option `--kind` keeps one kind.
`python -m app.cli.review close <review_id> --by <name> --note <text>` SHALL write
`facts/review/closed/<review_id>.json` once, with `overwrite=False`: a `review_closure` with the
identifier, `closed_at`, `closed_by` and the note. An item is open while it has no closing file.
The tool changes no item file. The note has at most 500 characters and holds no rating, target
or opinion on a restricted company.

No item closes by itself: an engineer closes it when the cause is dealt with. The loader SHALL
print the number of open items at the end of each run.

`shortcut: the name after --by is typed and not verified; it ends with the admin application.`

#### Scenario: An item is closed

- **WHEN** an engineer runs `close` for an open item with a name and a note
- **THEN** the closing file exists and is valid against `review_closure`
- **AND** `list` no longer prints the item, and the item file is unchanged

#### Scenario: An item is closed twice

- **WHEN** `close` is run for an item that has a closing file
- **THEN** the tool writes nothing and exits with an error

#### Scenario: An unknown identifier

- **WHEN** `close` names an identifier that has no item file
- **THEN** the tool writes nothing and exits with an error

### Requirement: Model-written text is checked before it is stored

A chart description SHALL have at most 150 tokens, and a chart passage SHALL have
`number_source` false. A generated summary SHALL have at most 500 tokens, SHALL be written only
where the analyst wrote none, and SHALL pass the number check and the support check of
[06-answering.md](06-answering.md) against the passages that it was written from. The number check
reads one sentence at a time. When a sentence fails, the model writes the summary a second time and
is told which numbers and periods the report does not hold. A sentence that still fails is left out,
and a summary that loses more than a third of its sentences is rejected. The support
check is one call for the whole summary: a call for each sentence would send the text of the
report to the model once for each of them.

#### Scenario: A summary writes an amount in another form

- **WHEN** a generated summary states `$1.6 million`, and the report writes `$1.6M`
- **THEN** the number check passes

#### Scenario: One sentence of a summary fails

- **WHEN** one of four sentences of the second summary states a number that the report does not hold
- **THEN** the summary is stored without that sentence

#### Scenario: A summary fails a check

- **WHEN** more than a third of the sentences of the second summary state a number that the report
  does not hold, or the summary fails the support check
- **THEN** no summary passage is stored, and `summary_passage_id` is null
- **AND** a review item of the kind `summary_rejected` is opened
- **AND** the report is loaded

`python -m app.cli.load --add-summaries` SHALL write the summary of each live version that has none,
from its passage file. It adds one passage to the index and to the passage file, sets
`summary_passage_id`, and takes the run as the `load_job_id`. The version and every other passage
stay the same, and no parser is called. It closes the open `summary_rejected` items of a report that
gets its summary.

#### Scenario: A missing summary is added after the load

- **WHEN** a live report has no summary, and an engineer runs `--add-summaries`
- **THEN** the report has a checked summary under the same version
- **AND** the next load run finds the report `unchanged`

#### Scenario: The models are unavailable

- **WHEN** the describer is unavailable
- **THEN** a table keeps its caption, header cells and row labels as search text
- **AND** the report is loaded, and the load job notes the missing descriptions

### Requirement: The catalogue and the passage file are the record of a load

The loader SHALL write one passage file per document version, with every passage and its vector,
and one catalogue row per version. The index can be built again from the passage files alone.

The catalogue row holds three fields that no passage holds: `report_reason`, why the report was
published, `industry` and `first_pages`. Only the publishing record states an industry. The index and
the retrieval do not change with them, and a report that is loaded already needs no new load: when
only the reason or the industry changes in its publishing record, the next load run writes them into
the catalogue row, and the outcome is `unchanged`. A record with no reason leaves the one that the
first pages gave.


#### Scenario: A reason and an industry in the publishing record

- **WHEN** the publishing record of a report states a reason and an industry
- **THEN** the catalogue row holds both, and no passage of the report holds either
- **AND** the row of a report with no publishing record holds no industry, and the reason that the
  first pages give

#### Scenario: An industry is added to a live report

- **WHEN** the publishing record of a live report gets an industry, and nothing else changes
- **THEN** the outcome of the next load run is `unchanged`, and the catalogue row holds the industry
- **AND** the version, the passages and the vectors stay as they were

#### Scenario: A load run after the first pages gave the type

- **WHEN** the publishing record states no reason, the first pages gave one, and the loader runs again
- **THEN** the outcome is `unchanged`, and the catalogue row keeps that reason

#### Scenario: The index is rebuilt

- **WHEN** an engineer runs `python -m app.cli.load --rebuild-index`
- **THEN** every passage of every live version is upserted from its passage file
- **AND** the fake models record no call

#### Scenario: A report is withdrawn

- **WHEN** the publishing record of a live report gets `withdrawn: true`
- **THEN** the policy snapshot stops every answer from citing it within 60 seconds
- **AND** the next load run deletes its passages from the index, sets its status to
  `withdrawn` and lists it in the load job with the outcome `withdrawn`

### Requirement: The live reports can be audited

`python -m app.cli.audit` SHALL compare the live reports with the index, with the stored results of
the parser and with the PDFs. It changes no report and no passage, and calls no model but the
embedding of the sampled passages. It is run by hand after a load and after a change of the split.

| Check | Finds |
|---|---|
| `count` | A live report whose passages in the index are not as many as in its passage file, and passages in the index of no live report |
| `vector` | A stored vector that has not 1,024 numbers, or not the length 1 (±0.01) |
| `lookup` | A sampled passage (50, or `--sample`) that is not the nearest one of its report to a new vector of its own text |
| `old_split` | A report whose passages are not those that the splitter gives today |
| `lost_text` | A sentence or a table row of the parser result that is in no passage and in no stored part |
| `lost_heading` | A passage that holds text without the headings over it, or a table row without the header rows |
| `no_picture` | A report with a chart that has a caption and no picture in the parser result |
| `lost_page` | A PDF page of 20 words or more, with more than 30% of its words in no element of the page or of the two pages before it |

The tool SHALL print counts only. `--out` writes one line for each finding, with the report, the page
and the text, to a file outside the repository. The exit code is 0 when no check found a fault, and
1 when one did or the tool stopped. A file or a page that cannot be read is counted as not checked.

#### Scenario: A passage is missing in the index

- **WHEN** the index holds one passage less than the passage file of a live report
- **THEN** the check `count` names the report, and the exit code is 1

#### Scenario: A heading is missing in a passage

- **WHEN** a passage holds the text below "Risks", and not the name of the company over "Risks"
- **THEN** the check `lost_heading` names the passage and the missing heading

#### Scenario: A load is open

- **WHEN** a load run is open
- **THEN** the tool stops and checks nothing

### Requirement: A load job is written once

Each run SHALL write `records/loads/<load_job_id>.json` with one outcome per input file and the
counts per outcome, with `overwrite=False`, at the end of the run. The loader SHALL print the
counts and no title, company or file content. The exit code is 0 when no file failed, 1 when a
file failed, and 3 when another run was open.

#### Scenario: The job file

- **WHEN** a run ends
- **THEN** the job file is valid against `load_job`
- **AND** the number of outcomes equals the number of PDFs found in step 1
