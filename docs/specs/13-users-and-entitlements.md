# Specification 13: users and entitlements

Who uses the application, and which reports each user may read. Formats:
[input.schema.json](../../contracts/schemas/input.schema.json), `account`, `entitlement_row` and
`research_area`. Sign-in: [03-accounts-and-sessions.md](03-accounts-and-sessions.md). Sessions:
S2 (roles), S4 (the list and the lookups), S5 (answers), S6 (turns and starters). Decision:
[contracts.md](../contracts.md), D-19.

Every user is a person of the firm with an account of their own. No client and no other person
outside the firm gets an account.

| Group | Roles of an account |
|---|---|
| Research analysts | `analyst` |
| Editorial and compliance | `editorial`, `compliance_officer` |
| Sales, marketing and trading | `sales`, `marketing`, `trading` |
| Application support | `administrator` |

Every role has the same five screens and the same functions. The role changes one thing: which
reports the user may read. The turn record holds the role and the filter clauses, so the access
behind a past answer can be checked.

## Requirements

### Requirement: The role of a user decides which reports the user may read

`facts/entitlements.jsonl` SHALL hold at most one row for each role: the research areas that the
role may read and, optionally, the report types. A user may read a report when both of these
hold:

1. The research area of the report is in the `research_areas` of the row.
2. The `doc_kinds` of the row is null, or holds the type of the report as the catalogue writes it.

A role with no row may read no report. No role may read a report that has no research area. The
restricted list applies to every role as well, also to `compliance_officer`. `may_read` of the
policy snapshot SHALL be the only code that decides this. No code, prompt or setting SHALL hold a
grant.

A role gives the right to read reports and nothing else. No role, also not `compliance_officer`,
`editorial` or `administrator`, reads a turn, a conversation or the feedback of another user in
the application. A review of a turn goes through the records tool of
[08-turns-and-records.md](08-turns-and-records.md).

#### Scenario: A role with one research area

- **WHEN** the row of `sales` holds `equity` only, and a user with that role asks about a topic
  that only a FICC report covers
- **THEN** the turn declines with `no_evidence`
- **AND** nothing in the reply says that a report exists

#### Scenario: A role with some report types

- **WHEN** the row of `marketing` names one report type
- **THEN** a user with that role can read the reports of that type, and no other report

#### Scenario: A role with no row

- **WHEN** the list has no row for the role of the user
- **THEN** `report_count` is 0 and `listReports` lists nothing
- **AND** a question about research declines with `no_evidence`, and the fake search records no
  query

#### Scenario: A compliance officer and a restricted company

- **WHEN** a user with the role `compliance_officer` asks about a restricted company
- **THEN** the turn declines with `restricted`

### Requirement: The entitlement list is part of the policy snapshot

The policy snapshot SHALL hold the rows of `facts/entitlements.jsonl`. The rules of
[01-input.md](01-input.md) for a restricted list that is replaced, invalid or missing SHALL hold
for this list too. Two rows for one role make the file invalid.

#### Scenario: A grant is taken away

- **WHEN** an engineer removes `ficc` from the row of `trading`
- **THEN** within 10 seconds no search, no lookup and no new turn of a user with that role gives
  a FICC report
- **AND** no restart and no new load is needed

#### Scenario: The list is missing at start

- **WHEN** the application starts and `facts/entitlements.jsonl` does not exist
- **THEN** every question declines with `service_problem` until the file exists

#### Scenario: Two rows for one role

- **WHEN** an engineer runs `python -m app.cli.check_lists` on a folder whose list has two rows
  for `sales`
- **THEN** the tool names the file, the line and the rule, and exits with a non-zero code

### Requirement: Every way to a report applies the entitlement

The application SHALL apply `may_read` in every place of the table.

| Place | A report that the user may not read |
|---|---|
| The search query | Its passages are kept out by the clauses of [05-index.md](05-index.md) |
| The evidence gate and sentence check 8 of [06-answering.md](06-answering.md) | A hit is dropped. A sentence that cites it is dropped |
| `createTurn` with a scope, `getReport`, `getReportFile` | The reply is 404 `not_found`, as for an unknown identifier. This rule comes before the rule on restricted companies |
| `listReports`, `getReportFacets`, `report_count` | It is not listed and not counted, and a value that only such reports have is not offered |
| Path C1 and `document_ref` | It is not found |
| `newer_report`, `last_report_at`, `last_report_id`, the newer-report note of a source | It is passed over: the newest report that the user may read counts |
| `previous_price_target`, `rating_history` and every other value of a report box | Its box is left out |
| The triggers of the starters | It sets off no trigger |

#### Scenario: A link to a report

- **WHEN** a user opens the link of a live report that the user may not read
- **THEN** `getReport` and `getReportFile` reply 404 `not_found`, and no byte of the file is read

#### Scenario: Evidence in two reports

- **WHEN** the best passages for a question are in two reports, and the user may read one of them
- **THEN** the answer cites that report only
- **AND** the turn record holds no passage of the other report

#### Scenario: A newer report that the user may not read

- **WHEN** a cited report has a newer report on the same company, and the user may not read the
  newer one
- **THEN** the source names no newer report

#### Scenario: A grant ends during a turn

- **WHEN** the snapshot takes a grant away after the query and before a sentence is released
- **THEN** check 8 drops a sentence that cites a report of that grant

### Requirement: The coverage list is equity research

A rating, a price target, a row of the coverage list, of the estimates list or of the model scores
list SHALL be shown only to a user whose role has the research area `equity`. The report types of
the row do not matter here. For every other user, path F SHALL decline with `no_evidence`,
`getCoverage` SHALL return no row, an empty `rating_mix` and empty `facets`, and `getBrief` SHALL
return no item.

#### Scenario: A question on a rating without access

- **WHEN** the row of a role holds `economics` only, and a user with that role asks for the
  rating of a company
- **THEN** the turn declines with `no_evidence`, and no lookup ran

#### Scenario: The coverage screen without access

- **WHEN** the same user opens the coverage screen
- **THEN** `getCoverage` returns no row, and `restricted_count` is 0

### Requirement: A change of access does not change an earlier turn

The history SHALL show an earlier turn as it was shown at the time, also after the user lost the
access to a report that it cites. A new turn, a lookup and a link to a report SHALL use the
access of that moment.

#### Scenario: A person moves to another role

- **WHEN** the account of a user gets a role that may not read a report that an earlier answer
  cites
- **THEN** the earlier answer is still in the history of the user, with its text and its sources
- **AND** the link to that report replies 404
- **AND** a follow-up question is answered only from reports that the new role may read
