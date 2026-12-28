# Specification 07: suggestions

Follow-up questions after an answer and starter questions on an empty screen. Formats:
[answer.schema.json](../../contracts/schemas/answer.schema.json), `suggestion_candidate` and
`suggestion`. Session: S6. Design: [suggestions.md](../suggestions.md). The company type-ahead
is a lookup: [11-lookups.md](11-lookups.md).

A suggestion is a convenience. It never delays a sentence of an answer, and a weak one is not
shown. The user can turn the follow-up questions off.

## Requirements

### Requirement: Follow-ups come from one model call after the answer

After the last block of an answered turn, the engine SHALL call the suggester once with the
question, the released sentences and the passages that those sentences cite. When no sentence
cites a passage, the call holds the first 3 passages of the turn. Each passage goes into the
call with at most 600 characters of its text, and with a short name (`p1`, `p2` and so on) in
the place of its key. The call SHALL return 3 to 4 candidates, each with a kind: deepen,
compare, quantify or challenge. A candidate names its passages by their short names, and code
gives each name its key again.

The engine SHALL make the call only for a turn that released a sentence block, holds a passage
for the call and has no notice `passage_only`. A list of reports and a passage-only answer hold
no sentence that a model wrote, and a lookup answer (path F) rests on no passage: their
suggestions are the rule-made candidates only. A suggester with no passage to read makes a
question up. For a stored summary (path D), the stored text is the one passage of the call. A
turn of path H (small talk) gets no suggester call and no rule-made candidate, because its reply
rests on no passage: its suggestions are the starter questions of its screen. So every answered
turn can show suggestions.

The call is small on purpose. A reply that comes after the wait is thrown away. The length of
the reply is most of the time of the call, so few candidates and short names get the reply
inside the wait.

#### Scenario: An answered turn

- **WHEN** a turn released at least one sentence block and holds a passage
- **THEN** exactly one suggester call is made, after the last block was released

#### Scenario: A lookup answer

- **WHEN** an answered turn of path F shows facts and read no passage
- **THEN** no suggester call and no embedding call is made
- **AND** the rule-made candidates are shown

#### Scenario: A stored summary

- **WHEN** a turn of path D released the stored summary of a report
- **THEN** the suggester call holds the stored text as its one passage

#### Scenario: Only the cited passages go to the suggester

- **WHEN** the writer read 5 passages and the released sentences cite 2 of them
- **THEN** the suggester call holds those 2 passages, each with at most 600 characters of text
- **AND** the call names them `p1` and `p2`
- **AND** the call asks for 3 to 4 candidates

#### Scenario: A small-talk reply

- **WHEN** a turn of path H released a sentence block
- **THEN** no suggester call is made
- **AND** the suggestions of the turn are the starter questions of its screen, also when the request
  holds `suggestions: false`: they take no model call

#### Scenario: A list of reports

- **WHEN** an answered turn lists reports and released no sentence block
- **THEN** no suggester call and no embedding call is made
- **AND** a rule-made question asks for the key points of each listed report that has a title of
  its own, up to 3

#### Scenario: A declined turn

- **WHEN** a turn ends with a decline
- **THEN** no suggester call is made, and the stream holds no `suggestions` event

#### Scenario: A passage-only answer

- **WHEN** a turn ends with the notice `passage_only`
- **THEN** no suggester call is made
- **AND** the rule-made candidates are shown

### Requirement: The user can turn the follow-ups off

`POST /api/turns` takes the field `suggestions`. It is true when the request does not hold it.
When it is false, the server SHALL make no suggester call, no embedding call for suggestions
and no rule-made candidate. The turn then ends right after its last block: `done` holds an
empty `suggestions` list, and so does the turn record. The screen keeps the choice of the user
and sends the field ([09-web-ui.md](09-web-ui.md)). The screen starts with the follow-ups off,
so a turn of the screen holds `suggestions: false` until the user turns them on. The report
screen sends the summary of its summary panel (the actions `summary_short` and `summary_long`),
and the search screen sends a topic search (the action `topic_search`), with
`suggestions: false` whatever the choice is: no follow-up shows under them there. This is a rule
of those two screens. The server follows the field of the request for every action, and a
summary that a typed question asks for follows the choice of the user.

The user can turn the follow-ups on under an answer that was asked without them. The screen then
calls `POST /api/turns/{turn_id}/suggestions` (`suggestLater`). The server SHALL make the
suggestions of that turn by the rules of this specification, from its record: the sources of the
turn, with their quotes, are the passages. A turn that was shown with suggestions gives those. A
turn that may not be shown any more, and a turn that is not answered, give none. The turn record
does not change; the log holds the count and the cost, and the cost counts for the day. When the
cost of the day is spent, the list is empty. The call counts with the feedback and copy events
for the limit of 30 a minute. A turn of another user, and a turn with no record, give 404.

#### Scenario: Suggestions for an answer that has ended

- **WHEN** a turn was asked with `suggestions` false and the user calls `suggestLater`
- **THEN** the reply holds up to 3 suggestions, and a click on one is recorded with its kind
- **AND** the turn record is unchanged

#### Scenario: Suggestions for a turn that may not be shown any more

- **WHEN** the company of the turn became restricted, or the turn is of another user
- **THEN** no suggester call is made: the list is empty for the first, and the second gives 404

#### Scenario: The suggestions are off

- **WHEN** a turn is sent with `suggestions` false and releases a sentence block
- **THEN** no suggester call and no embedding call is made
- **AND** the stream holds no `suggestions` event, and `done` and the turn record hold an empty
  `suggestions` list

### Requirement: Code makes candidates by rule

For every answered turn but a small-talk reply, code SHALL make candidates with no model call
and no embedding call. They fill the places that the candidates of the model leave, so that an
answer has follow-ups also when the suggester is late, not there or not called.

A rule-made candidate is a fixed question (the texts `follow_up.*` of
[contracts.md](../contracts.md), section 7) on the first company of the turn or on a report
that the answer cites or lists. The companies and the passages of the turn are those of the suggester
call. A restricted company is never one of these companies. When neither the question nor the
answer names a company, and the passages are about one company only, code takes that company.

Code makes a question only when the lists hold what it asks for. A click on it then does not
end in a decline for a report or a value that is not there.

| Kind | Question | Made when |
|---|---|---|
| deepen | What are the key points of the report "{report}"? | One question for each report that the answer cites or lists, the cited ones first, up to 3. The role may read the report, no other such report has its title, and the turn is not itself the summary of a report (path D or E) |
| deepen | What do the latest reports say about {company}? | The turn has no passage: its answer came from a lookup. A live report on the company exists that the role may read |
| deepen | What is the price target on {company} based on? | The answer shows the price target that the coverage list holds for the company, and a live report on the company exists that the role may read |
| compare | How does the view on {company} compare with the view on {other}? | The turn has a second company, and each of the two has a live report that the role may read |
| compare | How did the rating on {company} change over time? | The report boxes state a rating for the company in more than one report, and the turn was not that lookup |
| quantify | What is the price target on {company}? | The coverage list holds the value, the role may read equity research, and the answer shows no fact of that type |
| quantify | What is the rating on {company}? | The same, for the rating |
| challenge | Which risks do the reports name for {company}? | A live report on the company exists that the role may read |

A rule-made candidate SHALL pass the filters 1 and 2 of the next requirement. Code SHALL drop
one whose text equals the question, an earlier question of the conversation or a candidate of
the model; letter case and spaces do not count. A turn with no company and no such report gets
no rule-made candidate.

Code does not embed a rule-made candidate, so the duplicate filter does not see it. Three of the
questions have a word for their topic instead: "risk" for the question on risks, "compar" for
the question on two companies, and "based on" for the question on the price target. Code SHALL
NOT make such a question when the question of the turn or an earlier question of the
conversation holds that word, with letter case ignored: the user asked about the topic already.

#### Scenario: Code makes questions on the company of the turn

- **WHEN** an answered turn names one company that has reports, ratings and a price target, and
  the suggester is not there
- **THEN** the suggestions are rule-made questions on that company, of three kinds
- **AND** no model was called for them

#### Scenario: A cited report with a title of its own

- **WHEN** the answer cites a report whose title no other report has
- **THEN** a rule-made question asks for the key points of that report, by its title

#### Scenario: Several cited reports

- **WHEN** the answer cites 3 reports that each have a title of their own, it names no company,
  and the suggester is not there
- **THEN** 3 rule-made questions are shown, one for each report

#### Scenario: The answer showed the fact

- **WHEN** the answer shows the price target of the company as a fact
- **THEN** no rule-made question asks for the price target
- **AND** a rule-made question asks what the price target is based on

#### Scenario: A rule-made question repeats a question

- **WHEN** the text of a rule-made question equals the question or an earlier question of the
  conversation
- **THEN** it is not shown

#### Scenario: The user asked about the topic already

- **WHEN** the question of the turn, or an earlier question of the conversation, holds the word
  "risks"
- **THEN** no rule-made question asks for the risks

#### Scenario: A turn with no company and no cited report

- **WHEN** an answered turn names no company, and cites and lists no report
- **THEN** code makes no candidate by rule

### Requirement: An answer has a couple of suggestions

When an answered turn has fewer than 2 suggestions, code SHALL fill the places up to 2 with the
question on the key points of a report: the newest reports first that the user may read, each
with a title that no other such report has. This holds for a small-talk reply too. The filled
questions stand after the others. They pass the filters 1 and 2 of the next requirement, and
none repeats a question of the conversation. A turn whose scope is one report gets none: the
next question there is on that report only.

#### Scenario: Fewer than two suggestions

- **WHEN** an answered turn with no scope has no suggestion or one
- **THEN** questions on the key points of the newest reports fill the places up to 2
- **AND** no question of the conversation is repeated

#### Scenario: A question on one report

- **WHEN** a turn has a report as its scope and no suggestion
- **THEN** no question on another report is shown

### Requirement: Code filters the candidates

Code SHALL drop a candidate of the model that fails one of these filters, in this order.

| # | Filter | Rule |
|---|---|---|
| 1 | Wording | No wording of the list `OWN_VIEW_PATTERNS` ([contracts.md](../contracts.md), section 7). At most 160 characters. One question |
| 2 | Restricted | The matching rule of [06-answering.md](06-answering.md) finds no restricted company in the text |
| 3 | Answerable | The candidate names at least one passage that the suggester call held, or a fact type that a lookup of this release gives |
| 4 | Duplicate | Its embedding has a cosine similarity under 0.85 to the question, to every earlier question of the conversation and to every candidate kept so far |

When the answer said that no report gives the reason for the rating in force, code SHALL also drop every
candidate, of the model or rule-made, that names the rating: the user would get the same words again. A question on how the
rating changed stays.

#### Scenario: No report gives the reason for the rating

- **WHEN** the answer holds the text `reply.no_reason`, and a candidate asks for the reasons for the rating
- **THEN** it is not shown, and a question on another point is

#### Scenario: A candidate repeats the question

- **WHEN** a candidate has a similarity of 0.91 to the question just asked
- **THEN** it is not shown

#### Scenario: A candidate names a restricted company

- **WHEN** a candidate names a restricted company
- **THEN** it is not shown, and nothing says that one was removed

#### Scenario: Nothing passes

- **WHEN** no candidate of the model passes the filters, code can make none by rule, and no
  report can fill the places
- **THEN** the stream holds no `suggestions` event

### Requirement: Code ranks the candidates and shows the best three

Code SHALL give every candidate that passed its filters a score from 0 to 1. The score is the
sum of three parts.

| Part | Share of the score |
|---|---|
| It is far from the question | Up to 0.5. The similarity that counts is the highest one to the question and to an earlier question of the conversation. The part is 0.5 at a similarity of 0, and it falls in a straight line to 0 at the similarity of a duplicate, 0.85. Code does not embed a rule-made candidate: its similarity counts as 0 |
| It names a passage of this turn | 0.25. A candidate that names a fact type only is less sure |
| It names a company of the user's "my names" | 0.25 |

A candidate with a score under 0.05 is weak, and code SHALL NOT show it. In practice this is a
candidate of the model that is close to the question, names no passage and names no company of
the user's list.

Code SHALL put the candidates of the model first and the rule-made candidates after them. In
each of the two groups the highest score comes first; of two with the same score, the order
deepen, compare, quantify, challenge decides. From this list code SHALL take the first candidate
of each kind, and then fill the places that are left with the candidates that follow, up to 3.
So the 3 differ in kind when 3 kinds have a candidate, and a second candidate of a kind is shown
only when no other kind has one left. The 3 are sent in the order of the list: the candidates of
the model first, the best first. The screen shows no score.

#### Scenario: Three kinds remain

- **WHEN** 5 candidates of 3 kinds pass the filters
- **THEN** 3 suggestions are shown, one per kind, the highest score first

#### Scenario: A weak candidate is not shown

- **WHEN** a candidate of the model names a fact type only, names no company of the user's list
  and has a similarity of 0.83 to the question
- **THEN** it is not shown

#### Scenario: A rule-made question fills a free place

- **WHEN** 2 candidates of the model and 2 rule-made candidates are left
- **THEN** the 2 candidates of the model come first, and one rule-made question of another kind
  follows

#### Scenario: Only one kind is left

- **WHEN** 4 candidates of one kind are left and no candidate of another kind
- **THEN** the 3 with the highest scores are shown

### Requirement: Suggestions never delay the end of a turn

The suggester call SHALL start when the last block was released. The server SHALL wait at most
3 seconds from that moment for the candidates of the model. After that the turn ends without
them: the rule-made candidates are ranked and shown, and they need no wait. The turn record is
written after the wait and holds the suggestions that were shown. Every block of the answer is
on the screen before the wait starts: only `done` comes up to 3 seconds later.

#### Scenario: The suggester is slow

- **WHEN** the suggester has not replied 3 seconds after the last block
- **THEN** `done` is sent with the rule-made suggestions, or with an empty `suggestions` list
  when code could make none
- **AND** a late reply is thrown away

#### Scenario: The suggester is unavailable

- **WHEN** the suggester raises `Unavailable`
- **THEN** the turn ends as answered with the rule-made suggestions, and no error is shown

### Requirement: A click on a suggestion is recorded

Each shown suggestion SHALL have a `suggestion_id`. A turn that carries a `suggestion_id` and the
same text as that suggestion SHALL store the suggestion's kind in its record. A rule-made
suggestion has the same form of identifier and is recorded in the same way.

#### Scenario: The user clicks a follow-up

- **WHEN** the screen sends a turn with the `suggestion_id` and the text of a shown suggestion
- **THEN** the turn record holds `from_suggestion` with the kind

#### Scenario: The text was changed

- **WHEN** a turn carries a `suggestion_id` and another text
- **THEN** `from_suggestion` is null, and the turn runs as a typed question

### Requirement: Starters come from templates

`GET /api/starters` SHALL return up to 3 suggestions of the kind `starter` for a screen. Code
fills the templates of `facts/ref/templates.json` with the user's own companies, or with the
company of the open report. No model is called. For the screen `report`, a `document_id` of a
report that is not found, that is restricted, or that the role may not read SHALL give an empty
list with the status 200: the reply names nothing of the report.

| Trigger | The template is used when |
|---|---|
| `always` | Always |
| `new_report_last_7_days` | A live report on one of the user's companies has a `published_at` in the last 7 days |
| `rating_change_last_7_days` | The newest report box of the last 7 days on one of them states another rating code than the box before it |
| `company_has_report` | A live report on the company exists that the user may read |
| `my_list_has_upside` | The coverage list holds a price and a target for a company of the list of the user, and the company is not restricted. For a text with no slot |

A starter SHALL be shown only when the lists hold what it asks for, as a rule-made follow-up is:
a click on it then does not end in "no evidence". So a question on the reports of a company has
the trigger `company_has_report`, and a question on the highest upside of the list of the user
has `my_list_has_upside`. A template with the trigger `always` is for a question that has an
answer with no further condition, such as the key points of the open report.

The reports of this release are loaded once. Seven days after the load, the two triggers of the
last 7 days give no starter.

A starter of the ask screen SHALL ask a question that the lists can answer on any day: it names a
company of the user, and no day, week or month. The ask screen has three such templates, one for
each kind of task: the rating and the price target (`always`: the coverage list answers it), the
risks and the newest report (both `company_has_report`). A user with no company gets no starter
for the ask screen.

#### Scenario: A user with a list

- **WHEN** a user with 12 companies opens the ask screen
- **THEN** the starters name companies of that list

#### Scenario: A user with no list

- **WHEN** a user has no linked analyst and an empty list
- **THEN** only templates that need no company are returned: none for the ask screen

#### Scenario: A restricted company on the list

- **WHEN** one of the user's companies is restricted
- **THEN** no starter names it

#### Scenario: A report screen

- **WHEN** the screen is `report` with a `document_id`
- **THEN** the starters are the templates of that screen, filled with the company of the report

#### Scenario: A starter on a fixed set of reports

- **WHEN** no report was published and no rating changed in the last 7 days
- **THEN** no starter comes from a template with a trigger of the last 7 days
- **AND** the ask screen shows three starters on a company of the user, one for each kind of task

#### Scenario: A company with no report

- **WHEN** no live report on a company of the user exists that the user may read
- **THEN** no starter asks about the reports of that company
- **AND** the starter on its rating and its price target still shows

#### Scenario: A list with no price and target

- **WHEN** the list of the user is empty, or the coverage list holds no price and target for it
- **THEN** the starter on the highest upside of the list is not shown
