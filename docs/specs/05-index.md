# Specification 05: index design

What the search index holds and how the core queries it. Document format:
[loading.schema.json](../../contracts/schemas/loading.schema.json), `passage`. Interface:
[ports.py](../../contracts/ports.py), `Search`. Sessions: S1 (fake), S3 (writes), S5 (reads).
Design: [retrieval.md](../retrieval.md), section 3.

## Field roles

Every adapter builds its index from this table. The core names fields only as the table has them.

| Field | Type | Searched | Filtered | Returned | Note |
|---|---|---|---|---|---|
| `passage_id` | Text | | Key | Yes | `<document_id>_v<version>_<sequence>` |
| `document_id`, `version` | Text, integer | | Yes | Yes | |
| `load_job_id` | Text | | Yes | Yes | Trace to the load |
| `collection` | Text | | Yes | Yes | Only `published` in this release |
| `content_type` | Text | | Yes | Yes | |
| `company_keys`, `tickers`, `author_ids` | Text lists | `tickers` only | Yes | Yes | `company_keys`: the companies of the report and every company that the passage names |
| `view` | Text | | Yes | Yes | `firm`, `management`, `third_party` or `mixed`. The loader sets it |
| `research_area`, `sector`, `region`, `doc_kind`, `language` | Text | | Yes | Yes | |
| `published_at`, `as_of`, `report_date` | Date and time | | Yes | Yes | |
| `report_currency` | Text | | | Yes | |
| `title` | Text | Yes | | Yes | |
| `text` | Text | Yes, with language analysis | | Yes | Header plus search text |
| `text_exact` | Text | Yes, with no stemming | | | Same content as `text`; finds tickers and codes exactly |
| `answer_text` | Text | | | Yes | What the writer reads and the user sees |
| `page_from`, `page_to` | Integer | | | Yes | |
| `draft`, `number_source` | Boolean | | Yes | Yes | |
| `vector` | 1,024 numbers | Vector | | | Embedding of `text` |

## Requirements

### Requirement: The index holds only live versions

The index SHALL hold the passages of live document versions and nothing else. A replaced or
withdrawn version SHALL be deleted from the index, not filtered out. Between a withdrawal and
the next load run the index still holds the passages of the report: the status filter of
[06-answering.md](06-answering.md) drops such a hit before the gate. The same holds for a replaced
version from the switch to the new version until its delete
([04-loading.md](04-loading.md), "A load that stopped can be run again").

#### Scenario: After a new version

- **WHEN** version 2 of a report is live
- **THEN** `count` with clauses on that `document_id` and `version` 1 returns 0

### Requirement: The core builds filters as clauses

The core SHALL give every filter to `Search.query` as a list of `Clause` values. It SHALL build
no engine-specific filter text. Only an adapter translates clauses.

#### Scenario: A value with a quote

- **WHEN** a clause holds the value `O'Sample`
- **THEN** each adapter escapes it by its engine's rule
- **AND** the conformance test set proves it with a value that holds a quote, a backslash and a
  bracket

### Requirement: The fixed clauses are on every query

The filter builder SHALL add these clauses to every query. The restricted keys and the row of the
role ([13-users-and-entitlements.md](13-users-and-entitlements.md)) are those of the snapshot at
the moment of the query.

| Clause | When |
|---|---|
| `collection in ["published"]` | Always |
| `research_area in <research areas of the role>` | Always. A role with no row gets no query |
| `doc_kind in <report types of the role>` | The row of the role names report types |
| `company_keys none_in <restricted keys>` | A company is restricted |
| `tickers none_in <tickers of the restricted companies>` | A company is restricted. It covers a passage that was loaded before its company entered the company list: such a passage has the ticker and no key |
| `content_type not_in ["disclosure"]` | The route is not a disclosure question |

#### Scenario: A restricted company

- **WHEN** the restricted list holds `ZZBK:XZZA` and a user asks about the banking sector
- **THEN** the query holds `company_keys none_in ["ZZBK:XZZA"]`
- **AND** no hit names that company key

#### Scenario: A passage on two companies, one restricted

- **WHEN** a passage has two company keys and one is restricted
- **THEN** the passage is not returned

#### Scenario: A role with one research area

- **WHEN** a user asks a question, and the row of the role holds `equity` only and names no report
  type
- **THEN** the query holds `research_area in ["equity"]` and no clause on `doc_kind`

### Requirement: An evidence search leaves out charts and generated summaries

A search for the evidence of an answer SHALL add the clause `number_source eq true`. Only a chart
and a generated summary are stored with `number_source` false: a chart holds no words of the
report, and no sentence may rest on a generated summary. A question that names a chart, a graph, a
figure, an exhibit, a plot or a diagram SHALL get no such clause. A topic search, which asks for
the summaries, gets none either.

#### Scenario: A question on a company

- **WHEN** a user asks how the volumes of a company moved
- **THEN** the query holds `number_source eq true`
- **AND** no hit is a chart or a generated summary

#### Scenario: A question on a chart

- **WHEN** a user asks what the chart of the weekly volumes shows
- **THEN** the query holds no clause on `number_source`

### Requirement: A question is one hybrid query

For a search the core SHALL call `Search.query` once, with the standalone question as text, its
embedding as vector, the 50 nearest neighbours, the ranker on the top 50 fused results, and the
text fields `text`, `text_exact`, `title` and `tickers`. A search on the current view sends two
such queries, with one embedding: [06-answering.md](06-answering.md).

#### Scenario: The embedding is unavailable

- **WHEN** `Models.embed` raises `Unavailable`
- **THEN** the core queries with `vector=None`
- **AND** the turn record lists the degraded mode `embedding_unavailable`

#### Scenario: The ranker is unavailable

- **WHEN** a hit list comes back with `ranker_score=None`
- **THEN** the evidence gate cannot pass, and the turn shows the passages only, with the notice
  `passage_only`

### Requirement: Identical passages are shown once

After the status filter and before the gate, the core SHALL drop every hit whose `answer_text`,
with white space collapsed, equals that of a hit ranked above it.

#### Scenario: The same paragraph in two reports

- **WHEN** two reports hold the same paragraph and both passages are hits
- **THEN** the writer receives the higher-ranked one only

### Requirement: The index definition has a version

`Search.ensure_index` SHALL create the index when it is missing and SHALL fail with a clear error
when an index with another field set exists. A change of a field is a new index, filled from the
passage files.

#### Scenario: The field set changed

- **WHEN** the application starts on an index that lacks a field of the table
- **THEN** the start fails, and the error names the field
