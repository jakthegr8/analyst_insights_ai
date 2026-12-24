# Specification 11: lookups

The routes that read a table and run no model: the report search by attributes, one report and
its file, the coverage list, "my names" and the company type-ahead. API:
[openapi.yaml](../../contracts/openapi.yaml), tags `reports`, `coverage` and `companies`.
Session: S4. Decision: [contracts.md](../contracts.md), D-08.

A lookup writes no turn record. It passes the same two screens as an answer: restricted and
status.

## Requirements

### Requirement: A lookup shows only what an answer could show

Every lookup SHALL take the current snapshot and SHALL know only live document versions of
reports that the user may read ([13-users-and-entitlements.md](13-users-and-entitlements.md)). A
report is restricted when the `named_company_keys` of its catalogue row hold a restricted
company, or when one of its `tickers` is the ticker of a restricted company: the second rule
covers a company that entered the company list after the report was loaded. Two companies that
share a ticker on two exchanges are closed together. The table gives what each lookup does with
a restricted company.

| Lookup | A restricted company |
|---|---|
| `listReports`, `getReportFacets` | Its reports are not listed and not counted. A value that only its reports have is not offered |
| `getReport`, `getReportFile` | 403 `restricted`, with no title and no byte of the file |
| `getCoverage` | One row with the name, the ticker, the sector and `restricted` true. Every other field is null |
| `getMyList`, `searchCompanies` | Listed like any other company, with no mark |
| `report_count` of the session | Its reports are not counted |

#### Scenario: A sector note that names a restricted company

- **WHEN** one passage of a sector note names a company that is restricted
- **THEN** `listReports` does not list the note, and `getReportFile` replies 403 for it
- **AND** a passage of the note that does not name the company can still be a source of an answer
- **AND** that source has `can_open` false, and the screen shows "This report is not available."
  in place of the link to the report

#### Scenario: A restriction ends

- **WHEN** the clock passes the `effective_to` of the only row of a company
- **THEN** the next `listReports` lists its reports, with no file change and no restart

#### Scenario: The snapshot is stale

- **WHEN** `current_snapshot()` raises `SnapshotStale`
- **THEN** every lookup replies with the code `service_problem`, as
  [03-accounts-and-sessions.md](03-accounts-and-sessions.md) gives it for a fault, and no data

### Requirement: The report list is filtered, sorted and paged by code

`listReports` SHALL return the live reports that pass every filter that the request holds.

| Filter | Passes when |
|---|---|
| `company` | The company key is in the `company_keys` of the report |
| `research_area` | The value equals that of the report |
| `doc_kind`, `report_reason`, `sector`, `region` | The value equals that of the report, with letter case ignored |
| `industry` | The value equals the industry of the report, with letter case ignored |
| `analyst` | The analyst key is in the `author_ids` of the report |
| `name` | The words are in the title or in the `document_id`, which is the file name with no ending |
| `published_from` | `published_at` is at or after 00:00:00 UTC of that date |
| `published_to` | `published_at` is before 00:00:00 UTC of the day after that date |

A day is a UTC day in every filter, and the screens show dates in UTC as well
([09-web-ui.md](09-web-ui.md)).

The industry of a report is the `industry` of its catalogue row. A row with none takes the
industry that the coverage list gives for the first company of the report. So a report that was
loaded with no publishing record, or before the field existed, has an industry with no new load.
A report with no company and no stated industry has none. The reason of a report comes from the
publishing record only: `report_reason` is null without one.

`name` is compared with letter case ignored, with the ending `.pdf` dropped, and with an
underscore, a hyphen and a run of spaces each read as one space. `Q3_Results.pdf` finds the
title "Q3 results". A `name` of more than 100 characters is an invalid request.

A filter that the request does not hold costs no work for a report: the list is read several
times in one turn, mostly with one filter or none.

The order is `published_at`, newest first, then `document_id` from A to Z. `page` counts from 1.
`page_size` is 25 when the request has none, and 100 at most. `total` is the count of all
reports that pass.

#### Scenario: Two filters

- **WHEN** the request has a company and a report type
- **THEN** only reports that pass both are listed

#### Scenario: A reason and an industry

- **WHEN** the request has `report_reason` or `industry`
- **THEN** only the reports with that reason, or of that industry, are listed
- **AND** each item gives its `report_reason` and its `industry`

#### Scenario: An industry from the coverage list

- **WHEN** the catalogue row of a report has no `industry`
- **THEN** the report has the industry of the coverage list for its first company
- **AND** a row that states an industry keeps the stated one

#### Scenario: A part of the title or of the file name

- **WHEN** the request has `name` with words of a title, or with a file name such as
  `rpt000125.PDF`
- **THEN** the reports that hold the words in the title or in the `document_id` are listed
- **AND** a `name` of signs and spaces only is no filter

#### Scenario: A value that no report has

- **WHEN** a filter holds a value that no report has
- **THEN** the reply is 200 with `total` 0 and no item

#### Scenario: A page after the last

- **WHEN** `page` is higher than the last page
- **THEN** the reply is 200 with the true `total` and no item

#### Scenario: An invalid request

- **WHEN** `page_size` is 101, or a date is not a date
- **THEN** the reply is 422 `invalid_request`

### Requirement: The filter values come from the reports that can be listed

`getReportFacets` SHALL return the research areas, report types, report reasons, sectors,
industries, regions and analysts of the reports that `listReports` can list, each once, from A
to Z. A store in which no report has a reason gives an empty list of reasons. An analyst is given with the key
and the display name, in the order of the display names.

#### Scenario: A sector with restricted reports only

- **WHEN** every report of a sector is restricted
- **THEN** the sector is not in the reply

### Requirement: One report is read from the catalogue, its box and its stored summary

`getReport` SHALL reply 404 `not_found` for a report that is unknown, withdrawn, not live or not
one that the user may read, and 403 `restricted` for a restricted one. Otherwise it SHALL return
the fields of the catalogue row and these three parts.

| Part | Rule |
|---|---|
| `key_facts` | The typed values of the report box of the live version, in the order rating, price target, previous price target, price, horizon, each with the page of the box. A field that the box does not have is left out. Code writes each `value`: the rating as its name in the rating scale, money with its currency. The previous price target is the price target of the report box before this one on the same company. A report box is a fact on its own company: the box of a report that names another, restricted company stays in the history and in the previous values, and only the box of a restricted company is left out |
| `summary` | The passage that `summary_passage_id` names: its `answer_text` and its pages, which are null for a generated summary. The source is `analyst` when `has_analyst_summary` is true, else `generated`. Null without a stored summary. `has_summary` is true when `summary` is not null |
| `newer_report` | The newest report that `listReports` can list, on the first company of this report, with a later `published_at`. Null when there is none |
| `mentioned_companies` | The companies of `named_company_keys` that are not in `company_keys`: the other companies that the report names. A report that names a restricted company is a restricted report, so this list never holds one |

The reply gives `report_reason` and `industry` by the rules of `listReports`.

`getReport` SHALL keep a summary that it has read in the memory of the process, so the passage
file of a report version is read once and not at every request. The key of a kept summary is the
`document_id`, the `version`, the `summary_passage_id` and the `load_job_id` of the catalogue
row. The loader writes a passage file again only under a new version or in a new run, so a
report that is loaded again is read again. The rules for 404 and 403 SHALL be applied at every
request, before a kept summary is used. At most 256 summaries are kept, and the oldest goes
first. A summary that could not be read, because the file is missing or does not hold the
passage, is not kept. Nothing else of a report is kept, and no text that a model wrote for a
turn: this is not the answer cache that NFR-042 forbids.

`shortcut: a passage file that is changed by hand in the store, and not by the loader, is not
noticed: the kept summary is given until the application starts again or the report is loaded
again. Each process keeps its own summaries.`

#### Scenario: A report with a generated summary

- **WHEN** the catalogue row has a `summary_passage_id` and `has_analyst_summary` is false
- **THEN** `summary.source` is `generated`, and the fake models record no call

#### Scenario: A report that is opened a second time

- **WHEN** `getReport` is called twice for the same live version of a report
- **THEN** the second call reads no passage file, and gives the same reply

#### Scenario: A report that was loaded again

- **WHEN** the catalogue row of a report gets a new `load_job_id`, or a new `version`
- **THEN** `getReport` reads the passage file again and gives the summary that it holds now

#### Scenario: A kept summary of a report that the user may no longer read

- **WHEN** the summary of a report is kept, and then a company that the report names becomes
  restricted
- **THEN** `getReport` replies 403 `restricted`, with no text of the summary
- **AND** a user whose role may not read the report gets 404 `not_found`

#### Scenario: A report that names other companies

- **WHEN** a report on one company names a second company in its text
- **THEN** `mentioned_companies` holds the second company, and not the first

#### Scenario: A row that was written before the two fields existed

- **WHEN** a catalogue row has no `report_reason` and no `industry`
- **THEN** `getReport` and `listReports` answer as before, with `report_reason` null

#### Scenario: A report with no first-page box

- **WHEN** the report has no row in the report boxes
- **THEN** `key_facts` is an empty list

#### Scenario: A withdrawn report

- **WHEN** the publishing record of a live report gets `withdrawn: true`
- **THEN** within 60 seconds `getReport` and `getReportFile` reply 404 for it

### Requirement: The report file is served for the viewer only

`getReportFile` SHALL send the bytes of `raw/reports/<document_id>.pdf` with
`Content-Type: application/pdf`, `Content-Disposition: inline`,
`X-Content-Type-Options: nosniff` and `Cache-Control: no-store`. The rules for 404 and 403 are
those of `getReport`, and they are applied before a byte is read.

`shortcut: the route sends the file that is in raw at that moment. Between a replaced file and
its load, the viewer can show pages that the passages do not match. Run the loader directly
after a file is replaced.`

#### Scenario: A path in the identifier

- **WHEN** the `document_id` of the request does not match its pattern
- **THEN** the reply is 404, and no file is read

### Requirement: The coverage list never shows a restricted value

`getCoverage` SHALL return the rows of the coverage list that pass the filters, in the order of
the company names from A to Z, then of the tickers. A user whose role may not read equity research
gets no row: [13-users-and-entitlements.md](13-users-and-entitlements.md).

| Field | Rule |
|---|---|
| Filter `sector`, `rating`, `analyst` | The row has that sector, that rating code, that analyst key |
| Filter `mine` | For an account linked to an analyst: the rows of that analyst. Otherwise: the rows whose company is on the list that the user keeps |
| A restricted row | Returned only when the request has no `rating` and no `analyst` filter, and `mine` is false or the account has no linked analyst. Otherwise a filter would give away its rating or its analyst |
| `previous_price_target` | The price target of the newest report box on the company that differs from the current target. Null without one |
| `last_report_at`, `last_report_id` | The newest report on the company that `listReports` can list |
| `rating_mix` | The count per rating of the returned rows that are not restricted, in the order of the rating scale |
| `restricted_count` | The count of the returned rows that are restricted |
| `as_of` | The newest `as_of` of the coverage list file |
| `facets` | The sectors, ratings and analysts of all rows of the list that are not restricted |

#### Scenario: A restricted row

- **WHEN** a company of the list is restricted and the request has no filter
- **THEN** its row has the name, the ticker, the sector, `restricted` true, and null in every
  other field
- **AND** `rating_mix` does not count it, and `restricted_count` does

#### Scenario: The rating filter

- **WHEN** the request has a `rating` filter, and a restricted company has that rating in the
  file
- **THEN** the reply holds no row of that company, and `restricted_count` is 0

### Requirement: "My names" follow the account

`getMyList` SHALL return, for an account linked to an analyst, the companies of that analyst in
the coverage list with `editable` false. For every other account it SHALL return the companies
of `facts/user_lists/<user_key>.json` with `editable` true, and an empty list when the file does
not exist.

`putMyList` SHALL store the list as given, with a company key that is given twice kept once.

#### Scenario: A linked account tries to change its list

- **WHEN** an account linked to an analyst calls `putMyList`
- **THEN** the reply is 403 `list_not_editable`, and nothing is written

#### Scenario: An unknown company

- **WHEN** the list holds a company key that the company list does not have
- **THEN** the reply is 422 `invalid_request`, and nothing is written

#### Scenario: Another user's list

- **WHEN** a user reads or writes "my names"
- **THEN** the path of the file comes from the `user_key` of the session, never from the request

### Requirement: The type-ahead is the same for every user

`searchCompanies` SHALL return up to 10 companies for a text of 2 to 60 characters, in three
groups: first those whose ticker starts with the text, then those whose name or an alias starts
with it, then those whose name holds it. Letter case does not count. Within a group the order is
the ticker from A to Z. A restricted company SHALL be listed like any other.

#### Scenario: A ticker prefix

- **WHEN** the text is `zzr`
- **THEN** the company with the ticker `ZZRH` is first and the company with the ticker `ZZRL` is
  second

#### Scenario: One character

- **WHEN** the text has 1 character
- **THEN** the reply is 422 `invalid_request`
- **AND** the screen calls the route only from 2 characters on

#### Scenario: A restricted company

- **WHEN** the text matches a restricted company
- **THEN** the company is in the list, with no mark that it is restricted
- **AND** a question about it is declined by the restricted check
