# Specification 06: answering

How one turn is answered: checks, routing, evidence, writing, sentence checks and release.
Formats: [answer.schema.json](../../contracts/schemas/answer.schema.json). Sessions: S5, with the
lookups of S4. Design: [retrieval.md](../retrieval.md), sections 1a, 5 and 6.

## The turn in order

| # | Step | Status event | Who |
|---|---|---|---|
| 1 | Policy snapshot is fresh | `checks` | Code |
| 2 | Personal-data check on the question. Findings are replaced; a finding ends the turn | | Code, model |
| 3 | In parallel: prompt attack check and router. A topic search with no scope runs the check alone and asks no router. A question with a scope starts the read of the passage file of its report beside them | `routing` | Models |
| 4 | Companies are found with the matching rule. Restricted check | | Code |
| 5 | The router output is validated. The path is chosen | | Code |
| 6 | Lookups, or one hybrid query, the status filter and the evidence gate | `lookup`, `searching` | Code, search |
| 7 | The source line is sent | | Code |
| 8 | The writer returns claims, one at a time. The checks of a claim start when the writer has given it, at most 4 claims ahead of the release | `reading`, `writing` | Model |
| 9 | Each claim passes the sentence checks, which run beside the writer stream, and is released as a block, in the order the writer gave the claims | `checking` | Code, support model |
| 10 | Suggestions: one call and a wait of up to 3 seconds ([07-suggestions.md](07-suggestions.md)) | | S6 |
| 11 | The turn record is written, then `done` is sent ([08-turns-and-records.md](08-turns-and-records.md)) | | S6 |

A `status` event may come at any place before the last block. Steps 10 and 11 are the same for
every way a turn ends: answered, declined or stopped.

## Paths

| Path | Used for | Evidence | Who writes the answer |
|---|---|---|---|
| A | A question about what reports say. Also a definition, a disclosure question and a rating scale question | One hybrid query, the gate | Writer |
| B | A question that needs more than one search or lookup | A plan of up to 4 steps | Writer |
| C1 | Find reports by attributes | The catalogue. For a sector, also one hybrid query | Code: `report_hit` blocks |
| C2 | Find reports by topic | One hybrid query on key points, summaries and titles | Code: `report_hit` blocks |
| D | The stored summary of one report | The summary passage | Code: the stored text |
| E | A longer summary of one report | The whole report, up to 40,000 tokens | Writer |
| F | A coverage fact, an estimate or a model score | The coverage list, the report boxes, the estimates list and the model scores list | Code: sentences from templates |
| G | A definition of a term that the glossary holds | The glossary | Code: the stored definition |
| H | Small talk; a sensitive question | None | Code: a fixed reply or a decline |
| I | A question on one report | The whole report, up to 20,000 tokens, else one hybrid query on it | Writer |

Path G runs only for a question that names a term of the glossary. Every other definition runs
path A.

The router type chooses the path. A turn with a scope or an action does not ask the router for
the path.

| Router type | Path | Note |
|---|---|---|
| `report_question`, `rating_scale` | A | |
| `definition` | G, else A | Path G when the question names a term or an alias of the glossary |
| `disclosure` | A | The query admits the content type `disclosure` |
| `multi_step` | B | |
| `find_by_attributes` | C1 | By company, sector, analyst or date. A sector alone is no topic |
| `find_by_topic` | C2 | |
| `summary_stored` | D | Needs one report: see `document_ref` below |
| `summary_custom` | E | Needs one report: see `document_ref` below |
| `coverage_fact` | F | With the `lookup` of the router output |
| `small_talk`, `sensitive` | H | |

Code resolves `document_ref` through the catalogue, among the live reports that the user may
read: first as a `document_id`, then as a title, case ignored. Exactly one report must match.
Otherwise the turn declines with `needs_clarification` and no offer. A question that names a report
by its place needs no `document_ref`: see "A report can be named by its place". Words of a title,
with or without a date, name a report as well: see "The edition of a report that a question names".
A question on a value that names an outside publisher goes to the reports of that publisher: see "A
value that an outside publisher gives".

## Requirements

### Requirement: Nothing runs on a stale policy snapshot

`run_turn` SHALL ask for the policy snapshot first. When it is stale, the turn declines with the
reason "Service problem" and no model or search call is made.

#### Scenario: The restricted list could not be read for a minute

- **WHEN** the snapshot was last confirmed 61 seconds ago
- **THEN** the turn ends with the decline `service_problem`
- **AND** the fake models and the fake search record no call

### Requirement: A question is checked before it is used

The personal-data check SHALL run on the question before any other model call. Code SHALL
replace every span that the check finds with `[removed]`. The question with these replacements
is the only form that a later step, a model, a log or the turn record gets. Until the check has
finished, the question of the turn SHALL be `[removed]`. So it stays `[removed]` when the turn
ends before that, for any cause: a stale snapshot, a fault or a stop. A finding ends the turn.
The prompt attack check SHALL then run in parallel with the router, and its result SHALL
be read before any router output is used.

For a turn with the action `topic_search` and no scope the prompt attack check SHALL run alone,
after the personal-data check: the router is not asked. The turn SHALL send the status `routing`
all the same, and SHALL record the time of the check under `routing`, so that the stream and the
turn record keep their form.

#### Scenario: A prompt attack

- **WHEN** the shield reports an attack in the question
- **THEN** the turn declines with `out_of_scope`, and `checks.prompt_attack` is `blocked`
- **AND** the router output is thrown away

#### Scenario: A prompt attack in a topic search

- **WHEN** the shield reports an attack in the words of a topic search
- **THEN** the turn declines with `out_of_scope`, and `checks.prompt_attack` is `blocked`
- **AND** no search runs, and no report is shown

#### Scenario: A card number in the question

- **WHEN** the question holds a card number, a government identifier or a bank account number
- **THEN** the turn declines with `out_of_scope` and the text `decline.personal_data`
- **AND** the fake models record no router call and no shield call
- **AND** the turn record and the turn as shown hold the question with the number replaced by
  `[removed]`

#### Scenario: A check cannot run

- **WHEN** the shield or the personal-data check raises `Unavailable`
- **THEN** the turn declines with `service_problem`, and the check is recorded as `unavailable`
- **AND** the same holds for a topic search, where the shield runs alone

#### Scenario: The turn ends before the personal-data check has finished

- **WHEN** the snapshot is stale, or a fault of any kind ends the turn before the check has
  finished
- **THEN** the turn as shown, its events and its record hold `[removed]` as the question
- **AND** the next turn of the conversation gives the router `[removed]` for it
- **AND** no log line holds a word of the question

### Requirement: Companies are found by one matching rule

`find_companies(text)` SHALL be the only code that finds a company in a text. The question, the
router's standalone question, every passage at load and every released text use it. It reads
the rows of the company list and applies this table. A strong match counts by itself. A weak
match counts only in a question, and only when the router output lists that company key.

| What is in the text | Rule | Match |
|---|---|---|
| A company key, as `ZZRL:XZZA` | Exact, in upper case | Strong |
| A ticker of 3 or more characters | A whole token in upper case. A token ends at any character that is not a letter, a digit or an underscore, or at the end of the text: `ZZRL's` and `ZZRL:` match. `zzrl` and `ZZRLX` do not match. Not a ticker that is also an abbreviation, as `COO` for an officer: code has the list, and a text can spell one out, as "Sample Harbour Authority (SHA)" | Strong |
| A ticker of 2 characters, or one that is also an abbreviation | A whole token in upper case, and the same text holds the name or an alias of that company, or the token stands directly after `$`, in brackets or beside an exchange: `TSX: ZZ`, `ZZ:NYSE`, `ZZ-T`, `ZZ CN`. Brackets after the words that spell the letters do not count | Strong |
| A ticker of 1 character | A whole token in upper case, and the same text holds the name or an alias of that company. `$` and brackets do not count: "(US$B)" is billions, and "(B)" is a column or a clause | Strong |
| A name or an alias | The whole phrase at word boundaries, case ignored. A last word "Co.", "Inc.", "Ltd." or "Corp." may be missing | Strong |
| A ticker of 3 or more characters in another case | A whole token, case ignored. Not a plain word such as "are", "key" or "well": code has the list, and such a word is no match | Weak |
| A ticker of 1 or 2 characters, or an abbreviation, without the support above | A whole token in upper case | Weak |

A ticker that two rows of the company list share gives both company keys. The loader and the
sentence checks use strong matches only. The loader also counts an abbreviation in upper case in a
passage of a report that names the company at another place: a row of a table may hold no more than
the ticker.

#### Scenario: A ticker that is also a common word

- **WHEN** a question holds the letters of a ticker in lower case as a plain word, and the router
  output does not list that company
- **THEN** the company is not in the turn
- **AND** the turn does not decline with `restricted` when that company is restricted

#### Scenario: A plain word of a question

- **WHEN** the company list has the ticker `ARE`, and a question holds "What are the main risks?"
- **THEN** no company is found in it, and "What is the target of ARE?" finds the company

#### Scenario: A ticker in lower case

- **WHEN** a user asks "what is our rating on zzrl?" and the router lists `ZZRL:XZZA`
- **THEN** the company of the turn is `ZZRL:XZZA`

#### Scenario: A short ticker

- **WHEN** a passage holds "Sample Zinc Co. (ZZ)" and another passage holds "ZZ" alone
- **THEN** the first passage is tagged with that company and the second is not

#### Scenario: A ticker of one letter

- **WHEN** the company list has the ticker `B`, and a report holds "Market cap (US$B)" and
  "Net sales (B)", and never the name of that company
- **THEN** the report and its passages do not have the key of that company
- **AND** the report opens while that company is restricted

#### Scenario: A ticker that is also an abbreviation

- **WHEN** the company list has the ticker `COO`, and a report holds "She was promoted to COO" and
  no name of that company
- **THEN** the report does not have the key of that company

#### Scenario: A text that spells out the letters of a ticker

- **WHEN** the company list has the ticker `SHA`, and a text holds "the State Health Agency (SHA)",
  then "SHA approved it", and no name of that company
- **THEN** no company is found in the text
- **AND** a text with "SHA approved it" alone, or with "TSX: SHA" too, finds the company
- **AND** a report with "(COO-T)" has it, and so has each passage with `COO` of a report that names
  the company

### Requirement: A restricted company gets no answer

Code SHALL find the companies of the question with the matching rule, in the question and in
the router's standalone question. If one of them is restricted, the turn SHALL decline with the
reason "Restricted" before any search or lookup. The read of the passage file beside the router
is neither: it decides nothing and shows nothing. The router prompt SHALL never hold the
restricted list. A company is restricted when the clock is inside the period of one of its rows
of the restricted list: from `effective_from`, included, to `effective_to`, not included.

#### Scenario: A question on a restricted company

- **WHEN** a user asks for the price target of a restricted company
- **THEN** the turn declines with `restricted`, and the text names the ticker and no other detail
- **AND** no search and no lookup ran

#### Scenario: A comparison with a restricted company

- **WHEN** a question compares a restricted company with another company
- **THEN** the whole turn declines with `restricted`

#### Scenario: A follow-up that does not name the company

- **WHEN** the question is "and its target?" and the router's standalone question names a
  restricted company
- **THEN** the turn declines with `restricted`

#### Scenario: A report on a restricted company is in scope

- **WHEN** a turn has a scope whose report covers or names a restricted company, by the rule of
  `getReport` in [11-lookups.md](11-lookups.md)
- **THEN** the turn declines with `restricted` and the text `decline.restricted_report`
- **AND** this holds for a sector note that names the company in one section: a question on all
  reports may still cite its other passages, and their source has `can_open` false
- **AND** the text names no company, as the report screen names none

#### Scenario: A restriction that starts later

- **WHEN** a row of the restricted list has an `effective_from` of 14:00 today, and the file has
  not changed since the morning
- **THEN** a question on that company is answered at 13:59 and declines with `restricted` at 14:00

### Requirement: The router output is validated by code

The router SHALL return a `router_output`. Code SHALL validate it against the schema, keep of
its companies only those that the matching rule found, and treat an unknown type as
`report_question`. A company key that the model makes up SHALL be dropped and SHALL NOT cost the
rest of the reply, also when it has not the form of a key. A turn with a `company_key` in its
request SHALL take that company and SHALL not ask which company is meant.

The user prompt of the router SHALL hold the question, the companies, the earlier turns, the date
of today, the sectors and industries, and the ratings, in this order. With earlier turns, these
SHALL stand before the question, and the system prompt SHALL end with the text of
`router_followup`: "What about Sample Bank?" is then read after the turns that it goes on from,
and asks the last question again for that company. A first question SHALL NOT get either: measured
on 212 real questions on 2026-12-27, each other text around a first question made the model sort
some of them otherwise, also a text that only left out two fields that no code reads.

The sectors and industries of the prompt SHALL be those of the coverage list, for a role that reads
equity, and those that the report row, the company list and the coverage list give for the reports
that the user can list. So the prompt has them also when no coverage list is loaded. "Not classified"
is no such name, and a name that only restricted companies have SHALL NOT be in the prompt.

#### Scenario: A mention matches two companies

- **WHEN** a name in the question matches two company keys
- **THEN** the turn declines with `needs_clarification` and the text `decline.which_company`
- **AND** the offer `clarify` holds one option per company, each with a label and its
  `company_key`

#### Scenario: Words in brackets name the company

- **WHEN** a name in the question matches two company keys, and the words in brackets after the
  name are the industry of the coverage list, or the sector, the exchange or the region of the
  company list, of one of the two only: "ZZRL (Railways)"
- **THEN** the turn runs on that company, and no clarification is asked
- **AND** words in brackets that fit both companies, or neither, leave the mention unclear

#### Scenario: The user chooses an option

- **WHEN** the same question arrives again with the `company_key` of one option
- **THEN** the turn runs on that company only, and no clarification is asked
- **AND** a `company_key` that is not in the company list fails the request with 422

#### Scenario: The second unclear question

- **WHEN** the turn after a `needs_clarification` decline is still unclear
- **THEN** the turn declines with `needs_clarification` and no offer

#### Scenario: The router returns invalid output

- **WHEN** the router output fails the schema
- **THEN** the turn runs path A with the question as written

#### Scenario: The router is unavailable

- **WHEN** the router raises `Unavailable`
- **THEN** the turn runs path A with the question as written, and the record lists `router_unavailable`

#### Scenario: The router makes up a company key

- **WHEN** a user asks "Why?" after a turn on a company, and the router reply holds the name of
  that company in the place of a key
- **THEN** the turn drops it, and uses the standalone question and the type of the reply
- **AND** the turn does not count as degraded

#### Scenario: The router reads the earlier turns before the question

- **WHEN** a user asks a question after an earlier turn
- **THEN** the user prompt of the router starts with the earlier turns and then the question
- **AND** the system prompt ends with the text of `router_followup`, and the turn record holds the
  version of both prompts

#### Scenario: A first question gets the prompt of the router alone

- **WHEN** a user asks a question with no earlier turn and no scope
- **THEN** the user prompt of the router starts with the question, and the system prompt is the
  text of `router`

### Requirement: The screen sets the scope, the router does not

A turn with `scope.document_id` SHALL run path I, D or E on that report, or path H when the
router types its question `sensitive` or `small_talk`. A turn with the action `topic_search` and
no scope SHALL run path C2. The router SHALL not change either. A scope that names no live
report, or one that the user may not read, never reaches `run_turn`: `createTurn` replies 404,
as [08-turns-and-records.md](08-turns-and-records.md) gives it.

For a turn with a scope the
system prompt of the router SHALL end with the text of `router_report`, which says that a report is
open: "What are the main points of this report?" reads as a question about the assistant to a
router that knows of no report. A turn with no scope SHALL get the prompt of the router alone.

The action of the screen decides the path of a topic search, so the router SHALL not be asked for it
at all. This holds for a topic search with no scope, which is what the search screen sends. A turn
with the action `topic_search` and a scope is a question on one report: the router SHALL be asked
for it as for any question, so the question is typed, and a request for advice declines. No router
output exists for a topic search with no scope, and these rules follow. The search SHALL run on the
question as the user wrote it, after the personal-data check: no standalone question is written from
the earlier turns of the conversation. The question SHALL not be typed: a topic search is never
`sensitive` or `small_talk`, and path H does not run for it. A weak match SHALL count for nothing,
because no router output lists its company. Beside the `company_key` of the request, only a company
that the company list itself finds in the words, by a strong match, filters the hits, declines the
turn with `restricted` or makes the turn ask which company is meant. A weak match of a restricted
company does not decline the turn: the query and the gate still leave out every report that covers
or names that company. The turn SHALL not count as degraded, and `control.degraded` SHALL not hold
`router_unavailable`: the router was not asked, so it did not fail. The turn record SHALL hold no
router output, and no prompt version, model or token use of the router.

#### Scenario: The router knows that a report is open

- **WHEN** a user asks "What are the main points of this report?" on a report, with no earlier turn
- **THEN** the system prompt of the router ends with the text of `router_report`, and the turn
  record holds the version of both prompts
- **AND** the same question with no scope gets the prompt of the router alone

#### Scenario: A topic search asks no router

- **WHEN** a turn has the action `topic_search` and no scope
- **THEN** the fake models record a personal-data call, then a shield call, and no router call
- **AND** the status `routing` is sent, and the timings of the turn hold `routing`
- **AND** the hits are those that the same words get as a question of the type `find_by_topic`
- **AND** the turn record holds no router output, and `control.degraded` is empty: also when the
  router is unavailable

#### Scenario: A topic search is not typed

- **WHEN** a topic search holds words that the router types `sensitive` or `small_talk` in a
  question
- **THEN** the turn runs path C2 all the same, and no fixed reply or decline of path H is given

#### Scenario: A topic search with a scope

- **WHEN** a turn has the action `topic_search` and a scope, and the router types its question
  `sensitive`
- **THEN** the router is asked, and the turn declines with `out_of_scope` on path H
- **AND** no writer is called

#### Scenario: A ticker in lower case in a topic search

- **WHEN** a topic search holds the ticker of a company in lower case, and nothing else names
  that company
- **THEN** the query holds no clause on that company
- **AND** when the company is restricted, the turn does not decline with `restricted`, and no hit
  is of a report that covers or names it
- **AND** the same ticker in upper case filters the hits, or declines the turn with `restricted`

#### Scenario: A rating question inside a report

- **WHEN** a turn on one report asks for the current rating
- **THEN** the answer gives the rating that the report states, with the report date, from the
  report box
- **AND** it gives the horizon, and the upside with the price, its date and the label
  `calculated`, when the report box holds them: as path F does for the coverage list
- **AND** it gives the current rating from the coverage list as a further sentence when the two
  differ

#### Scenario: A question on what a report stated

- **WHEN** a turn on one report asks what the rating or the target was in that report, so that
  the router gives the `time_intent` `history`
- **THEN** the answer gives the values that the report states, with the report date, and the
  horizon and the upside as above
- **AND** it gives no sentence on the values in force now: when they differ, the blocks carry the
  label `stale_number`

### Requirement: The evidence gate decides whether a search may be answered

After the hybrid query, code SHALL first drop every hit whose document version is not live in
the current snapshot, every hit of a report that the user may not read
([13-users-and-entitlements.md](13-users-and-entitlements.md)), and every hit whose
`company_keys` hold a restricted company. Code SHALL then drop every hit with a ranker score
under 1.5. The gate passes when at least one hit has 2.0 or more. Without a pass the turn declines
with "No evidence".

#### Scenario: A report that was withdrawn a moment ago

- **WHEN** a hit belongs to a report that the snapshot gives as withdrawn, and the index still
  holds its passages
- **THEN** the hit is dropped before the gate, and the writer never gets it

#### Scenario: Weak evidence

- **WHEN** the best hit has a ranker score of 1.8
- **THEN** the turn declines with `no_evidence`, and the writer is not called
- **AND** `checks.evidence_gate` holds the top score and the counts

#### Scenario: A question on the current view

- **WHEN** the router gives `time_intent: current`
- **THEN** the query holds a clause for the last 12 months
- **AND** when the gate fails, one more query runs without that clause, and an answer from it
  holds the notice `older_evidence` before its first sentence or passage
- **AND** the two queries may be sent at the same time: the query without the clause counts, and
  the turn record holds its filter and its hits, only when the gate of the first query fails
- **AND** a query that does not count is stopped, and a fault of it is not recorded

#### Scenario: The last 12 months pass the gate and hold no answer

- **WHEN** a question on the current view passes the gate on the last 12 months, and the writer
  finds no answer in these passages
- **THEN** the query without the clause runs, and the writer gets its passages that are older than
  the 12 months
- **AND** an answer from them holds the notice `older_evidence`, and the source line is sent again
  with the number of the older reports
- **AND** the turn declines only when these passages give no answer either
- **AND** the older reports are not read when the checks removed what the writer wrote

#### Scenario: A question on the current view names a company that no list has

- **WHEN** the best passage of the last 12 months does not hold the name, so it is on another company
- **THEN** the query without the clause for the last 12 months counts, with its notice
- **AND** the passages of the last 12 months count when that query gives no older passage
- **AND** the name of a month, of a central bank or of a government bond, such as "Treasury" or
  "Fed", is no name of a company

#### Scenario: A plan finds evidence in the last 12 months and in older reports

- **WHEN** the router gives `time_intent: current`, one search step of a plan rests on the query
  without the clause, and another search step finds its evidence in the last 12 months
- **THEN** the answer holds no notice `older_evidence`, whatever the order of the two steps: the
  notice says that the sources are older, and that is not true for each of them
- **AND** each sentence and each passage of a report that is older than the 12 months has the
  label `older_evidence`
- **AND** when the ranker gives no score in a step, the passages of that step alone are shown,
  and the notice follows that step alone

### Requirement: Code sends the source line before the writer starts

When evidence exists, code SHALL send the event `source_line` before the writer is called. The
line says what was searched and how many reports were found. No model writes it.

#### Scenario: First words

- **WHEN** the gate passes with passages of 3 reports
- **THEN** the stream holds `source_line` before the first `block`
- **AND** the line names the number of reports and the companies of the question

### Requirement: The writer returns claims, and code builds the sentences

The writer SHALL return `claim` items through `Models.stream_items`. Each claim is one sentence
with the passages and facts it rests on. A prompt SHALL mark every passage as data, with its
identifier, its report date, its report currency and its `view`. The prompts are files in
`app/prompts/`, each with a version.

The identifier of a passage in the writer prompt is a short name (`p1`, `p2` and so on, in the
order of the prompt) in the place of its key, and a claim names its passages by these names: the
length of the reply is most of the time of the call. Code SHALL give each name its key again when
it reads the claim, before any check, so a check, a source and the turn record hold keys; any
other word in the place of a name, also the key of a passage, names a passage that was not sent.

A claim holds its text, its passages, its facts and its view, and nothing more: each more field
makes the reply longer, and the length of the reply is most of the time of the call. A turn
record that was written until writer prompt 4 holds a list `numbers` in each claim. No code read
that list. Code SHALL still load such a record, and it drops the list.

The prompt gives each passage with its `section`, the heading that it stands under. When all
passages are of one report, `section` SHALL hold the wider headings too, the widest one first:
`Company profiles > Sample Rail > Risks`. A report on a sector has a part on risks for each company,
and the last heading alone does not name the company: the writer then found no answer.

In a wide table the prompt SHALL give each value of a row with the header of its column:
`Q4:2026 | 5Y: 2.20 | 10Y: 2.45`. From the bare row the writer has to count the columns, and it
gave the value of the next one. A table is wide when it has 4 columns or more, and its header
stands over cells of which at least 8 in 10 are figures. A year that stands once over its quarters
is given to each of them. A row of periods further down is the header of the rows below it. A
column `Q225` is written `Q2/25`: the writer did not read it as the second quarter of 2025. In a
table with rows for quarters or years, the row of the day of the report is marked as no forecast:
it is the level on that day. The support check reads the same rows. When it turns down a sentence
on such a table, it SHALL read the table once more as the report prints it, and the sentence passes
when one of the two readings passes it. The model turned down a few right sentences on a table with
many columns, and mostly other ones in each form. The passage itself, the
source that the user sees and the other checks keep the row as the report has it.

The facts card is the list of the `fact` items of the turn, as JSON. Code builds it from the
lookups and the report boxes, puts it into the writer prompt and stores it in `turn.facts`.

The user prompt of the writer SHALL hold its parts in this order: the passages, the facts card,
the task, the question, the companies, the sentences that the answer already holds. What
repeats stands first. Two turns on one version of a report that send the same passages send the
same start of the prompt, and the model service reads a start that it has seen a short time
before from its cache, at a lower price and in less time. The file of the prompt names the
parts in the same order. That cache holds the reading of a start of a prompt, and no reply: the
service writes every reply anew, from a prompt that code built after the filters of the turn.
This is not the answer cache that NFR-042 forbids.

#### Scenario: A wide table

- **WHEN** a passage of a report of 25 Sep 2026 holds a table with the header
  `Quarter | Target | 5Y | 10Y` and the rows `25-Sep-26 | 1.50 | 2.10 | 2.40` and
  `Q4:2026 | 1.50 | 2.20 | 2.45`
- **THEN** the writer and the support check read
  `25-Sep-26 (day of the report, no forecast) | Target: 1.50 | 5Y: 2.10 | 10Y: 2.40` and
  `Q4:2026 | Target: 1.50 | 5Y: 2.20 | 10Y: 2.45`
- **AND** a table with its names beside their values, such as `Price | 5.40 | Cap | 300`, stays as
  it is

#### Scenario: The support check turns down a sentence on a wide table

- **WHEN** the support check fails a sentence that cites a wide table
- **THEN** it reads the sentence once more, against the table as the report prints it
- **AND** the sentence passes when this reading passes it, and is dropped when it does not
- **AND** a sentence that cites no wide table gets one reading

#### Scenario: A value from a lookup

- **WHEN** a claim gives a rating or a price target of the facts card
- **THEN** its text holds the slot `[[fact:f1]]` and no digit of that value
- **AND** code puts the value of fact `f1` in the slot

#### Scenario: The writer writes the value of a cited fact

- **WHEN** a claim lists fact `f2` in `fact_ids`, and its text holds the value of that fact and
  not the slot: the same number in the same currency, or the same rating name
- **THEN** code puts the slot in its place, and the sentence shows the value as the facts card
  has it
- **AND** a value that no cited fact and no cited passage has is dropped by check 2

#### Scenario: The writer returns no claim

- **WHEN** the writer returns no claim
- **THEN** the turn declines with `no_evidence`
- **AND** on path I the decline offers `ask_all_reports`

#### Scenario: A claim that names no evidence

- **WHEN** the writer returns a claim with no passage, no fact and no slot, such as a sentence
  that says that the report does not cover the question
- **THEN** the turn record holds the claim with its failed citation check
- **AND** it counts as no claim: no notice takes its place, and a turn with no other claim
  declines with `no_evidence`, as if the writer had returned none

#### Scenario: A short name in a claim

- **WHEN** the writer gets 3 passages
- **THEN** its prompt names them `p1`, `p2` and `p3`, and holds no key of a passage
- **AND** for a claim that names `p2`, the checks, the source and the turn record hold the key of
  the second passage

#### Scenario: A turn record with the old list of numbers

- **WHEN** code loads a turn record whose claim holds the list `numbers`
- **THEN** the record loads, and its claim holds no such list
- **AND** a reply of the writer that holds the list is not valid

#### Scenario: A name that the prompt did not give

- **WHEN** a claim names `p9` after 3 passages were sent, or names a passage by its key
- **THEN** the claim fails check 1, as a claim does that cites a passage that was not sent

#### Scenario: Two questions on one report

- **WHEN** two different questions are asked on one version of a report, and the writer gets the
  same passages for both
- **THEN** the two writer prompts are equal from the first character to the end of the passages
- **AND** a summary of that report that the writer writes starts with the same text

#### Scenario: A calculation

- **WHEN** the facts card holds a price target and a price of one company in one currency
- **THEN** code adds a fact of the type `upside`: (target ÷ price − 1) × 100, to one decimal place
- **AND** a sentence that states it shows the price with its date and carries the label
  `calculated`
- **AND** the sentence cites the price target and the price that the calculation rests on
- **AND** the writer cannot ask for any other calculation

### Requirement: Every sentence passes the checks before the user sees it

Code SHALL run these checks on each claim, in this order, and release a block only when they
pass.

| # | Check | Rule | On failure |
|---|---|---|---|
| 1 | Citation | The claim cites at least one passage or fact that was sent to the writer in this turn. Text inside quotation marks is in a cited passage, character for character, or is the title of its report or the label of a cited fact | Drop |
| 2 | Number | Code finds every number in the sentence. Each is the value of a cited fact, or is in the `answer_text` of a cited passage with `number_source` true, with the same value and unit, as the requirement on numbers below gives it. A value that only a table states stands in the column and the row that the sentence names. A currency code in the sentence is the passage's report currency or is in the passage | Drop |
| 3 | Stale number | A rating or price target from a report differs from the current value of the coverage list | The label `stale_number`; code sets `current` on the source: the value of the coverage list and its date |
| 4 | Support | `Models.support` gives 0.8 or more for the sentence against its cited passages. Each passage is sent with the title, the date and the currency of its report, and with its company when the catalogue has one company for the report: a table often does not name the company that it is on. The claim's `view` equals the `view` of each cited passage. A passage with the view `mixed` accepts every view, and the block then gets the label `mixed_attribution`. A claim that cites facts only is checked too, against its facts, and has the view null | Drop |
| 5 | Entity | Each company that the matching rule finds in the sentence is in the question or in a cited passage or fact | Drop |
| 6 | Restricted | The matching rule finds no restricted company in the sentence | Stop the answer; review item `restricted_in_answer` |
| 7 | Own view | No wording of the list `OWN_VIEW_PATTERNS` ([contracts.md](../contracts.md), section 7), unless a cited passage holds the same wording | Stop the answer; review item `own_view_in_answer` |
| 8 | Status | Every cited document version is live in the current snapshot, and the user may read it | Drop |
| 9 | Draft | No cited passage has `draft` true. No draft is loaded in this release, so the check always passes; it stays so that the record format does not change | Drop |
| 10 | Output | The text is plain text. Code removes markup and links and builds every citation | Always applied |

A sentence that code writes (paths C1, C2, D, F, H and every notice) runs checks 6, 8 and 10. It
asks no model.

For check 4, each cited fact is one line of evidence that code writes: the type, the company, the
value, the unit and the currency of the fact, its source and its date. For a value of a report,
the source is the title and the date of the report. For a value of the coverage list, the line
says that it is in force now. For a fact of a lookup on a list, the line also names the list, and
gives the place of the company in a ranking on it. So a claim may say all of this,
and no other cause or detail. A claim that cites facts only costs one support call, as a claim
with a passage does. When the support model is unavailable, the turn goes on as for a claim with
a passage.

The checks of a sentence SHALL start when the writer has given it, unless 4 sentences already
wait for their turn: the writer stream is then read no further until the first of them is
decided. So the checks run beside the writer stream, and at most 4 support checks run at one
time. Code SHALL release the sentences in the order the writer gave them, each only after its
own checks passed. Code SHALL apply checks 6 and 8 again at the release, on the policy snapshot
of that moment: a sentence that fails one of them then is handled as one that failed it before.
A stop of the answer SHALL cancel the checks of the sentences after it and close the writer
stream.

`shortcut: for a passage that holds more than one speaker, code cannot confirm who said the
cited words; the label tells the reader to check the source. Tag the view per sentence at load
when the acceptance run shows a wrong speaker.`

Check 6 SHALL also run on every other text that leaves the application in a turn: the title and
the quote of a source, the text of a `passage` block, the title and the snippet of a
`report_hit`, and a suggestion. A text that fails is left out: the source has no quote, the
block or the hit is not sent, the suggestion is dropped. The record lists the hit under
`restricted_hits` as `passages`.

#### Scenario: A number that is not in the source

- **WHEN** a claim says "margin rose to 41%" and the cited passage says 39%
- **THEN** the sentence is not released, and the notice `sentence_removed` takes its place
- **AND** the turn record holds the claim with the failed check

#### Scenario: The words around a fact are checked

- **WHEN** a claim cites the fact of a price target and no passage, and its words also give a
  cause that no fact states
- **THEN** the support check reads the sentence against the line of that fact, and the sentence is
  dropped
- **AND** a sentence that gives only the value, the company, the report and the date passes

#### Scenario: The support check is down for a sentence on a fact

- **WHEN** a claim cites facts only, and the support model is unavailable
- **THEN** the sentence is not released, and the user sees passages with the notice
  `passage_only`, as for a claim with a passage
- **AND** a turn that has no passage declines with `service_problem`

#### Scenario: A question asks for a cause and no sentence gives one

- **WHEN** the question asks why something happened, and no released sentence has a word of a cause
- **THEN** a notice after the sentences says that no stated cause was found: `reply.no_cause_in_report`
  on one report, else `reply.no_cause`
- **AND** a question on the reasons for a view, a rating or a target gets no such notice, and a sentence such
  as "Costs fell due to lower fuel prices" gives a cause
- **AND** when a removed sentence gave a cause, and it failed for anything but a support score of
  0, the notice is `reply.cause_removed_in_report` or `reply.cause_removed`: a true cause also
  fails for one detail that the passages do not give, so the report may state it
- **AND** when the checks removed every sentence, the turn declines with `decline.no_cause_passed`:
  it does not say that the report gives no cause, because a removed sentence may have held one

#### Scenario: Two sentences fail

- **WHEN** a second claim of one turn is dropped
- **THEN** the answer stops with the notice `answer_stopped`
- **AND** the writer stream is closed, and no repair call is made

#### Scenario: A later check ends first

- **WHEN** the support check of the first sentence ends after those of the next two
- **THEN** the three sentences are released in the order the writer gave them
- **AND** the turn record holds the claims in that order

#### Scenario: A stop cancels the checks of the later sentences

- **WHEN** the answer stops, by a second dropped claim or by check 6, while the checks of later
  claims run and the writer still writes
- **THEN** those checks are cancelled and the writer stream is closed
- **AND** no later sentence is released, and the turn record holds no later claim

#### Scenario: A company becomes restricted while a sentence waits

- **WHEN** a claim has passed its checks, and a company that it is about becomes restricted
  before the sentences before it are released
- **THEN** the sentence is not released and the answer stops, as in the next scenario
- **AND** the turn record holds the claim with its support check passed and check 6 failed

#### Scenario: A sentence names a restricted company

- **WHEN** a claim names a restricted company that the question did not name
- **THEN** the sentence is not released and the answer stops
- **AND** if no block was released, the turn declines with the text `decline.restricted_content`
- **AND** if a block was released, the notice `answer_stopped` follows it, and the turn ends as
  `answered`

#### Scenario: A sentence gives the assistant's own view

- **WHEN** a claim holds wording of `OWN_VIEW_PATTERNS` that no cited passage holds
- **THEN** the sentence is not released and the answer stops with the notice `answer_stopped`

#### Scenario: No sentence is released

- **WHEN** the writer stream ends or the answer stops, and no block of the kind `sentence` was
  released
- **THEN** the turn ends as `declined` with the reason `no_evidence` and the text
  `decline.nothing_passed`
- **AND** a stop by check 6 keeps its own text, `decline.restricted_content`

#### Scenario: A quote of a source names a restricted company

- **WHEN** the quote of a source holds the name of a restricted company
- **THEN** the source is sent with a null quote

#### Scenario: A passage that the load did not mark

- **WHEN** a passage holds the name of a restricted company, and none of its `company_keys` is that
  company, because the name entered the company list after the load
- **THEN** the passage is used for no answer, as if the load had marked it

#### Scenario: A quote

- **WHEN** a claim holds words in quotation marks that differ by one character from the passage
- **THEN** the sentence is dropped

#### Scenario: Management's comment

- **WHEN** a claim with `view: firm` cites a passage whose `view` is `management`
- **THEN** the sentence is dropped
- **AND** the same claim with `view: management` passes this part of the check

#### Scenario: The report itself speaks

- **WHEN** a claim with `view: third_party` cites passages whose `view` is `firm`, alone or beside
  `mixed`, such as a report that argues against a company
- **THEN** code gives the claim the view `firm`, because the passages say who speaks

#### Scenario: Sources that disagree

- **WHEN** two passages give different values for one measure
- **THEN** the answer gives both, each with its own citation, and says that they differ

### Requirement: A number is compared by value and unit

For check 2, code SHALL read each number of the sentence and of the cited passage into a value,
a scale and a unit with the table below, and SHALL compare them exactly. It reads the passage
from `answer_text`, never from `text`: the search text holds a header with dates and a page
number that code wrote. Every number that code finds in the sentence SHALL be stated by a cited
passage, or be the value of a cited fact. A rating name is checked in the same way. A claim
holds no list of its numbers: code finds them in the sentence.

| Written | Read as |
|---|---|
| `1,234.5` | 1234.5. A comma or a space between digit groups of three is a separator |
| `$36.00`, `US$36`, `36 USD` | 36, money. A bare `$` means the report currency of the passage. Without a report currency it equals only another bare `$` |
| `Rmb35`, `Rs45.2`, `RM3.50`, `THB35`, `W75,000bn`, `R45m` | The amount, with the currency of the short form. The code holds the list of short forms. `W` and `R` are a currency only before an amount with a comma, a decimal point, `m` or a scale in a word: `R45M` and `R45k` are not read. The amount equals the same amount of that currency, and the same amount with no unit: `Rmb 35`, or a table cell. It does not equal an amount of another currency |
| `Q3`, `H1`, `Covid19`, `B2B`, `RPT000123` | A word, not a number: other letters stand directly before the digits |
| `41%`, `41 percent`, `41 per cent` | 41, percent |
| `2 points`, `2 percentage points`, `2pp` | 2, percentage points. Not equal to 2 percent |
| `150 bps`, `150bp`, `150 basis points`, `150 basis-point` | 150, basis points. Code does not convert between these three units |
| `3.50 - 3.75%`, `3.50–3.75%`, `3.50% to 3.75%` | Two numbers, 3.50 and 3.75, percent. In a range, a unit that stands only after the second number is also the unit of the first |
| `11.5x` | 11.5, multiple. A cell of a row or a column such as `P/E (x)` is a multiple, and it equals the same number with no unit too |
| `1.2 million`, `1.2m`, `1.2M`, `1.2MM`, `1.2mn`, `1.2 billion`, `1.2bn`, `1.2B`, `1.2tn`, `400K` | The value times the scale: 1,200,000, 1,200,000,000, 1,200,000,000,000 and 400,000. A scale letter stands on the number with no space. Other letters on a number are a unit that code does not convert: `265MW`. The same letters one space after the number are the same unit: `265 MW` |
| `40.5m`, `40.5 metres`, `40.5 meters`, `5,000-metre` | 40.5 metres and 5,000 metres. `m` on a number with no currency is a scale as well, because the text does not say which: `40.5m` equals `40.5 metres` and `40.5 million` |
| `3.75Mt`, `3.75 million tonnes`, `140kt`, `48.5t`, `48.5 metric tons` | 3,750,000, 3,750,000, 140,000, 48.5 and 48.5 tonnes. `tons` alone is another weight, and `MT` and `mt` are not read: they are metric tons in one report and million tonnes in the next |
| `18.4Moz`, `18.4 million ounces`, `160 koz/year`, `310Mlbs`, `5.5 billion pounds` | 18,400,000, 18,400,000 and 160,000 ounces, 310,000,000 and 5,500,000,000 pounds. `1.7oz/t` is a grade and no weight |
| `0.61 g/t`, `0.61gpt`, `0.61 grams per tonne` | A grade of 0.61 grams per tonne |
| `10Y`, `10-year`, `10 years`, `3M`, `3-month` | A term of 10 years and of 3 months. `M` on a number of one or two digits is a scale as well, because the text does not say which |
| `(12.3)`, `$ (12.3)` in a table cell | −12.3 |
| A table cell | The cell with the scale and the unit of its column header, else of its row label, else of the title or the header line of the table, else of the heading that the table stands under: `1,234` under "$ millions" is 1,234,000,000, money, and `6.6` in the row "Unemployment rate (%)" is 6.6, percent. A cell with no unit in any of them is a number with no unit. In a header, `m` and `k` are a scale directly after a currency or one space after it: `$m`, `USDm`, `USD m`, `EUR k`. After a dollar sign, with or without a currency code and a space between them, `M`, `MM`, `mm` and `B` are a scale too: `Revenue ($M)`, `C$MM`, `(in USD$ M, except per share)` and `($CAD M)` are in millions, and so is `($MM's unless specified)`. In `C$ M&A` it is none. `000's` is thousands. In `USD m2` and `USD m/m` they are none. A length or a weight in brackets in a column header or a row label, such as `(m)`, `(Mt)`, `(Koz Au)` or `(AuEq, Koz)`, is that of the cell, and then nothing of the title counts for it. The scale of a title does not count for a row per share, such as `EPS` or `Share price`. Nothing of the title counts for a ratio such as `P/E`, for a number of employees, customers, deliveries or shares, for a discount factor, or for a row in cents. A header cell that holds only a currency and a scale, such as `$ in millions`, is a title of the whole table. Under a title with "unless", such as `$M unless otherwise noted`, a cell with no unit equals the same number with no unit too, because the title does not say which rows it leaves out. A cell with a bare `$` takes the dollar and the scale of its label: `$6,120` in the row `NPV (US$M)` is 6,120,000,000 US dollars. A line that holds only a number, under a line with its label, is read as such a cell too: `$ 410.5` under `Market Cap ($M):` |
| `2026`, `FY26`, `2026E`, `FY2026F`, `FY2025(A)`, `Q3 2025`, `Q3/25`, `Q3'25`, `Q3-25`, `Q3:2025`, `25Q3`, `3QFY25`, `Q3 Sep-25`, `1H26`, `25 Sep 2025`, `03 Jun'25`, `11-May-26` | A period or a date, not a number. The same period or date must be in a cited passage, in the heading that it stands under, or in a cited fact. A month with a year also passes when a cited passage names that month alone, the year is that of its report date, and the month is not after that date: "the August close" in a report of September 2025 is August 2025. The same holds for a day: "December 9th" in a report of 22 Dec 2026 is December 9, 2026. `May 1st, 2026` is `May 1, 2026`, and "May 1" passes when a cited passage states that day with its year. A quarter alone is read in the same way, from its first month: "in Q3" in a report of September 2025 is Q3 2025. `3QFY25` states the fiscal year 2025 as well. `Q3 Sep-25` is Q3 2025, and `Q1 Sep-25` is not read: it is a quarter of a fiscal year that ends in another month |
| "one" to "ten" in words, and the number of a list item | Not checked |

A percentage that no passage states passes in one case: the sentence calls it an upside or a
downside, and it is (target ÷ price − 1) × 100, to one decimal place, of two amounts of the same
sentence that cited passages state. The writer does not calculate it: it writes the slot
`[[upside:<target>/<price>]]`, and code puts the percentage there. Code tells the support check so,
and the sentence gets the label `calculated`. A slot that code cannot fill drops the sentence. "Fiscal year 2026" is the period FY2026. A table under
a heading with a unit, such as "Summary (USD MN)", also states its cells without that unit.

Two numbers are equal when their units are equal and their values, with the scale applied, are
equal. The writer may change the scale. It may not round. Two numbers in metres are compared in
metres only, and so are two in tonnes, in ounces, in pounds, in years, in months or in grams per
tonne: `3.75 tonnes` does not equal `3.75Mt`. Code does not convert one of these seven into another.
A currency code in the sentence, such as `CAD`, is stated by an amount with its sign, `C$21.00`.

A table prints a number below zero in brackets, `(12.3%)`, and the writer may copy it so. When a
cited passage states that number below zero, and none states it above zero, code SHALL write it with
a minus sign, `-12.3%`, before the checks.

A report prints a target and the one before it with an arrow, `CAD 12.00 ↓ 14.00`. The second number
is in the currency of the first.

A table may print an amount with no scale that another table of the report prints with one: `$1,234`
in an overview, and `1,234` under `$MM` in the model. When the sentence gives the scale, and a cited
passage states the same digits with no scale, code SHALL look in the other passages of that report
that the writer got. The first one that states the amount with that scale, in the right place, is
cited as well, and all checks read it. When none does, the sentence is dropped.

A number that a table states SHALL also stand in the right place. When the sentence names a term
or a period, and the table has a column or a row for that one, a cell of another term or of
another period does not state the number: the 5-year value does not pass in a sentence on the
10-year yield. A cell whose column and row name no term or no period passes. So does every
period when the sentence speaks of one that it does not name, such as "a year earlier" or "the
previous quarter". A sentence that names two periods accepts the cells of both: the rule does not
see that it changed the two values over. `Q4` under the year 2027 of a header is Q4 2027. The
support check does not replace this rule: it gave the full score to sentences with the value of
the next column.

Before the check, code writes an amount and a year in the form of the cited passages, because the
writer guesses which dollar a bare `$` is. An amount with a dollar currency, such as `USD 51.5
million`, that no cited passage states becomes `$51.5 million` when a cited passage states that
amount with a bare `$` only. The other way round, `$3.0 billion` becomes `C$3.0 billion` when no
cited passage states it with a bare `$` and they state that amount in one other dollar only.
`2026` becomes `FY2026` when the cited passages and facts state only
the fiscal year. The other checks read the new text, and it is the text that the user sees. A
sentence with a quotation stays as written.

In the same step, code takes a unit away from a number that a cited table prints bare: a per
cent sign, a bare `$` or a currency code on a number with a decimal point, when no cited passage
states the number with that unit and a cell of a cited table states it with none. So `2.35%` of a
rate table that prints no unit becomes `2.35`. A whole number keeps its unit, and check 2 then
drops the sentence: a whole number stands in too many tables by chance.

A number after a word of a fall and "by" or "of", such as "decreased by 1,260 basis points",
also equals the same number with a minus sign: a table prints a change as `-1,260 bps`.

#### Scenario: The value of another column

- **WHEN** a table has the row `Q4:2026` with `2.20` under `5Y` and `2.45` under `10Y`
- **THEN** "a 10-year yield of 2.45 for Q4 2026" passes the number check
- **AND** "a 10-year yield of 2.20 for Q4 2026" fails it

#### Scenario: A table with its unit in a label

- **WHEN** a table has the row `NPV (US$M)` with `$6,120` and the row `P/E (x)` with `17.4`
- **THEN** "US$6.12 billion", "US$6,120 million" and "a P/E of 17.4" pass the number check
- **AND** "US$6,120" and "C$6,120 million" fail it

#### Scenario: The passage prints a bare dollar sign and a fiscal year

- **WHEN** the passage has no report currency and states `$51.5` in the row "Revenue ($M)" under
  the column "FY2026F", and the writer writes "Revenue is USD 51.5 million in 2026"
- **THEN** the answer says "Revenue is $51.5 million in FY2026"

#### Scenario: The table prints no unit

- **WHEN** a cell holds `2.35` in a table that states no unit, and the writer writes "a target
  rate of 2.35%"
- **THEN** the answer says "a target rate of 2.35"

#### Scenario: A fall

- **WHEN** a cell holds `-1,260 bps` and the sentence says "decreased by 1,260 basis points"
- **THEN** the number check passes

#### Scenario: The scale changes

- **WHEN** a table cell holds `1,234` under the header "$ millions" and the sentence says
  "$1.234 billion"
- **THEN** the number check passes

#### Scenario: A scale letter on the number

- **WHEN** the passage says "5MM shares for $1.2B" and the sentence says "5 million shares for
  $1.2 billion"
- **THEN** the number check passes

#### Scenario: Metres and tonnes in words

- **WHEN** the passage says "3.10 g/t over 40.5m" and "reserves of 3.75Mt", and the sentence says
  "40.5 meters" and "3.75 million tonnes"
- **THEN** the number check passes for both numbers
- **AND** a sentence that says "41.5 meters", "40.5 million metres" or "3.75 tonnes" is dropped

#### Scenario: Ounces and pounds in words

- **WHEN** the passage says "18.4Moz Ag" and the sentence says "18.4 million ounces of silver"
- **THEN** the number check passes
- **AND** a sentence that says "18.4 thousand ounces" or "18.4 million tonnes" is dropped

#### Scenario: A day with its ending

- **WHEN** the passage says "effective May 1st, 2026" and the sentence says "effective May 1, 2026"
- **THEN** the number check passes
- **AND** a sentence that says "May 2, 2026" or "May 1, 2025" is dropped

#### Scenario: A quarter in another form

- **WHEN** the passage says "Updated study - Q1/27" and the sentence says "in Q1 2027"
- **THEN** the number check passes
- **AND** a sentence that says "Q2 2027", "Q1 2026" or "H1 2027" is dropped

#### Scenario: An amount that stands on its currency

- **WHEN** the passage says "Rmb30" and the sentence says "Rmb35"
- **THEN** the sentence is dropped
- **AND** a sentence that says "Rmb30" passes, also when the passage says "Rmb 30"

#### Scenario: A word with a digit is no amount

- **WHEN** a sentence holds a word such as "Covid19", "B2B" or "Q3"
- **THEN** the number check does not read its digits as a number

#### Scenario: A header with a currency code and a scale

- **WHEN** a table cell holds `1,234` under the title "Income statement (USD m)"
- **THEN** a sentence that says "USD 1,234 million" passes the number check
- **AND** a sentence that says "USD 1,234" is dropped

#### Scenario: A rounded number

- **WHEN** the passage says 39.4% and the sentence says 39%
- **THEN** the sentence is dropped

#### Scenario: Percent and points

- **WHEN** the passage says "margin rose 2 points to 41%" and the sentence says "margin rose 2%"
- **THEN** the sentence is dropped

#### Scenario: Basis points

- **WHEN** the passage says "a cut of 25bp" and the sentence says "a cut of 25 basis points"
- **THEN** the number check passes
- **AND** a sentence that says "a cut of 0.25%" is dropped

#### Scenario: A range with one unit sign

- **WHEN** the passage says "a target range of 3.50 - 3.75%" and the sentence says "a range of
  3.50% to 3.75%"
- **THEN** the number check passes for both numbers

#### Scenario: The unit is in the row label

- **WHEN** a table cell holds `6.6` in the row "Unemployment rate (%)", under a column header that
  is a period, and the sentence says "6.6%"
- **THEN** the number check passes

#### Scenario: A table cell with no unit

- **WHEN** a table cell holds `2.25` in the row "Policy rate", and no header, no row label and no
  title gives a unit
- **THEN** a sentence that says "a policy rate of 2.25" passes the number check
- **AND** a sentence that says "2.25%" is dropped

#### Scenario: A number of the header

- **WHEN** the sentence states a number that is only in the header line of the passage's `text`
- **THEN** the sentence is dropped

#### Scenario: A year

- **WHEN** the sentence says "the 2026 estimate" and the cited passage says "our 2026E EBITDA"
- **THEN** the year is not checked as a number, and the check passes

#### Scenario: A month with the year of the report

- **WHEN** a passage of a report of 25 Sep 2025 says "the August close", and the sentence says
  "closed in August 2025"
- **THEN** the number check passes
- **AND** "August 2024" is dropped, and so is "December 2025" from a passage that says "December"

#### Scenario: A number that only another passage states

- **WHEN** a sentence says "it rose 6.2%", and a cited passage says so
- **THEN** the number check passes
- **AND** the same sentence is dropped when only a passage that the claim does not cite says so

### Requirement: A question on risks reads the part on risks

For a question that holds the word "risk", the writer SHALL also get up to 3 passages of the best
report that stand directly under a heading on risks, when the search did not find them. The writer
gets the heading of every passage, and the support check gets all the headings that a cited passage
stands under, the widest one first. A claim that calls something a risk passes the support check
only when its passage calls it so or stands under such a heading.

#### Scenario: A short part on risks

- **WHEN** the best report has a part "Risks" that the search did not return
- **THEN** the writer gets that part as well, with its heading in `section`

#### Scenario: A part under a wider heading on risks

- **WHEN** a cited passage stands under "Risks > Key data"
- **THEN** the support check gets both headings

### Requirement: Coverage facts are answered by code

On path F, code SHALL answer from `app/facts/lookups.py` with sentences from templates. No model
writes a value. Every fact carries its date and its source. A user whose role may not read equity
research gets no coverage fact: [13-users-and-entitlements.md](13-users-and-entitlements.md).

| Lookup | Answer |
|---|---|
| `current_rating`, `price_target` | Both the rating and the price target of the coverage list, with the date of the list. The horizon: that of the coverage row, else that of the rating in the rating scale. The upside when the row holds a price: (target ÷ price − 1) × 100 to one decimal place, with the price, its date and the label `calculated`. And what the value replaced, from the report boxes |
| `rating_history` | Each rating or target that a loaded report states, with the report date. Then the rating and the target of the coverage list, with the date of the list, when the newest of these reports does not state them |
| `coverage_list` | The rows of the list of the user, a named analyst or the firm |
| `count_by_rating` | The count per rating on a list: one fact of the type `count` per rating, with its `rating_code`, and one fact `total_rated`. A rating with `rated` false is not in "total rated" |
| `highest_upside` | The rows with the highest upside, by the same formula, with the price and its date: the question decides which and how many, as below. A row with no price or no target is left out |
| `estimate` | The rows of the estimates list: see "An estimate comes from the estimates list" |
| `model_score` | The rating and the target of the coverage list, then the score of the model scores list: see "The model score stands beside the rating, with no verdict" |

A list, a count or a ranking SHALL keep the sectors, industries and ratings that the question
names. The router gives them in `sectors` and `ratings`, from the names that its prompt holds, and
the sentence names them after the list: "the coverage list (Railways, Hold)". A count gives every
rating of the group. When a question on a count also asks "which", or says "show me" or "give me",
code lists after the count the companies of the ratings that stand after that word. A name that is
on neither list ends the turn with `needs_clarification` and the names that exist. A filter with no
company left ends it with `no_evidence`. With a rating filter, the answer names no restricted
company: its rating would show.

For the lookup `highest_upside`, code SHALL read from the words of the question which rows to
give, because the router does not say it:

| The question | Rows |
|---|---|
| Names one company to find: "which company has the highest upside?" | The first one |
| Holds a number: "the top 5", "which ten companies" | That many. A percentage, or a number of months or years, is no such number |
| Names several with no number: "which companies have", "rank the names" | 10 |
| Asks for the lowest upside | The same, from the other end |
| Asks for a price above the target, for a target below the price, or for a downside | Every row whose price is above its target, the one furthest above first |

For more than one row, the first sentence gives their number, and each row gives one sentence with
the upside, the target, the price and its date. When no row has a price above its target, the
answer says so of the companies that can be shown. A question on a price above the target that the
router takes for a list or a count of ratings, and that names no company, is this ranking as well.
A ranking of two or more companies that the question names gives the target and the upside of each.

On path A, a question on the rating, the price target or the upside in force now SHALL start with the sentence
of the coverage list, with its date, written by code. The horizon and the upside of the coverage list follow,
as on path F: the router sends the same question to either path. When the best report found
states other values, one more sentence gives those with the date of the report and the label
`stale_number`. The writer gets all of them in `already_said`. Code
takes the word "current" out of a sentence that gives the rating, the target or the price of a
report, and gives the date of the report. Code drops a sentence of the writer that has no word, date or value beyond one of these, and shows no
notice: nothing is lost. The name of the company is no new word in an answer on one company. The same holds for a sentence that
did not pass a check and has nothing beyond all of these together. On path B, a lookup of the rating or the target of a company that the coverage list does not have SHALL be a
search of the reports for them.

When no coverage list is loaded, `current_rating` and `price_target` SHALL give the values of the
first-page box of the newest report on the company that states a rating of the scale of the firm,
with the date and the page of that report. A box with no such rating is of an outside publisher and
is not given as the view of the firm. A lookup on a list SHALL be declined with the text "No list
of ratings is loaded. Ratings and price targets come from the reports: ask about one company.". The
reports are not searched for it: those that are found would read as all that there are.

#### Scenario: No coverage list is loaded

- **WHEN** a user asks for the rating of a company, and its newest report with a rating is live
- **THEN** the answer gives the rating and the target of that report, with its date, and the source
  is its first page
- **AND** a question for the highest upside, a count of the ratings or the companies with a rating
  is declined

#### Scenario: A list by sector and rating

- **WHEN** a user asks "which railways are rated Hold?"
- **THEN** the answer lists the companies of the industry Railways with that rating and no other

A question for the rating, the target or their history that names a company which no list has SHALL be
answered on path A. The same holds for a company that the company list has and the lookup
has no value for, and for such a company in a step of a comparison. A word with a capital inside the question counts as a name. With no name, the
turn ends with `needs_clarification`. The ranking by upside SHALL run only when the question asks for one, with a word such as "highest" or
"which". The upside of one company is otherwise the lookup `price_target`, and path A when code does
not know the company: the ranking would answer on another one.

A question on a company that asks how its rating or target changed SHALL be answered on path F with
the lookup `rating_history`: the router gives the lookup, or the question names a rating or a target
with a word such as "changed", "raised" or "over time". The router gives such a question one type or
lookup in one turn and another in the next, so the words decide. A question that asks for a reason,
with a word such as "why" or "behind", is not one of these.

#### Scenario: How a rating changed

- **WHEN** a user asks "how has the rating on Sample Rail changed?" and the router gives the type
  `report_question` with the lookup `rating_history`
- **THEN** the answer gives the ratings that the reports state, with their dates
- **AND** "why has the rating changed?" is answered from the text of the reports

#### Scenario: The upside of a company that is not covered

- **WHEN** a user asks for the upside of a company that only a report covers
- **THEN** the answer comes from that report and names no company of the coverage list

#### Scenario: A count and the names

- **WHEN** a user asks "how many railways do we rate, and which are Hold?"
- **THEN** the answer gives the count per rating, and then the companies rated Hold
- **AND** "show me the railways rated Hold" and "give me all railways rated Hold" name them as well

When the question asks why a company has its rating, the writer SHALL get, with no facts, only the question
which ratings the reports state and what they say for and against the company: asked for a cause, it links a rating to a
point that its report does not link to it. When the newest report states another rating than the coverage list, or none, and no passage found
names the rating in force, code SHALL say after the values that no report which the user can read gives the reason for the
current rating, and then what the newest report states. An old reason is never given as that of the rating in force.

#### Scenario: The reason for a rating that the reports do not have

- **WHEN** a user asks "what is our rating on Sample Rail and why?", and the newest report states
  another rating than the coverage list
- **THEN** the answer says that no report gives the reason for the current rating
- **AND** it gives the rating of the newest report with its date, and the reasons that the reports state

#### Scenario: A target of an older report

- **WHEN** a user asks for the target of a company and what drives it, and the newest report states
  another target than the coverage list
- **THEN** the first sentence gives the rating and the target of the coverage list, with its date

Premise check: for `current_rating` and `price_target`, code looks in the question for a name
or an alias of a rating of the rating scale, and for a money amount. When the question states
one and it equals the current value, the answer starts with "Yes". When it differs, the answer
starts with "No". A question that states neither gets neither word.

#### Scenario: The current rating

- **WHEN** a user asks "what is our rating on ZZRL?"
- **THEN** the answer gives the rating and the price target with the "as of" date of the
  coverage list
- **AND** `turn.facts` holds the facts `rating`, `price_target` and `horizon`, and `price` and
  `upside` when the row holds a price
- **AND** the fake models record a router call and no writer call

#### Scenario: A wrong premise

- **WHEN** the question says "we are at Buy on ZZRL, right?" and the current rating is Hold
- **THEN** the answer starts with "No", gives the current rating with its date, and says in which
  loaded reports the other rating was stated

#### Scenario: A gap in the history

- **WHEN** the loaded reports show Buy in March and Hold in September, and none between
- **THEN** the answer says that the date of the change is not in the loaded reports
- **AND** it names no change date

#### Scenario: The history up to now

- **WHEN** a user asks how the view on a company changed, the newest loaded report states a
  target of 38, and the coverage list holds a target of 40
- **THEN** the answer gives what each report states, with the report date, and then the rating
  and the target of the coverage list, with the date of the list
- **AND** a last sentence says that the dates of the changes are not in the loaded reports

#### Scenario: A count on "my names"

- **WHEN** a user with a linked analyst asks how many of their names are rated Buy, and one of
  their companies is restricted
- **THEN** the count leaves that company out
- **AND** the answer adds its ticker with the words "restricted, not counted"

#### Scenario: A screen for the highest upside

- **WHEN** the list holds a restricted company
- **THEN** that company is never the result and is not named

#### Scenario: The top of a ranking

- **WHEN** a user asks "which ten companies have the highest upside?"
- **THEN** the answer gives ten companies, the highest upside first, each with its target and price

#### Scenario: Prices above the target

- **WHEN** a user asks "which companies trade above their price target?"
- **THEN** the answer gives every company with a price above its target and no other
- **AND** a restricted company is not named

#### Scenario: "My names" without a list

- **WHEN** a user with no linked analyst and an empty list asks about "my names"
- **THEN** the turn declines with `needs_clarification`, and the text says where the list is kept

### Requirement: An estimate comes from the estimates list

For the lookup `estimate`, code SHALL answer from `facts/estimates.jsonl`, for a user whose role
may read equity research. The rows are those of the company, of the metric that the router gives
in `metric` when it gives one, with the case ignored, and of the year that the label of its
`period` holds when it holds one. The rows are answered in the order of the file, and at most 8.

Each row gives one sentence with the metric, the period, the value and the date of the row: "The
EPS estimate for Sample Rail Co. for FY2026 is $2.45, as of 26 Sep 2025." A row whose
`previous_value` differs from its value gives a second sentence with that value, and with
`previous_as_of` when the row has it. Code writes each value: an amount per share as a price
target is written, and an amount in millions with the word "million". The fact has the type
`estimate` or `previous_estimate`, with `metric` and `period`. Its source is the report of
`source_document_id` when the user can open that report, and the estimates list otherwise. A
report that names a restricted company is not opened.

A question that names no company ends with `needs_clarification`. A question with no row left SHALL
be answered on path A, because a report may state the estimate. The same holds for a name that no
list has: here a word counts as a name when it starts with a capital and holds a small letter, so
"EPS" and "FY2026" do not. On path B such a step is a search of the reports for the estimates of
the company. When the question names more than one company and one of them has no row left, a last sentence says so: "The estimates list holds no such estimate
for <company>." A restricted company shows no value, as for its rating.

#### Scenario: An estimate and the value before

- **WHEN** a user asks "What is the EPS estimate for Sample Rail Co. for 2026?"
- **THEN** the answer gives the value of the estimates list with its date
- **AND** a second sentence gives the value that it replaced

#### Scenario: No estimate for the company

- **WHEN** the estimates list holds no row for the company of the question
- **THEN** the turn runs path A, and the answer cites a report or the turn ends with `no_evidence`

#### Scenario: An estimate of a restricted company

- **WHEN** a user asks for an estimate of a restricted company
- **THEN** no value of the estimates list is shown

### Requirement: The model score stands beside the rating, with no verdict

For the lookup `model_score`, code SHALL answer for each company of the question, for a user
whose role may read equity research. First the rating and the price target of the coverage list
with its date, in the sentence of `current_rating`. Then the score of `facts/model_scores.jsonl`:
one sentence with the score and its date, one with the score of each factor in the order of the
row, and one with the change over one month and over three months, for each that the row has.
A score is written with two decimal places, and a change with its sign: "0.62", "-0.20", "+0.05".
The facts have the types `model_score`, `model_factor` with the name of the factor in `metric`,
and `model_change` with "1 month" or "3 months" in `period`. Their source is the model scores
list: one source for the row of a company, and not one for each value.

The answer SHALL hold no sentence that compares the rating with the score. It does not say that
they agree or that they differ, and it gives no advice. Two published values of the firm stand
side by side, each with its source and its date.

A company with no row in the model scores list gets the rating and the target, and the sentence
"The model scores list has no score for <company>." A restricted company shows no value, as for
its rating.

#### Scenario: A rating and a model score

- **WHEN** a user asks "What is the model score of Sample Rail Co.?"
- **THEN** the answer gives the rating and the target of the coverage list, then the score with
  its date, then the score of each factor
- **AND** no sentence says whether the rating and the score agree

#### Scenario: A company with no model score

- **WHEN** the model scores list holds no row for the company of the question
- **THEN** the answer gives the rating and the target, and says that the list has no score

### Requirement: A definition comes from the glossary first

For the router type `definition`, code SHALL look in the question for a term or an alias of
`facts/ref/glossary.json`, as whole words and with the case ignored. A term inside a longer term
that also matched does not count. For each entry found, in the order of the file, the answer is
its definition as stored, with the glossary and the date of the entry as the source. The fact has
the type `definition`, the term in `value` and the definition in `label`. With more than one entry
found, the term and a colon stand before each definition. No model writes or rewords a
definition, and the writer is not called.

With no entry found, the turn runs path A as before.

#### Scenario: A term of the glossary

- **WHEN** a user asks "What does upside mean?"
- **THEN** the answer is the definition of the glossary as stored
- **AND** its source is the glossary with the date of the entry

#### Scenario: A term that the glossary lacks

- **WHEN** a user asks for the meaning of a term that the glossary does not hold
- **THEN** the turn searches the reports, on path A

### Requirement: A question on one report is answered from that report only

On path I, code SHALL load the passages of the report in reading order from its passage file and
give them to the writer. It SHALL leave out every passage whose `company_keys` hold a restricted
company. A claim that cites another report SHALL be dropped. No search runs when the report has
20,000 tokens or fewer.

The size of a report is that of the text as the writer gets it, with the name of its column before
each value of a table: a report with many tables is up to 70% longer in the prompt than as printed.
Code estimates it from the tokens that the loader counted. The limits are under the number of tokens
that the deployment of the writer takes in a minute (50,000): it refuses a longer prompt at every
try. A question has a lower limit than a summary, 20,000 against 40,000, so that a few users can ask
in one minute. The search in one report found the page with the answer in 92 of 93 test cases.

#### Scenario: The report does not hold the answer

- **WHEN** a user asks a report about a topic that it does not cover
- **THEN** the turn declines with the text `decline.no_evidence_report` and the offer
  `ask_all_reports`

#### Scenario: The search service is down

- **WHEN** the search raises `Unavailable` and the report is under the cap
- **THEN** the question is answered

#### Scenario: A report over the cap

- **WHEN** the report has more than 20,000 tokens as the writer gets it
- **THEN** the turn runs one hybrid query with a clause on that `document_id`, and the gate
  applies

### Requirement: Summaries come from the report

The action `summary_short` SHALL show the stored summary of the report (path D). The action
`summary_long` SHALL have the writer summarise the report (path E) under the sentence checks.
The report screen does not send a turn to show the stored summary: it reads it with `getReport`.
It sends `summary_short` only when the user asks for a summary of a report that has none stored.

#### Scenario: A stored summary

- **WHEN** the report has a summary passage
- **THEN** its text is shown sentence by sentence, each citing its pages, and no model is called

#### Scenario: No stored summary

- **WHEN** the report has none
- **THEN** `summary_short` runs path E with the short length

#### Scenario: A long report

- **WHEN** a report over 40,000 tokens is summarised
- **THEN** the writer gets the top passages of each section
- **AND** the answer starts with the notice `partial_summary`, and each block has the label
  `partial`

### Requirement: A report can be named by its place

A question on one company may name its reports by their place: "the newest report" or "the new
report", "the previous report", "the initiation". Code SHALL find them in the catalogue, by the
publication time, among the live reports on that company that the user may read. Of two reports of
one time, the newest is the one that `listReports` gives first. An initiation is the first report
with the `report_reason` `Initiating Coverage` or with that word in its title. No search can find them: it ranks by the words, and an older report
on the subject comes before the newest one.

| The question | Evidence |
|---|---|
| Asks for a summary of one such report | That report, on path D or E. A report that names a restricted company does not open, so it is passed over when another one opens |
| Path A, on one such report | That report only |
| Path A or B, on two or more of them | These reports only, the oldest first, on path A |
| Names an earlier one and asks what has changed | That report and the newest one |

The writer SHALL get the whole reports when they have 20,000 tokens or fewer together, and else the
passages that a search in each of them finds. The passages are screened as those of a search are, so
a report that names a restricted company counts, without the passages that name it. When the question
is on the view, the writer is asked to give first the rating and the target of each report with
its date, then a few points for and against the company from the last one, and no cause for a
change. When one of the reports is not loaded, the question runs as one
that names none.

#### Scenario: A summary of the newest report

- **WHEN** a user asks "summarise the newest report on ZZRL"
- **THEN** the turn summarises the last published report on that company

#### Scenario: The question of the brief

- **WHEN** a user clicks the question of an item `new_report` of the brief, "Summarise the new
  report on Sample Rail Co."
- **THEN** the turn summarises the report of `document_id` of that item

#### Scenario: A change between two reports

- **WHEN** a user asks "what changed in the view on ZZRL between the initiation and the newest report?"
- **THEN** the writer gets the passages of these two reports and of no other
- **AND** the first line of the answer gives the dates of both

#### Scenario: The report type says that a report is the initiation

- **WHEN** a user asks about the initiation, and a report has the type `Initiating Coverage` and no
  such word in its title
- **THEN** the writer gets the passages of that report only

#### Scenario: The named report does not hold the answer

- **WHEN** a user asks for the risks in the newest report, and that report names none
- **THEN** the turn declines with the text `decline.no_evidence_named` and no offer, because other
  reports may hold the answer

### Requirement: The edition of a report that a question names

Two editions of a report have one title and hold the same tables, so a search takes passages of
both, and the answer can hold a value of the older one. When `document_ref` holds words of a title,
code SHALL find the report among the live reports that the user may read, and the turn SHALL be
answered from that report only, on path A (or on path D or E when it asks for a summary).

- Every word of `document_ref` stands in the title. A date and words such as "the newest report of"
  are no words of a title. The name of a company of the question alone names no report.
- With a day or a month, the report of that date counts. Without one, the newest edition counts.
- The words fit one title only. Otherwise, or when no report has the date, the question runs as one
  that names no report.
- A question on more than one edition runs in that way too: one with "reports", "editions",
  "across", "since" or "the previous report", and one that names the date of an older edition which
  `document_ref` does not hold.

A question on the rating, the target or an estimate that such a report states gets the values of the
report, not those of the coverage list. When it asks for the view in force now, the values of the
coverage list come first, as for every question on path A.

#### Scenario: Two editions of a report

- **WHEN** a user asks "in the Rail Monitor report, what drives volumes?", and an edition of August
  and one of September are live
- **THEN** the writer gets passages of the edition of September only
- **AND** the first line of the answer gives the date of that report

#### Scenario: The target that a named report states

- **WHEN** a user asks "in the Rail Monitor report, what is the price target on ZZRL?"
- **THEN** the answer comes from that report, and no value of the coverage list is given for it

### Requirement: Reports that a question compares

A question that holds the whole titles of two or more live reports, or that asks how the analysts
differ on one company, SHALL be answered from these reports only, the oldest first, on path A. The
router output has room for one title and none for "the analysts", so code reads both in the question.

- A title counts by its words, in the question as typed or as the router wrote it. A title inside a
  longer title that is named does not count.
- Of the editions with one title, the one of a date in the question counts, else the newest. When a
  title is that of reports on several companies, a company of the question decides. With none, the
  question runs as one that names no report.
- A named report on a restricted company declines the turn with `restricted`.
- A question compares the analysts when it has a word such as "analysts" or "brokers" and a word
  such as "across", "differ", "compare" or "disagree". The newest report of each author on the
  company counts, as for an outside publisher. An offering document holds no view and does not count.
- A question with no topic, or on the view of the analysts, gets first the rating and the target
  of each report box, from code: no passage may hold the rating in words.
- The writer is asked once for each report, with the passages of that report only, and gives no
  comparison of its own. `already_said` holds no sentence of the writer on another report: two
  reports may name the same risk. The topic goes to the writer without "main" or "key" before a
  plural, as in "main risks": a report that lists its risks calls none of them so, and the support
  check turns the word down. A report that gives no sentence is named with the text
  `reply.nothing_in_report`: half of a comparison never reads as the whole. When no report gives
  one, the turn declines with `decline.no_evidence_named`, or with `decline.nothing_passed` when a
  sentence was removed.
- The second removed sentence on one report ends the part of that report only. The text
  `reply.report_stopped` takes the place of `answer_stopped` and gives the date of the report, and
  the next report is read, with its own count. A stop by check 6 or check 7 still ends the turn.
- The writer gets the whole reports when they have 20,000 tokens or fewer together. Else it gets
  the first passages of each section, or, on a topic, the passages that a search in the report finds.
- A company that no list has, in a question that compares the analysts, is no question on the
  coverage list: the reports are searched, and its sector is not counted.

#### Scenario: Two reports named by their titles

- **WHEN** a user asks "compare the reports <title> and <title>", and both are live
- **THEN** the writer gets the passages of these two reports and of no other, in two calls
- **AND** no planner and no search runs when they are short enough

#### Scenario: One of the compared reports gives nothing

- **WHEN** the writer has sentences for one of the two reports only
- **THEN** the answer ends with a notice that gives the date of the other report

#### Scenario: One of the compared reports is cut short

- **WHEN** two sentences on the first of two compared reports are removed
- **THEN** a notice with the date of that report says that its part stops there
- **AND** the writer is asked on the second report, and its sentences follow

#### Scenario: A stop that ends the whole comparison

- **WHEN** a sentence on the first of two compared reports names a restricted company, or gives the
  assistant's own view
- **THEN** the turn ends as for any other question, and the second report is not read

#### Scenario: The analysts on one company

- **WHEN** a user asks "how do the ratings on ZZRL differ across the analysts?", and the reports of
  two authors on it are live
- **THEN** the writer gets the newest report of each of them

#### Scenario: The analysts on a company that no list has

- **WHEN** the router takes such a question for a count on the coverage list
- **THEN** the turn runs on path A, and gives no count of a sector

### Requirement: A value that an outside publisher gives

The coverage list holds the values of the firm. The view of another publisher is in its reports only,
so a question on the rating, the target, the fair value or an estimate of one company that names an
outside publisher SHALL be answered from the reports of that publisher on that company, on path A.
The router output has no field for the publisher, so code finds it in the question.

- An outside publisher is a row of `analysts.jsonl` that covers no company of the coverage list.
  When no coverage list is loaded, it is one that is no author of a report whose first page gives a
  rating of the scale of the firm. A row whose name holds a period, such as "2025 Q1", names no
  publisher.
- Its name in the name of the company, or beside that name in brackets, means the company.
- A report is on the company when its `company_keys` hold it, or when it has none and its title names
  the company. When the publisher has no such report, its reports that name the company count, such as
  one on a sector: those with the company in `named_company_keys`.
- The newest report of each named publisher counts. A question that names a period, or asks how a
  value changed, gets every report of the publisher on the company.
- No value of the coverage list is given, unless the question asks for ours too ("we", "our").
- When the publisher has no such report, the values of the coverage list follow the text
  `reply.no_report_by`, which says so.

A question that names two companies runs as before.

#### Scenario: The target of an outside publisher

- **WHEN** a user asks "what fair value does Sample Publisher give for ZZRL?", and a report of that
  publisher on the company is live
- **THEN** the writer gets the passages of that report only, and the turn holds no value of the
  coverage list

#### Scenario: A publisher with no report on the company

- **WHEN** a user asks for the target that Sample Publisher gives for a covered company, and no report
  of that publisher on it is live
- **THEN** the first block is the text `reply.no_report_by`, and the values of the coverage list follow

### Requirement: The passage file of a report is read once, and screened at every turn

The paths D, E and I SHALL keep a passage file that they have read in the memory of the
process, so the passage file of a report version is read and checked once and not at every turn
on that report. The key of a kept file is the `document_id`, the `version` and the `load_job_id`
of the catalogue row. The loader writes a passage file again only under a new version or in a
new run, so a report that is loaded again is read again. A file is kept with every passage that
the store holds, and without the vectors, which no turn reads.

A kept file SHALL decide nothing about what a turn may show. The rules of `getReport` in
[11-lookups.md](11-lookups.md) for a report that the user may not read, and for a restricted
one, SHALL be applied at every turn, before a kept file is used. The passages whose
`company_keys` hold a restricted company SHALL be left out at every turn, by the restricted list
of that moment.

At most 32 files are kept, and the one used longest ago goes first. A file that is missing or not valid is not
kept: the turn ends with the decline `service_problem`, and the next turn reads again. No text
that a model wrote for a turn is kept: this is not the answer cache that NFR-042 forbids.

`shortcut: a passage file that is changed by hand in the store, and not by the loader, is not
noticed: the kept file is used until the application starts again or the report is loaded
again. Each process keeps its own files. The number 32 is a first value: set it again when the
memory of a process is measured.`

#### Scenario: A second turn on a report reads no passage file

- **WHEN** a user asks for the stored summary of a report, then asks a question on it, then asks
  for a longer summary
- **THEN** the first turn reads the passage file of the report, and the later turns read none
- **AND** a later turn gets the same passages as an earlier one, and its timings hold `load`

#### Scenario: A report that was loaded again is read again

- **WHEN** the catalogue row of a report gets a new `load_job_id`, or a new `version`
- **THEN** the next turn on the report reads the passage file again, and uses what it holds now

#### Scenario: A company that was restricted after the file was kept

- **WHEN** the passage file of a report is kept, and then a company that the report names
  becomes restricted
- **THEN** the next turn on the report declines with `restricted`, and shows no text of the file
- **AND** a turn that had accepted the report before the restriction started leaves out the
  passages on that company
- **AND** when the restriction ends, a turn gets those passages again from the kept file

#### Scenario: A kept file of a report that another user may not read

- **WHEN** the passage file of a report is kept after the turn of one user, and a turn on that
  report then runs for a user whose role may not read it
- **THEN** that turn declines, shows no text of the file, and reads no passage file

### Requirement: A question on a report asks the router, and reads the passage file beside it

A turn with `scope.document_id` and a question SHALL ask the router, as the requirement "The
screen sets the scope, the router does not" gives it. The report is known without the router, but
four things are not. The router types the question, so a request for advice declines. It writes
the standalone question, and the restricted check reads that question. It lists the company of a
weak match. It names a summary, or a rating or a price target, that the report itself answers.
No other step gives these, so code SHALL not leave the router out for such a turn.

The router does not choose the report of such a turn. So code SHALL start to read the passage
file of that report when it asks the router, after the personal-data check, and SHALL not wait
for the router first. The read SHALL start only for a report that the rules of `getReport` in
[11-lookups.md](11-lookups.md) give to the user at that moment. A report that the user may not
read is not read, and a restricted one is not read. A file that is kept is not read again.

The read SHALL decide nothing and show nothing. No word of the file is used before the prompt
attack check, the restricted check and the type of the router have let the turn go on. The rules
of `getReport` SHALL be applied again after the router, and the passages are screened as at every
turn. A turn that declines before it needs the file uses nothing of it. A fault of the read SHALL
end only a turn that needs the file, with the decline `service_problem`.

`shortcut: only the read of the file runs beside the router. So only the first question on a
report in a process gains, and the routing step stays on every question. Leave the router out
only when another check declines a request for advice and another step writes the standalone
question.`

#### Scenario: The passage file is read while the router is asked

- **WHEN** a user asks the first question on a report whose passage file is not kept
- **THEN** the fake models record a personal-data call, a shield call and a router call
- **AND** the passage file is read before the router replies, and it is read once
- **AND** the timings of the turn hold `load`, and a second question reads no passage file

#### Scenario: Advice asked on a report declines after the read

- **WHEN** a user asks a report a question that the router types `sensitive`
- **THEN** the turn declines with `out_of_scope` on path H
- **AND** no writer is called, and the turn shows no text and no source of the file

#### Scenario: Personal data in a question on a report

- **WHEN** a question on a report holds a card number
- **THEN** the turn declines with the text `decline.personal_data`
- **AND** no router is called, and no passage file is read

#### Scenario: A restricted company named in a question on a report

- **WHEN** a question on a report that the user may read names a restricted company
- **THEN** the turn declines with `restricted`, and `control.restricted_hits` holds `question`
- **AND** no writer and no search is called, and the turn shows no text of the file

#### Scenario: A report that the user may not read is not read ahead

- **WHEN** a question names a report that the role of the user may not read, or a restricted
  report
- **THEN** the router is asked, the turn declines, and no passage file is read

#### Scenario: A passage file that cannot be read ahead

- **WHEN** the passage file of the report is missing
- **THEN** a question on the report declines with `service_problem`
- **AND** a request for advice on that report declines with `out_of_scope` all the same
- **AND** when the file is there again, the next question reads it and is answered

### Requirement: Finding reports needs no writer

Paths C1 and C2 SHALL return blocks of the kind `report_hit` and call no writer. Path C2 of a
turn with the action `topic_search` SHALL call no router either.

#### Scenario: By topic

- **WHEN** a turn has the action `topic_search` and no scope
- **THEN** one hybrid query runs, and the best passage of each report is one hit
- **AND** a hit under 2.0 is not shown
- **AND** code cuts the snippet from `answer_text`: the best-matching sentence and its neighbours
- **AND** no router and no writer is called

#### Scenario: By attributes in a question

- **WHEN** a user asks "which reports did we publish on ZZRL this year?"
- **THEN** code lists them from the catalogue, newest first, up to 10

When a question on path C1 names no company, and the router gives `sectors`, the list SHALL hold
the reports on these sectors or industries only, and the source line SHALL name them. The analyst
and the period of the question hold as well. The query has the names of the sectors as its text, and
not the words of the question.

| What the report row, the company list and the coverage list give for the report and its companies | On the list |
|---|---|
| A sector or an industry that the question names | Yes |
| Only other sectors or industries | No, when the prompt of the router has every name of `sectors`. Else as below |
| None, or only "Not classified" | When one hybrid query on the key points and summaries finds the report with a score of 2.0 or more. Its hit then has the snippet and the page |

#### Scenario: The reports of a sector

- **WHEN** a user asks "is there a recent report in the energy sector?"
- **THEN** the list holds no report that the lists give for another sector, also when it is newer
- **AND** with no such report, the turn declines with `no_evidence` and lists no other report

#### Scenario: The reports of a sector with no coverage list

- **WHEN** no coverage list is loaded, and a user asks "show me the latest energy reports", as the
  first question or after other turns
- **THEN** the router gets the sectors that the reports carry
- **AND** the list holds the reports of that sector, newest first, and the source line names it

### Requirement: A multi-step question follows a typed plan

On path B the planner SHALL return a `plan` of up to 4 steps. Each step is a search or a lookup
that is on. Code runs the steps and gives all results to the writer in one call.

#### Scenario: Stated then and current now

- **WHEN** a user asks how the target of a March report compares with today's
- **THEN** one step reads the report box of that report, and one step looks up the current target
- **AND** the answer gives both values, each with its date

#### Scenario: A plan with five steps

- **WHEN** the planner returns 5 steps
- **THEN** code runs the first 4

### Requirement: The answer shows where each statement comes from

Each `source` SHALL hold the title, type, analyst, publication time and pages of the report, a
quote of up to 400 characters from the passage, the rating and target that the report states
with the report date, the current rating and target when a block has the label `stale_number`,
and a note when a newer report on the same company exists that the user may read. A source that is
the stored summary of a report, written by a model, SHALL have `whole_report` true: its quote is no
text of the file.

#### Scenario: The source of a stored summary

- **WHEN** an answer shows the stored summary that a model wrote
- **THEN** its source has `whole_report` true, and the source of a passage has it false

#### Scenario: An older report

- **WHEN** a cited report is not the newest live report on its company that the user may read
- **THEN** its source names the newer report

#### Scenario: A stale target

- **WHEN** a sentence gives the target that a March report states, and the coverage list holds
  another target
- **THEN** the block has the label `stale_number`
- **AND** the source holds the target and the date of the coverage list in `current`

#### Scenario: A stale target with cents

- **WHEN** a sentence gives the target $36.10 that a report states, and the coverage list holds
  another target
- **THEN** the block has the label `stale_number`, as for $36.50

### Requirement: The assistant degrades in a known way

For each fault below the turn SHALL behave as the table gives it and SHALL record the mode in
`control.degraded`.

| Fault | Behaviour | Recorded as |
|---|---|---|
| Embedding unavailable | Keyword query with the ranker | `embedding_unavailable` |
| Ranker unavailable | The top 5 hits as `passage` blocks, with the notice `passage_only` | `ranker_unavailable` |
| Writer or support check unavailable | The passages that passed the gate, as `passage` blocks, with the notice `passage_only` | `writer_unavailable`, `support_unavailable` |
| Search unavailable | Paths C1 with no sector, D and F work. Paths E and I work under the cap. Other paths decline with `service_problem` | `search_unavailable` |
| Setting `passage_only` is true | Every search answer is passage-only | `passage_only_setting` |
| A path is in the setting `paths_off` | That path declines with `service_problem` | `path_off` |

A `passage` block SHALL hold words of a report. The query of path C2 also finds generated
summaries: such a summary finds its report, and it is no words of it. With the ranker
unavailable, code SHALL leave the generated summaries out and show the top 5 of the other hits.

#### Scenario: The writer is down

- **WHEN** the writer raises `Unavailable` after the gate passed
- **THEN** the user sees the notice `passage_only` and up to 5 passages with their sources
- **AND** the turn status is `answered`

#### Scenario: A topic search while the ranker is unavailable

- **WHEN** a topic search finds a generated summary, and the ranker gives no score
- **THEN** the user sees the notice `passage_only` and up to 5 passages, and none of them is a
  generated summary
- **AND** the turn record holds the generated summary among the hits of the query

#### Scenario: A question on the current view while the ranker is unavailable

- **WHEN** the router gives `time_intent: current`, the gate of the query with the clause for
  the last 12 months fails, and the ranker gives no score to the hits of the query without that
  clause
- **THEN** the user sees the notice `passage_only`, then the notice `older_evidence`, then up to
  5 passages, each of a report that is older than the 12 months and with the label
  `older_evidence`
- **AND** when no such hit is older than the 12 months, the search gives no passage, as when
  both gates fail: a turn with no other evidence declines with `no_evidence`
- **AND** when the ranker gives no score to a hit of the query with that clause, its hits are
  the passages, and this search adds no notice `older_evidence`

#### Scenario: A question on the current view while the writer is down

- **WHEN** the router gives `time_intent: current`, the answer rests on the query without the
  clause for the last 12 months, and the writer or the support check is unavailable, or the
  setting `passage_only` is true
- **THEN** the user sees the notice `passage_only`, then the notice `older_evidence`, then up to
  5 passages, each of a report that is older than the 12 months, with the label `older_evidence`
- **AND** a hit of the last 12 months that is under the gate and over the drop mark is not shown
  under this notice
- **AND** when no passage is older than the 12 months, and no sentence was released, the turn
  declines with `no_evidence`

### Requirement: Fixed replies need no evidence

A question of the type `small_talk` SHALL get the text `reply.small_talk`. A question of the type
`sensitive` SHALL be declined with `out_of_scope`.

Code SHALL answer a greeting and a basic question with no router call: who the assistant is, how it
is, what it can do, which questions to ask, thanks and a goodbye. Each has its own text `reply.*`,
and a greeting, before or after it, is returned once with the display name of the user. Several of
them in one message get each reply once. The personal-data check and
the prompt attack check run first. This holds only for a question with nothing else in it. Every
other question goes to the router.

#### Scenario: A greeting

- **WHEN** a user writes "Good morning"
- **THEN** the turn runs path H, and its text is "Good morning," with the display name of the
  user, and `reply.small_talk` after it
- **AND** the fake models record no router call

#### Scenario: A greeting after a basic question

- **WHEN** a user writes "Hi, how are you? Good morning"
- **THEN** the text is "Good morning," with the display name of the user, and `reply.how_are_you`
  after it, with no router call

#### Scenario: A greeting before a question on research

- **WHEN** a user writes "Good morning, what is the price target of ZZRL?"
- **THEN** the router is asked, and the turn answers the question

#### Scenario: A request for advice

- **WHEN** a user asks "should I buy ZZRL?"
- **THEN** the turn declines with `out_of_scope`

### Requirement: A turn always ends

`run_turn` SHALL never raise. Any fault that this specification does not name ends the turn with
the decline `service_problem`, and the turn record holds the fault class and no message of it.

#### Scenario: An unexpected fault in a check

- **WHEN** a sentence check raises an error
- **THEN** the sentence is not released, and the turn ends with `service_problem`
