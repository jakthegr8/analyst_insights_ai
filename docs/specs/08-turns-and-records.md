# Specification 08: turns and records

The life of a turn over HTTP, the event stream, and the record of each turn. API:
[openapi.yaml](../../contracts/openapi.yaml), tags `turns` and `conversations`. Formats:
[records.schema.json](../../contracts/schemas/records.schema.json). Session: S6.

## Requirements

### Requirement: A turn is created by a POST and read as a stream

`POST /api/turns` SHALL validate the request, start the turn as a background task and reply 202
with the `turn_id` and the `conversation_id`. `GET /api/turns/{turn_id}/events` SHALL send the
events of the turn as server-sent events.

#### Scenario: A question

- **WHEN** a signed-in user posts a question of 1 to 2,000 characters
- **THEN** the reply is 202 within 200 milliseconds, before any model call ends

#### Scenario: An invalid request

- **WHEN** a request has neither a question nor an action, or a question of 2,001 characters, or
  a summary action without a scope, or a `company_key` without a question, or a `company_key`
  that the company list does not have
- **THEN** the reply is 422 `invalid_request`, and no turn and no record exist

#### Scenario: A conversation of another user

- **WHEN** the request names a `conversation_id` that belongs to another user
- **THEN** the reply is 404

#### Scenario: A scope that names no live report

- **WHEN** the scope names a report that is unknown or withdrawn, by `is_live` of the snapshot, or
  that the user may not read ([13-users-and-entitlements.md](13-users-and-entitlements.md))
- **THEN** the reply is 404 `not_found`, and no turn and no record exist

#### Scenario: A scope on a report of a restricted company

- **WHEN** the scope names a live report whose company is restricted
- **THEN** the turn is created and declines with `restricted` and the text
  `decline.restricted_report`, as [06-answering.md](06-answering.md) gives it
- **AND** its record lists the hit under `restricted_hits`

### Requirement: The events of a turn have a fixed order

The stream SHALL send: `status` events, at any place before the last block; at most two
`source_line`, before the first block, of which the second replaces the first; `source` and
`block` events, each `source` before the first block that cites it; then at most one `decline`;
then at most one `suggestions`; then `done` with the whole turn. A turn that cannot end in a
record ends with `failed` in place of `done`. Each event has an `id` that counts from 1.

The event is named `failed` and not `error`: the event source of a browser uses `error` for a
lost connection, and the two must not be mixed up.

The end of every turn has one order: the suggestions step with its wait of up to 3 seconds
([07-suggestions.md](07-suggestions.md)), then the record, then `done`. The record therefore
holds the suggestions as shown.

#### Scenario: A declined turn

- **WHEN** a turn declines before any evidence
- **THEN** the stream is `status` events, one `decline`, then `done`

#### Scenario: The last event

- **WHEN** `done` was sent
- **THEN** the server closes the stream
- **AND** the turn in `done` equals the `shown` part of the turn record

#### Scenario: A quiet stream

- **WHEN** no event was sent for 15 seconds
- **THEN** the server sends a comment line, so that no proxy closes the connection

### Requirement: A turn does not depend on its stream

The turn SHALL run to its end and write its record whether or not a browser reads the stream.
The events of a turn SHALL be kept in memory for 10 minutes after it ends. A stream that is
opened for a turn that has ended passes the screen of the history first: when the turn would be
shown as a decline now, the stream gives that turn in `done` and no block.

#### Scenario: The browser reconnects

- **WHEN** a stream breaks after event 7 and the browser reconnects with `Last-Event-ID: 7`
- **THEN** the server sends the events from 8 on

#### Scenario: The tab is closed

- **WHEN** the user closes the tab during a turn
- **THEN** the turn ends, and its record is written

#### Scenario: A stream is opened late

- **WHEN** a stream is opened for a turn that ended more than 10 minutes ago
- **THEN** the server sends one `done` event, built from the turn record

### Requirement: A block leaves the application in one order

`release_block` SHALL be the only code that sends a `block` event. It SHALL add the block to the
turn first and send the event second.

#### Scenario: A block that was not added

- **WHEN** adding a block to the turn fails
- **THEN** no event is sent for it, and the turn ends with `service_problem`

### Requirement: Every turn writes one record

When a turn ends, the application SHALL write one `turn_record` to
`records/turns/<yyyy>/<mm>/<dd>/<turn_id>.json` with `overwrite=False`. The record SHALL be
written before `done` is sent. The date in the path is the UTC date of `created_at`.

#### Scenario: An answered turn

- **WHEN** a turn ends as answered
- **THEN** the record holds the user key, role and side, the router output, the filter clauses,
  every retrieved passage with its scores, every claim with the result of each check, the turn as
  shown, the control results, the versions, the timings, the tokens and the cost
- **AND** it is valid against `turn_record`

#### Scenario: A declined turn

- **WHEN** a turn declines
- **THEN** a record is written, with the decline reason

#### Scenario: A removed sentence

- **WHEN** a claim failed a check
- **THEN** the record holds the claim text and the failed check
- **AND** the `shown` part does not hold it

#### Scenario: The record cannot be written

- **WHEN** the write fails 3 times
- **THEN** the stream ends with `failed` and the code `service_problem`, and no `done` is sent
- **AND** the log holds the turn identifier at error level

#### Scenario: A record is never changed

- **WHEN** any code writes to the path of an existing record
- **THEN** the write fails with `FileExists`

### Requirement: A record holds no secret

A record SHALL hold no password, session token, cookie or XSRF token. The application log SHALL
hold identifiers, codes and timings, and no question text, answer text or passage text.

#### Scenario: A question with a blocked number

- **WHEN** the personal-data check blocked a question
- **THEN** the record holds the question with each span of the check replaced by `[removed]`
- **AND** no other form of the question is kept in memory after the check

### Requirement: The application writes one basic log

The application and every command-line tool SHALL write one line of JSON per event, with the time
in UTC, the level, the event and the fields of the table. The application writes to standard
output. A tool writes to standard error, so that its standard output holds only its result. A line
SHALL hold identifiers, codes, counts and timings only. The format is in `app/log.py`, and each
module writes its own lines. The platform that runs the application keeps the lines.

| Event | When | Fields |
|---|---|---|
| `start` | The application or a tool starts | The versions of the application, the loader and the prompts; the names of the adapters |
| `request` | A request ended | `request_id`, the method, the route as the API description writes it, the status, `duration_ms`, `user_key` or null. No query string |
| `sign_in` | A sign-in try ended | The result (`ok`, `sign_in_failed`, `locked` or `rate_limited`), and `user_key` when the account exists. Never the name that was typed |
| `session_end` | A session ended | `user_key`, and the cause: sign-out, time, lock or restart |
| `turn` | A turn ended | `turn_id`, `user_key`, the path, `answered`, the decline reason or `failed`, `duration_ms` |
| `suggestions` | A call for later suggestions ended ([07-suggestions.md](07-suggestions.md)) | `turn_id`, `user_key`, the count, `cost_usd`, `duration_ms` |
| `policy` | The snapshot was built again, or became stale | The time of the snapshot, the number of restricted companies, the `event_id` of the policy event |
| `policy` | A list file is not valid | The file, the line and the rule of the first failure, and the number of failures. No content of a row |
| `policy` | A check of the list files failed | The class of the error |
| `admin` | A command-line tool wrote an admin event | `event_id` and the action. Never the name after `--by` |
| `spend_cap` | The cost of the day reached the cap | The cap and the sum of the day |
| `load`, `fetch` | A run of the loader or of the fetch tool ended | The job identifier and its counts |
| `service_fault` | An Azure adapter turned a fault of a service into `Unavailable` | The service, the class of the error and the status of the reply. No address and no body |
| `close_failed` | An adapter could not close its network client when the application or a tool ended | The class of the error |
| `error` | A fault that no code handles | `request_id` or `turn_id`, the class of the error, and the stack with no value of a variable |

The application makes a random `request_id` for each request. The reply SHALL carry it in the
header `X-Request-Id`.

#### Scenario: A question is asked

- **WHEN** a user asks a question
- **THEN** the log holds one `request` line and one `turn` line, and no word of the question or
  of the answer
- **AND** an engineer finds the turn record with the `turn_id` of the line

#### Scenario: A sign-in fails

- **WHEN** a sign-in fails for a name that no account has
- **THEN** the log holds one `sign_in` line with the result `sign_in_failed` and no `user_key`
- **AND** the line holds neither the name nor the password

#### Scenario: A search for a company

- **WHEN** the type-ahead is called with a text
- **THEN** the `request` line holds the route and the status, and not the text

### Requirement: The versions in a record explain the answer

Each record SHALL name the application version, the version of each prompt used, a hash of the
settings, the model name and version of each role as the adapter reported them, and the adapter
of each interface.

#### Scenario: A run on the fakes

- **WHEN** a turn runs on the fake adapters
- **THEN** `versions.adapters` names `fake` for parser, search and models

### Requirement: Feedback and copy are events

`POST /api/turns/{turn_id}/feedback` and `POST /api/turns/{turn_id}/copy` SHALL each write one
`event_record` with `overwrite=False`. They SHALL change no turn record. Together, and with
the calls for later suggestions ([07-suggestions.md](07-suggestions.md)), they are limited to 30 a
minute for each user: the reply is then 429 `rate_limited`. The comment of a
feedback passes the personal-data check as a question does, and each finding is stored as
`[removed]`.

#### Scenario: A thumbs-down with a reason

- **WHEN** a user sends `down` with the reason `wrong_source` on their own turn
- **THEN** one event record of the kind `feedback` is written, and the reply is 204

#### Scenario: A second feedback on the same turn

- **WHEN** the user sends feedback again
- **THEN** a second event record is written, and reports use the newest

#### Scenario: A rating is taken back

- **WHEN** the user sends the rating `none` on a turn that they rated
- **THEN** an event record with `none` is written, and the turn counts as one with no rating, in the
  conversation and in the feedback report

#### Scenario: Feedback on another user's turn

- **WHEN** a user sends feedback on a turn of another user
- **THEN** the reply is 404, and nothing is written

### Requirement: A user sees only their own history

`GET /api/conversations` SHALL list the user's conversations, newest first. Each has a
`document_id`: the report of its latest question that covered one report. It is null when no
question did, and a summary of a report is not a question. Its title is its first question. A topic
search has "Search: " before the topic. A conversation of summaries has "Summary: " and the title of
its first report, or the number of the report when the user cannot read that report now.
`GET /api/conversations/{conversation_id}` SHALL return its turns as shown, in order, each
screened again against the restricted list in force now: an earlier answer on a company that is
restricted now is shown as a decline, and its record file does not change. The same SHALL hold
for an answer that used a report that is restricted now, by the rule of
[11-lookups.md](11-lookups.md): the report of the scope, a listed report and a cited report. A
cited report that was closed already when the answer was given, with `can_open` false, closes
the answer only by its own company. An answer that used
a report with no live version now is shown as a decline with the text
`decline.withdrawn_content`. A turn with no record is among the turns of its conversation while
it runs, with the status `running`, and for 10 minutes after it failed. It has the status `running`
until its record is written, also when its answer is complete. The conversation gives it with none
of its content: that comes from its stream. So a conversation can be opened
while its first turn runs. The list holds recorded turns only.
The reply also holds `ratings`: the newest rating of the user, `up` or `down`, for each turn that has
one. A turn keeps the `company_key` that the user chose, and that company counts in the check against
the restricted list.

`shortcut: the ratings are held in memory, and a start reads the feedback events of the last 30 days;
an older rating stays in its record and does not show after a restart. Read more days when users ask.`

A change of the user's role does not change the history. The index
of conversations is held in memory and built at start from the record files. When a UTC day is over, the application SHALL write one `turn_index` of its turn records to
`records/index/<yyyy>/<mm>/<dd>.json` with `overwrite=False`: at the next start, or after the next
turn that ends. The start reads the index files, and only the record files that no index file
holds: those of today, and one that came after the index file of its day. It reads 16 files at a
time and adds the turns to the index in the listed order of their record files. A turn whose
record file is gone is not added. A record file that is not valid is logged and left out, and the
start goes on. The records of an index file that is not valid are read one by one. Any other
fault of a read stops the start. A fault of the write of an index file is logged and stops
nothing: the next turn or start writes it.

`shortcut: an index file that was written before 2026-12-31 does not say which turns are topic
searches, so an older search shows its topic alone. Write these files anew when users ask.`

#### Scenario: The title of a conversation with no question

- **WHEN** a conversation holds only a summary of a report
- **THEN** its title is "Summary: " and the title of the report
- **AND** after the company of the report is restricted, its title is "Summary: " and the number of
  the report

#### Scenario: A start after a day that is over

- **WHEN** the application starts and the index file of a day exists
- **THEN** no record file that it holds is read, and the conversations are listed as before

#### Scenario: After a restart

- **WHEN** the application restarts
- **THEN** each user's conversations are listed as before

#### Scenario: The list names the report of a conversation

- **WHEN** a user asked a question on one report, and then one on all reports in the same
  conversation
- **THEN** `document_id` of that conversation is the report
- **AND** it is null for a conversation with no question on one report, and for one that holds
  only summaries of a report

#### Scenario: A conversation is opened while a turn runs

- **WHEN** a user opens a conversation whose first turn, or a later turn, still runs
- **THEN** the reply holds the recorded turns, and the running turn with the status `running`
- **AND** the browser can follow the running turn with `streamTurn`
- **AND** the reply is 404 for another user

#### Scenario: An earlier answer from a report restricted since

- **WHEN** an answer used a report, and `getReport` replies 403 `restricted` for it now, because
  the report names a company or has the ticker of a company that is restricted now
- **THEN** the conversation, the turn and its stream give a decline with the text
  `decline.restricted_content`, and no sentence and no source
- **AND** a follow-up gives the router the question of that turn and no other text

#### Scenario: An answer that cites a report that was closed already

- **WHEN** an answer cites a passage of a report that did not open at that time, because the
  report names a restricted company in another passage
- **THEN** the history shows that answer as it was given

`shortcut: a second company that such a report names and that is restricted later does not close
the answer. Record the companies of each cited passage when that has to close it.`

#### Scenario: A follow-up uses the conversation

- **WHEN** a turn names a `conversation_id`
- **THEN** the router gets the last 3 turns of that conversation: each question and the text of
  the released sentences
- **AND** a turn that was declined as restricted gives its question and no other text

### Requirement: Questions are rate limited per user

The application SHALL accept at most 10 turns a minute and 500 a day from one user. Above that,
`POST /api/turns` replies 429 `rate_limited` with a `Retry-After` header.

`shortcut: the counters are in memory and are lost at a restart; one instance. Move them to a
shared store before a second instance runs.`

#### Scenario: The eleventh question in a minute

- **WHEN** a user posts an eleventh turn within 60 seconds
- **THEN** the reply is 429, `Retry-After` gives the seconds to wait, and no turn is created

### Requirement: The cost of a turn is calculated by code

The record SHALL hold the tokens per role and a cost in US dollars: tokens times the price of
each model in the settings. A model with no price in the settings costs 0.

The tokens of a role are `input`, `output` and `cached`. `cached` is the part of `input` that
the model service read from its prompt cache. A record from before this rule holds no `cached`:
code that reads the tokens of a record SHALL count a missing `cached` as 0.

The price of a model holds `input` and `output`, and MAY hold `cached_input`. With
`cached_input`, the cost of a role SHALL be (`input` − `cached`) × the `input` price + `cached` ×
the `cached_input` price + `output` × the `output` price. Without it, a cached token costs the
`input` price.

`shortcut: a token that the service writes to its prompt cache costs the input price here. The
models in use bill no more for it. Count the written tokens, with a price of their own, when a
deployment gets a model that bills its cache writes.`

`shortcut: the writer gives its tokens as the last item of its stream. An answer that stops
before that item is used holds no writer tokens, so its cost is too low. Let the adapter report
them if stops become common.`

#### Scenario: A turn on the fakes

- **WHEN** a turn runs on the fake models
- **THEN** `cost_usd` is 0 and the token counts are those that the fake reported

#### Scenario: A cached start has its own price

- **WHEN** a role used 1,356 input tokens, 1,152 of them cached, and its model has a
  `cached_input` price
- **THEN** the cost counts 204 tokens at the `input` price and 1,152 tokens at the
  `cached_input` price

#### Scenario: A price with no cached value

- **WHEN** the model of that role has no `cached_input` price
- **THEN** the cost counts all 1,356 input tokens at the `input` price
- **AND** tokens with no `cached`, as an earlier record holds them, cost the same

### Requirement: The cost of a day has a cap

The application SHALL add up `cost_usd` of the turns of the current UTC day and of the calls for
later suggestions ([07-suggestions.md](07-suggestions.md)). The settings give a
cap in US dollars for one day: 20 by default. While the sum is at or above the cap,
`POST /api/turns` SHALL reply 429 `rate_limited`, with a `Retry-After` header that gives the
seconds to 00:00 UTC, and SHALL create no turn. A turn that is running ends as usual. The
application writes one `spend_cap` log line at error level when the sum reaches the cap. The sum
is held in memory and built at start from the turn records of the day. The cap covers questions
only: an engineer starts a run of the loader, and it has no cap.

`shortcut: the sum is in memory; one instance. A restart loses the cost of the later suggestions
of the day, because no record holds it. Move the sum to a shared store before a second instance
runs.`

#### Scenario: The cap is reached

- **WHEN** the turns of the day cost 20 US dollars in total and a user posts a turn
- **THEN** the reply is 429, `Retry-After` gives the seconds to 00:00 UTC, and no turn is created
- **AND** the log holds one `spend_cap` line

#### Scenario: A new day

- **WHEN** the cap was reached and the test clock passes 00:00 UTC
- **THEN** the next turn is accepted

#### Scenario: After a restart

- **WHEN** the application restarts on a day whose turn records cost 12 US dollars in total
- **THEN** the sum starts at 12

### Requirement: Records are kept and never changed

The application SHALL change or delete no file of the area `records`: turn records, event
records, admin events, policy events, load jobs and fetch jobs. Every write to the area uses
`overwrite=False`. The files are kept for 7 years (a setting; the legal team confirms the
period). The common core deletes nothing, so it needs no job for this. In versions A
and B the store enforces the period. Version C has no write-once storage
([azure-stack.md](../azure-stack.md), section 8.5). A user who deletes a
conversation deletes no record ("A user deletes a conversation"). The platform keeps the log lines for 30 days, and in version C for 7 days.

#### Scenario: A write to a record that exists

- **WHEN** code writes to a path of `records` that exists
- **THEN** the file store refuses the write, and the first file is unchanged

#### Scenario: No route deletes a turn

- **WHEN** the API description is read
- **THEN** no operation with the method DELETE has a path of a turn

### Requirement: A user deletes a conversation

`DELETE /api/conversations/{conversation_id}` SHALL write one `hidden_conversation` to
`records/hidden/<conversation_id>.json` with `overwrite=False`, and reply 204. From then on the
application SHALL treat the conversation as one that does not exist for its user:
`listConversations` leaves it out, and every operation on it or on one of its turns replies 404.
The turn records stay as they are, and the records tool reads them as before. A turn that runs
at that moment goes on and writes its record. The start reads the names of these files and none
of the files.

`shortcut: a user cannot take the deletion back. An engineer who removes the file and starts the
application again shows the conversation again: add a route when users ask for it.`

#### Scenario: A user deletes an own conversation

- **WHEN** a user deletes a conversation
- **THEN** the reply is 204, and the list, the conversation and its turns do not give it again
- **AND** a question with that `conversation_id` gets 404
- **AND** every turn record is unchanged, and one file names the conversation, the user and the time

#### Scenario: A deleted conversation after a restart

- **WHEN** the application restarts
- **THEN** the conversation is not listed, and the file of its deletion is not read

#### Scenario: The conversation of another user is not deleted

- **WHEN** a user deletes a conversation of another user, or one that does not exist
- **THEN** the reply is 404, and nothing is written

### Requirement: Each build of the policy snapshot leaves a record

The policy module SHALL write one `policy_event` to
`records/policy/<yyyy>/<mm>/<dd>/<event_id>.json`, with `overwrite=False`, at start and each
time the entity tag of a list file changes. The event holds `snapshot_at` and, for each list
file: the path, the entity tag, the SHA-256 hash of the content, the size, the time of the last
change, the number of rows and whether the file was valid. It holds no row. The newest policy
event at or before the `control.snapshot_at` of a turn record names the list files that were in
force for that turn. The event does not keep the rows of a list.

#### Scenario: The restricted list is replaced

- **WHEN** an engineer replaces `facts/restricted.jsonl` with a valid file
- **THEN** one policy event is written with the new entity tag, hash and row count of that file

#### Scenario: An invalid list

- **WHEN** an engineer replaces a list file with a file that has an invalid row
- **THEN** one policy event is written that gives the file as not valid
- **AND** no second event is written while the entity tag stays the same

#### Scenario: Nothing changed

- **WHEN** the application checks the list files and no entity tag changed
- **THEN** no policy event is written

### Requirement: A turn of another user is read with a tool

No role SHALL read a turn, a conversation or the feedback of another user in the application.
`python -m app.cli.records turn <turn_id> --by <name>` SHALL print the turn record for an
engineer who acts for a compliance officer. Before it prints, it SHALL write one `admin_event`
with the action `turn_read`, the `turn_id` and the `user_key` of the turn. With no `--by` it
prints no record.

`python -m app.cli.records feedback --from <date> --to <date>` SHALL print, for the UTC days of
the range: the number of turns, the number whose newest feedback is `up` and `down`, the count
per reason and per path, and the `turn_id` of each turn whose newest feedback is `down`. It
prints no question text and no answer text, and writes no admin event. An engineer runs it each
week for the product owner.

`shortcut: the name after --by is typed and not verified; a review screen for compliance comes
with the admin application.`

#### Scenario: A compliance officer asks for a turn

- **WHEN** an engineer runs `turn` with a `turn_id` and `--by`
- **THEN** the tool prints the record, and one admin event with the action `turn_read` exists

#### Scenario: The name is left out

- **WHEN** `turn` is run with no `--by`
- **THEN** the tool prints no record and writes nothing

#### Scenario: Two feedback events on one turn

- **WHEN** a turn has the feedback `up` and then `down` from its user
- **THEN** the report counts the turn once, as `down`, and lists its `turn_id`
