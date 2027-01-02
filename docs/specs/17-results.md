# Specification 17: quarterly results

The two screens for the season of quarterly results: every company of one quarter, and one report.
Formats: [loading.schema.json](../../contracts/schemas/loading.schema.json), `report_results`;
[openapi.yaml](../../contracts/openapi.yaml), `listResults` and `getResults`. Sessions: S3 (load),
S4 (lookups), S8 (screens).

Ratings, estimates and price targets come from the reports of the store only. For a quarter with no
report, the figures come from the results release that the company filed with the SEC
([18-releases.md](18-releases.md)). No market data is read. A value that the source does not state is
not on the screen.

## Requirements

### Requirement: The results are read once, by a run of its own

`python -m app.cli.load --read-results` SHALL read each live report on the results of a quarter
that has no row in `facts/results.jsonl`, or a row of another version of the prompt `results`. A
report is on the results of a quarter when its first pages say `Quarterly Results`; when no model
read them, when its publishing record has the reason `Earnings update`. With identifiers of
reports after the option, the run SHALL read those reports, also when they have a row.

The run takes the stored result of the parser, sends the text page by page to the summariser and
stores one row for each report. It changes no passage, no index entry and no catalogue row. A
report that gave no figure gets a row without measures, so it is not paid for again. A normal load
does not read the results.

`shortcut: a report over the limit of whole_report_max_tokens is read from its start only; read it
in parts when the figures of long reports are missed.`

#### Scenario: A run reads the quarterly reports once

- **WHEN** an engineer runs `--read-results` two times
- **THEN** the first run reads each quarterly report, and the second one calls no model

### Requirement: Code keeps only what the page prints

A model proposes the values. Code SHALL keep a value only when the page that the model names
prints that number. A negative value needs a minus sign, brackets, or a word such as "loss" or
"fell" on the page. The quarter SHALL be named in the text. A measure without its actual figure is
dropped, and without a measure the report has no results. A table that names its columns only `2QA`
is enough for the calendar quarter that ended in the four months before the report.

The model can take a value from the wrong column or row. So code SHALL read the year-ago value and
the earlier quarters itself from a table whose columns name the quarters, in the row that has the
actual figure and the most words of the measure. Without such a table, an estimate, a consensus
and a year-ago value SHALL stand in one row or paragraph with the actual figure. Revenue is an
amount and EPS a value per share: another unit makes the measure `other`. A percentage that a line
with the name of the measure prints as `4.3 times` or `4.3x` SHALL be a number in times, and so
SHALL a ratio of debt to EBITDA, unless such a line prints it with a percent sign. Only a cost, a loss, a debt
or a similar measure is better when it is lower. Guidance SHALL stand in
one paragraph with a word such as guidance, outlook, target or expectations: the forecast table of
the authors has none. One earlier figure against a new range is last year's figure, not a cut. A reason or a one-off item that
names one of the next two quarters is dropped.

A figure of a full year is no figure of the quarter. A row under a heading that names years and no
part of a year, and a row that starts with `FY`, SHALL count for no actual figure, estimate or
year-ago value. A forecast such as "we now expect EPS of $0.64" is no actual figure
either. A loss per share that is printed with no sign SHALL be kept as a negative value.

A sentence (a reason, a one-off item, a thing to watch) SHALL be kept only when its quote is on the
page word for word, when the page prints every number of the sentence, and when the support check
passes for the sentence against the quote.

`shortcut: the check proves that a figure is on the page, not that it is the figure that the model
calls it: consensus that the model gives as our estimate would pass. Compare a sample of reports with the PDF
after each change of the prompt or of the model.`

#### Scenario: A figure that its page prints

- **WHEN** the model gives an EPS of 0.64 on page 1, and page 1 prints `$0.64`
- **THEN** the row holds it

#### Scenario: A figure that its page does not print

- **WHEN** the model gives an estimate of 0.62, and the page prints no such number
- **THEN** the measure is kept with no estimate

#### Scenario: A value from the wrong column or row

- **WHEN** the model gives the EPS of the quarter before as the year-ago EPS, and the table names its
  quarters
- **THEN** the row holds the value from the column of the year-ago quarter

#### Scenario: A ratio in times

- **WHEN** the model gives a net debt-to-EBITDA ratio of 4.3 as a percentage, and the page says
  "4.3 times" or prints a bare 4.3 in the row of the ratio
- **THEN** the measure is 4.3 in times
- **AND** an operating margin that the page prints as 4.3% stays a percentage

#### Scenario: A quarter that the report does not name

- **WHEN** the model gives the third quarter, and the report names only the second
- **THEN** the report has no results

#### Scenario: A sentence with no passage behind it

- **WHEN** the quote of a reason is not on its page, or does not support the reason
- **THEN** the reason is dropped

### Requirement: Code calculates every difference

`listResults` and `getResults` SHALL run no model. Code calculates each difference from the stored
values:

| Values | Difference |
|---|---|
| Amounts, numbers, and an EPS against last year | Percent, one decimal. In the unit itself when a value is negative or the base is 0 |
| An EPS against an estimate or the consensus | Money |
| Percentages | Points |

For a measure where lower is better, a value above the estimate is a bad one.

#### Scenario: A company with a loss

- **WHEN** the EPS is -$0.02 after $0.03 a year before
- **THEN** the change is $0.05 and not a percentage

#### Scenario: The part of the growth

- **WHEN** the segments add up to a measure of the company within 1%, and it grew
- **THEN** each segment shows its part of the growth. In every other case none does

#### Scenario: The quarters of a chart

- **WHEN** the report prints three to five quarters of a measure with no gap
- **THEN** the measure has a chart of its actual figures. With fewer it has none

#### Scenario: A report that disagrees with itself

- **WHEN** the text states a change on the year that the two figures cannot give, also not by
  rounding
- **THEN** the screen says so and names both changes

#### Scenario: A report with no estimate

- **WHEN** a report gives no estimate of its own
- **THEN** the summary line compares with last year, and the screen says that there is no estimate

### Requirement: The results pass the screens of a report

A report that `listReports` does not list for the user SHALL give no results: a restricted company,
a report that names one, a version that is not live, and a research area or report type outside the
role. `getResults` replies 403 `restricted` and 404 `not_found` as `getReport` does. With `mine`
the reply names the restricted tickers of the user's list and nothing else of them.

#### Scenario: Results on a restricted company

- **WHEN** a company enters the restricted list after its results were read
- **THEN** no row and no text of the reply holds its name, and `getResults` replies 403

### Requirement: The season screen shows every company of a quarter

The screen `#/results` SHALL open on the quarter that most of the reports of the newest 90 days
are on. Its title is "Results" for every quarter. It shows the filters in one row, a headline, and
tabs with a count each: "All companies", "Read first", "Guidance raised", "Guidance lowered" and
"Shared reasons". A tab with nothing in it does not show, except the first one. The table has one row
for each company. "Read first" holds up to four things to read first, and how EPS moved. The other
filters stand in the list "Show". Fixed rules in code choose what to read first: guidance that was lowered, the largest EPS
miss, and a report that disagrees with itself. A lower range for a cost does not lower guidance, and
a higher one does not raise it. The tag "Figures disagree" in the table SHALL lead to the lines of
the detail screen that name the two figures.

A shared reason SHALL name its first five companies, and a button shows the rest. Where a source gives
no estimate, no guidance or no price target, the cell SHALL show a dash, which a screen reader reads as
"No estimate" or "None given".

The columns "Revenue against ours" and "EPS against ours" SHALL sort the table by the difference in
percent of the estimate: the largest first, then the smallest first, then the order of the names. A
company with no such percentage is last in both directions. A field finds a company by its name or
ticker; it changes the table only, not the counts. The quarter, the list of companies, the sector,
the filter, the open tab, the order, the words of that field and the page SHALL stand in the address.

The table SHALL show 25 companies a page, with the page buttons of the other lists under it. Another
filter, order or word starts at the first page. The counts, the order and the CSV file are of the
whole list, not of the page.

A button SHALL save the rows that are shown as a CSV file, which Excel opens. The name of the file
and the column "Quarter" name the quarter of the list that is loaded. While a list loads, and after
a load that failed, there is no button. A text that starts with `=`, `+`, `-` or `@` and is no
number gets an apostrophe before it, so Excel runs no formula.

#### Scenario: The companies of a quarter

- **WHEN** the user opens the screen
- **THEN** each company with a report on the quarter has one row, from its newest report on it, and
  a company with a release only has one row that says so

#### Scenario: A company of my names with no report

- **WHEN** the user chooses "My names", and one of them has no report and no
  release on the quarter
- **THEN** its row says "No report yet"

#### Scenario: A quarter that does not load

- **WHEN** the user chooses another quarter, and its list cannot be read
- **THEN** the screen says so, and offers no file of the quarter before

### Requirement: The results screen of one report opens the source of each value

The screen `#/results/<document_id>` SHALL show a section only when the report gives something for
it. Each value and each sentence has a numbered source. The number shows the passage and the page
in the panel at the right, and from there the report opens at that page. The panel stays in view
beside the figures. In a window with no room for that it stands under them: then the number leads to
the panel, with the focus, and "Back to the figures" leads back to the number. A value that is bad
for the company has an arrow and words, not the colour of a link.

The link "All companies" SHALL open the list with the choices that the user made there, also after
a visit to the report. The text says that AI read the report. Under it, the user can ask a question
on the report, as on the report screen.

#### Scenario: A source number is chosen

- **WHEN** the user chooses the number after a reason
- **THEN** the panel shows its passage, and the link opens the report at the page with the passage
  marked

#### Scenario: The way back to the list

- **WHEN** the user chose a sector and an order, opened a company, and chooses "All companies"
- **THEN** the list has that sector and that order

#### Scenario: A section with nothing in it

- **WHEN** a report gives no segments and no guidance
- **THEN** the screen has no such section
