# Specification 18: results releases of companies

A company that is listed in the United States files the press release on its quarter with the SEC, on
the day it is out. A tool reads these releases for our companies, and the results screens of
[17-results.md](17-results.md) show them next to the reports. Formats:
[loading.schema.json](../../contracts/schemas/loading.schema.json), `release` and `fetch_job`.
Decision: [contracts.md](../contracts.md), D-21. Sessions: S3 (reading), S4 (lookups), S8 (screens).

A company that files only in Canada has no release here. The service of the SEC is free, needs no
key, and its filings are public.

## Requirements

### Requirement: Only our companies are read, from a list that a person checked

`python -m app.adapters.sec.fetch --match <file>` SHALL write a list of our companies, each with the
company of the SEC that it seems to be: by the whole name, or by the ticker and the first word of
the name. Our companies are the company list and each company outside it that a live report is on.
An engineer checks each line and deletes the wrong ones, because two companies can have one name.

A restricted company SHALL be in no list, and the tool SHALL send no request for it, also when it was
restricted after the list was written.

#### Scenario: Two companies with nearly one name

- **WHEN** the SEC has a company with the ticker of one of ours and another name
- **THEN** the list does not match the two

#### Scenario: A restricted company is not asked for

- **WHEN** the checked list holds a company that is restricted now
- **THEN** the tool sends no request for it

### Requirement: The tool reads the new releases and is polite to the SEC

`--companies <file>` SHALL read, for each company of the list, its filings since a day: 100 days ago
when `--since` names none. A filing counts when it is an 8-K with the item 2.02, 7.01 or 8.01, or a
6-K. Its release is the first press exhibit (`EX-99`) that opens as a report on a quarter. The
financial statements, the discussion of the management and the tables of figures are no release, and
neither is the short notice of the day on which results will come.

Each release is read once with one version of the prompt. `--dry-run` counts the releases and calls
no model. The tool SHALL send only `GET` requests, to the two hosts of the SEC, about 5 a second, with
the contact of the environment value `SEC_CONTACT`, which the SEC asks for. The contact is never in
the repository, in a job file or in the log. The run follows the rule of one run at a time of
[04-loading.md](04-loading.md) and writes one fetch job. A release that failed is read by the next run.

#### Scenario: A run reads each release once

- **WHEN** an engineer runs the tool two times
- **THEN** the first run stores each release, and the second one calls no model

#### Scenario: A filing with the statements of the company

- **WHEN** a 6-K holds the financial statements and no release
- **THEN** nothing is stored for it, and no model is called

#### Scenario: The SEC cannot be read

- **WHEN** the SEC refuses the requests
- **THEN** the tool ends with the exit code 2, and the releases that it stored before stay

### Requirement: A release passes the checks of a report, and more

The checks of [17-results.md](17-results.md) hold for a release. The tool reads the page as text and
tables: the cells `$`, `1,204` and `)` are one figure, and each column gets the whole of its heading.
Code SHALL then hold these rules, because tests on 24 releases showed the faults that they stop:

| Rule | The fault that it stops |
|---|---|
| A release gives no estimate of ours, no consensus and no change of an estimate | Guidance of the company was shown as our estimate |
| Earlier quarters come only from columns that name them | The figure of nine months stood for the second quarter |
| Each reason is the view of the company | A reason was marked as the view of the authors |
| A figure can stand on another page than the model names | A right figure was lost |
| An amount in millions can stand on the page in thousands or in billions. The figure is then kept as printed | The same |
| Guidance can stand under a heading, or in a column, that names it. A column of another year does not count | The guidance of half of the companies was lost |
| The EPS of the quarter is the adjusted one, unless only another one has a value of the year before | One release gave three |
| A figure that stands only in a column, or in a sentence, of six, nine or twelve months is dropped | The cash flow of nine months stood for the quarter |
| Revenue is dropped when the release prints the figure as a profit, and nowhere as revenue or sales | The adjusted earnings stood as revenue |
| A segment counts only in a row, a paragraph or a table with its name, not under the name of a column | Each mine had the revenue of its neighbour |
| "Raised", "lowered" and "held" need the range before, or a line on guidance that says so | Guidance that a company had updated was marked as held |
| "New" is dropped when the line says "now expects" or "updated" | The same |
| A growth against the quarter before is dropped | It stood beside the year before |
| A conference call is nothing to watch | It filled the list |

`shortcut: the check proves that a figure is on the page, not that it is the figure that the model
calls it. Compare a sample of releases with their pages after each change of the prompt or model.`

#### Scenario: A figure in thousands

- **WHEN** the model gives revenue of 912.4 in $M, and the page prints `912,350` in thousands
- **THEN** the row holds 912,350 in thousands

#### Scenario: Guidance under a heading

- **WHEN** a range stands in a list under the heading "Full-Year 2025 Outlook"
- **THEN** it is kept, and a range under the next heading is not

#### Scenario: A figure of nine months

- **WHEN** the page prints a figure only under "Nine Months Ended", or only as "in the first nine months"
- **THEN** the row does not hold it as a figure of the quarter

#### Scenario: The segments of a release

- **WHEN** a segment is named only over a column
- **THEN** it is dropped, and the segments that name their row are kept

#### Scenario: A change of guidance that the release does not state

- **WHEN** the model marks guidance as held, and no line on guidance says so
- **THEN** the range is kept with no mark

#### Scenario: A growth against the quarter before

- **WHEN** the release compares a figure with the quarter before only
- **THEN** the figure is kept without the growth

#### Scenario: Guidance of two years in one table

- **WHEN** a table has a column "2024 Guidance" and a column "2025 Guidance"
- **THEN** a range for 2025 is kept only from the column of 2025

#### Scenario: A release states no estimate of ours

- **WHEN** the model gives an estimate or a consensus for a release
- **THEN** the row holds neither

### Requirement: A release is marked, and a report comes first

A release SHALL be on the results screens only. It is no report: no answer, no search and no list of
reports uses it, and it has no rating and no price target.

On the season screen, a company with a report on the quarter has the row of the report. A company with
a release only has the row of the release, with the words "Company release". The screen of a report
links to the release on the same quarter. The screen of a release says that the figures come from the
company, links to the filing at the SEC, and has no question box.

A release passes the screens of a report: it is shown to a role that reads equity research, and not
when its company, or a company that its text names, is restricted.

#### Scenario: A company with a release and no report

- **WHEN** a company has a release on the quarter and no report
- **THEN** its row shows the figures and the words "Company release", with no price target

#### Scenario: A company with a release and a report

- **WHEN** a company has both on one quarter
- **THEN** the row is that of the report, and the screen of the report links to the release

#### Scenario: A release of a company that is restricted now

- **WHEN** a company enters the restricted list after its release was read
- **THEN** no reply holds its name, and `getResults` replies 403
