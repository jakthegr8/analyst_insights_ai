# Specification 19: private notes, a NAV model and a report draft

An analyst keeps notes of meetings, documents and recordings, asks questions on them and gets
answers with their evidence. From the notes the analyst builds a NAV model of a mine, and from both
a Word draft of an initiation report. Decision: [contracts.md](../contracts.md), D-22.

Both steps are built and run on the fakes. On Azure the notes are off until the settings
`AIA_AZURE_NOTES_BLOB_URL` and `AIA_AZURE_NOTES_INDEX` are set: the variable `private_notes` of the
[deployment](16-azure-deployment.md) makes the storage account and sets both. Recordings have a
switch of their own, `AIA_NOTES_RECORDING`, which is off until the test of the open points is done.

| Step | What it brings |
|---|---|
| 1 | Typed notes and PDF files, questions on notes, the NAV model, the Word draft |
| 2 | Voice notes and recordings of meetings |
| 3 | A transcript (TXT, VTT, SRT), a picture or a video as a note |
| Later, not in this specification | Word and Excel files as notes, sharing of a note |

The notes hold invented text only. A note on a real meeting can hold inside information, so real
notes need the approval of compliance first ([governance.md](../governance.md), risk R3). The code
is the same for both: what changes is who gets an account that may save.

## Words

| Word | Meaning |
|---|---|
| Note | One item that an analyst saves: a typed text, a PDF file or a recording |
| Owner | The account that saved the note, the model or the draft |
| Sample note | A ready-made note with invented text that comes with the application |
| Model | The inputs and the result of one NAV calculation |
| Draft | The sections that the application wrote from notes and one model. The Word file is made from them at each download |

## Contract changes

The technical lead changed these before the build.

| File | Change |
|---|---|
| [ports.py](../../contracts/ports.py), `FileStore` | A fifth area `notes`, and `delete(area, path)`, which works on that area only. The four other areas still have no delete |
| `ports.py`, `Search` | No change. The application gets a second instance of it, for the index `internal` |
| `ports.py`, `Speech` | Step 2: a call that turns a long recording into text with times and speakers |
| [openapi.yaml](../../contracts/openapi.yaml) | The operations of the table below, and the field `sources` of `createTurn` |
| [schemas](../../contracts/schemas/) | A new file `notes.schema.json`: note, note passage, model, draft. The field `notes` of an account. The kind `note` of a source of an answer |

| Operation | Does |
|---|---|
| `listNotes`, `getNote`, `createNote`, `updateNote`, `deleteNote`, `restoreNote` | The notes of the user |
| `getNoteFile` | The PDF or the sound of a note |
| `listModels`, `getModel`, `createModel`, `updateModel`, `deleteModel` | The NAV models of the user |
| `proposeInputs` | Reads the notes and proposes inputs for a model |
| `getModelWorkbook` | The Excel file of a model |
| `listDrafts`, `getDraft`, `createDraft`, `getDraftFile`, `deleteDraft` | The Word drafts of the user |

## Limits

These are starting values in `app/settings.py`, for each account.

| Limit | Value |
|---|---|
| Typed note, or the words of a transcript | 100,000 characters |
| PDF file | 50 pages and 20 MB |
| PDF files a day | 5 |
| Typed notes a day | 50 |
| Runs of `proposeInputs` a day | 20 |
| Drafts a day | 10 |
| Recording (step 2) | 1 hour |
| Recordings a day (step 2) | 3 |
| Time until a deleted note is erased | 30 days |

A day is a UTC day. A PDF of 50 pages costs about 0.25 US dollars to read, so the PDF files of one
account cost at most about 1.25 US dollars a day.

## Requirements

### Requirement: Saving needs a personal account

Each account SHALL have the field `notes` with the value `samples` or `own`. An account without the
field has `samples`. The account tool sets it with `set-notes`, and leaves an admin event as for
each change of an account.

An account with `samples` SHALL see the sample notes, a sample model and a sample draft, and may ask
questions on them. It cannot save, change or delete anything: each such operation replies 403, and
the screens show no button for it. The screen says that saving needs a personal account. An account
with `own` SHALL see its own items only, and no samples.

An account that several people use, such as a demonstration account, SHALL have `samples`: all who
sign in with it would read the same notes.

#### Scenario: A shared demonstration account

- **WHEN** a user with `samples` opens the notes
- **THEN** the sample notes are listed, with no button to add, change or delete
- **AND** `createNote` replies 403 and stores nothing

#### Scenario: A personal account starts empty

- **WHEN** a user with `own` opens the notes for the first time
- **THEN** the list is empty, and the screen offers to write a note or to add a PDF

#### Scenario: An administrator lets an account save

- **WHEN** an administrator runs `set-notes` with `own` for an account
- **THEN** the account can save after its next sign-in, and one admin event exists

### Requirement: Only the owner reaches a note

Every operation on a note, a model or a draft SHALL take the owner from the session and never from
the request. An item of another user replies 404, as an item that does not exist does. No role opens
the items of another user, and an administrator has no operation for it.

Every path in the area `notes` SHALL start with the `user_key` of the owner. Every passage in the
index `internal` SHALL hold that key, and one function SHALL build every query on this index and add
the clause on the owner. The index `published` never holds a passage of a note, so no question on
reports can reach one by a mistake in a filter.

The tools for agents ([mcp.md](../mcp.md)) SHALL reach no note, no model and no draft, also with a
token of the owner. No log line, no review item and no starter or suggestion of another user SHALL
hold text of a note.

#### Scenario: The note of another user

- **WHEN** a user asks for the identifier of a note of another user
- **THEN** the reply is 404, for reading, changing, deleting and for its file

#### Scenario: Two users with a note on one company

- **WHEN** two users have a note on the same company, and one of them asks a question on notes
- **THEN** each query on the index `internal` holds the key of that user
- **AND** the answer cites no note of the other one

#### Scenario: An agent asks for a note

- **WHEN** an agent with the token of an analyst asks about something that only a note of the
  analyst says
- **THEN** no tool returns the note or its words

### Requirement: A note is typed text or a PDF file

A note SHALL have a title, a kind (`meeting`, `call`, `document` or `other`), the date of the event,
and its text or its file. The company and the names of the people are optional. The owner chooses
the company with the type-ahead of the companies. The date is today when the owner gives none.

`createNote` SHALL check a file before it stores it, by the check of the loader on a PDF
([04-loading.md](04-loading.md)), and SHALL refuse a file over a limit, an encrypted file and a file
that is no PDF. A change of a note may send the longest text. The limit of 64 KiB on a request body
stays for every other operation. The reply
comes when the note is stored. The reading goes on after it, and the note has the status `reading`,
then `ready` or `failed` with the reason. A restart of the application SHALL read a note again that
was left at `reading`.

A PDF with almost no text gets the status `failed`, as in the loader: no text is read from a
picture.

#### Scenario: A typed note

- **WHEN** an owner saves a typed note on a meeting
- **THEN** it is in the list, with its title, date, company and people, and gets the status `ready`

#### Scenario: A PDF over the limit

- **WHEN** an owner adds a PDF of 51 pages
- **THEN** the reply names the limit of 50 pages, nothing is stored, and no parser is called

#### Scenario: The sixth PDF of a day

- **WHEN** an owner has added 5 PDF files on this UTC day and adds another one
- **THEN** the reply is 429, and nothing is stored

#### Scenario: A restart during the reading

- **WHEN** the application stops while it reads a note
- **THEN** the note is read again after the start, and it has each passage once

#### Scenario: A scanned PDF

- **WHEN** a PDF holds pictures of pages and almost no text
- **THEN** the note has the status `failed`, and the screen says that no text was found

### Requirement: A transcript, a picture and a video become a note in the browser

The browser SHALL turn each of these into a form that the server takes already, so the limits, the
checks and the day counts of that form hold for it:

- A transcript (TXT, VTT or SRT) becomes text in the field of a typed note, and the owner can correct
  it before saving. The numbers and times of a subtitle file are left out, and a speaker that it names
  stands at the start of the paragraph. The words go under a text that is there already.
- A picture becomes a PDF of one page. Only its text is read: a chart or a scene is not described.
- A video becomes its sound, and the note is a recording. The pictures of the video are not sent. A
  video has at most 500 MB, and needs the agreement and the switch of the recordings.

#### Scenario: A transcript with speakers

- **WHEN** an owner chooses a VTT file in which one speaker says two lines in a row
- **THEN** the field holds one paragraph with the name of the speaker, and no time

#### Scenario: A video

- **WHEN** an owner chooses a video of a meeting and saves
- **THEN** the server gets a sound file, and the note is a recording with its speakers

#### Scenario: A file that the browser cannot read

- **WHEN** a video has no sound, or the browser does not know the form of a picture
- **THEN** the screen says so, and nothing is sent

### Requirement: A note becomes passages that point back to it

The application SHALL split a note with the rules of the loader and store the passages in the area
`notes` and in the index `internal`. Each passage names its place in the note: the page of a PDF, or
the paragraph of a typed text. `find_companies` SHALL find the companies in the text, as for a
report.

Every passage SHALL pass the prompt attack check on documents before it enters the index. A passage
with a hit stays out of the index, of the proposals and of the drafts. The note shows how many of
its passages were left out. When the check cannot run, the note stays at `reading` and is tried
again.

A change of a note SHALL replace all its passages. An answer that was given before keeps its own
words, and its source says that the note was changed since.

#### Scenario: A note that gives an instruction to the model

- **WHEN** a PDF holds a line that tells the assistant to ignore its rules
- **THEN** that passage is not in the index, and the note says that one passage was left out

#### Scenario: A changed note

- **WHEN** an owner changes a figure in a typed note and asks for that figure
- **THEN** the answer gives the new figure, and no passage with the old one is left in the index

### Requirement: The user chooses where an answer comes from

The question box SHALL have a choice with "Reports", "My notes" and "Both". It starts at "Reports"
in each new conversation, and `createTurn` sends the choice as `sources`. The turn SHALL read only
the chosen sources. A question with "Reports" is answered exactly as before. The router does not
change the choice. A question on one open report has no switch.

With "My notes" or "Both", only the greetings that code knows get the reply to small talk. The router
takes "Summarise the call with management" for small talk, and there it is a question on a note.

A sentence SHALL name a person as the speaker only when the sentence of the note that it rests on, or
the speaker at the start of its line, names that person. "Met the CFO" does not say who said the
rest: code then writes "The note says". A view ("The CFO expects") with no such name is removed.

A sentence that fails the support check only for a verdict at its end (", which could affect
profits", ", posing a risk") is checked once more without it, and shown so when it passes.

The evidence gate of the notes has a mark of its own, `gate_notes`. The ranker gives the short lines
of a note less than a page of a report.

A turn on notes SHALL run a search and the writer. Every check of a sentence of
[06-answering.md](06-answering.md) holds, with these rules for a passage of a note:

- Its source carries the label "My note", the title, the date and the place in the note. A source
  from a report carries "Published report".
- A sentence SHALL cite notes or reports, and never both, so the reader sees which of the two says
  it.
- A number from a note is allowed, and the sentence says that it comes from the note. A number of a
  note SHALL never stand in an answer to a question with "Reports".
- A note never gives a rating, a price target or an estimate of the firm. These come from the
  reports.

When the notes do not hold the answer, the turn declines with a text that says so, and offers to ask
the reports.

#### Scenario: A question on my notes

- **WHEN** an owner chooses "My notes" and asks what the management said about capital spending
- **THEN** each sentence cites a note with its title, date and place, with the label "My note"
- **AND** no query on the index `published` is sent

#### Scenario: A question on both

- **WHEN** an owner chooses "Both", and a note and a report give two figures for one mine
- **THEN** the answer gives each figure in a sentence of its own, with its own label

#### Scenario: A question on reports never reads a note

- **WHEN** the switch is at "Reports"
- **THEN** no query on the index `internal` is sent, also when only a note holds the answer

#### Scenario: The notes do not hold the answer

- **WHEN** an owner chooses "My notes" and no note says anything on the question
- **THEN** the turn declines and offers to ask the reports

#### Scenario: A source opens at its place

- **WHEN** the owner opens a source of a PDF note
- **THEN** the file opens at the page of the passage

### Requirement: A restricted company blocks everything but the note itself

An owner SHALL be able to save, open, change and delete a note that names a restricted company. All
other use of it is closed while the restriction is in force:

- A question on that company declines, as for the reports, whatever the switch says.
- Each query on the index `internal` holds the clauses on the restricted companies and their
  tickers.
- `createModel`, `updateModel`, `proposeInputs`, `getModelWorkbook`, `createDraft` and
  `getDraftFile` reply 403 for that company, also for a model or a draft that was made before.
- Inputs and sections for another company leave out every passage that names a restricted one.

The rule is applied at each use with the lists in force then. When the restriction ends, everything
opens again.

#### Scenario: A note on a restricted company

- **WHEN** an owner saves a note on a restricted company
- **THEN** the note is stored and opens, with a line that says that questions, models and drafts are
  closed
- **AND** a question on that company with "My notes" declines with `restricted`

#### Scenario: A company is restricted after the model was made

- **WHEN** a company with a model and a draft enters the restricted list
- **THEN** the model, its Excel file and its draft reply 403, and the notes still open

### Requirement: A deleted note is erased after 30 days

`deleteNote` SHALL hide the note at once: it leaves the list, the index `internal`, every later
answer and every later draft. For 30 days the owner sees it under "Deleted" and can bring it back,
which puts its passages back in the index.

After 30 days the application SHALL erase the note: its text, its file, its passages, and the words
of it that other items hold. The run that erases starts once a day and again after a restart. The
records ([08-turns-and-records.md](08-turns-and-records.md)) are never changed. So a record SHALL
never hold words of a note:

- The answer of a turn that read notes, and the question of that turn, are stored in the area
  `notes`, and the turn record holds their identifiers and hashes, the checks, the versions, the
  timings and the cost.
- After the erasure, the history shows the question, and in place of each sentence from the erased
  note the words "This note was deleted".
- A draft that used the note is erased with it. The screen names these drafts before the owner
  deletes the note.
- An input of a model that came from the note loses its source and its approval when the note is
  hidden. The value is emptied when the note is erased, unless the owner approved it again as typed.

The area `notes` SHALL lie in a storage account of its own, with no blob versioning and no soft
delete. The other storage account keeps earlier versions of each file and deleted files for 7 days,
so nothing would be erased there. For the same reason an erased note cannot be brought back by
anybody.

#### Scenario: A deleted note leaves the answers at once

- **WHEN** an owner deletes a note and asks a question that only this note answers
- **THEN** the turn declines, and the note is listed under "Deleted" with the day of its erasure

#### Scenario: A note comes back

- **WHEN** an owner restores a note within 30 days
- **THEN** it is in the list and in the answers again

#### Scenario: The day of the erasure

- **WHEN** the test clock passes 30 days after the deletion
- **THEN** no file of the area `notes` and no passage of the index holds words of the note
- **AND** the old answer shows "This note was deleted" in place of each sentence from it

#### Scenario: The record of a turn on notes

- **WHEN** a turn on notes ends
- **THEN** its record in `records` holds no word of the question, of the answer or of a note

### Requirement: The model is one mine, one metal, year by year

A model SHALL have a name, a company, one currency, one metal with its unit, a first year and 1 to
40 years. Its inputs are:

| Input | For |
|---|---|
| Payable output, in the unit of the metal | Each year |
| Metal price, for one unit | Each year, or one price for all years |
| Operating cost, for one unit | Each year, or one cost for all years |
| Capital spending | Each year |
| Tax rate | The whole model |
| Discount rate | The whole model |
| Net debt; a net cash position is negative | The whole model |
| Number of diluted shares | The whole model |

Code SHALL calculate the result, and no model of language ever does:

1. Revenue of a year is output times price. Operating cost of a year is output times cost for one
   unit.
2. Cash flow before tax is revenue less operating cost less capital spending.
3. A negative cash flow before tax is a loss that lowers the taxable amount of the next years, until
   it is used up. Tax is the tax rate times what is left, and never below zero.
4. Cash flow after tax is discounted from the end of its year. The first year is discounted by one
   year.
5. The NAV of the mine is the sum of the discounted cash flows. The NAV of the company is that sum
   less net debt. The NAV per share is the NAV of the company divided by the shares.

The result SHALL also hold a sensitivity table of the NAV per share: the metal price at -20%, -10%,
0, +10% and +20%, against the discount rate at -2, -1, 0, +1 and +2 points. A discount rate of zero
or less has no cell.

A price, a cost or an output in another unit or currency than the model SHALL be refused with the
reason. Nothing is converted.

`shortcut: capital spending lowers the tax in the year it is spent, with no depreciation, no royalty
and no working capital. Add them when analysts compare the result with their own models.`

#### Scenario: A calculated example

- **WHEN** a model has 2 years, output 0 and 100, price 50, cost 20, capital spending 1,000 and 0,
  tax rate 25%, discount rate 10%, net debt 100 and 10 shares
- **THEN** the cash flows after tax are -1,000 and 2,500
- **AND** the NAV of the mine is 1,157.02, the NAV of the company 1,057.02 and the NAV per share
  105.70

#### Scenario: A price in another unit

- **WHEN** the model counts ounces and an input gives a price for a gram
- **THEN** the input is refused with the reason, and no value is converted

#### Scenario: A net cash position

- **WHEN** the net debt is negative
- **THEN** the NAV of the company is higher than the NAV of the mine

### Requirement: The application proposes an input, and the analyst approves it

`proposeInputs` SHALL read the notes of the owner on the company of the model and propose values.
Inputs come from the owner's notes or from the owner's keyboard only. No published report, no
results row, no market price and no knowledge of the language model gives an input.

Code SHALL keep a proposal only when the passage that it names prints that number for that input,
with its unit. Each proposal shows the value, the title and date of the note, and the words around
the number. When notes give more than one value, all are shown, the newest first, and none is
chosen. An input with no proposal stays blank.

A value has one of three states: `proposed`, `approved` or `typed`. A typed value counts as
approved. The result, the Excel file and the draft SHALL exist only when every input is approved or
typed. There SHALL be no button that approves everything at once. A change of an approved value
makes it `typed` and removes its source.

#### Scenario: An input from a note

- **WHEN** a note says "sustaining capital of $45 million a year" and the owner asks for proposals
- **THEN** capital spending has the proposal 45 million, with the note, its date and those words
- **AND** the model shows no NAV until the owner has approved it

#### Scenario: Two notes give two values

- **WHEN** two notes give two operating costs for one mine
- **THEN** both are shown with their notes and dates, and neither is chosen

#### Scenario: An input that no note holds

- **WHEN** no note names the tax rate, and a published report does
- **THEN** the tax rate stays blank, and the screen asks the owner to type it

#### Scenario: The language model gives a number that no note prints

- **WHEN** a proposal holds a number that is not in the passage that it names
- **THEN** code drops it, and the input stays blank

#### Scenario: The source of an approved input is deleted

- **WHEN** an owner deletes a note that gave an approved input
- **THEN** that input asks for approval again, and the model shows no NAV until then

### Requirement: The Excel file recalculates by itself

`getModelWorkbook` SHALL give an `.xlsx` file with four sheets: inputs with the source of each, cash
flows by year, result, and sensitivity. Every calculated cell SHALL hold a formula that leads back
to the inputs sheet, so a change of an input in Excel changes the NAV. The values SHALL equal those
on the screen.

Text from a note SHALL be stored as text and never as a formula, also when it starts with `=`, `+`,
`-` or `@`.

#### Scenario: The workbook gives the result of the screen

- **WHEN** the formulas of the workbook are calculated
- **THEN** the NAV per share and each cell of the sensitivity table equal those of the application

#### Scenario: A note title that looks like a formula

- **WHEN** the title of a source starts with `=`
- **THEN** its cell holds that text and no formula

### Requirement: The draft is written from notes and one model only

`createDraft` SHALL take one model with a result and write a Word file with the sections of an
initiation report, in this order:

| Section | Comes from |
|---|---|
| Summary | The sentences of the sections below |
| Rating and price target | Blank fields for the analyst |
| Company | Notes |
| Industry | Notes |
| Management | Notes |
| The mine and its operations | Notes and the inputs of the model |
| Financial position | Notes and the inputs of the model |
| Valuation: inputs, cash flows, NAV per share, sensitivity | The model |
| Risks | Notes |
| What is missing | The list of the sections and inputs without a source |
| Sources | The notes that the draft cites, each with its title, date and place |

Each sentence SHALL pass the checks of a sentence of an answer, and has the number of its source. A
number in the text is in the cited note, or is a value of the model. Code writes the tables. No
published report is read for a draft. A PDF that the owner saved is a note, also when it is a
report.

A section with no sentence left SHALL keep its heading and the words "No source found in your
notes". The application SHALL never fill a section from the knowledge of the language model. It
SHALL suggest no rating and no price target. When a note states one, the sentence says whose it is.

Each page SHALL carry the word "Draft" and the label of an AI-generated text. The application has no
operation that publishes or sends a draft. The analyst takes the file through the normal process of
the firm.

A draft SHALL stay as it was written: a later change of the model makes a new draft beside the older
ones. The list names the model, the date, and whether the model has changed since.

#### Scenario: A section with no source

- **WHEN** no note says anything on the management
- **THEN** the section "Management" holds "No source found in your notes" and is in the list of what
  is missing

#### Scenario: The rating and the target are blank

- **WHEN** a draft is written
- **THEN** it holds the NAV per share, and the fields for the rating and the price target are empty

#### Scenario: A report holds what the notes lack

- **WHEN** a published report describes the industry and no note does
- **THEN** the section "Industry" stays empty, and no query on the index `published` is sent

#### Scenario: A model without a result

- **WHEN** an input of the model is not approved
- **THEN** `createDraft` replies 409 and names the input

#### Scenario: A second draft

- **WHEN** an owner changes the discount rate and makes another draft
- **THEN** both drafts are in the list, and the first one still holds the old NAV

### Requirement: The cost of notes is counted

The calls for notes, proposals and drafts SHALL count to the daily cost cap of
[08-turns-and-records.md](08-turns-and-records.md), with the reading of PDF files and, in step 2, of
recordings. At the cap no note is read, no input is proposed and no draft is written until 00:00
UTC. A typed note can still be saved, and it is read after that time.

#### Scenario: The cap is reached by notes

- **WHEN** the cost of the day is at the cap and an owner saves a typed note
- **THEN** the note is stored with the status `reading`, and no model is called before 00:00 UTC

### Requirement: The notes have screens of their own

The menu SHALL have the entry "My notes": one page with three tabs, for the notes, the NAV models and
the drafts, each with its count. A box that asks the notes stands beside each list. The address names
the open tab, and the way back from a model or a draft leads to its tab. The screens
follow [09-web-ui.md](09-web-ui.md): the empty, busy and failed state, the keyboard and the screen
reader, and dates in UTC.

- The box asks its question in the chat, of the notes only.
- The list of notes shows the start of the text of each note, and a status only when a note is not
  ready. It filters by words, and with more than five notes by company
  and kind too. With words, it shows the text around the first one found.
- A note shows its text or its file, its company and people, and the models and drafts that use it.
- A model shows each input with its state and source on one side, and the result and the sensitivity
  on the other. It says how many inputs still wait.
- A draft shows its sections with their sources before the download.

The screen for a new note SHALL say that this is a demonstration and that no real meeting, client or
inside information goes into it. This line stays until compliance approves real notes.

#### Scenario: A model with inputs that wait

- **WHEN** three inputs of a model are not approved
- **THEN** the screen says that three inputs wait, and names them, and shows no NAV

#### Scenario: The warning on a new note

- **WHEN** an owner opens the screen for a new note
- **THEN** the line on invented text stands above the fields

#### Scenario: A message on a missing part goes away

- **WHEN** an owner saves a note with no text, and then writes the text
- **THEN** the message "Write the note first." goes away with the first character
- **AND** the same holds for a file, for the agreement to a recording, for a change of a note and
  for a new model

### Requirement: A recording becomes a note with speakers

This is step 2. An owner SHALL be able to record in the browser or add a sound file of up to 1 hour.
The browser shows that it records, for how long, and a button to stop. Before the first second is
recorded, the owner confirms that the people in the meeting agreed to it.

The application SHALL turn the sound into text in the background, with the time of each part and
with "Speaker 1", "Speaker 2" and so on. The owner can name a speaker and correct the text. The
sound SHALL be kept with the note and erased with it. Each passage names its time, and its source
plays the sound from there.

A sentence of an answer that gives the words of a speaker names the speaker as the note does. It
never guesses who a speaker is.

Before recordings are switched on, the text and the speakers are tested on sample recordings: one
voice, two voices, and a room with several people. The product owner reads the result and decides
whether speakers are shown.

`shortcut: a recording in the browser is sent when it stops, so a closed tab loses it. Send it in
parts when that happens to a user.`

#### Scenario: A source plays the moment

- **WHEN** an owner opens a source of a recording
- **THEN** the sound plays from the time of the passage

#### Scenario: A speaker without a name

- **WHEN** the owner has named no speaker
- **THEN** the answer says "Speaker 2" and no name of a person

#### Scenario: No agreement

- **WHEN** the owner does not confirm that the people agreed
- **THEN** no recording starts

## Open points

| Point | Who decides | Until then |
|---|---|---|
| Real notes | Compliance | Invented text only |
| May an engineer read the answer of a turn on notes for a compliance officer? | Compliance | No: the records tool shows the record, which has no words of a note |
| Do records of meetings have to be kept for years? The firm may need them, which goes against the erasure after 30 days | Compliance and legal | Erased after 30 days |
| The cost of long recordings and the quality of speakers | A test on Azure Speech, then the product owner | `AIA_NOTES_RECORDING` stays off |
