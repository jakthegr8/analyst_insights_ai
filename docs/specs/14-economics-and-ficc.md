# Specification 14: economics and FICC research

How reports on economics and on fixed income, currencies and commodities (FICC) are loaded, found
and answered. Formats: [input.schema.json](../../contracts/schemas/input.schema.json),
`research_area` and `publishing_record`;
[loading.schema.json](../../contracts/schemas/loading.schema.json), `passage` and
`catalog_document`. Sessions: S3 (load), S4 (lookups), S5 (answers), S6 (starters), S8 (search
screen). Decision: [contracts.md](../contracts.md), D-20.

These reports use the same loader, index, answer paths, sentence checks and screens as an equity
report. This file gives only what differs.

| Item | Equity report | Economics or FICC report |
|---|---|---|
| First-page box | Read into typed fields | None is read |
| Company | The company of the report | None, or the issuer that the publishing record names |
| Rating, price target, upside, coverage list, estimates list, model scores list | Yes | No. A view is given as the report states it, with its citation |
| Tables | Mostly one header row, with the unit in the column header | Forecast tables with many columns, two or three header rows, and the unit in the row label or in the title. The rules are the same for every report: [04-loading.md](04-loading.md) for the passage, [06-answering.md](06-answering.md) for the number check |
| Who may read it | The roles with `equity` | The roles with `economics` or `ficc`: [13-users-and-entitlements.md](13-users-and-entitlements.md) |

## Requirements

### Requirement: Every report has one research area

The catalogue row and every passage of a report SHALL hold its `research_area`: `equity`,
`economics` or `ficc`. The loader SHALL take it from the publishing record. For a report with no
publishing record it SHALL set `equity` when the first-page box gives a ticker. Otherwise it
SHALL store null and open a review item of the kind `research_area_missing`. No code and no model
guesses the area from the words of a report.

#### Scenario: A report with a publishing record

- **WHEN** the publishing record of a report has the research area `ficc`
- **THEN** the catalogue row and every passage of the report hold `ficc`

#### Scenario: A PDF only, with a ticker

- **WHEN** a report has no publishing record, and its first-page box gives a ticker
- **THEN** its research area is `equity`

#### Scenario: A PDF only, with no ticker

- **WHEN** a report has no publishing record and no ticker in a first-page box
- **THEN** the report is loaded with a null research area, and the review item is opened
- **AND** no user can read the report

#### Scenario: The missing area is added

- **WHEN** an engineer adds a publishing record with the research area for that report, and the
  loader runs
- **THEN** the outcome is `new_version`, and the roles with that area can read the report

### Requirement: An economics or FICC report is loaded without a first-page box

For the research areas `economics` and `ficc` the loader SHALL read no first-page box, write no
row of `facts/report_box.jsonl` and open no review item for a missing box. The `ticker` and the
`sector` of the publishing record may be null. Every other step of
[04-loading.md](04-loading.md) is the same, also the companies of each passage.

#### Scenario: An economics report

- **WHEN** the loader loads an economics report with no ticker and no sector
- **THEN** its outcome is `loaded`, and its `company_keys` are empty
- **AND** the report boxes hold no row for it, and no review item is opened

#### Scenario: A FICC report that names a restricted company

- **WHEN** a passage of a FICC report names a company that is restricted
- **THEN** no query returns the passage, and the report is not listed and not opened, as for an
  equity report

### Requirement: A question on economics or FICC needs no company

A question on an economy, an interest rate, a currency, a commodity or a credit market SHALL run
on the paths for reports, with no company. The router prompt SHALL say that the type
`coverage_fact` is only for companies. A forecast, a target for a yield or a price level, and a
trade recommendation SHALL be answered as the words of a report, with the report date and a
citation. None of them SHALL become a fact of the type `rating` or `price_target`.

#### Scenario: A rate forecast

- **WHEN** a user asks what the firm expects for the 10-year yield, and a FICC report states it
- **THEN** the answer gives the forecast with the date of the report and a page citation
- **AND** the turn does not ask for a company, and `turn.facts` holds no `rating` and no
  `price_target`

#### Scenario: A recommendation with a rating word

- **WHEN** a FICC report recommends to buy 10-year bonds, and a sentence of the answer cites it
- **THEN** the sentence passes check 7, because the cited passage holds the same wording
- **AND** check 3 compares nothing, because the coverage list has no row for a bond

#### Scenario: A question over two research areas

- **WHEN** a user asks what the rate forecast means for a railway company, and the evidence is in
  a FICC report and in an equity report
- **THEN** the answer cites both reports, when the user may read both

### Requirement: Reports can be filtered by research area

`listReports` SHALL take the filter `research_area`. `getReportFacets` SHALL return the research
areas of the reports that `listReports` can list. The search screen SHALL offer them as the
filter "Research area", with the names "Equity", "Economics" and "FICC".

#### Scenario: Only FICC reports

- **WHEN** a user who may read every area sets the filter to "FICC"
- **THEN** the table shows FICC reports only, and the column for the company is empty for a
  report with no company

#### Scenario: A user with one research area

- **WHEN** the role of the user has the research area `equity` only
- **THEN** the filter offers "Equity" only

### Requirement: A report with no company gets starters with no company

On the report screen of a report with no company, `GET /api/starters` SHALL use only the
templates of that screen that need no company.

#### Scenario: An economics report is open

- **WHEN** the screen is `report` and the report has no company
- **THEN** no starter holds an empty place for a company name
- **AND** the list is empty when every template of the screen needs a company
