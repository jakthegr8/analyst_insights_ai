# Build contract: the common core

This file is the build contract for the agent team: a technical lead, four senior developers, a QA
engineer and a security engineer. It covers the common core of Analyst Insights AI: everything
that is the same whether the application runs on a developer's machine or on Azure.

The common core was built first, against fake stand-ins for four interfaces (speech came later). The Azure adapters
([specs/15-azure-adapters.md](specs/15-azure-adapters.md)) are built too. An adapter changes no
file of the core.

## 1. How to read this contract

| Order | Source | What it fixes |
|---|---|---|
| 1 | [../contracts/](../contracts/) | The machine-readable contract: [ports.py](../contracts/ports.py), [openapi.yaml](../contracts/openapi.yaml) and the five files in [schemas/](../contracts/schemas/) |
| 2 | This file | Decisions, layout, file ownership, order of work, done gate |
| 3 | [specs/](specs/) | One specification per common item, as requirements with scenarios |
| 4 | The design documents | The reasons: [architecture.md](architecture.md), [retrieval.md](retrieval.md), [quality.md](quality.md), [suggestions.md](suggestions.md), [azure-stack.md](azure-stack.md) |

Rules for the team:

- Where two sources differ, the source with the lower order number wins. Report the difference to
  the technical lead.
- A gap in the contract is a stop, not a guess. Ask the technical lead. The lead changes the
  contract first, then the work goes on.
- Only the technical lead changes a file in `contracts/`, this file, or a specification.
- A developer changes only the files that section 9 gives to the session.
- No name of a real company, analyst, bank, product or system goes into the repository. Sample
  data uses invented names: "Sample Rail Co.", tickers that start with ZZ, "Analyst A".
- No rating word is written in code, prompts or tests. Rating words are data in the rating scale
  file. Examples in this contract use Buy, Hold and Sell.

## 2. Decisions

| # | Decision | Why |
|---|---|---|
| D-01 | The server is one Python application: FastAPI, with Pydantic models that match the schemas. The lock file pins every package | One unit to run on a laptop and on one App Service plan |
| D-02 | The web front end is Angular 19.2 with NgModules, hash routing and template-driven forms, as [architecture.md](architecture.md), section 1a, gives it. The Python application serves the static build | It follows the front-end stack of the reference product |
| D-03 | The core calls the outside world only through the five interfaces of [ports.py](../contracts/ports.py): files, parser, search, models, speech. Only `app/main.py` and `app/adapters/` name an adapter. A test fails the build if any other module imports one | The move to Azure then changes adapters only |
| D-04 | The core has no database. Lists, catalogue, report boxes and accounts are files, read through the file interface and held in memory. Each turn is one record file | Version C has no database ([azure-stack.md](azure-stack.md), section 8). Versions A and B replace the file reads behind the same functions |
| D-05 | The policy snapshot is built from the list files. Every 10 seconds the application compares the files' entity tags and rebuilds the snapshot when one changed. A snapshot that could not be confirmed for 60 seconds declines every question. The snapshot holds the rows of the restricted list with their periods. Whether a row applies is decided at each use, with the clock | The restricted list must act within 60 seconds. A restriction with a start time acts at that time, with no file change. No restart is needed |
| D-06 | Sessions are held in the memory of the application. A restart signs everyone out | Version C runs one instance. `shortcut: one instance only; move sessions to a shared store before a second instance runs` |
| D-07 | A block is released through one function, `release_block`, in this order: checks pass, the block is added to the turn, the event goes to the browser. The turn record is written when the turn ends | The order is the seam where versions A and B put the ledger transaction |
| D-08 | Every free-text request is a turn: a question, a summary, a topic search. A turn passes the pre-checks and writes a record. A table read is a lookup: report list by attributes, report detail, coverage list. A lookup passes the restricted and status screens, runs no model and writes no turn record | One rule decides what is recorded |
| D-09 | The model stream goes to the application. The browser receives only blocks that passed their checks, as server-sent events | [architecture.md](architecture.md), section 6 |
| D-10 | If the prompt attack check or the personal-data check cannot run, the turn declines with the reason "Service problem" | The safe choice. The design documents name no degraded mode for these checks |
| D-11 | A report has no side. The side belongs to the account and is stored on each turn record. No filter uses it | [architecture.md](architecture.md), section 1a.4 |
| D-12 | "My names" follow the account, not the side. An account that is linked to an analyst has that analyst's companies of the coverage list, and cannot edit them. An account with no linked analyst keeps a list in the application | [../intent.md](../intent.md), Q105. A sell-side account without a linked analyst would otherwise have no list |
| D-13 | Identifiers: `document_id` is the report number. A passage key is `<document_id>_v<version>_<sequence>`. A company key is `<TICKER>:<EXCHANGE>`. Turn, conversation and event identifiers are random UUIDs | One form in every file and every engine |
| D-14 | Every text that the user sees and that is not model output or report content is in `app/texts.py` (section 7), in `app/answer/templates.py` (the sentences of path F) or in the Angular templates | A fixed text cannot leak and can be reviewed once |
| D-15 | Tunable values are in `app/settings.py` with the starting values of section 6. No other module holds a threshold | Values are set again per adapter without a code change |
| D-16 | Code reads the time only through `app/clock.py` `now()`, which gives UTC. A test fails the build if another module of `app/` reads the system clock | Restriction periods, session ends, locks, rate limits and the 12-month window can then be tested without waiting |
| D-17 | A company is found in a text by one function, `find_companies`, with the matching rule of [specs/06-answering.md](specs/06-answering.md). The loader, the question checks and the sentence checks all call it | One rule decides what "names a company" means, at load and at answer time |
| D-18 | Report files reach `raw/reports/` by hand or by one copy tool that reads one SharePoint folder with read-only access ([specs/12-sharepoint-intake.md](specs/12-sharepoint-intake.md)). The loader reads only the file store. No user uploads a report. A private note of D-22 is no report. The tool is in `app/adapters/sharepoint/` and is built with the Azure adapters, not in the common core | The loader, its duplicate rules and its tests do not change. D-03 holds: only an adapter talks to SharePoint |
| D-19 | The users are staff in three groups: research analysts; editorial and compliance; sales, marketing and trading. The role of an account decides which reports its user may read. `facts/entitlements.jsonl` holds, for each role, the research areas and, optionally, the report types. A role with no row reads nothing ([specs/13-users-and-entitlements.md](specs/13-users-and-entitlements.md)) | Product owner, 23 December 2026. D1 and D2 of [../intent.md](../intent.md), sections 4a and 5, say the same. Access is two clauses on the query and one function for everything else, with no new service |
| D-20 | A report has one research area: equity, economics or FICC. Economics and FICC reports use the same loader, index and answer paths. They have no first-page box and no coverage facts ([specs/14-economics-and-ficc.md](specs/14-economics-and-ficc.md)) | Product owner, 23 December 2026 |
| D-21 | A results release that a company filed with the SEC is a second source, on the results screens only ([specs/18-releases.md](specs/18-releases.md)). It is marked as the company's own. A report on the same quarter comes first. No answer, search or rating uses a release | Product owner, 30 December 2026. Ratings, estimates and price targets still come from the reports only |
| D-22 | An analyst can keep private notes, ask questions on them, and build a NAV model and a Word draft from them ([specs/19-notes-and-drafts.md](specs/19-notes-and-drafts.md)). Only the owner reaches them. They lie in an area and an index of their own, and can be erased. No answer on reports reads a note. Built, and off on Azure until its storage and index are set | Product owner, 31 December 2026. Invented notes only until compliance approves real ones |

## 3. Repository layout

```text
contracts/            the contract (a Python package; read-only for developers)
  ports.py            the five interfaces
  openapi.yaml        the HTTP API
  schemas/            data formats
app/
  main.py             builds the application and chooses the adapters
  settings.py         tunable values and pattern lists
  texts.py            fixed texts
  clock.py            the only reader of the system clock
  adapters/           fake, local and Azure adapters of the five interfaces; SharePoint copy tool
  auth/               accounts, passwords, sessions, request guards
  policy/             the policy snapshot
  facts/              lists, catalogue, report boxes, the lookups on them, type-ahead
  loading/            the loader
  answer/             router, search, gate, writer, checks, release
  prompts/            prompt texts, one file per prompt and version
  suggestions/        follow-ups and starters
  turns/              turn state, event log, rate limits
  records/            turn records and event records
  api/                the HTTP routes
  cli/                command-line tools: accounts, loader, list check, review, records, recall test
web/                  the Angular workspace
eval/                 the acceptance runner and invented sample cases
fixtures/             invented sample reports, lists and model replies
tests/                Python tests; the folders mirror app/
infra/                the Azure deployment: Terraform files and the deploy script
docs/                 this contract, the specifications, the design documents
```

## 4. The five interfaces

Full text: [ports.py](../contracts/ports.py). Requirements and the behaviour of the fakes:
[specs/02-interfaces-and-fakes.md](specs/02-interfaces-and-fakes.md).

| Interface | Calls | Fake in the common core | Other adapters |
|---|---|---|---|
| `FileStore` | `get`, `put`, `stat`, `list` on four areas: `raw`, `passages`, `facts`, `records` | In memory for tests. A local folder for a running application | Blob Storage |
| `Parser` | `parse(pdf)` gives elements in reading order | Reads the parsed elements of a sample report from `fixtures/parsed/` | A local PDF parser. Content Understanding |
| `Search` | `ensure_index`, `upsert`, `delete`, `count`, `query` | In memory: keyword overlap, cosine on vectors, reciprocal rank fusion, a ranker score from 0 to 4 | A local engine. Azure AI Search |
| `Models` | `embed`, `count_tokens`, `structured`, `stream_items`, `support`, `shield`, `personal_data` | Rule-based replies, with canned replies from `fixtures/models/` first | Local models. Foundry deployments |
| `Speech` | `say`, `hear`. It can be left out: the browser then does both | One second of silence, one fixed question | Azure Speech |

The five Azure adapters of the last column are built. The local adapters of parser, search and
models are not.

Prompts. The instructions of a call are its system prompt: a file in `app/prompts/` with a
version. The user prompt is one JSON object that holds the data of the call and nothing else,
written with `json.dumps(..., ensure_ascii=False)`. The fakes read the names below; a prompt may
hold more. The user prompt of the writer starts with `passages`: what repeats between calls
stands first, and the model service reads it from its prompt cache
([specs/06-answering.md](specs/06-answering.md)). Each call returns its token counts with the
cached part of the input ([specs/02-interfaces-and-fakes.md](specs/02-interfaces-and-fakes.md)).

| Role | Names in the user prompt | Reply |
|---|---|---|
| `router` | `question`, `companies`: a list of `{company_key, match}` with `match` `strong` or `weak`, `sectors` and `ratings`: the names that a list question may be limited to | `router_output` of [answer.schema.json](../contracts/schemas/answer.schema.json) |
| `planner` | `question`, `companies`: a list of `{company_key}` | `plan` of the same file |
| `writer` | `passages`: a list of `{passage_id, answer_text, view, section}`, best first, and `already_said`: the sentences that code released before | Items: `claim` of the same file |
| `suggester` | `companies`: a list of `{name}`, `passages`: a list of `{passage_id}` | `{"candidates": [suggestion_candidate]}` |
| `describer` | For a table: `rows`, `header_rows`. For a chart: `caption` | `{"text": "..."}` |
| `describer`, with the prompt `first_pages` | `sectors`: the names of the company list, and `text` | `first_pages` of [loading.schema.json](../contracts/schemas/loading.schema.json), without `prompt_version` and `facts_page`. Its `report_type` has other names too: `StatedOnFirstPages` in `app/models/loading.py` |
| `summariser` | `text` | `{"text": "..."}` |

One file per prompt: `app/prompts/<name>.md`. Its first line is `version: <version>`, and the
text of the system prompt follows a blank line. `app/prompts/__init__.py` (S5) gives
`versions()` and `system_prompt(name)`, and reads every file of the folder. S5 writes the files
of the router, the planner and the writer, S3 those of the describer and the summariser, S6
that of the suggester. `first_pages.md` is a second prompt of the describer. S5 also writes three
files that are no role of the table: `router_report.md`, which follows the router prompt when the
question has a scope, `router_followup.md`, which follows it when the question has earlier turns,
and `support.md`, with which the Azure adapter makes the support check.

A hit of `Search.query` holds the passage without `vector` and `text_exact`.

## 5. Data: files, formats and who writes them

Each file is read and written through `FileStore`. "Engineer" means a person who puts the file in
place; the application never writes it.

| Area and path | Format | Written by | Read by |
|---|---|---|---|
| `raw/reports/<document_id>.pdf` | The report as received | Engineer, or the fetch tool of [specs/12-sharepoint-intake.md](specs/12-sharepoint-intake.md) | Loader; report file route |
| `raw/reports/<document_id>.html` or `.mhtml` | The saved web page of the same report | Engineer, or the fetch tool | Loader |
| `raw/metadata/source_state.json` | For each stored name: the item identifier, the content tag and the size of the last copy | Fetch tool | Fetch tool |
| `records/fetches/<fetch_job_id>.json` | [loading](../contracts/schemas/loading.schema.json) `fetch_job` | Fetch tool, once | Engineer |
| `raw/metadata/publishing.jsonl` | [input](../contracts/schemas/input.schema.json) `publishing_record` | Engineer, or the fetch tool when the SharePoint folder holds a valid `publishing.jsonl` | Loader; policy snapshot (withdrawals) |
| `fixtures/` (in the repository, not in a store) | The fixture set of [specs/02-interfaces-and-fakes.md](specs/02-interfaces-and-fakes.md) | S0 | Every test; the fakes |
| `facts/companies.jsonl` | input `company` | Engineer | Company matching; type-ahead |
| `facts/analysts.jsonl` | input `analyst` | Engineer | Display names |
| `facts/coverage.jsonl` | input `coverage_row` | Engineer | Coverage lookups |
| `facts/restricted.jsonl` | input `restricted_row` | Engineer | Policy snapshot |
| `facts/entitlements.jsonl` | input `entitlement_row` | Engineer | Policy snapshot |
| `facts/ref/rating_scale.json` | Array of input `rating` | Engineer | Loader; lookups; display |
| `facts/ref/templates.json` | Array of input `starter_template` | Engineer | Starters |
| `facts/estimates.jsonl` | Input `estimate_row`, one for each line. May be missing | Engineer | Lookups; the brief |
| `facts/model_scores.jsonl` | Input `model_score_row`, one for each line. May be missing | Engineer | Lookups; the coverage list; the brief |
| `facts/ref/glossary.json` | Array of input `glossary_term`. May be missing | Engineer | Definitions |
| `facts/identity/accounts.json` | `{ "accounts": [ input account ] }` | `app/auth/accounts.py` only: the account tool, sign-in counters, password change | Sign-in |
| `facts/user_lists/<user_key>.json` | `{ "company_keys": [ ... ] }` | Application | "My names" of a buy-side analyst |
| `facts/catalog/documents.jsonl` | [loading](../contracts/schemas/loading.schema.json) `catalog_document` | Loader | Lookups; status check |
| `facts/report_box.jsonl` | loading `report_box` | Loader | Rating and target history; key facts |
| `facts/results.jsonl` | loading `report_results` | Loader, `--read-results` | The results screens |
| `facts/releases.jsonl` | loading `release` | The release tool of [specs/18-releases.md](specs/18-releases.md) | The results screens |
| `facts/review/<review_id>.json` | loading `review_item` | Loader; answer checks. Once each, with `overwrite=False` | Engineer, with the review tool |
| `facts/review/closed/<review_id>.json` | loading `review_closure` | Review tool, once | Review tool |
| `facts/runs/<job_id>.json` | loading `run_start` | Loader and fetch tools: created once, then `seen_at` is written each minute | Loader; fetch tools |
| `passages/<document_id>/v<version>.json` | loading `passage_file` | Loader | Question on one report; custom summary; index rebuild |
| `passages/parsed/<file_hash>.json` | The result of `Parser.parse` ([specs/04-loading.md](specs/04-loading.md)) | Loader | Loader, in place of a parser call |
| `records/turns/<yyyy>/<mm>/<dd>/<turn_id>.json` | [records](../contracts/schemas/records.schema.json) `turn_record` | Application, once | History; acceptance runner |
| `records/index/<yyyy>/<mm>/<dd>.json` | records `turn_index`: the turns of one UTC day that is over | Application, once | The start, in place of the records of that day |
| `records/hidden/<conversation_id>.json` | records `hidden_conversation`: the user deleted it | Application, once | The start: its name is enough |
| `records/events/<yyyy>/<mm>/<dd>/<event_id>.json` | records `event_record` | Application, once | Reports |
| `records/loads/<load_job_id>.json` | loading `load_job` | Loader, once | Engineer; QA |
| `records/admin/<yyyy>/<mm>/<dd>/<event_id>.json` | records `admin_event` | Account tool and records tool, once | Engineer; compliance |
| `records/policy/<yyyy>/<mm>/<dd>/<event_id>.json` | records `policy_event` | Policy snapshot, once for each build | Engineer; compliance |

The search index holds loading `passage` documents and nothing else. The index can always be
rebuilt from the passage files with no model call.

Before an engineer puts a list file in place, the engineer runs
`python -m app.cli.check_lists <folder>`. It checks every list file of the folder with the rules
of [specs/01-input.md](specs/01-input.md) and changes nothing.

## 6. Settings and their starting values

| Setting | Starting value |
|---|---|
| Question length | 2,000 characters |
| Earlier turns given to the router | 3 |
| Nearest neighbours of the vector query; results passed to the ranker | 50; 50 |
| Passages sent to the writer | 10 for a report question; 20 for a step of a multi-step question |
| Evidence gate | Passes with at least one passage at 2.0 or more. A passage under 1.5 is dropped |
| Window for a current-view question | 12 months, then one search without the window. Both may be sent at the same time: the second counts only when the gate of the first fails, or when the writer finds no answer in the passages of the first |
| Support check pass mark | 0.8 |
| Dropped sentences before the answer stops | 2 |
| Steps of a plan | 4 |
| Whole report in the prompt | Up to 40,000 tokens for a summary; up to 20,000 for a question. Counted as the writer gets the text, with the column names in its tables |
| Passage size | 400 to 800 tokens; cap 1,024; overlap 12% where a section is cut |
| Chart description; generated summary | Up to 150 tokens; up to 500 tokens |
| Embedding | 1,024 dimensions |
| Suggestions | 3 to 4 candidates; the suggester reads the cited passages, or the first 3 when none is cited, and 600 characters of each, under short names; similarity 0.85 is a duplicate; a score under 0.05 is weak; wait 3 seconds; at least 2, filled with the newest reports; show up to 3 |
| Type-ahead | From 2 characters; up to 10 results |
| Policy snapshot | Check every 10 seconds; stale after 60 seconds |
| Session | Ends after 8 hours, or after 30 minutes without a request |
| Sign-in | 5 failures lock the account for 15 minutes. 10 tries a minute from one address. 2 password checks run at the same time |
| Password | At least 12 characters |
| Rate limit | 10 questions a minute and 500 a day for each user |
| Cost cap | 20 US dollars a UTC day for the questions of all users (starting value). Then no question is accepted until 00:00 UTC |
| Users | About 200 accounts in the three staff groups of D-19. One instance serves them (D-06) |
| Retention | Files of `records` are kept 7 years and never changed. The platform keeps log lines 30 days |
| Dates on a screen | UTC |
| Lookups | 25 reports a page by default; 100 at most. The screens ask for 20 |
| Loader | `loader_version` is `2`. Raise it when a change of the loader must load every report again |
| Upload limits | A PDF of up to 50 MB and 300 pages |
| Report with almost no text | Under 100 characters a page on average: not loaded |
| Run of the loader or the fetch tool | One at a time. A run writes `seen_at` each minute and counts as stopped after 5 minutes without it |
| Fetch schedule (Azure build) | Daily at 01:00 UTC; the loader runs after it |
| Switches | `passage_only` is false. `paths_off` is empty |

The gate values belong to the ranker scale. They are set again for each search adapter.

## 7. Fixed texts of the server

| Key | Text |
|---|---|
| `label` | AI-generated summary, not a research report. Verify against the source. |
| `decline.restricted` | Restricted: {tickers}. No rating, target or opinion is shown for a company on the restricted list. |
| `decline.restricted_content` | The answer would cover a company on the restricted list. No answer is shown. |
| `decline.restricted_report` | This report is not available at the moment. No answer is shown from it. |
| `decline.withdrawn_content` | This answer is no longer shown: a report that it used was withdrawn. |
| `decline.nothing_passed` | No part of the answer passed the checks. No answer is shown. |
| `decline.no_cause_passed` | No stated cause for this passed the checks. No answer is shown. |
| `decline.no_evidence` | The published research that you can read does not hold an answer to this question. |
| `decline.no_evidence_report` | This report does not cover that. No answer is shown from outside the report. |
| `decline.no_evidence_named` | No report that the question names covers that. No answer is shown from other reports. |
| `decline.no_evidence_notes` | Your notes do not hold an answer to this question. |
| `decline.no_evidence_both` | Your notes and the published research that you can read do not hold an answer to this question. |
| `decline.out_of_scope` | The assistant reports what was published. It gives no advice beyond the research. |
| `decline.personal_data` | The question holds an identity, bank or card number. Remove it and ask again. |
| `decline.needs_clarification` | The question is not clear enough to answer. Name the company or the report. |
| `decline.which_company` | More than one company matches. Which one do you mean? |
| `decline.service_problem` | The assistant cannot answer at the moment. Try again in a few minutes. |
| `reply.small_talk` | I answer questions about the firm's published research. Ask about a company, a report or a topic. |
| `reply.greeting` | {greeting}, {name}. |
| `reply.how_are_you` | I am doing well, thank you for asking. What would you like to know from the research today? |
| `reply.who_are_you` | I am an AI assistant for the firm's published research. I find reports, summarise them and answer questions from them, with the source of each answer. |
| `reply.help` | I can find reports, summarise a report, give a rating or a price target, and answer questions on a company or a topic. Each answer shows its sources. I give no personal advice. |
| `reply.questions` | Here are some questions to start with. Select one, or type your own. |
| `reply.thanks` | You are welcome. Ask another question at any time. |
| `reply.goodbye` | Goodbye. Your conversations stay in the list for your next visit. |
| `notice.sentence_removed` | One sentence was removed because it did not pass the checks. |
| `notice.answer_stopped` | The answer stops here because a part of it did not pass the checks. |
| `notice.no_notes` | Your notes say nothing on this question. |
| `notice.no_reports` | The published reports that you can read say nothing on this question. |
| `notes.deleted` | This note was deleted. |
| `notice.older_evidence` | No report of the last 12 months that you can read covers this. The sources below are older. |
| `reply.no_reason` | No report that you can read gives the reason for the current rating of {company}. |
| `reply.no_report_by` | No report by {publisher} on {company} is in the research that you can read. The values below are our own. |
| `reply.no_cause` | No stated cause for this was found in the reports that were read. |
| `reply.no_cause_in_report` | No stated cause for this was found in this report. |
| `reply.cause_removed` | A sentence on the cause did not pass the checks. The reports may state a cause: open them to check. |
| `reply.cause_removed_in_report` | A sentence on the cause did not pass the checks. The report may state a cause: open it to check. |
| `reply.nothing_in_report` | The report of {day} gave no sentence that can be shown for this question. |
| `reply.report_stopped` | The answer on the report of {day} stops here because a part of it did not pass the checks. |
| `notice.passage_only` | The assistant cannot write an answer at the moment. These passages match the question. |
| `notice.partial_summary` | This report is too long to read whole. The summary covers the main passages of each section. |
| `follow_up.report_points` | What are the key points of the report "{report}"? |
| `follow_up.latest_reports` | What do the latest reports say about {company}? |
| `follow_up.target_basis` | What is the price target on {company} based on? |
| `follow_up.two_companies` | How does the view on {company} compare with the view on {other}? |
| `follow_up.rating_history` | How did the rating on {company} change over time? |
| `follow_up.price_target` | What is the price target on {company}? |
| `follow_up.rating` | What is the rating on {company}? |
| `follow_up.risks` | Which risks do the reports name for {company}? |

The texts `follow_up.*` are the follow-up questions that code makes with no model
([specs/07-suggestions.md](specs/07-suggestions.md)). Code fills `{company}` and `{other}` with
company names of the company list and `{report}` with the title of a report.

Pattern lists. They are in `app/settings.py`, are matched as whole words with letter case
ignored, and are data: the product owner can change them without a change of the checks.

| List | Used by | Starting content |
|---|---|---|
| `OWN_VIEW_PATTERNS` | Sentence check 7 of [specs/06-answering.md](specs/06-answering.md); filter 1 of [specs/07-suggestions.md](specs/07-suggestions.md) | "we recommend", "I recommend", "I suggest", "I would", "you should", "investors should", "in my view", "in my opinion", "I think", "I believe", "I expect", "we think", "we believe", "we expect", "will rise", "will fall", "will outperform", "will underperform", "is likely to", "is set to", "is poised to", "good investment", "bad investment". And, for each name and alias of a rating in the rating scale file: "should `<name>`", "is a `<name>`", "rate it `<name>`" |

| `MANAGEMENT_TERMS` | The view of a passage, [specs/04-loading.md](specs/04-loading.md) | "management", "the company said", "the company expects", "the company guided", "guidance", "CEO", "CFO", "chief executive", "chief financial officer", "on the call", "conference call" |
| `THIRD_PARTY_TERMS` | The view of a passage, [specs/04-loading.md](specs/04-loading.md) | "consensus", "the Street", "according to", "reported by", "industry data", "third-party" |

A wording of `OWN_VIEW_PATTERNS` that a cited passage also holds passes check 7: the firm said
it, and the sentence reports it. A change of the two term lists needs a higher `loader_version`.

## 8. Screens

The screen mockup is the visual reference: five artboards of the version C mockup. The QA engineer
compares each built screen with its artboard. Requirements:
[specs/09-web-ui.md](specs/09-web-ui.md).

The ask screen has a second form, `#/chat`, for the chat view. Its reference is option A of the
chat mockup. In the chat view, the three screens after it in the table open in the frame of the
chat view, and they do not change. The classic view is switched off since 28 December 2026: the
user sees the chat view only, and `#/ask` leads to `#/chat`
([specs/09-web-ui.md](specs/09-web-ui.md), "The classic view is switched off").

| Route | Module | Artboard | Reads | Sends |
|---|---|---|---|---|
| `#/sign-in` | `SignInModule` | 1 Sign in | `getSession` | `signIn`, `changePassword` |
| `#/ask` | `AskModule` | 2 Ask and answer | `listStarters`, `getBrief`, `searchCompanies`, `listConversations`, `getConversation`, `streamTurn` | `createTurn`, `suggestLater`, `sendFeedback`, `recordCopy` |
| `#/reports/:document_id` | `ReportModule` | 3 Report: summary and questions | `getReport`, `getReportFile`, `listStarters`, `listConversations`, `getConversation`, `searchCompanies`, `streamTurn` | `createTurn`, `suggestLater`, `sendFeedback`, `recordCopy` |
| `#/reports` | `SearchModule` | 4 Report search | `getReportFacets`, `listReports`, `searchCompanies`, `getTurn`, `streamTurn` | `createTurn` |
| `#/coverage` | `CoverageModule` | 5 Coverage and ratings | `getCoverage`, `getMyList`, `listStarters`, `searchCompanies`, `streamTurn` | `createTurn`, `suggestLater`, `sendFeedback`, `recordCopy`, `putMyList` |
| `#/results`, `#/results/<document_id>` | `ResultsModule` | 6 Results ([specs/17-results.md](specs/17-results.md)) | `listResults`, `getResults`, `listStarters`, `streamTurn` | `createTurn`, `suggestLater`, `sendFeedback`, `recordCopy` |
| `#/chat` | `ChatModule` | Chat mockup, option A: A1 to A3, A5, A7 to A11 | The same as `#/ask` | The same as `#/ask`, with the `origin` value `ask` |

Differences from the mockup. The contract wins:

| Mockup | Built |
|---|---|
| A "Side" filter on the report search, and "Sell side" on the report page | Not built. A report has no side (D-11) |
| Key facts of a report include a target multiple and estimates | Only the typed values of the first-page box: rating, price target, previous price target, price, horizon |
| The coverage footer says the list is built from the latest reports | The list is the coverage list file. The previous target and the last report date come from the report boxes |
| Rating words and region names of the sample data | Whatever the rating scale file and the catalogue hold |
| No place for a buy-side analyst's own list | A "My names" panel on the coverage screen, for an account with no linked analyst |
| The scope control says "All reports · 208" | The count is `report_count` of the session |
| Text fields, chips and the question box have round ends | Every box and field has square corners. A button has a corner of 4 pixels |
| The footer has a line on the proof of concept | The footer has the name of the product and the note on advice. The credit line is a tab that floats in the top right corner of the window |

Differences from the chat mockup, option A. The contract wins:

| Chat mockup | Built |
|---|---|
| A table and charts in an answer (A6, and the second turn of A2) | Not built. The API gives no table and no chart |
| The report screen has its own layout in the chat view, with "Back to the conversation" and a question box at the lower end (A4) | Not built. The report screen of version C opens in the frame of the chat view |
| The question box has round corners | The question box has square corners, as every box. The scope and the button are inside it |
| The side bar ends with the label "Proof of concept · sample data" | The side bar ends with the account. The credit line is a tab that floats in the top right corner of the window |
| A decline shows its kind as a tag | The decline of the shared turn part: "No answer shown" and the text |
| A new conversation is in the list while its first answer is written (A11) | The list is read again when the turn ends |
| No switch between two views | The same, while the classic view is switched off. With two views, the switch "Classic / Chat" floats as a tab at the right edge of the window |

## 9. Sessions of work and file ownership

A session is one piece of work for one team member. The sessions of one wave run in parallel
and share no file. A session touches only the files it owns.

| Session | Who | Owns | Delivers | Specification |
|---|---|---|---|---|
| S0 Skeleton | Technical lead | Project and lock files, `app/main.py`, `app/settings.py`, `app/texts.py`, `app/clock.py`, `app/log.py`, `app/ports.py`, `app/models/`, `app/api/errors.py`, `app/api/health.py`, `app/cli/__init__.py`, `tests/conftest.py`, `tests/contract/`, `fixtures/`, the `web/` workspace files outside `web/src/app/`, the root module, the root component and the route table in `web/src/app/`, the generated API types in `web/src/app/core/`, `web/e2e/support/`, `web/e2e/smoke/`, and a stub of every module that section 10 names | A build that starts and passes the contract tests. The fixture set of [specs/02-interfaces-and-fakes.md](specs/02-interfaces-and-fakes.md): 10 invented sample reports (8 on equities with 4 invented companies, 1 on economics, 1 on FICC) with their lists, a rating scale and the test accounts P01 to P04 | All |
| S1 Interfaces | Senior developer A | `app/adapters/`, `tests/adapters/`, `tests/ports/` | The fakes, the local folder file store, and a conformance test set that every later adapter must pass | 02 |
| S2 Accounts | Senior developer B | `app/auth/`, `app/api/session.py`, `app/api/dev_login.py`, `app/cli/accounts.py`, `tests/auth/` | Sign-in, sessions, request guards, the account tool with its admin events, the development sign-in route | 03, 13 |
| S3 Loading | Senior developer A | `app/loading/`, `app/cli/load.py`, `app/cli/review.py`, `app/cli/audit.py`, `tests/loading/` | The loader, from a file in `raw` to live passages, with the duplicate rules, the rule of one run at a time and the review tool | 01, 04, 05, 14 |
| S4 Lists and lookups | Senior developer B | `app/policy/`, `app/facts/`, `app/cli/check_lists.py`, `app/api/reports.py`, `app/api/coverage.py`, `app/api/companies.py`, `app/api/my_list.py`, `app/api/brief.py`, `app/api/results.py`, `tests/policy/`, `tests/facts/` | The policy snapshot, company matching, the list check, coverage and catalogue lookups, type-ahead, the brief, their routes | 01, 11, 13, 14, and the matching rule of 06 |
| S5 Answering | Senior developer C | `app/answer/`, `app/prompts/`, `tests/answer/` | `run_turn`: every path, the gate, the ten checks, the release order | 06, 13, 14 |
| S6 Turns | Senior developer D | `app/turns/`, `app/records/`, `app/suggestions/`, `app/api/turns.py`, `app/api/starters.py`, `app/api/conversations.py`, `app/cli/records.py`, `tests/turns/`, `tests/records/`, `tests/suggestions/` | Turn routes, the event stream, rate limits, the cost cap, records, the records tool, history, suggestions and starters | 07, 08, 13, 14 |
| S7 Web: shell and ask | Senior developer C | `web/src/app/core/` but the generated API types, `web/src/app/shared/answer/`, `web/src/app/sign-in/`, `web/src/app/ask/`, `web/src/app/chat/`, their tests, `web/e2e/ask/`, `web/e2e/chat/`, `web/e2e/scroll/` | The shell, the API and event clients, the answer components, two screens, the chat view | 09 |
| S8 Web: reports and coverage | Senior developer D | `web/src/app/shared/report-viewer/`, `web/src/app/report/`, `web/src/app/search/`, `web/src/app/coverage/`, their tests, `web/e2e/reports/` | Three screens and the PDF viewer wrapper | 09, 14 |
| S9 Acceptance | Senior developer A | `eval/`, `app/cli/recall.py`, `tests/eval/` | The load check, the answer run, the grounding rule, the result file, the recall test of the search | 10 |

Order:

| Wave | Sessions | Gate before the next wave | Working days |
|---|---|---|---|
| 1 | S0 | The lead's own check of section 11 | 1.5 |
| 2 | S1, S2, S7 and S8 | The lead: items 1 to 4 and 6 of section 11 | 1.5 |
| 3 | S3, S4, S5 and S6 | The lead: the same items | 3 |
| 4 | S9 | QA: one pass over every session: conformance tests, sign-in, the sample reports loaded twice, lookups, every path through the API on the fakes, each screen in the browser against its artboard. Security: one review of the whole branch, with S2, the answer path and the records first. The lead lands the branch | 1 |

QA and the security review run once, after wave 4, and not after each wave (owner call of
23 December 2026). A defect they find goes back to the developer who owns the file. The cost of
this call: a defect of an early wave is found late, after later sessions are built on it.

Total: 7 working days, with four developers at a time. The first plan had two developers at a
time, six waves and 11.5 working days; the lead shortened it on 23 December 2026, when the owner
asked for a shorter build. One of the three days of wave 3 is an estimate of the same day: half
a day for specifications 13 and 14 and half a day for the gap fixes (S3 and S4: one run at a
time, reports with no text, the review tool, policy events; S5 and S6: cost cap, records tool,
admin events of the tools).

The cost of the shorter order: S7 and S8 build against the API description and the stubs of
section 10 before the server routes exist, and S5 and S6 build against the stubs of S3 and S4.
A mismatch between two sessions of one wave shows at the gate of the wave, and not earlier.

A session starts when the sessions it builds on have passed the lead's check: the server
sessions of wave 3 need S1 and S2 and do not wait for S7 and S8.

All sessions of a wave run on one machine and in one working tree. The lead starts them only
while at least 30% of the memory is free and the use of swap is not growing. One build or test
run of the Angular workspace runs at a time. A session runs the checks of its own folders; the
lead runs the one command of section 11 at the gate.

Built after these waves: the SharePoint fetch tool of
[specs/12-sharepoint-intake.md](specs/12-sharepoint-intake.md), in `app/adapters/sharepoint/`,
with the copy of the publishing record and the entry point that starts the loader after it. Its
tests run on a stand-in for Microsoft Graph and call no service. A real run still needs the
grant of a tenant administrator. The daily timer that starts the entry point is part of the
Azure build and is not built yet. Also built after these waves: the Azure adapters
([specs/15-azure-adapters.md](specs/15-azure-adapters.md)) and the Azure deployment in
`infra/azure/` ([specs/16-azure-deployment.md](specs/16-azure-deployment.md)), and the tool that reads the results releases of companies from the
SEC, in `app/adapters/sec/` and `app/loading/releases.py` ([specs/18-releases.md](specs/18-releases.md)).

## 10. Seams between sessions

S0 creates each of these as a stub with the final signature. The owning session fills it in. The
calling session builds against the stub.

| Module and name | Owner | Called by | Contract |
|---|---|---|---|
| `app/auth/guards.py` `require_user` | S2 | Every route | A FastAPI dependency. Returns the signed-in user: `user_key`, `role`, `side`, `analyst_key`, `display_name`. Otherwise replies 401, or 403 while a password change is due |
| `app/clock.py` `now()` | S0 | Every module | Returns the time in UTC. No other code of `app/` reads the system clock. Tests replace it (D-16) |
| `app/policy/snapshot.py` `current_snapshot()` | S4 | S3, S5, S6, lookups | Returns the snapshot: `built_at`, `is_restricted(company_key)`, `restricted_keys()`, `is_live(document_id, version=None)`, `entitlement(role)`, `may_read(role, research_area, doc_kind)`, `list_status()`. `entitlement` gives the row of the role or None, for the filter builder. The two restricted calls read the clock at each call. Raises `SnapshotStale` after 60 seconds without a confirmed check |
| `app/facts/companies.py` `find_companies(text)` | S4 | S3, S5, S6 | The matching rule of [specs/06-answering.md](specs/06-answering.md) (D-17). Returns each mention with its place in the text, every company key it matches, and whether the match is strong or weak |
| `app/facts/lookups.py` | S4 | S5, routes | `current_rating`, `rating_history`, `price_target`, `coverage_rows`, `count_by_rating`, `highest_upside`, `report_list`, `report_facets`, `report_detail`, `company_search`, `my_company_keys`, `estimate`, `model_score`. Each takes the snapshot and the role of the user, and screens restricted companies and reports that the role may not read itself. `definitions(question)` reads the glossary and takes neither. Rules: [specs/11-lookups.md](specs/11-lookups.md) |
| `app/facts/brief.py` `brief(snapshot, user)` | S4 | Its route | The items of "Latest on my names", by the rules of [specs/11-lookups.md](specs/11-lookups.md). No model runs |
| `app/facts/results.py` `season`, `detail` | S4 | Their routes | The results of a quarter and of one report or company release, by the rules of [specs/17-results.md](specs/17-results.md). No model runs |
| `app/answer/pipeline.py` `run_turn(context, emit)` | S5 | S6 | Runs one turn to its end. Calls `emit` for every event of the stream. Returns the data of the turn record. Never raises: a fault ends the turn with "Service problem" |
| `app/turns/release.py` `release_block(turn, block)` | S6 | S5 | The only way a block leaves the application (D-07) |
| `app/records/store.py` `save_turn_record`, `save_event` | S6 | S6 | Write once through `FileStore.put(..., overwrite=False)`. The start of the application calls `app/turns/runner.py` `startup()`. The admin events of S2 and the policy events of S4 are written by their own module, in the same way |
| `app/loading/runs.py` `claim_run(prefix)`, `open_runs()` | S3 | S3, the fetch tool | The rule of one run at a time of [specs/04-loading.md](specs/04-loading.md) |
| `app/suggestions/engine.py` `suggest(context, turn)`, `starters(user, screen, document_id)` | S6 | S6 | Never raises. No suggestion is better than a late or a weak one |
| `web/src/app/core/` `ApiService`, `TurnStreamService`, `SessionService` | S7 | S8 | One method per operation of the API description, named as its `operationId` |
| `web/src/app/shared/answer/` `aia-ask-box`, `aia-turn`, `aia-sources`, `aia-checks`, `aia-suggestions` | S7 | S8 | Inputs and outputs in [specs/09-web-ui.md](specs/09-web-ui.md) |

## 11. Done gate

A session is done when items 1 to 4 and 6 hold. The technical lead confirms them with the one
command; a developer's own word is not enough. Items 5 and 7 are confirmed once for the whole
branch, after wave 4, by the QA engineer and the security engineer (section 9). The branch does
not land before they hold.

1. One command runs every check and passes: lint and type check of the Python code; all Python
   tests; lint, unit tests and production build of the Angular workspace; the end-to-end tests in
   a browser on the fakes, with no content security policy violation in the browser console.
2. The contract tests pass: every model the application returns is valid against its schema, the
   API description that the application object generates has the operations, parameters and
   response codes of [openapi.yaml](../contracts/openapi.yaml), no module outside `app/main.py`
   and `app/adapters/` imports an adapter, and no module but `app/clock.py` reads the system
   clock. The test reads the description from the application object: no route serves it.
3. Every scenario of the session's specification has a test that carries the scenario's name.
4. The session changed no file outside its ownership.
5. For a session with a screen or a route: the QA engineer signed in through the development
   sign-in route and saw each scenario in the running application.
6. No secret and no real name is in the diff, and no rating word outside the fixture data: the
   rating scale file, the reports that `fixtures/build.py` makes from it, and the sample cases
   and canned replies of `eval/`, which use the words of that file.
7. The security engineer has no open finding of high or medium severity.

## 12. Calls only the product owner can make

The default is built until the owner answers. Each is one setting or one data file away from the
other answer. The questions are in [../intent.md](../intent.md), section 10, group H.

| Question | Default that is built | Where it lives |
|---|---|---|
| Q99 Targets for the three benefits with no target | None. The acceptance runner reports the measures | `eval/` |
| Q100 Does content change after the first load | Coverage list changes load. New reports do not | Data: `facts/coverage.jsonl` |
| Q101 Source of the current rating and price target | Answered: the reports only. The application runs with no coverage list, and answers from the newest report with its page and date. The code reads a coverage list when one is loaded, as the sample data does | `app/facts/lookups.py` |
| Q102 Price for the upside | Answered: the price that the report prints, with its date | `app/facts/lookups.py` |
| Q103 May an answer name a company as restricted | Yes: the ticker and the word "restricted", in a decline and as "not counted" in a count | `app/texts.py`, lookups |
| Q104 What arrives besides the PDF | The web page and a publishing record | Loader |
| Q105 "My names" of a sell-side analyst | The linked analyst's companies in the coverage list | `my_company_keys` |
| NQ12 Which personal data blocks a question | Government identifiers, bank and card numbers | `app/answer/` pre-checks |
| May an answer cite a passage of a report that the user cannot open, because another passage of it names a restricted company | Yes, as [specs/11-lookups.md](specs/11-lookups.md) says. The source shows the quote and the page, has `can_open` false, and shows "This report is not available." in place of the link | `app/answer/`, `aia-sources` |
| Is a restricted list with no row accepted | No. A list with no row, or with a key that the company list lacks, is not valid: the held rows stay, and after 60 seconds nothing is answered. A firm with no restriction keeps one row that has ended | `app/policy/lists.py` |
| Does the history keep an answer whose report the user can no longer read | After a change of role: yes, the history is what the person saw. After the report was withdrawn, or a company of it was restricted: no, the turn is shown as a decline | `app/records/history.py` |
| Does an answer on a rating or a target also give the horizon and the upside | Yes, when the coverage list holds a price | `app/answer/templates.py` |
| Which wording counts as the assistant's own view | The list `OWN_VIEW_PATTERNS` of section 7 | `app/settings.py` |
| A report on one company that also names a restricted company | Not listed and not opened. Its passages that do not name the restricted company can still be cited | [specs/11-lookups.md](specs/11-lookups.md) |
| Q107 Which role may read which research area and report type | Answered on 23 December 2026. The starting list has six rows: `analyst`, `editorial`, `compliance_officer`, `sales`, `marketing` and `trading`, each with the three research areas and `doc_kinds` null. `administrator` has no row. A role with no row reads nothing | Data: `facts/entitlements.jsonl` |
| The release bar of the acceptance run | No failed case, and a person's pass on each case that code cannot grade ([quality.md](quality.md), section 1a.5) | `eval/` |
| Who grades the cases that code cannot grade, and who reads the weekly feedback report | The QA engineer with a research analyst; the product owner | Outside the code |
| How long records are kept; what happens on a request to erase personal data | 7 years, and nothing is erased. The legal team confirms | Store policy of the Azure build |
| The cost cap of a day | 20 US dollars | `app/settings.py` |
| The time zone of dates on a screen | UTC | `web/` |
| Who produces `publishing.jsonl`, and who keeps the earlier versions of a list file | An engineer, by hand or into the SharePoint folder; nobody keeps earlier versions: a policy event holds the hash of each | Data |
| Who may ask for the turn of another user | A compliance officer, through an engineer with the records tool | `app/cli/records.py` |
| Hosting region; the date of the move to a supported Angular version | Not needed by the common core | Azure phase |

Accepted after the security review of 23 December 2026: the time of a refused sign-in differs by
about 1 ms between a known and an unknown name; the limit of 10 tries a minute for each address
covers it. The development sign-in signs in only the accounts of the sample data, so a store
that holds real reports must not hold those accounts. The application refuses to start when a
model that is not a fake has no price, because the daily cost cap counts a model with no price
as 0.

## 13. Stays out of the common core

- The Azure adapters and the local adapters of parser, search and models.
- An admin application. An engineer replaces a list file; the account tool manages accounts.
- A database and a ledger. Section 2, D-04 and D-07, name the seams.
- The history of the estimates, drafts of the firm, external content, transcripts and every
  collection other than `published` and the private notes of
  [specs/19-notes-and-drafts.md](specs/19-notes-and-drafts.md).
- Export of an answer. No screen has it. Copy is recorded.
- A synonym map for the search. It is set per search adapter.
- Per-user learning for suggestions. Only counts per kind and template are kept.
- Phone layout. The screens are built for a desktop browser.
- Reading text from an image. A scanned report is not loaded and gets a review item.
- A review screen for compliance. The records tool and the review tool are command-line tools.
- Load tests and the latency targets. They need the real services.
