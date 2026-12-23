# Specification 07: suggestions

Follow-up questions after an answer and starter questions on an empty screen. Formats:
[answer.schema.json](../../contracts/schemas/answer.schema.json), `suggestion_candidate` and
`suggestion`. Session: S6. Design: [suggestions.md](../suggestions.md). The company type-ahead
is a lookup: [11-lookups.md](11-lookups.md).

A suggestion is a convenience. It never delays a sentence of an answer, and a weak one is not
shown.

## Requirements

### Requirement: Follow-ups come from one model call after the answer

After the last block of an answered turn, the engine SHALL call the suggester once with the
question, the released sentences and the passages of the turn. The call SHALL return 6 to 8
candidates, each with a kind: deepen, compare, quantify or challenge. A turn of path H (small
talk) gets no suggester call: its reply rests on no passage.

#### Scenario: An answered turn

- **WHEN** a turn released at least one sentence block
- **THEN** exactly one suggester call is made, after the last block was released

#### Scenario: A small-talk reply

- **WHEN** a turn of path H released a sentence block
- **THEN** no suggester call is made

#### Scenario: A declined turn

- **WHEN** a turn ends with a decline
- **THEN** no suggester call is made, and the stream holds no `suggestions` event

#### Scenario: A passage-only answer

- **WHEN** a turn ends with the notice `passage_only`
- **THEN** no suggester call is made

### Requirement: Code filters the candidates

Code SHALL drop a candidate that fails one of these filters, in this order.

| # | Filter | Rule |
|---|---|---|
| 1 | Wording | No wording of the list `OWN_VIEW_PATTERNS` ([contracts.md](../contracts.md), section 7). At most 160 characters. One question |
| 2 | Restricted | The matching rule of [06-answering.md](06-answering.md) finds no restricted company in the text |
| 3 | Answerable | The candidate names at least one passage of this turn, or a fact type that a lookup of this release gives |
| 4 | Duplicate | Its embedding has a cosine similarity under 0.85 to the question, to every earlier question of the conversation and to every candidate kept so far |

Of the candidates that remain, code SHALL keep the first of each kind, in the order in which
the model returned them. It SHALL put those that name a company of the user's "my names" first,
keep the order deepen, compare, quantify, challenge within each group, and show the first 3.

#### Scenario: A candidate repeats the question

- **WHEN** a candidate has a similarity of 0.91 to the question just asked
- **THEN** it is not shown

#### Scenario: A candidate names a restricted company

- **WHEN** a candidate names a restricted company
- **THEN** it is not shown, and nothing says that one was removed

#### Scenario: Three kinds remain

- **WHEN** 5 candidates of 3 kinds pass the filters
- **THEN** 3 suggestions are shown, one per kind

#### Scenario: Nothing passes

- **WHEN** no candidate passes the filters
- **THEN** the stream holds no `suggestions` event

### Requirement: Suggestions never delay the end of a turn

The suggester call SHALL start when the last block was released. The server SHALL wait at most
3 seconds from that moment for the suggestions. After that the turn ends without them. The turn
record is written after the wait and holds the suggestions that were shown. Every block of the
answer is on the screen before the wait starts: only `done` comes up to 3 seconds later.

#### Scenario: The suggester is slow

- **WHEN** the suggester has not replied 3 seconds after the last block
- **THEN** `done` is sent with an empty `suggestions` list
- **AND** a late reply is thrown away

#### Scenario: The suggester is unavailable

- **WHEN** the suggester raises `Unavailable`
- **THEN** the turn ends as answered with no suggestions, and no error is shown

### Requirement: A click on a suggestion is recorded

Each shown suggestion SHALL have a `suggestion_id`. A turn that carries a `suggestion_id` and the
same text as that suggestion SHALL store the suggestion's kind in its record.

#### Scenario: The user clicks a follow-up

- **WHEN** the screen sends a turn with the `suggestion_id` and the text of a shown suggestion
- **THEN** the turn record holds `from_suggestion` with the kind

#### Scenario: The text was changed

- **WHEN** a turn carries a `suggestion_id` and another text
- **THEN** `from_suggestion` is null, and the turn runs as a typed question

### Requirement: Starters come from templates

`GET /api/starters` SHALL return up to 3 suggestions of the kind `starter` for a screen. Code
fills the templates of `facts/ref/templates.json` with the user's own companies, or with the
company of the open report. No model is called.

| Trigger | The template is used when |
|---|---|
| `always` | Always |
| `new_report_last_7_days` | A live report on one of the user's companies has a `published_at` in the last 7 days |
| `rating_change_last_7_days` | The newest report box of the last 7 days on one of them states another rating code than the box before it |

The reports of this release are loaded once. Seven days after the load, only the templates with
the trigger `always` are used.

#### Scenario: A user with a list

- **WHEN** a user with 12 companies opens the ask screen
- **THEN** the starters name companies of that list

#### Scenario: A user with no list

- **WHEN** a user has no linked analyst and an empty list
- **THEN** only templates that need no company are returned

#### Scenario: A restricted company on the list

- **WHEN** one of the user's companies is restricted
- **THEN** no starter names it

#### Scenario: A report screen

- **WHEN** the screen is `report` with a `document_id`
- **THEN** the starters are the templates of that screen, filled with the company of the report

#### Scenario: A starter on a fixed set of reports

- **WHEN** no report was published and no rating changed in the last 7 days
- **THEN** every starter comes from a template with the trigger `always`
