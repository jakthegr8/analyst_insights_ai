# Specification 09: web front end

Five screens in Angular 19.2. API: [openapi.yaml](../../contracts/openapi.yaml). Routes and
artboards: [contracts.md](../contracts.md), section 8. Sessions: S7 and S8. Design:
[architecture.md](../architecture.md), section 1a.

The screens have two views, the classic view and the chat view. **The classic view is switched off
since 28 December 2026: the user sees the chat view only.** Since 31 December 2026 only the ask
screen of the chat view has the side bar, and every other screen has the header with the menu. The section
[The two views](#the-two-views) at the end holds the chat view, the switch and what "switched off"
means. The requirements before it describe the classic view, and what both views share.

The mockup is the visual reference. Where the mockup and this specification differ, this
specification wins; [contracts.md](../contracts.md), section 8, lists the differences.

## Stack

| Item | Rule |
|---|---|
| Framework | Angular 19.2, pinned to 19.2.25. TypeScript in strict mode |
| Structure | NgModules. Every component has `standalone: false`. One feature module per screen, loaded with `loadChildren` |
| Routing | Hash routing: `useHash: true` |
| Forms | Template-driven, with `ngModel` |
| State | Component fields and services. No store library |
| Libraries | `@angular/material` and `@angular/cdk` 19.2.19, `@ng-bootstrap/ng-bootstrap` 18.0.0, `@ng-select/ng-select` 14.9.0 (15.0.0 does not build on Angular 19.2: it imports `DOCUMENT` from `@angular/core`), `ngx-ui-loader` 19.0.0, `ngx-extended-pdf-viewer` 32.1.5 |
| Style | The CSS variables of the mockup, in one file. One self-hosted font with an open licence. No request to another host |
| HTTP | `HttpClient`, same origin, with the XSRF cookie `XSRF-TOKEN` and the header `X-XSRF-TOKEN` |
| Tests | Karma and Jasmine for units. Playwright for the end-to-end tests |

## Shared parts

S7 builds these. S8 uses them and changes none.

| Part | Inputs | Outputs | Does |
|---|---|---|---|
| `ApiService` | | | One method per operation of the API description, named as its `operationId` |
| `TurnStreamService` | `turn_id` | An observable of stream events | Opens an `EventSource`, parses each event, completes on the event `done` or `failed`. The `error` of the event source itself means a lost connection: the browser reconnects with the last event identifier. After a reply that is not 200 the browser gives up: the service opens a new event source, which cannot send that identifier, so the stream starts from 1 again. The service drops an event whose identifier is not above the last one, but never `done` or `failed`: a stream that is opened late or again can be a lone `done` with the identifier 1 |
| `SessionService` | | The session state | Loads the session at start; signs in and out; holds `report_count` and gives the greeting |
| `aia-ask-box` | `placeholder`, `starters`, `busy`, `held` (the server asked to wait), `returned` (a question that the server refused: it goes back into the box) | `ask` with the text and an optional `suggestion_id` | A text area of up to 2,000 characters that grows with the text up to 8 lines, with a counter that shows from 1,600 characters, a line that says when a text was cut or why Enter asks nothing, the company type-ahead and the starter chips |
| `aia-turn` | `turn` (a turn, running or ended), `active`, `reportCount`, `problem` (a copy of this turn that the server did not take), `chosen` (the option of a clarification that the user took), `viewLine` (the line on the firm view may show). Content of the screen: one control for this turn | `openSource`, `clearSource`, `stop`, `again`, `edit`, `askAllReports`, `chooseOption` with the `company_key` of the option, `feedback`, `copy` | Status steps with the control "Stop", the label, the source line, the view line, blocks with citation numbers, view tags and labels, notices, a decline with its offer and its next steps, the saved time. With the class `free` it has no frame |
| `aia-sources` | `sources`, `active` | `openReport`, `choose` (the number of a source), `leave` (Escape on a source) | The source list, one box for each report: its title, kind, date and analyst, a row for each passage with number, pages and quote, the stated rating and target, the current rating and target when the source has `current`, and the newer-report note |
| `aia-checks` | `checks` | | The five lines of "Checks on this turn", each with one line that says what the check does. `checkSummary` gives the result in one line |
| `aia-suggestions` | `items`, `ended` (false while the turn runs), `turn_id` (the answered turn, for which the part asks the server when the switch is on and there is no item), `small_talk` (the turn runs path H) | `pick` | Up to 3 follow-up chips, the best first, under a heading row with the switch "Suggestions". The look of the switch is the class `aia-switch` of `styles.css` |
| `aia-brief` | `brief` (null when it is not there), `failed`, `busy` | `ask` with the text | The panel "Latest on my names" of an ask screen with no turn: each item with its date, its sentence, its question as a chip and a link to its report. The screen loads the brief. Its `data-testid` values are `brief`, `brief-item`, `brief-question`, `brief-report`, `brief-empty`, `brief-restricted` and `brief-failed` |
| `aia-report-viewer` (S8) | `document_id`, `page`, `highlight`, `startedFile` (not required: a request for the file that the screen started before the viewer was on the page) | `pageChange` | The PDF of the report, opened at a page. It takes the reply of `startedFile` once, for its first load of that report, and asks `ReportFilesService` itself for every other load and for "Try again" |
| `Conversation` (a class, not a component) | The ask box of the screen | The turns, the chosen turn, the scope, the list, the message | The conversation of an ask screen: load, send, stop, ask again, open a conversation, a new conversation, feedback, copy, choose a company, ask all reports, the scope, the wait after too many questions, and the conversation in the address. `#/ask` and `#/chat` use it |
| `aiaInView` (a directive) | A value: the view goes to the part each time it changes to one that is not empty. `follow`: the view follows the end of the part while it grows | | The rules of "The view goes to what changed". Every screen but sign-in uses it |
| `ConversationListService` | `document_id` for the conversation of a report | The conversations of the user, and the newest one with a question on a report | Reads `listConversations` once for all readers, and forgets the list at sign-out |
| `ReportFilesService` | `document_id` | The file of the report | The one caller of `getReportFile`. It asks the server at every use, and keeps the files that it got in the memory of the page: the requirement on the report screen has the rules |

## Requirements

### Requirement: Model text is never rendered as markup

Every text from the server SHALL be shown with interpolation. No template SHALL bind `innerHTML`,
and no code SHALL call a method that bypasses the sanitiser.

#### Scenario: A sentence with markup

- **WHEN** a block text holds `<img src=x onerror=alert(1)>`
- **THEN** the screen shows those characters as text, and no script runs

#### Scenario: The lint rule

- **WHEN** a template holds `[innerHTML]` or code holds `bypassSecurityTrust`
- **THEN** the lint step fails

### Requirement: A screen needs a session

A route guard SHALL load the session before any screen but sign-in. Without a session it routes
to `#/sign-in` and keeps the wanted route. An API reply of 401 on any call SHALL do the same.

#### Scenario: A deep link without a session

- **WHEN** a user opens `#/reports/RPT000123` without a session
- **THEN** the sign-in screen shows, and after sign-in the report screen opens

#### Scenario: The session ends during use

- **WHEN** a call returns 401
- **THEN** the sign-in screen shows with the text "Your session ended. Sign in again."

### Requirement: The sign-in screen signs in and changes a temporary password

The screen SHALL have a user name field, a password field and a sign-in button, and the six
capability cards of the artboard. A failed sign-in shows one text for every cause. When the screen
opens, the focus is on the user name. The whole form, with its button, SHALL fit in the first
screen of a window of 1180 by 720 pixels.

#### Scenario: An empty field at sign-in

- **WHEN** the user presses "Sign in" with an empty field
- **THEN** the field says "Enter your user name." or "Enter your password.", and nothing is sent
- **AND** the focus is on the first empty field, and its text goes when the user types

#### Scenario: A failed sign-in

- **WHEN** the server replies 401 `sign_in_failed`
- **THEN** the screen shows "The user name or the password is not correct." and clears the
  password field

#### Scenario: A temporary password

- **WHEN** the session state has `must_change_password` true
- **THEN** the screen shows the change form: current password, new password, the new password
  again
- **AND** the button is off until the new password has 12 characters and both entries are equal
- **AND** once a field was left, the form says why the button is off: "The new password needs at
  least 12 characters." or "The two entries are not the same."

### Requirement: The shell shows who is signed in

Every screen after sign-in SHALL show the navigation (Ask, Reports, Coverage and ratings, Results), the
user's display name with the side, and a sign-out control. The chat screen has them in the side bar.
Every other screen has them in the header, with "My notes" for an account that has notes, "AI agents
and API", and a field that searches the reports by topic. That search opens the screen "Reports" with
the answer to it. A reload or a step back does not send it again.

Under the header each screen SHALL show where it is: "Home", then its place in the menu. On a detail
page, such as one report, the second part is a link back to that screen.

The ask screen of the classic view and the empty chat screen SHALL greet the user by the display
name, above the title: "Good morning" from 05:00, "Good afternoon" from 12:00 and "Good evening"
from 17:00. The greeting goes by the clock of the browser, in the time zone of the user. It is the
one text that does: every date and time that a screen shows is in UTC.

#### Scenario: The user is greeted by name

- **WHEN** a signed-in user opens the ask screen or the empty chat screen at 18:30 in their time
  zone
- **THEN** the screen shows "Good evening," and the display name

#### Scenario: Sign-out

- **WHEN** the user chooses sign-out
- **THEN** the session is deleted on the server, and the sign-in screen shows

### Requirement: The application names its developer

The application SHALL show one credit line, in small letters: "POC by" and the name of the
developer. The text is in one file, `core/credit.ts`. A tab shows it, with the look of the view
switch: it floats at the right edge of the window, in the top corner, with the text running down
the edge. It is on every screen of both views and on the sign-in screen, at one place. It takes
no room of a screen, and it is no control: a click goes to what lies under it. No control and no
text of a screen stands under it or under the view switch: the chat view keeps the upper right
corner of its bars free, and the right edge of its text in a window that is not wide. The footer
and the side bar do not show the line. A window of 640 pixels or less in height has no room for
the tab above the view switch, and shows none.

#### Scenario: The credit line

- **WHEN** the sign-in screen, a screen of the classic view or a screen of the chat view shows
- **THEN** one tab in the top right corner of the window shows the credit line
- **AND** the footer, the header and the side bar do not hold it

### Requirement: The ask screen streams a checked answer

The ask screen SHALL send a question with `createTurn` and read the answer with `streamTurn`. It
SHALL show each block when its event arrives, and nothing that the server did not send.

#### Scenario: A running turn

- **WHEN** a turn is running
- **THEN** the status step of the latest `status` event is shown, and the ask box is busy

#### Scenario: A running turn is stopped

- **WHEN** the user chooses "Stop" beside the status step
- **THEN** the screen reads the stream no more, and the ask box is free again
- **AND** the blocks that came stay, with the line "Stopped. This answer is not complete.", or
  "Stopped before an answer was written." when none came. The line goes on: "The assistant may still
  finish it. The whole answer then shows when you open this conversation again."
- **AND** the panel under a question box of the report, the coverage and the result screen has the
  same control
- **AND** the focus is in the question box, and the turn has "Ask again" and "Edit the question",
  which puts its text in the box
- **AND** the server ends the turn and saves its record as for every turn

#### Scenario: Blocks arrive

- **WHEN** a `block` event of the kind `sentence` arrives
- **THEN** the sentence is added to the answer with its citation numbers, and with its view tag
  when its view is not the firm view
- **AND** a screen reader hears it: the answer is a live region
- **AND** a sentence that is one row of a table, as "Rating | Buy", shows as a name and its
  value: "Rating: Buy"

#### Scenario: An answer does not repeat the AI label

- **WHEN** an answer shows on a screen
- **THEN** the text "AI-generated summary, not a research report…" does not show above it: the same
  line on every answer is noise
- **AND** the label stays in the turn and its record, and it is the first line of a copy and of the
  read-aloud text
- **AND** the generated summary on the report screen keeps its line

#### Scenario: A labelled sentence

- **WHEN** a sentence block has a label
- **THEN** the sentence shows the text of the label: "Newer value on the coverage list" for
  `stale_number`, "Calculated" for `calculated`, "Older source" for `older_evidence`, "Partial"
  for `partial`, "More than one speaker in the source" for `mixed_attribution`
- **AND** for `stale_number` the current value and its date show under the sentence, and at its
  source

#### Scenario: A citation is chosen

- **WHEN** the user chooses a citation number
- **THEN** the sources panel shows that source with its quote, and the link "Open the report"
  leads to the report screen at the cited page
- **AND** each sentence that cites this source is marked, and its number shows as chosen
- **AND** a second choice of the chosen number takes the mark away
- **AND** the number in the source list marks and unmarks in the same way, also on the report and the
  coverage screen
- **AND** a choice in the source list scrolls to the first marked sentence, when it is out of view

#### Scenario: The view of a sentence

- **WHEN** an answer has a sentence with the firm view
- **THEN** one line above the sentences of the first such answer that shows in full says "Each sentence gives the firm view, as the cited
  report states it. A tag marks another view.", and no sentence of the firm view has a tag
- **AND** a sentence with another view shows its view tag as text, with no control: the citation
  number leads to the source

#### Scenario: The sources of one report

- **WHEN** an answer cites two passages of one report
- **THEN** the sources panel shows one box for the report with its title, kind, date and analyst,
  and in it a row for each passage with its number, its pages and its quote
- **AND** the number of a row has the look of a citation number. It marks the sentences that cite
  the source, and a second choice takes the mark away
- **AND** the Escape key on a source gives the event `leave`, with which a screen leads the focus
  back to the sentence
- **AND** a quote of a table keeps its rows, and a quote that was cut ends with "…"

#### Scenario: A report that cannot be opened

- **WHEN** a source has `can_open` `false`
- **THEN** its report shows no link "Open the report", and once the line "This report cannot be
  opened. The passages above are the parts that the answer used."
- **AND** no reason shows

#### Scenario: A view tag explains itself

- **WHEN** an answer shows a sentence with a view tag, which is a view other than the firm view
- **THEN** the tag has a hint that says whose view it is: "Management view: what the management
  of the company said." or "Third-party view: a view from outside the firm and the company."
  The firm view has no tag and no hint: one line of the answer names it
- **AND** the hint shows while the pointer is on the tag, as a small note under the line of the
  tag that moves no text, and a screen reader hears it as the description of the tag
- **AND** under the first tag of an answer the hint shows by itself for about 4 seconds when the
  answer arrives, and then dissolves; with reduced motion it goes away in one step

#### Scenario: Back from a report

- **WHEN** the user opens a report from a source and then goes back in the browser
- **THEN** the ask screen shows the same conversation with its answers and sources
- **AND** the next question continues that conversation
- **AND** the same holds after a reload of the ask screen
- **AND** the turn and the source that the user left for the report show as chosen
- **AND** the address of the ask screen holds the conversation: `#/ask?conversation=<id>`. An
  address of a conversation that does not exist, or that belongs to another user, shows an empty
  screen with "This conversation is not available."

#### Scenario: The way back while an answer runs

- **WHEN** an answer runs, the first one of a conversation or a later one, and the user changes the
  view, reloads the screen, or opens a report from a source and goes back
- **THEN** the screen shows the conversation with the running turn, and the answer goes on to its end
- **AND** the ask box is busy until then, and "Stop" works as before
- **AND** an answer that ended meanwhile shows as ended
- **AND** a stopped turn that still runs at the server goes on here too

#### Scenario: A company is chosen from the type-ahead

- **WHEN** the user types "what about Sample Ra" and chooses "Sample Rail Co. (ZZRL)"
- **THEN** the question is "what about Sample Rail Co. (ZZRL)": the option replaces every typed
  word that matched it
- **AND** at every width the open list leaves the Ask button free
- **AND** a mark at the end of the typed word, as in "ZZRL?", is not part of the name that is
  looked up, and stays after the chosen name

#### Scenario: A notice

- **WHEN** a block of the kind `notice` arrives
- **THEN** it is shown in the notice style at its place in the answer

#### Scenario: A decline

- **WHEN** a `decline` event arrives
- **THEN** the screen shows "No answer shown", the reason text, and the offer when there is one
- **AND** a decline for lack of evidence after a search says where the search looked: "Searched:
  the 208 reports that you can read. Too little evidence for an answer."
- **AND** such a decline, one for a question that is out of scope and one for a restricted company
  have two links when there is no offer: "Find a report" and "Coverage and ratings"

#### Scenario: A clarification

- **WHEN** a decline has the offer `clarify` with two options
- **THEN** the heading is "Choose a company", and each option is a button with the label of the
  option
- **AND** a click sends the same question again with the `company_key` of that option, in the
  same conversation
- **AND** in the chat view the chosen option then ends with "· chosen", and the new turn has the
  line "On " with the company. "Ask again" keeps the company

#### Scenario: The turn ends

- **WHEN** `done` arrives
- **THEN** the screen shows "Saved to the record" with the time of `record_saved_at`, the checks,
  and the suggestions

#### Scenario: The stream fails

- **WHEN** the stream ends with the event `failed`, or cannot be opened after 3 tries
- **THEN** the screen shows "The assistant cannot answer at the moment." and the ask box is free
  again
- **AND** a stream that was lost says "The connection was lost before an answer came.", or "The
  connection was lost. This answer is not complete." under the blocks that came: they stay
- **AND** the turn has a control "Ask again", which sends the same question with the same scope, in
  the same conversation: on the ask, the chat, the report and the coverage screen. A turn whose
  question the server does not hold (`[removed]`) has no such control
- **AND** a question that could not be sent for lack of a connection shows "No connection to the
  server. Check the network, then ask again."

#### Scenario: Too many questions

- **WHEN** `createTurn` replies 429
- **THEN** the screen shows how long to wait, from `Retry-After`: in seconds under 2 minutes, in
  minutes under 2 hours, and in hours above that
- **AND** the Ask button cannot be used, and looks so, until that time has passed

### Requirement: The ask screen keeps the conversations of the user

The ask screen SHALL list the conversations of the user from `listConversations`, newest first,
with the title and the date. It SHALL open one with `getConversation`, and SHALL have a "New
conversation" control.

#### Scenario: An earlier conversation is opened

- **WHEN** the user chooses a conversation of the list
- **THEN** its turns show as they were shown, with their sources, and no model runs
- **AND** the next question is sent with that `conversation_id`

#### Scenario: A new conversation

- **WHEN** the user chooses "New conversation" and asks a question
- **THEN** the question is sent with no `conversation_id`
- **AND** the screen keeps the `conversation_id` of the reply for the questions that follow

#### Scenario: No earlier conversation

- **WHEN** the list is empty
- **THEN** the panel shows "No earlier conversations."

### Requirement: The user can turn the suggestions off

The part `aia-suggestions` SHALL show a heading row: the heading "Suggested follow-ups" and, at
its right end, the label "Suggestions" with its switch after it. The switch is a native checkbox
with the role `switch`. The browser keeps the choice under the name `aia.suggestions`, and the start
value is off: a browser that keeps no choice shows no follow-up and asks the server for none, so
the first answers end as soon as they can. One choice holds for every screen with a question
box.

When the user turns the switch on, the part SHALL show the note "Suggestions are on. An answer
can take a little longer to finish." near the switch. The note is a status for a screen reader.
It dissolves by itself after about 6 seconds, and with reduced motion it goes away in one step.
It stands under the chips, so no chip moves when it goes. Under a turn with no suggestion the
note shows first, and the line "Suggestions are on. This answer has none." takes its place:
the two start with the same sentence and never show together. A choice "on" that the browser
kept shows no note when the page loads: the note is for the moment of the change.

While the switch is on, an answered turn with no suggestion gets some: the part calls
`suggestLater` for the turn it stands under ([07-suggestions.md](07-suggestions.md)), shows
"Looking for suggestions…" until the reply comes, and then the chips. So the switch works for the
answer on the screen and for an opened conversation too. The page keeps the reply until the
session ends.

While the switch is off:

- No screen shows follow-up chips, also for a turn that holds suggestions. One case is different:
  see the questions under a small-talk reply, below.
- Every turn that a screen sends holds `suggestions: false`
  ([07-suggestions.md](07-suggestions.md)). The server then makes no call for suggestions, and
  the turn ends sooner.
- Under an answered turn the part shows one row with the switch, so that the user can turn them on
  again. The switch alone says that they are off. The part shows nothing while the turn runs, and
  nothing under a turn with no answer.

While the switch is on, the part shows the chips of a turn that has some, and nothing for a
turn that gets none. One case is different: the user turns the switch on under a turn that gets
no suggestion. The row then stays with the line "Suggestions are on. This answer has none.",
so that the switch and the keyboard focus do not go away. A summary that the summary panel of
the report screen asks for, and a topic search, hold `suggestions: false` also while the switch
is on: no chip shows under them, and the turn ends sooner.

Under a small-talk reply (path H) that holds questions, the part SHALL show them with the switch on
or off, under the heading "Questions to try" and with no switch: they took no model call.

Each follow-up chip, and each starter of a question box, shows sparkles before its text: a
large and a small four-point star, in the brand colour, 20 pixels wide. The picture is
decoration: it has no name, and a screen reader says the text alone.

#### Scenario: A suggestion shows sparkles before its text

- **WHEN** a turn has follow-up chips, or a question box has starters
- **THEN** each shows the sparkles before its text
- **AND** the accessible name of each is its text alone

#### Scenario: A first visit has the suggestions off

- **WHEN** the browser keeps no choice and a turn ends
- **THEN** the switch under the answer is off, and no chip shows
- **AND** a question holds `suggestions: false`

#### Scenario: The user turns the suggestions on and sees a note on speed

- **WHEN** the user turns the switch on
- **THEN** the note "Suggestions are on. An answer can take a little longer to finish." shows
- **AND** it goes away by itself, and at once when the user turns the switch off

#### Scenario: The user turns the suggestions off

- **WHEN** the user turns the switch off under an answer with follow-up chips
- **THEN** the chips go, and the switch stays
- **AND** the browser keeps the choice

#### Scenario: A question with the suggestions off

- **WHEN** the switch is off and the user asks a question
- **THEN** the request holds `suggestions: false`

#### Scenario: The page is opened again with the suggestions off

- **WHEN** the browser keeps the choice "off" and the page loads
- **THEN** the switch is off, no chip shows, and a question holds `suggestions: false`

#### Scenario: A summary asks for no follow-up

- **WHEN** the switch is on, and the user chooses "Summarise" or "Longer" on the report screen,
  or searches a topic
- **THEN** the request holds `suggestions: false`

#### Scenario: The user turns the suggestions on again

- **WHEN** the switch is off and the user turns it on under a turn that gets no suggestion
- **THEN** the row stays with the line "Suggestions are on. This answer has none."

#### Scenario: The user turns the suggestions on under an answer

- **WHEN** the user turns the switch on under an answer that was asked without suggestions, or
  opens a conversation with the switch on
- **THEN** `suggestLater` is called once for that turn, and its suggestions show as chips

### Requirement: An answer can be copied with its label

The copy control SHALL put on the clipboard: the label, the released sentences with their
citation numbers, and the source list. It SHALL then call `recordCopy`.

#### Scenario: Copy

- **WHEN** the user copies an answer
- **THEN** the first line of the copied text is the label
- **AND** one copy event is recorded
- **AND** the turn shows "Copied" for 3 seconds

### Requirement: A question can be spoken, and an answer read aloud

The question box and the topic field SHALL have a microphone control. It listens only while the
user holds it, and puts the words in the field when the user lets go. A click never leaves it on:
a press shorter than 0.3 seconds writes nothing, and the note "Keep it pressed while you speak."
shows. It never sends the words: the user reads them first, because a recogniser can write a
ticker wrongly. A tool that cannot hold a button, such as a screen reader, sends a click with no
pointer: the control then listens for one phrase, and a second click stops it. Each answered turn and the stored summary of a report
SHALL have a "Read aloud" control, which reads the released sentences alone, with
no label and no citation numbers, and which stops the reading on a second use.

The speech service of the server SHALL do both when it has one (`speech` of the session): one
voice for every user, `azure_speech_voice`, and a recogniser that is given the names and tickers
of the company list. The browser records the words and sends them (`transcribe`). The recording
ends when the user lets go, or after 30 seconds. Silence does not end it. One that a click with no
pointer started ends 1.5 seconds after the last word, after 8 seconds with no speech, after 30
seconds, or with the control "Stop listening", which keeps the words. While the server writes,
the note reads "Writing…". The text of an answer goes to the server and back as sound
(`readAloud`), in pieces: the first sentence alone, then whole sentences of 300 characters or more,
so that the voice starts at once. Neither the sound nor the text is stored or logged. Both count for the cost cap of
the day, and as one event of the limit of 30 a minute. The recording goes to the server as a WAV
file of 16,000 samples a second. When the server does not answer in 15 seconds, or refuses, the
browser does that part for one minute, reading or listening, and then the server is asked again. A
microphone that got no answer does not stop the voice of the server.

`shortcut: a level of sound decides that the speaker has ended, where no button is held. In a loud
room the recording ends with the control, or after 30 seconds.`

With no speech service at the server, the rules of the browser hold. The microphone SHALL then use
the language pack of the device when the browser has one: the sound
then stays on the device. A browser with no pack recognises the speech with the service of its
maker, which gets the sound of the question, and a pack that the browser can get is fetched for
the next time. One setting, `ON_DEVICE_ONLY` in `core/speech.service.ts`, forbids that service: a
browser with no pack then shows no microphone control. It is off for the proof of concept. Turn
it on where a spoken question must not leave the device, because a question can name a
restricted company: the server then hears nothing either. The reader of the browser SHALL use a
voice of the device only, never a network voice of its maker.

A problem of the microphone shows as a small note at the control, with a ground of its own.

While the microphone listens, the control is a stop button: a filled square, with the name "Stop
listening". The name alone tells the state, here and on "Read aloud", which reads "Stop reading"
meanwhile: neither control has a pressed state beside its name. The question box then shows that
it listens: its placeholder reads "Listening…", and a row of thin bars moves in the box. The bars
are decoration with no name; a screen reader hears the status "Listening…" instead. They stand
still with reduced motion. The topic field of the search screen shows the note "Listening…" at
the control.

`shortcut: the bars are a fixed animation and do not follow the level of the voice. Read the
level from the microphone when a real meter is wanted.`

`shortcut: the language is en-US only. Add a choice of language when a user asks questions in
another one.`

#### Scenario: The microphone listens while it is held

- **WHEN** the user holds the microphone, says two phrases with a silence between them, and lets go
- **THEN** it listens until the user lets go, on the control or beside it, and the field gets all
  the words
- **AND** a change to another window ends the press too
- **AND** a next press does not drop words of the last press that are still being written

#### Scenario: The server writes the question down

- **WHEN** the server has a speech service, and the user speaks a phrase and stops
- **THEN** the recording goes to the server only, and its words reach the field
- **AND** a full stop at the end of the phrase is left out, and the microphone is off

#### Scenario: The voice of the server

- **WHEN** the server has a speech service, and the user chooses "Read aloud"
- **THEN** the voice of the server reads, and no voice of the device does

#### Scenario: The server has no speech service, or it does not answer

- **WHEN** a call for speech fails
- **THEN** the voice of the device reads what is left
- **AND** the microphone shows "The speech service did not answer. Press the microphone and say it
  again.", and the browser listens the next time

#### Scenario: The server is asked again

- **WHEN** a minute has passed after a call for speech failed
- **THEN** the server reads and listens again, with no new load of the page
- **AND** a failure of the microphone never moves "Read aloud" to the voice of the device

#### Scenario: The limits of speech

- **WHEN** a user makes a 31st call in a minute, or the cost cap of the day is reached
- **THEN** the reply is 429 with the seconds to wait

#### Scenario: The microphone: the words are recognised on the device

- **WHEN** the user starts the microphone
- **THEN** the browser is asked for recognition on the device, in en-US
- **AND** a phrase that the browser may still change is not put in the field

#### Scenario: A browser with no language pack on the device: its own service recognises the speech

- **WHEN** the browser has no language pack, or can only fetch one
- **THEN** the microphone listens with the service of the browser, and the words reach the field
- **AND** a pack that the browser can get is fetched for the next time, and nobody waits for it

#### Scenario: A question must not leave the device

- **WHEN** `ON_DEVICE_ONLY` is set
- **THEN** a browser that can fetch the language pack fetches it first, then listens on the device
- **AND** a browser with no pack shows no microphone control, and records no sound

#### Scenario: A ticker that the speaker spells

- **WHEN** the recogniser writes three or more single letters in a row, such as "z z b k"
- **THEN** the field gets them as one word in capitals, "ZZBK", which the company finder knows
- **AND** two letters, and whole words, stay as the recogniser wrote them

#### Scenario: The microphone: the words join the question and are not sent

- **WHEN** the box holds text and the microphone hears a phrase
- **THEN** the phrase joins the text after a space, within the 2,000 characters
- **AND** no turn is sent, and the focus is on the box

#### Scenario: The question box shows that it listens

- **WHEN** the user starts the microphone of a question box
- **THEN** the placeholder of the box reads "Listening…", a row of bars moves in the box, and
  the control is a stop button with the name "Stop listening"
- **AND** the bars and the placeholder go back when the listening ends

#### Scenario: A browser with no speech recognition: no microphone button

- **WHEN** the browser has no speech recognition
- **THEN** no microphone control is shown, and its place takes no room

#### Scenario: The microphone is blocked: a fixed text

- **WHEN** the user or the organisation blocks the microphone for the site
- **THEN** the control shows the note "The microphone is blocked for this site."
- **AND** a browser whose speech service does not answer shows "Speech recognition does not work
  in this browser."

#### Scenario: Read aloud: the sentences alone, with no label and no citation numbers

- **WHEN** the user chooses "Read aloud" on an answer
- **THEN** the voice says each released sentence, and the label stays on the screen
- **AND** a turn with no released sentence has no such control

#### Scenario: Read aloud: one part reads at a time

- **WHEN** one answer is read and the user starts another
- **THEN** the first reading stops, and only the control of the second shows "Stop reading"

#### Scenario: A device with no voice of its own: nothing is read

- **WHEN** the device has network voices only
- **THEN** nothing is read, and the control shows "This device has no voice to read with."

### Requirement: The keys of the voice

The Space key SHALL hold the microphone of the screen, from anywhere on it: the microphone listens
while the key is down. Enter does the same while the microphone has the focus. The R key SHALL
press "Read aloud". On a screen with more than one such control, R puts a number on each, from the
top of the page down, and the screen asks "Read which one? Press 1 to 3." The number then presses
its control, so the number of a text that is being read stops it. With ten texts or more, a first
digit waits one second for a second one. Escape takes the question back.

A key SHALL stay with the field that it types in and with the control that it works: Space on
another button presses that button, and R in a field is a letter. The empty field of the microphone
is the one exception: no question starts with a space, so Space listens there. The keys do nothing
with Ctrl, Alt or Command, and under the full window of a report. Space also stays with a part that
scrolls and that the user reached with the Tab key.

The help of the chat view SHALL hold the switch "Keys Space and R". While it is off, the two keys do
nothing outside the microphone. The browser keeps the choice, and the start value is on.

Escape in the question box SHALL lead the focus to the main region of the screen, where the keys
work. A question that was spoken does so by itself when the user sends it. After a typed question
the focus stays in the box.

#### Scenario: Space in the empty question box

- **WHEN** the focus is in the empty question box, and the user holds Space
- **THEN** the microphone listens until the key is up, and no space is typed
- **AND** with text in the box, Space types a space

#### Scenario: R on a screen with one answer

- **WHEN** the screen has one "Read aloud" control, and the user presses R outside a field
- **THEN** the text is read, and a second R stops it
- **AND** only the control shows it: no focus mark stands around the answers or the screen, until
  the user moves the focus with Tab

#### Scenario: R on a screen with more than one answer

- **WHEN** the screen has two answers, and the user presses R and then 2
- **THEN** the controls read "1 · Read aloud" and "2 · Read aloud", and the second answer is read
- **AND** a "Read aloud" control in a hidden part of the screen has no number

### Requirement: Feedback is one click and an optional reason

Each ended turn SHALL have a thumbs-up and a thumbs-down control. Thumbs-down opens a reason
list and a comment field of up to 1,000 characters, with the buttons "Send" and "Cancel". When the
server took the feedback, and not before, the control is pressed and the turn shows "Feedback sent".
A feedback or a copy that the server did not take shows its text in the foot of that turn, and the
form opens again with what the user wrote. An answer that the browser did not copy shows "The answer
was not copied. Select the text and copy it."

A press on the pressed control SHALL take the rating back: `sendFeedback` with `none`. A conversation
that opens again shows the ratings that `getConversation` gives.

#### Scenario: Thumbs-down

- **WHEN** the user chooses thumbs-down, the reason "Wrong source" and sends
- **THEN** `sendFeedback` is called with `down` and `wrong_source`

#### Scenario: The rating is taken back

- **WHEN** the user presses the pressed thumbs-down
- **THEN** `sendFeedback` is called with `none`, no control is pressed, and the turn shows "Feedback
  taken back"

### Requirement: The scope control sets what a question covers

The ask screen SHALL show the scope: all reports with the count of the session, or one report.
A question with a report scope is sent with `scope.document_id`.

#### Scenario: From a report to all reports

- **WHEN** a turn on one report declines with the offer `ask_all_reports` and the user accepts
- **THEN** the same question is sent with no scope, and the ask screen shows it

### Requirement: The report screen shows one report

The screen SHALL load `getReport` and show the header, the summary panel, the "Ask about this
report" panel, the key facts table and the report viewer. A tag of the header that does not say
what it is has a name for a screen reader: "Industry", "Region", "Report reason", "Subject",
"Series", "Frequency" and "Analyst". The headline that the report prints stands under the title.
The subject `Company` is not shown: the name of the company says it.

The screen SHALL ask for the file with `getReportFile` at the same moment as `getReport`, so the
file loads while the screen waits for the report. The viewer takes that request once, for its
first load of the report. The screen SHALL cancel the request, and drop a reply that has come,
when `getReport` fails, when another report opens and when the screen closes. Each open of a
report SHALL ask the server for the file again, because a report can be withdrawn or restricted
in between: the server decides at each open ([11-lookups.md](11-lookups.md)).

The page SHALL keep the files that it got, so a second open of a report in one page session
transfers no file: in December 2026 a file of 526 kB took 0.46 s on the deployed application.
The request for a file that the page holds carries the `ETag` of that file in `If-None-Match`.
On a reply 304 the viewer shows the kept file. On a reply 200 the viewer shows the file of the
reply, and the page keeps it in place of the other. The page SHALL drop the kept file of a
report when the request ends in any other way: a reply 403 or 404, a fault, or a request that
the screen cancelled before its reply. So a file is shown a second time only after the server
allowed that open.

The files are kept in the memory of the page only: a reload of the page drops them. The cache
of the browser keeps no file, because every API reply carries `no-store`
([03-accounts-and-sessions.md](03-accounts-and-sessions.md)), and the page writes none to a
storage of the browser. The page keeps the files of 5 reports at most, and 64 MB together at
most: the file that was used longest ago goes first. A file of more than 64 MB is not kept, and
neither is a file with no `ETag`. The page SHALL drop every kept file when the user signs out,
when the session ends and when another user signs in. A kept file is the file of the report
itself, as the server sent it, and no text that a model wrote for a turn: this is not the
answer cache that NFR-042 forbids.

The screen SHALL ask for the starter questions with `listStarters` at that moment too: the call
needs the number of the report only. The question box shows them when the report is there. The
screen SHALL end that request when another report opens and when the screen closes. A report
that cannot be shown shows no starter: the server gives an empty list for it
([07-suggestions.md](07-suggestions.md)).

The report viewer SHALL start the code of its PDF library as soon as it is on the page, before
the file is there: the code loads while the file is on its way. Until the pages are loaded, the
viewer shows "Loading the report…" over an empty box.

The viewer SHALL show the page over its whole width, with no side bar of the PDF library, also
when the report file itself asks for one.

The viewer SHALL have two sizes: in its column, and in the full window as a dialog. The button
"Full window" opens the dialog. "Close full window" and Escape close it. The change of size SHALL
keep the page and the marked text, and SHALL not ask for the file again.

The summary panel SHALL have a button "Hide summary", and "Show summary" when it is hidden. A
hidden summary gives its room to the report viewer: the column with the "Ask about this report"
panel gets narrower and the PDF gets wider. The choice stays when another report opens, until the
user leaves the screen.

#### Scenario: The file is asked for with the report

- **WHEN** the screen opens a report
- **THEN** `getReportFile` is called before `getReport` replies
- **AND** the viewer shows that file, and `getReportFile` is called once

#### Scenario: The starter questions are asked for with the report

- **WHEN** the screen opens a report
- **THEN** `listStarters` is called before `getReport` replies
- **AND** the question box shows the starter questions when the report is there

#### Scenario: A report file that asks for a side bar

- **WHEN** the user opens a report whose file asks the viewer to show its outline or its page
  pictures
- **THEN** no side bar is open, and the page has the whole width of the viewer

#### Scenario: The full window

- **WHEN** the user presses "Full window", moves to another page and presses Escape
- **THEN** the report fills the window until then, and after it the viewer is in its column again,
  at that page

#### Scenario: Hide the summary

- **WHEN** the user presses "Hide summary"
- **THEN** the text of the summary is hidden, the question box stays, and the PDF gets wider at the
  same page
- **AND** "Show summary" brings the summary back, and no turn is sent

#### Scenario: The file comes after the viewer

- **WHEN** the code of the viewer is ready before the file of a report has come
- **THEN** the viewer shows "Loading the report…", and no page
- **AND** when the file comes, the report opens at the page of the address

#### Scenario: Another report opens before the file arrived

- **WHEN** the user opens a second report while the file of the first one loads
- **THEN** the request of the first report is cancelled, and the viewer never shows its file
- **AND** the screen asks for the file of the second report

#### Scenario: A report is opened a second time

- **WHEN** the user opens a report that the page showed before, in the same page session
- **THEN** the request for the file carries the `ETag` of the kept file, and the server replies
  304 with no body
- **AND** the viewer shows the kept file
- **AND** when the server sends a file, the viewer shows that file, and the page keeps it in
  place of the other

#### Scenario: A kept file of a report that was withdrawn

- **WHEN** the page holds the file of a report, and the report was withdrawn or restricted
  after that
- **THEN** the server replies 404 or 403 to the request with the tag, and the page drops the
  file
- **AND** the page drops it too when the request fails, or is cancelled before its reply

#### Scenario: More files than the page keeps

- **WHEN** the page holds the files of 5 reports and gets a sixth, or the kept files pass
  64 MB together
- **THEN** the page drops the file that was used longest ago
- **AND** a file of more than 64 MB is not kept

#### Scenario: The kept files go at sign-out

- **WHEN** the user signs out, the session ends, or another user signs in
- **THEN** the page holds no file, and a file that is on its way is not kept
- **AND** the next open of a report gets the whole file

#### Scenario: The summary

- **WHEN** `getReport` gives a `summary`
- **THEN** the panel shows its text and its pages, with "Analyst summary" for the source
  `analyst`, and with the label for the source `generated`
- **AND** no turn is sent when the screen opens

#### Scenario: The tags of a report

- **WHEN** `getReport` gives a `report_reason`, an `industry` and `mentioned_companies`
- **THEN** the header shows the reason and the industry, and the line "Also names" with each
  company
- **AND** a report with none of them shows no empty place for them

#### Scenario: What the first pages state

- **WHEN** `getReport` gives a `headline`, a `stated_company`, a subject, a series and a frequency
- **THEN** the header shows them, and the key facts show the previous rating
- **AND** a report with none of them shows no empty place for them

#### Scenario: A report with no stored summary

- **WHEN** `summary` is null
- **THEN** the panel shows "No summary is stored for this report." and a "Summarise" control
- **AND** the control sends a turn with the action `summary_short`

#### Scenario: A longer summary

- **WHEN** the user chooses "Longer"
- **THEN** the screen sends a turn with the action `summary_long` and shows the blocks

#### Scenario: A page link

- **WHEN** the user chooses a page number in a summary, an answer or the key facts
- **THEN** the viewer shows that page
- **AND** the cited text of an answer is marked on it with the tint and a line of the brand
  colour, with square corners
- **AND** the search for it compares letters and digits only, in parts of 8 words, so other
  spaces, signs, bullets and column orders in the file do not hide the mark. A part that is not in
  the file stays without a mark, as does a page that is a picture
- **AND** a second choice of the same number shows the mark again
- **AND** beside the text, the viewer stays in view while the text scrolls
- **AND** under the text, in a narrower window, "Back to the answer", or "Back to the page link",
  stands in the head of the viewer and has the focus. It and the Escape key lead back to the pressed control,
  and the next press on the same number opens its page again

#### Scenario: The way back from a report

- **WHEN** a report opens from the coverage screen, a result or a conversation
- **THEN** the link over the header leads back there, with its address as it was, and names it:
  "Back to coverage", "Back to results" or "Back to the conversation"
- **AND** from any other place it is "Back to reports"

#### Scenario: A source that is the summary of the whole report

- **WHEN** a source has `whole_report` `true`
- **THEN** its number is grey in the answer and in the source list, and the name of the number in
  the answer ends, for a screen reader, with "the summary of the whole report"
- **AND** the source list says "Summary of the whole report. No single passage is marked in the
  PDF."

#### Scenario: Key facts

- **WHEN** the report has a first-page box
- **THEN** the table shows each key fact with its value and page
- **AND** a report with no box shows "No key facts were read from this report."

#### Scenario: A restricted report

- **WHEN** `getReport` replies 403 `restricted`
- **THEN** the screen shows "This report is not available." and no title, company or page
- **AND** the request for the file is cancelled if it still runs, its reply is dropped, and no
  viewer is shown

#### Scenario: A newer report exists

- **WHEN** `newer_report` is set
- **THEN** the header shows a link to it

### Requirement: The report screen keeps the questions of the user

When a report opens, the "Ask about this report" panel SHALL show the newest conversation of the
user that has a question on this report: each question with its answer, its sources and its checks,
the newest question first. The next question SHALL continue that conversation, and SHALL show
above the others. The follow-up suggestions show under the newest question only. The newest answer
shows. Of an earlier one only the question shows, with "Show the answer", unless the answer still runs
or failed. The sources and the checks of an answer are closed: the control "Sources and checks", or
"Checks on this turn", opens them, and so does a citation of a source that is not this report. The
coverage screen and the result screen use the same panel.

The screen SHALL find the conversation with `listConversations`: the first one of the list that
has the report in `document_id`. It SHALL read the turns with `getConversation`, so the server
screens every turn again at each open ([08-turns-and-records.md](08-turns-and-records.md)). It
asks at the same moment as `getReport`, and it ends the call when another report opens, when
`getReport` fails and when the screen closes. The browser SHALL keep no question and no answer of
a report that is closed: this is not the answer cache that NFR-042 forbids.

The list does not hold a conversation whose first answer still runs. For that time only, the page
keeps the identifier of the conversation in its memory, for each report, until sign-out. The
server decides at each open whether it still gives that conversation.

A summary that was made in the report is not a question, and the panel does not show it. A user
can go on with the conversation on the ask screen: the panel then shows a question on all reports
too, with the line "Question. Scope: all reports" over it.

Until the turns are there, the panel shows "Loading your earlier questions…". A question that the
user asks in that time waits for them, and goes out in that conversation: it would start a second
one otherwise. The earlier turns of a report that opens move nothing on the screen.

`shortcut: a report shows its newest conversation only, and the older ones are under "Your
conversations". After a reload of the page, the first question on a report shows only when its
answer has ended. Offer the older ones on the report, and list a conversation from its first
question on, when users miss them there.`

#### Scenario: Two questions on one report

- **WHEN** the user asks a question on a report, and then a second one
- **THEN** both questions show with their answers, the second one first
- **AND** the second one is sent with the `conversation_id` of the first

#### Scenario: The questions of a report that is opened again

- **WHEN** the user leaves a report on which they asked questions, and opens it again, also after
  a reload of the page
- **THEN** the panel shows all of them, as the server gives them now
- **AND** the next question is sent with the `conversation_id` of that conversation
- **AND** the view does not move to them

#### Scenario: A report is opened again while its answer runs

- **WHEN** the user asks a question on a report, the first one or a later one, leaves the report
  and opens it again before the answer has ended
- **THEN** the panel shows the running turn, and the answer goes on to its end
- **AND** the question box is busy until then

#### Scenario: The earlier questions are on their way

- **WHEN** the report is there and its earlier questions are not
- **THEN** the panel shows "Loading your earlier questions…"
- **AND** a question that the user asks makes the box busy, and is sent with the `conversation_id`
  of that conversation when its turns are there and none of them runs

#### Scenario: A report with no question of the user

- **WHEN** no conversation of the user has a question on the report, or all that the user has on
  it are summaries
- **THEN** the panel shows the question box and no turn, and `getConversation` is not called
- **AND** the first question is sent with no `conversation_id`

#### Scenario: An earlier answer on a report that may not be shown now

- **WHEN** an earlier answer used a company or a report that is restricted or withdrawn now
- **THEN** the panel shows the question with the decline that the server gives, and no sentence

#### Scenario: The deleted conversation of a report

- **WHEN** the user deletes a conversation that has questions on a report
- **THEN** the report never shows it again
- **AND** when that report is open, in the frame of the chat view, the panel closes the
  conversation, and the next question starts a new one

#### Scenario: The earlier questions of a report cannot be loaded

- **WHEN** `listConversations` or `getConversation` fails
- **THEN** the panel shows "Your earlier questions could not be loaded." with "Try again", and the
  rest of the screen works
- **AND** a question that the user asks then starts a new conversation
- **AND** a reply 404 is no failure: the conversation was deleted in between

### Requirement: The search screen finds reports in two ways

"By topic" and its results SHALL stand first on the screen, and "By attributes" with its table
after them. "By attributes" shows the company, the title, the type and the dates. "More filters" shows the
others, and they show at once when the user comes back to a list that uses one. It SHALL call `listReports` with the chosen company, the words of a title or a
file name, type, reason, research area, sector, industry, region, analyst and dates. "By topic"
SHALL send a turn with the action `topic_search`. It uses none of the filters, and a line under the
topic says so.

A search by attributes SHALL NOT drop a filter in silence. A text in "Company or ticker" that is
the exact ticker of one company with a report is that company. With any other text, or with a start
date after the end date, the screen searches nothing, keeps the fields, says why at the field and
puts the focus there. "Clear filters" empties the fields and shows every report; without a filter
it is not active.

A topic search whose reply holds `passage` blocks lists no report: the ranker gave no score
([06-answering.md](06-answering.md)). The screen draws no passage, so it SHALL then show "The
search cannot rank the reports at the moment. Try again later." in place of the notice
`passage_only` and of "No report matches.".

`shortcut: the passages of such a reply are not shown here, so the user gets no result until the
ranker is back. List their reports, without a relevance, when users meet this state.`

The topic field SHALL offer the last 8 topics that this user searched in this browser, the
newest first, and those that hold the typed text when the field has text. A topic that the user
takes is searched at once. The browser keeps the list for each user apart, and the "Clear recent
searches" control empties it. The server keeps no such list.

The screen SHALL keep its place while the page is open: a user who leaves it and comes back, by
the Back button of the browser, the link "Back to reports" or the link "Reports", finds the
filters with the chosen company, the page of the list, and the topic search with the page of its
results as they were. The screen keeps in memory what that user chose, and of the
replies of the server the filter values of `getReportFacets` only: the filters show at once with
them, and the screen reads them again at each return. It keeps no row and no topic result: it reads the rows again with `listReports` and the topic search again with `getTurn`, a
topic search that still runs goes on to its end, one that the server no longer gives leaves the
topic part empty, and a reload of the page or another user of the same page starts with an empty
screen. The topic search is read and not run again: its results are those of the search, less
what the server no longer shows, and the topic field shows the question as the server recorded
it. A topic search that could not be read (the session ended, the server or the network failed)
leaves the topic part empty, and the screen asks for it again at the next return. The same user
who signs in again on the same page finds the place.

`shortcut: the screen does not keep a topic that was typed and not searched, and it does not set
the scroll position on the way back. A kept filter
value that the lists no longer offer stays in force. A topic search that lost a report to a
withdrawal shows "No report matches." and not the text of the server. Keep the typed text, set
the scroll position, drop such a value and show that text when users report one of these.`

#### Scenario: By attributes

- **WHEN** the user chooses a company and a type
- **THEN** the screen calls `listReports` with `page_size=20`
- **AND** the table shows date, report, company, type and pages, newest first, 20 a page
- **AND** each row opens the report screen

#### Scenario: By attributes: only companies with a report

- **WHEN** the user types in "Company or ticker"
- **THEN** the screen calls `searchCompanies` with `with_reports=true`, so each company that it
  offers gives at least one report
- **AND** for a company with no report it says "No company with a report matches"

#### Scenario: By attributes: a company that is typed and not chosen

- **WHEN** the user types `zzrl`, which is one ticker, and searches
- **THEN** the field shows that company, and the list has its reports only
- **WHEN** the user types a part of a name and searches
- **THEN** the field keeps the text and says "Choose a company from the list."
- **AND** the list does not change

#### Scenario: By attributes: dates in the wrong order

- **WHEN** "Published from" is after "Published to" and the user searches
- **THEN** the screen says "The start date is after the end date." and does not call `listReports`

#### Scenario: By attributes: a part of the title or of the file name

- **WHEN** the user types a file name such as `RPT000124.pdf`, chooses a reason and an industry,
  and searches
- **THEN** the screen calls `listReports` with `name`, `report_reason` and `industry`

#### Scenario: By attributes: the subject, the frequency and the series

- **WHEN** the user chooses a subject, a frequency and a series, and searches
- **THEN** the screen calls `listReports` with the three
- **AND** a row of the table shows the reason of the report under its type

#### Scenario: A store with no report reason: no empty list

- **WHEN** `getReportFacets` gives no reason, no industry, no subject, no frequency and no series
- **THEN** the screen shows no list for any of them
- **AND** the field for the title or the file name stays

#### Scenario: Recent topics: kept, offered and cleared

- **WHEN** the user searched two topics, and opens the screen again
- **THEN** the topic field offers both, the newest first, and each once
- **AND** a topic that the user takes is searched at once
- **AND** the last line of that list is "Clear recent searches", and after it the field offers none

#### Scenario: By topic

- **WHEN** the user searches a topic
- **THEN** each `report_hit` block is a result with its snippet, the matched part marked, and its
  relevance as "x of 4"
- **AND** the line "Passages that score below 2.0 of 4 are not shown." is under the results

#### Scenario: No result

- **WHEN** a search by attributes returns nothing
- **THEN** the screen shows "No report matches.", names the filters in use, offers "Clear filters"
  and keeps the filters
- **WHEN** a search by topic returns nothing
- **THEN** it shows "No report matches. Try other words, or a wider topic."

#### Scenario: The reports of a topic cannot be ranked

- **WHEN** the reply to a topic search holds the notice `passage_only` and passages
- **THEN** the screen shows "The search cannot rank the reports at the moment. Try again later."
- **AND** it shows neither that notice nor "No report matches."

#### Scenario: Back to the report search

- **WHEN** the user opens a report from the list and comes back
- **THEN** the filters, the page and the topic results are as they were
- **AND** the rows and the topic search were read from the server again

### Requirement: A long list shows in pages

Every list of a screen that can grow SHALL show in pages, with one part for the page buttons
(`aia-pager`): "Previous", the line "Page 2 of 5" and "Next". A list of one page shows no
button. A screen reader hears the new page, and the buttons have the name of their list.

| List | Rows a page | The pages are made by |
|---|---|---|
| The report list of the search screen | 20 | The server (`page`, `page_size`) |
| The topic results of the search screen | 10 | The screen |
| The coverage list | 25 | The screen |
| The earlier conversations of the ask screen | 10 | The screen |
| The conversations in the side bar of the chat view | 20 | The screen, with the small form of the buttons |

A list that the screen makes the pages of arrives whole, so its counts stay those of the whole
list: the count line and the rating mix of the coverage screen do not change with the page. A new
search, and a new filter of the coverage list, start at the first page. When a list gets
shorter, the last page shows.

`shortcut: the screen makes the pages of four lists, because their calls return every row. Give
those calls a page of the server when a list passes some hundreds of rows.`

#### Scenario: The pages of a list

- **WHEN** a list has more rows than one page holds
- **THEN** the first page shows with "Page 1 of 3", and "Previous" is not active
- **AND** "Next" shows the next rows, and on the last page "Next" is not active
- **AND** a list of one page shows no button

#### Scenario: A long coverage list

- **WHEN** the coverage list has 30 rows
- **THEN** the table shows 25 rows and "Page 1 of 2", and the count line says "30 rows"

#### Scenario: Many topic results

- **WHEN** a topic search returns 12 results
- **THEN** 10 show with "Page 1 of 2", and a new search starts at the first page

#### Scenario: Many earlier conversations

- **WHEN** the user has 12 conversations and opens the ask screen
- **THEN** the list shows the 10 newest, and "Next" shows the other 2

#### Scenario: Many earlier conversations in the chat view

- **WHEN** the user has 23 conversations and the chat view is on
- **THEN** the side bar shows the 20 newest with the small page buttons

### Requirement: The coverage screen shows the list and never a restricted value

The screen SHALL load `getCoverage` and show the rating mix, the filters and the table: company,
ticker, sector, rating, target, previous target, model score, last report and analyst. An amount
has the code of its currency, as in the answers: "USD 38.00".

The first filter is a company or a ticker. `getCoverage` has no such parameter, so the screen
filters the rows that it has, by a part of the name or the start of the ticker. The count line then
says "1 of 5 rows", and the rating mix is of the rows that show. With no row there is no rating mix.

The filters SHALL stand in the address of the screen, so that the way back from a report gives the
same list. A link to a report gives that address as `back` in the state of the navigation.

#### Scenario: Back from a report to the coverage list

- **WHEN** the user filters the list, opens a report and comes back
- **THEN** the filters and the rows are as they were

#### Scenario: A restricted row

- **WHEN** a row has `restricted` true
- **THEN** it shows the company, the ticker, the sector, the word "Restricted" and "Not shown"
  in every other column
- **AND** the rating mix does not count it

#### Scenario: A coverage question

- **WHEN** the user asks a question in the coverage box
- **THEN** a turn is sent with the origin `coverage`, and the answer shows under the question, below the table
- **AND** the answer to a later question shows above the earlier ones, which stay

#### Scenario: A user with no linked analyst

- **WHEN** `getMyList` returns `editable` true
- **THEN** the "My names" panel lets the user add a company with the type-ahead and remove one
- **AND** each change calls `putMyList`
- **AND** a company that is on the list already is not saved again: the panel says so
- **AND** after "Remove" the focus goes to the next name, and "Undo" puts the company back at its
  place

#### Scenario: A user with a linked analyst

- **WHEN** `getMyList` returns `editable` false
- **THEN** the "My names" panel shows the companies with no control, and says that the list follows
  the coverage list

#### Scenario: "My names only" with an empty list

- **WHEN** the user turns "My names only" on and the list has no company
- **THEN** the screen says "Your list is empty. Add a company below."

#### Scenario: The footer

- **WHEN** the list is shown
- **THEN** the footer gives the date of the coverage list from `as_of`

#### Scenario: No coverage list is loaded

- **WHEN** `as_of` is empty
- **THEN** the screen says that ratings and price targets come from the reports
- **AND** it shows the question box and "My names", and no rating mix, filter, table or footer

#### Scenario: A model score beside the rating

- **WHEN** a row has a `model_score`
- **THEN** the column "Model score" shows it with two decimal places, beside the rating
- **AND** a row with null shows a dash, and a restricted row "Not shown"
- **AND** when `model_scores_as_of` is not null, the footer gives that date and the line "A model
  score is between -1 and 1. It is a value of the firm's quantitative model and not a rating."
- **AND** nothing on the screen says whether a rating and a score agree

### Requirement: The ask screen opens with the brief on "my names"

The ask screen SHALL load `getBrief` when it opens, in the classic view and in the chat view.
While the screen shows no turn, the panel "Latest on my names" shows the items under the starter
questions: the date, the sentence, a link to the report when the item has a `document_id`, and
the question of the item as a chip with the look of a starter. The panel is one shared part,
`aia-brief`, so that each view stays removable. It shows nothing that the server did not send. A
user who has names, but no item and no restricted name, sees no panel.

#### Scenario: The brief on the empty ask screen

- **WHEN** the ask screen opens and `getBrief` returns items
- **THEN** the panel "Latest on my names" lists them in the order of the reply, each with its date

#### Scenario: A question of the brief

- **WHEN** the user chooses the question of an item
- **THEN** the question is asked, as a starter question is

#### Scenario: The list of the user is empty

- **WHEN** `has_names` is false
- **THEN** the panel shows the line 'Your list "My names" is empty.' with the link "Add companies on
  Coverage and ratings" to the coverage screen, and no item

#### Scenario: A restricted name in the brief

- **WHEN** `restricted` holds a ticker
- **THEN** the panel shows that ticker with the words "restricted, not shown" and nothing else
  of the company

#### Scenario: The brief gives way to an answer

- **WHEN** the screen shows a turn
- **THEN** the panel is not shown

#### Scenario: The brief cannot be loaded

- **WHEN** `getBrief` fails
- **THEN** the panel shows "The brief could not be loaded." and the rest of the screen works

### Requirement: The view goes to what changed

A change that the user asked for SHALL be in view when it is on the screen. The view moves only as
far as it must: a part that is in view already moves nothing. It moves at once, with no smooth
scrolling, so sentences that come fast do not outrun it.

- A new question goes into view on every screen with a question box, also when the user asked it
  from another place: "Ask again", a company of a clarification, a follow-up.
- While an answer grows, the view goes with it until the start of the turn is at the upper edge, on
  `#/chat`, `#/ask`, the report screen and the coverage screen, and in a summary. There it stays: the
  question and the first line do not leave the view while the user reads.
- A user who scrolled past the start to the end of the answer gets the end: the view follows it.
  A user who scrolls up again keeps the place.
- Text that comes in one piece and is higher than the view shows from its first line.
- Another page of the report list, of the topic results or of the coverage list shows from its
  first row. So does the result of a search, when it is out of view.
- The feedback form of an answer, and the text that a question was refused, go into view.

An earlier conversation that opens on an ask screen shows its newest question. The first load of a
screen moves nothing, and neither do the earlier questions of a report that opens.

#### Scenario: An answer grows past the lower end of the window

- **WHEN** an answer of twelve sentences comes, on each screen with an answer
- **THEN** its first sentence stays in view, and the last one is under the lower end

#### Scenario: The user went to the end while an answer grows

- **WHEN** the user scrolls to the end of an answer that still grows
- **THEN** each new sentence is in view
- **AND** when the user scrolls up, the text that they read stays where it is

#### Scenario: An answer comes in one piece

- **WHEN** an answer that is higher than the view comes at once
- **THEN** its first sentence is in view

#### Scenario: A question is asked again from an earlier turn

- **WHEN** the user asks again under an earlier turn, or chooses a follow-up at the end of a page
- **THEN** the new question is in view

#### Scenario: Another page of a list

- **WHEN** the user chooses "Next" under a list
- **THEN** the first row of the new page is in view

### Requirement: Every date and time on a screen is in UTC

The application SHALL show each date and each time in UTC, whatever the time zone of the
browser: a date as `26 Sep 2025`, a time as `26 Sep 2025, 09:15 UTC`. A date filter of the
search screen is a UTC day, as [11-lookups.md](11-lookups.md) gives it, so the table and the
filter agree.

`shortcut: a report that is published late or early in the day of the firm's own time zone shows
the UTC date. Add a display time zone to the settings when the owner names one.`

#### Scenario: A browser in another time zone

- **WHEN** the browser is 10 hours ahead of UTC, and a report has the `published_at`
  `2025-09-26T22:30:00Z`
- **THEN** the report table shows `26 Sep 2025`
- **AND** a filter from 26 Sep 2025 to 26 Sep 2025 keeps the report

#### Scenario: The time of a record

- **WHEN** a turn has the `record_saved_at` `2025-09-26T09:15:10Z`
- **THEN** the screen shows `26 Sep 2025, 09:15 UTC`

### Requirement: Every screen has its empty, busy and failed state

Each screen SHALL show a loader while its first data loads, an empty state when there is none,
and a fixed text with a retry control when a call fails. The loader SHALL go when the wait ends,
and no sooner than 0.3 seconds after the start of that wait, so that it does not flash: from
that moment its veil over the window takes no click, and has faded 0.15 seconds later.

A wait SHALL show where it starts. The sign of a wait is a ring that turns. One rule of
`styles.css` draws it, before the text of a busy button and of a line with the class `aia-wait`.

- A button that started a call SHALL have `aria-busy="true"` and the ring until the call ends:
  sign-in, the change of a password, sign-out, "Ask" and the two "Search" buttons. A second
  press SHALL start no second call. The sign-in button SHALL stay busy until the next screen is
  open.
- A part that loads after the first data SHALL show the ring before a text: the conversations
  in the side bar of the chat view, an earlier conversation, the report list and the coverage
  list after a change of a filter or of the page, a topic search, a summary, the file of a
  report, and a change of "My names".
- The loader SHALL also show while a screen that is opened fetches its code, and while the
  session is read before the first screen opens.
- When a screen has opened, the code of the other screens SHALL be fetched ahead, with no
  loader: a first click on a screen then waits for no code. A screen whose code could not be
  fetched ahead fetches it when it is opened.
- The page SHALL show the ring and "Loading…" until the application has started.

`shortcut: a screen that is opened while its code is still on its way has no loader for that
wait, and the screen that is open stays until the code has arrived. Show a loader for it when
users of a slow line report a click that seems to do nothing.`

`shortcut: a screen whose code cannot be fetched when it is opened shows no text: the loader
goes, and the screen that is open stays. Show "This could not be loaded." with "Try again" for
it when a user reports a click that does nothing.`

#### Scenario: A call fails

- **WHEN** a read call returns 500
- **THEN** the screen shows "This could not be loaded." and a "Try again" button
- **AND** the ask screen and the chat screen name what could not be loaded: "The conversation
  could not be loaded.", or "The starter questions and your conversations could not be loaded."
- **AND** no error code or server text is shown

#### Scenario: A button waits

- **WHEN** a user presses "Sign in" and the reply has not arrived
- **THEN** the button shows the ring and "Signing in…", and has `aria-busy="true"`
- **AND** a second press sends no second call

#### Scenario: A list waits

- **WHEN** the chat view opens and the conversations have not arrived
- **THEN** the side bar shows the ring and "Loading…" in the place of the list

#### Scenario: The loader goes when the data is there

- **WHEN** the first data of a screen arrives after a wait of more than 0.3 seconds
- **THEN** a click on a control of the screen is taken at once
- **AND** the veil of the loader has faded 0.15 seconds later

#### Scenario: The code of a screen loads

- **WHEN** the first screen is opened, and its code has not arrived
- **THEN** the loader shows until the code has arrived

#### Scenario: The code of the other screens is fetched ahead

- **WHEN** the first screen has opened
- **THEN** the browser fetches the code of the other screens, and no loader shows for it
- **AND** a first click on another screen asks for no code

#### Scenario: Before the application starts

- **WHEN** the page is open and the code of the application has not arrived
- **THEN** the page shows the ring and "Loading…"

### Requirement: A screen does not jump while it loads

What the user reads SHALL stay in its place while the rest of the screen arrives:

- A screen with the header shows the header with its first paint. The application reads the screen
  from the address, before the session is known and before the code of the screen has arrived.
- The white sheet is at least as high as the window, so the footer starts under the window and data
  that arrives does not push it out of view.
- On "Coverage and ratings", the place of the list is kept while the list loads, so the blocks under
  it do not move down when it arrives.

Measured with Lighthouse (layout shift) on the sample data: 0.10 to 0.20 on the screens with the
header before this requirement, at most 0.01 after it.

#### Scenario: A page loads again and the session is slow

- **WHEN** a user loads `#/results` again, and the reply with the session has not arrived
- **THEN** the header and the breadcrumb show already

### Requirement: The first data of a screen is asked for early

A wait is mostly the way to the server and back. So a call SHALL NOT wait for another one that it
does not need:

- When the application starts, it asks for the session and for the first data of the screen of the
  address at the same time. The screen still opens only with a session.
- When the pointer rests on a link to a screen for 0.08 seconds, the application asks for the first
  data of that screen. A screen that the user chose filters for asks by itself.
- When the first screen has opened, the browser fetches the files of the report viewer ahead.

The screen gets the reply that is on its way. A reply is used once. It is not used after 10 seconds,
or after a call that changes something, sign-out included: a report can be withdrawn or restricted
in between. A reply with an error is the error of the screen, and a line that failed is tried again.

#### Scenario: The pointer rests on a link

- **WHEN** the pointer rests on "Results", and the user clicks it
- **THEN** the list is asked for once, before the click

#### Scenario: A page loads again

- **WHEN** a signed-in user loads `#/results` again
- **THEN** the session and the list are asked for together, once each

### Requirement: The files of the front end arrive small and are kept

The server SHALL send a file of the built front end with `Content-Encoding: gzip` and
`Vary: Accept-Encoding` when the request accepts gzip. Three kinds go out as they are: a file
under 500 bytes, a font, and an image that is compressed already. The server SHALL send a JSON
reply of the API of 1,000 bytes or more in the same way, and it compresses that reply at each
request: in December 2026 the coverage list was about 85 kB of JSON, three flights of packets
on a new connection, and one flight when compressed. Over HTTP/2 a smaller reply leaves in
one packet either way. The server SHALL NOT compress the stream of a turn: a compressor holds
text back, and the sentences of an answer would arrive late or in lumps. It SHALL NOT compress
the file of a report: a PDF is compressed already. It compresses no other reply, and no JSON
reply that comes in parts: each part leaves when it comes, as it is.

The server SHALL send a font with the type `font/woff` or `font/woff2` on every host. The
type of a file comes from the tables of the host, and the Linux host of the deployment has no
table that knows a font: the font would go out as `application/octet-stream`, and compressed.

The build puts the hash of the content of a file in its name: `main-VHOQJW5Q.js`. It does so
for the code, for the style file, and for the fonts in `media/`. The server SHALL send such a
file with `Cache-Control: public, max-age=31536000, immutable`, so the browser keeps it and
does not ask for it again. The code of the report viewer in `assets/` has the version of its
library in its name (`viewer-6.5.1538.min.mjs`, and its worker). A new version has a new name,
so the server SHALL send that code as it sends a file with a hash. The other files of the viewer
in `assets/` change with the library only, and SHALL carry `Cache-Control: public, max-age=86400`:
asking for each of them delayed the first page of a report. Every other file of the front end
SHALL carry `Cache-Control: no-cache`: the page and the icon. The browser then asks at each
use whether the file changed, so a new deployment shows at the next load. A reply with an error
status carries `no-store`, as an API reply does
([03-accounts-and-sessions.md](03-accounts-and-sessions.md)).

A file with a hash or a version in its name never changes, so the server SHALL compress it
once: it keeps the reply of the first request in memory and sends it again to each browser that
takes gzip. A request for a part of a file, and one that asks whether the file changed, is
answered by the file itself. A reply that is not a success is not kept. Neither is a reply that
was cut because the browser left before its end: every later browser would get a part of the
file. Every other file is compressed at each request, which takes under 1 ms. In December 2026
the first load was 12 files, 199 kB as sent in the place of 818 kB, and the server spent under
1 ms on a kept file in the place of 26 ms for the first screen and 107 ms more for a report. The
code of the other screens, which the browser fetches ahead when the first screen has opened, is
not in that count: it was about 260 kB as sent, of which 227 kB for the report screen.

The first load SHALL NOT hold the animation engine of the framework (61 kB). No part of the
application has an animation of the framework, and the parts of the component library move
with CSS: the engine is a file of its own, which comes only when a part asks for it.

#### Scenario: A file of the front end is sent compressed

- **WHEN** a request that accepts gzip asks for a file of the build
- **THEN** the reply has `Content-Encoding: gzip`, and fewer bytes than the file
- **AND** a request that does not accept gzip gets the bytes of the file
- **AND** both replies carry the safe headers
- **AND** a font goes out as it is, with the type `font/woff2`, also where the host does not
  know that type

#### Scenario: A built file is kept, the page is not

- **WHEN** the browser asks for `main-VHOQJW5Q.js` and for the page
- **THEN** the file carries `Cache-Control: public, max-age=31536000, immutable`, and the
  page carries `Cache-Control: no-cache`
- **AND** a file of the report viewer is kept for a day, also when its name looks like one
  with a hash, but its code with the version of the library in the name is kept as a built
  file is
- **AND** a file of an older build, which is not there, gets 404 with `no-store`

#### Scenario: A file that never changes is compressed once

- **WHEN** two browsers that take gzip ask for `main-VHOQJW5Q.js`
- **THEN** the second gets the reply that the server kept from the first, with its own request
  identifier
- **AND** a request that asks whether the file changed gets 304 from the file itself
- **AND** a reply "not there" is not kept, and the page is read at each request

#### Scenario: A reply that was cut is not kept

- **WHEN** the first browser that asks for `main-VHOQJW5Q.js` leaves before the end of the reply
- **THEN** the server keeps nothing of that reply
- **AND** the next browser gets the whole file, and that reply is kept

#### Scenario: A JSON reply of the API is sent compressed

- **WHEN** a request that accepts gzip reads the coverage list or a page of the report list,
  of 1,000 bytes or more
- **THEN** the reply has `Content-Encoding: gzip` and `Vary: Accept-Encoding`, and its
  `Content-Length` is the number of the bytes as sent
- **AND** it carries the request identifier and `Cache-Control: no-store`, as every API reply
- **AND** the bytes, unpacked, are those that a request that does not accept gzip gets
- **AND** a JSON reply under 1,000 bytes, as an error reply is, goes out as it is

#### Scenario: The stream of a turn and the file of a report are not compressed

- **WHEN** a request that accepts gzip opens the stream of a turn, or the file of a report
- **THEN** the reply has no `Content-Encoding`
- **AND** nothing holds an event of the stream back: it leaves when it is written

### Requirement: A box has square corners, and a button a small corner

A box, a card, a panel, a list, a text field and a text area SHALL have square corners. A button
SHALL have a corner of 4 pixels, and a button with text for the main action of a form is 48 pixels
high. The number of a citation is a circle. Text in capitals has a letter spacing of 1 pixel. The
weight for emphasis is medium (500), and the label of a field is bold. A field keeps a border that
a user with low vision can see: its colour is `--aia-line-strong`. A list of choices (`select`)
shows an arrow that the page draws, 14 pixels from the right edge of its box, and the box leaves
room for it: the arrow of the browser stands at the very edge. With a forced palette the arrow
of the browser shows.

#### Scenario: The shape of a field and of a button

- **WHEN** a screen shows a text field, a text area or a box
- **THEN** its corner radius is 0
- **AND** a button with text has a corner radius of 4 pixels

#### Scenario: The arrow of a list of choices

- **WHEN** a screen shows a list of choices
- **THEN** its arrow is the one that the page draws, 14 pixels from the right edge
- **AND** the text of a choice does not run under the arrow

### Requirement: The screens work with a keyboard and a screen reader

Every control SHALL be reachable and usable with the keyboard, have a visible focus mark and an
accessible name. Text and controls SHALL meet a contrast of 4.5 to 1. Motion SHALL stop when the
user asks for reduced motion.

Each screen SHALL name itself in the title of the browser tab, before the name of the
application, as "Find reports · Analyst Insights AI": tabs, the history and a screen reader tell
the screens apart by it. The report screen names its report there, and the chat screen its
conversation.

A table that a narrow window scrolls sideways SHALL take the focus, with a name, so that the
keyboard can scroll it. A control that can lose its use while it has the focus, as "Next" on the
last page of a list, SHALL keep the focus: it is marked as not active, and its press does nothing.

#### Scenario: The title of the browser tab

- **WHEN** the user opens the sign-in screen, the ask screen, the search screen, the coverage
  screen and a report
- **THEN** the tab reads "Sign in", "Ask", "Find reports", "Coverage and ratings" and the title
  of the report, each before " · Analyst Insights AI"
- **AND** the chat screen with no conversation reads "Ask · Analyst Insights AI"

#### Scenario: Keyboard only

- **WHEN** a user signs in, asks a question, opens a source and opens the report with the
  keyboard only
- **THEN** each step works, and the focus is always visible
- **AND** after each change of screen the focus is on the main region of the new screen, not on
  the page body. On the sign-in screen it is on the user name

#### Scenario: The automated check

- **WHEN** the end-to-end tests run
- **THEN** an accessibility scan of each screen reports no serious finding

### Requirement: The QA engineer can address every part

Each part that a scenario names SHALL carry a `data-testid`. The end-to-end tests SHALL use these
and run on the fakes, signed in through the development sign-in route.

#### Scenario: The end-to-end run

- **WHEN** the end-to-end tests run on a fresh start with the fixtures
- **THEN** they cover: sign-in, an answered question with a citation, a restricted decline, a
  question on one report with the "ask all reports" offer, both searches, and the coverage screen
  with a restricted row

## The two views

The application has two views of the same screens and the same data. The owner tries both, and may
remove one of them later. The classic view is the screens above, with the header, the tabs and the
footer. The chat view is option A of the chat mockup: a side bar, a thread and a panel. No view
changes the API: the chat view sends its turns with the `origin` value `ask`.

### Requirement: The classic view is switched off

The constant `CLASSIC_VIEW` in `core/classic-view.ts` says whether the user can have the classic
view. It is `false`. While it is `false`:

- The view is `chat`, whatever the browser keeps, and the switch "Classic / Chat" does not show.
- The start route and an unknown route open `#/chat`. `#/ask` leads to `#/chat`, with the
  conversation of the address: an address that somebody kept still works.
- The sign-in screen keeps the header and the footer.
- The requirement "The user chooses between two views" does not hold. Its tests wait.

The code of the classic view stays, with its unit tests. `true` brings the view back, with the
switch, and the tests of the switch run again. The end-to-end tests of the ask screen run on
`#/chat` since then: before the classic view comes back, run them on `#/ask` too.

#### Scenario: No switch shows

- **WHEN** a user whose browser keeps `classic` opens the application
- **THEN** `#/chat` opens with the side bar, and no screen shows the switch

#### Scenario: An address of the classic view

- **WHEN** the user opens `#/ask?conversation=<id>`
- **THEN** `#/chat?conversation=<id>` opens and shows the same turns

### Requirement: The user chooses between two views

This requirement holds only while `CLASSIC_VIEW` is `true`.

The application SHALL have one view setting with the values `classic` and `chat`, and the browser
SHALL keep it. A switch "Classic / Chat" SHALL float as a tab at the right edge of the window, at
the same place in both views, on every screen of a signed-in user. It lies over the screen and
takes no room of it. Its `data-testid` value is `view-switch`. The address sets the view too:
`#/chat` sets `chat`, and `#/ask` sets `classic`. The start route and an unknown route SHALL open the ask screen of the kept view.
The sign-in screen has the header and the footer in both views.

#### Scenario: The switch floats

- **WHEN** a signed-in user opens a screen in the classic view or in the chat view
- **THEN** the switch shows at the right edge of the window, outside the header and the side bar
- **AND** the sign-in screen does not show it

#### Scenario: The switch keeps the conversation

- **WHEN** the user has a conversation open on `#/ask?conversation=<id>` and chooses "Chat"
- **THEN** `#/chat?conversation=<id>` opens and shows the same turns
- **AND** "Classic" opens `#/ask?conversation=<id>` again

#### Scenario: The switch on another screen

- **WHEN** the user chooses the other view on the report search, a report or the coverage screen
- **THEN** the same screen shows in the frame of the other view
- **AND** the address and the content of the screen do not change, and the focus stays on the
  switch

#### Scenario: The browser keeps the view

- **WHEN** the user chose the chat view and opens the start route later
- **THEN** `#/chat` opens

#### Scenario: The address sets the view

- **WHEN** the kept view is `classic` and the user opens `#/chat`
- **THEN** the chat view shows, and `chat` is the kept view
- **AND** `#/ask` sets `classic` in the same way

### Requirement: The user deletes a conversation

Each line of the list of conversations, in the ask screen of the classic view and in the side
bar of the chat view, SHALL have a control "Delete". It SHALL ask first, in the line itself: "Delete this
conversation? You will not see it again. The firm keeps its record.", with "Delete" and "Cancel".
Only "Delete" calls `deleteConversation`. The control is one shared part,
`aia-delete-conversation`.

#### Scenario: A conversation is deleted from the list

- **WHEN** the user chooses "Delete" and then "Delete" again
- **THEN** the line goes from the list, and the other lines stay
- **AND** the open conversation closes when it is that one, and the screen shows no turn

#### Scenario: The user keeps the conversation

- **WHEN** the user chooses "Delete" and then "Cancel", or presses Escape
- **THEN** nothing is sent, and the focus is on the control "Delete" of that line

#### Scenario: The deletion fails

- **WHEN** `deleteConversation` fails
- **THEN** the line stays, with "It was not deleted. Try again."
- **AND** a reply 404 is no failure: the conversation was deleted already

### Requirement: The chat view has a frame of its own

On the chat screen the shell SHALL NOT draw the header, the menu and the footer. It SHALL draw a
side bar on the left with: the mark and the name of the product, "New conversation", links to the
four screens, a link to the guides, the conversations of the user with title, date and time,
newest first, the display name with the role and the side, and sign-out. The line of the open
conversation is the current one: the address names it. A title takes up to two lines. With more than
20 conversations a field "Find a conversation" stands above the list. It keeps the titles that hold
the typed words, or says "No conversation has these words."
Every other screen opens under the header, with no side bar.

The side bar, and the panel of the chat screen, are side navs of Angular Material. Each has a
toggle with `aria-expanded` and `aria-controls`, and the browser keeps each state.

The first stop of the Tab key is a control that shows only while it has the focus: "Skip to the
question box" on the chat screen, and "Skip to the screen" on the other screens.

#### Scenario: The side bar closes to a rail

- **WHEN** the user chooses "Hide the side bar"
- **THEN** the side bar shows icons only, each with a name, and the account is a menu with
  sign-out
- **AND** the toggle is named "Show the side bar", has `aria-expanded` `false`, and keeps the focus
- **AND** the rail has a control "Your conversations". It opens the side bar, and the focus is on
  the heading of the list
- **AND** the side bar is still a rail after the page loads again

#### Scenario: A screen from the side bar

- **WHEN** the user chooses "Reports" in the side bar
- **THEN** the report search shows from its top, under the header, with no side bar
- **AND** the menu marks "Reports" as the current screen
- **AND** "Ask" in the menu leads back to the chat screen with its side bar

#### Scenario: The guides open from the side bar

- **WHEN** the user chooses "AI agents and API" in the side bar
- **THEN** a new tab shows the guide to the tools for AI agents, and it links to the guide to the
  HTTP API
- **AND** the commands of the guides hold the address of this application
- **AND** the guides need no sign-in: they are the public files `docs/mcp.md` and `docs/api.md`
- **AND** a guide has the mark and the look of the application, a link back to it, and a list of
  its sections. It names no file that the reader cannot open
- **AND** each block of code has a button "Copy", which says "Copied" or that it failed. With no
  script there is no button

#### Scenario: The chat view on a narrow window

- **WHEN** the window is 900 pixels wide or less
- **THEN** the side bar and the panel are closed at the start, and a top bar shows the button of
  the side bar, the mark, the name and "New conversation"
- **AND** the side bar and the panel open over the thread
- **AND** the Escape key, a click beside it, and a link of the side bar close it

#### Scenario: The chat view on a window of middle width

- **WHEN** the window is from 901 to 1,200 pixels wide, and the panel of the chat screen is open
- **THEN** the panel stands beside the thread, and the side bar is a rail
- **AND** "Show the side bar" opens the side bar and closes the panel: the two do not fit beside
  the thread

#### Scenario: The control Skip

- **WHEN** the user presses the Tab key once on the chat screen, and chooses "Skip to the question
  box"
- **THEN** the focus is in the question box
- **AND** on another screen of the frame the control is "Skip to the screen", and the focus goes
  to the screen

### Requirement: The chat screen shows a conversation as a thread

`#/chat` SHALL show the turns of the conversation with the oldest first, the question box under
the thread, and a panel on the right with the sources and the checks of one turn. The question box
is one box. It holds the text, the scope, the counter and the Ask button, in this order. The
counter shows from 1,600 characters. With no report to choose, the scope is the line "Scope: all
208 reports that you can read". With a report it is two buttons, and the report shows by its
title. An account with notes has the choice "Answer from" in place of the line.

The Ask button is the one framed control of the box. Under an answer, copy, "Read aloud" and the
two thumbs are icons with no frame, each with its name for a screen reader and in a hint. The
control of the panel and "Build a NAV model" are text with no frame. In the side bar the bin of a
conversation shows with the pointer or the focus on its line, and always on a device with no
pointer.
It SHALL use the
shared parts and the conversation logic of `#/ask`, and keep the conversation in the address as
`#/ask` does. Each ended turn SHALL have a control that opens the panel for this turn: "Sources and
checks", or "Checks on this turn" when the turn has no source. The empty screen shows the large
mark, the title and the starter questions, each a line of text with its mark and no frame, and the control
"What can I ask?", which opens the text of the help there.

A question that was typed and not sent SHALL stay in the box when the user opens another screen and
comes back, and when the session ends by itself and the same user signs in again. It is in the memory
of the page only, and a sign-out drops it.

In a window of 760 pixels or less in height, the box has one line with the Ask button beside it.

The first question names the conversation: the title above the thread, in the column of the
thread, and the title of the browser tab. A question on one report has the title of the report
before it.

The head of the panel stays in view while the panel scrolls. It holds the control "Help", which
shows a short text on what to ask, the citation numbers, the views and the checks. The help shows
the white number of a passage or a list and the grey number of a whole-report summary as they look in an
answer, each with what it means. With more than one turn, the panel names the question that it
belongs to. Under the head, one line gives the result of the checks, as "Checks: 10 of 10 sentences passed and are
shown.", and leads to the checks, which stand under the sources. The keyboard can scroll the
panel as it can scroll the thread.

#### Scenario: A thread in the chat view

- **WHEN** the user asks a question on `#/chat`
- **THEN** the question shows at the end of the thread, and the answer under it, block by block
- **AND** the question stands at the upper end of the thread and stays there while the answer grows
- **AND** the panel comes with the first question at once, with no slide
- **AND** the same holds when an earlier conversation opens: its newest question stands at the
  upper end
- **AND** the panel shows the sources and the checks of this turn
- **AND** the address holds the conversation

#### Scenario: A decline in the chat view

- **WHEN** a turn is declined
- **THEN** the thread shows the decline, and the turn has the control "Checks on this turn"
- **AND** in a conversation with more than one turn the panel says "For the question" and not "For
  the answer to"
- **AND** the panel shows the checks, and why it lists no source: "The reports were searched. Too
  little evidence was found, so no source is listed." after a search, and else "No report was read
  for this question."
- **AND** when passages were found but they hold no answer, the check "Enough evidence" says "Not
  passed" and not "Passed"

#### Scenario: A list of reports in the chat view

- **WHEN** the answer of a turn is a list of reports
- **THEN** the panel says "The answer lists the reports themselves, so no source is listed."

#### Scenario: A citation in the chat view

- **WHEN** the user chooses a citation number of any turn
- **THEN** the panel opens with the sources of that turn, and the source is marked and has the
  focus
- **AND** each sentence of the thread that cites this source is marked
- **AND** the Escape key on the source leads the focus back to the citation number
- **AND** when the panel closes, no sentence stays marked

#### Scenario: The question box of the chat view

- **WHEN** the chat screen shows
- **THEN** the scope control and the Ask button are inside the question box, the scope control
  before the button

#### Scenario: The panel closes and opens

- **WHEN** the user chooses "Hide the sources and checks"
- **THEN** the panel hides, and the toggle "Show the sources and checks" with `aria-expanded`
  `false` shows at the same corner
- **AND** the focus is on the control that opened the panel, or on this toggle
- **AND** the panel is still closed after the page loads again
- **AND** the control of a turn opens the panel for that turn
- **AND** the thread does not scroll to the side while the panel slides in

#### Scenario: An earlier conversation in the chat view

- **WHEN** the user chooses a conversation in the side bar
- **THEN** its turns show with the oldest first, and no model runs
- **AND** the next question is sent with that `conversation_id`

#### Scenario: A new conversation in the chat view

- **WHEN** the user chooses "New conversation"
- **THEN** the empty screen shows, and the focus is in the question box
- **AND** the next question is sent with no `conversation_id`
- **AND** no line of the conversations is the current one
- **AND** the focus is in the question box too when `#/chat` opens with no conversation

#### Scenario: A starter question in the chat view

- **WHEN** the user chooses a starter question of the empty screen
- **THEN** it is asked with its `suggestion_id`
- **AND** the focus is in the question box, as after the choice of a follow-up chip

#### Scenario: Keyboard only in the chat view

- **WHEN** a user asks a question, opens a source, closes the panel and the side bar, and opens
  another screen with the keyboard only
- **THEN** each step works, and the focus is always visible and never on the page body

#### Scenario: The automated check of the chat view

- **WHEN** the end-to-end tests run
- **THEN** an accessibility scan of the chat screen, empty and with an answer, with the sides open
  and closed, and of a screen in the chat frame reports no serious finding

### Requirement: The mark of the chat view moves, and stops on request

The mark of the side bar SHALL wake once when the application opens. The mark of the side bar and
the mark beside an answer SHALL turn while a request runs. The large mark of the empty screen
SHALL blink, and a switch "Motion" beside it stops the blink; the browser keeps this choice. The
switch is a native checkbox with the role `switch` and the look of the switch "Suggestions".
All of it is CSS keyframes. When the system asks for reduced motion, no mark moves, the switch
"Motion" does not show, and the side bar and the panel open with no slide. The empty screen
comes in one step of 0.2 seconds.

#### Scenario: The mark turns while a request runs

- **WHEN** a turn runs
- **THEN** the mark of the side bar and the mark beside the answer turn
- **AND** they rest when the turn ended

#### Scenario: The Motion switch

- **WHEN** the user turns "Motion" off on the empty screen
- **THEN** the large mark does not blink
- **AND** "Motion" is still off after the page loads again

#### Scenario: Reduced motion in the chat view

- **WHEN** the system asks for reduced motion
- **THEN** no mark moves, and the switch "Motion" does not show

### Requirement: Each view can be removed

The code of one view SHALL NOT use the code of the other view. Only the files of the last row of
this table know that there are two views. All paths are under `web/src/app/`.

| Belongs to | Files |
|---|---|
| The classic view | `ask/` |
| The chat view | `chat/` and `core/chat-frame/`. In `core/shell/`: the element `aia-chat-frame` around `main`, and `full`. In `shared/answer/`: the content and the class `free` of `aia-turn`. In `core/turn-runner.service.ts`: `running` and `ended` |
| Both views | `shared/answer/conversation.ts`, `core/conversation-list.service.ts`, `core/kept.ts`, `core/credit.ts`, `core/credit.component.ts`, `core/read-keys.component.ts`, the header, the menu and the footer of the shell, and every other screen and shared part |
| Both views exist | `core/classic-view.ts`, `core/view.service.ts` and `core/view-switch.component.ts`. They are used in `app-routing.module.ts` (the start route and `#/ask`), `core/core.module.ts`, `core/shell/` (`askRoute` in the menu, and the switch) and `report/report.component.ts` (the ask route of the view) |

To remove the chat view:

1. Delete `chat/`, `core/chat-frame/`, `web/e2e/chat/` and the route `chat`. Take `#/chat` out of
   the tests in `web/e2e/scroll/` and `web/e2e/smoke/`.
2. In the shell, take `main` out of `aia-chat-frame`, and delete `frame`, `full` and the style rules
   of `main.full`. The header and the footer then always show.
3. Delete the files of the row "Both views exist" and each use of them. The start route is `ask`.
4. Take the side nav and the menu of Angular Material out of `core/core.module.ts`.
5. Delete what only the chat view used: `running` and `ended` in `core/turn-runner.service.ts`,
   and the content and the class `free` of `aia-turn`.
6. Delete this section, and the row `#/chat` in [contracts.md](../contracts.md), section 8.

To remove the classic view:

1. Delete `ask/` and the route `ask`. Keep its redirect to `chat` while people may hold an old
   address.
2. Delete the files of the row "Both views exist" and each use of them. The start route is `chat`.
3. Delete the tests that wait: search for `CLASSIC_VIEW` in the tests.
4. Move the requirements of the chat view up into the requirements of the ask screen.

#### Scenario: A view does not use the other view

- **WHEN** the code of the front end is read
- **THEN** no file of the classic view imports a file of the chat view, and no file of the chat
  view imports a file of the classic view
- **AND** only the files of the row "Both views exist" import the view setting

The parts of the chat view have these `data-testid` values: `skip`, `side-bar`,
`side-toggle`, `menu-toggle`, `conversations-toggle`, `new-conversation`, `new-conversation-top`,
`navigation`, `conversations`, `no-conversations`, `account`, `user`, `role`, `sign-out`,
`thread`, `title`, `asked`, `turn-panel`, `panel`, `panel-toggle`, `panel-for`, `help-toggle`,
`help`, `help-numbers`, `checks-summary`, `no-sources`, `empty`, `greeting`, `motion`, `starters`,
`message`, `load-failed`, `conversation-loading`, `conversations-loading` and `scope`.
