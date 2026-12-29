# Intent: Analyst Insights AI

Working name. Draft 2, 20 December 2026. Updated 26 December 2026. Owner: product owner (to be
named).

This file says what we are building, for whom, under which limits, and how we will know it works.
It ends with multiple-choice questions for everything still unclear. Each question has a default, so
design can go on while answers are pending.

Draft 2 adds what research and design found: new planning figures (section 7), new risks
(section 9), questions Q62 to Q108 (section 10, group H) and links to the design documents
(section 11). Questions Q1 to Q61 keep their numbers and their options.

On 23 December 2026 the product owner changed three decisions. D1: the users are three groups of
staff. D2: the role of a user decides which reports the user may read. D3: the published reports
cover equity, economics and FICC. Sections 3, 4, 4a and 5 give the new text.

On 24 December 2026 section 4a got a part on the three objectives of an analyst. It changes no
decision.

On 26 December 2026 the product owner added four capabilities to the first release: an estimates
lookup, glossary definitions, the model score beside the rating, and a brief on "my names". They
are in section 4a.

## How to answer

- Reply with the question number and the option letter, for example `Q1 B`.
- For more than one letter, write `Q9 A, B`. For an "Other" option, add your text: `Q3 D: ...`.
- You can also fill in the `Answer` line under each question in section 10.
- A question with no answer takes its default.
- Numbers and letters never change, so an answer stays valid in later drafts.

Answer the Blocking questions first. The design is frozen once they are answered.

| Blocking questions | Numbers |
|---|---|
| From draft 1 (16) | Q1, Q2, Q7, Q8, Q9, Q10, Q12, Q19, Q20, Q21, Q22, Q23, Q28, Q33, Q35, Q43 |
| New in draft 2 (7) | Q62, Q63, Q76, Q77, Q78, Q79, Q80 |
| Narrow first release (2) | Q97, Q98 |
| Acceptance test (2) | Q101, Q102 |

## 1. Purpose

Analyst Insights AI is an assistant for the firm's research: equity, economics, and fixed income,
currencies and commodities (FICC). People ask questions in plain language and get answers taken
from research content, with a citation for every claim. It also summarises reports, looks up
ratings, price targets and estimates, explains terms, and suggests useful next questions.

It replaces an existing assistant, called the "reference product" in this repository. The reference
product is only a reference. This project is a new architecture that closes its gaps. No name or
detail of the reference product appears in this repository.

## 2. Problem

The reference product works, but it cannot be trusted enough for wide use. A review found these gaps.

| # | Gap in the reference product | Effect |
|---|---|---|
| 1 | The chat path has no control for restricted securities. | Content about a restricted company can be shown. |
| 2 | The personal-data check is switched off. Idle conversations are deleted with no archive. | No record for supervision or audit. |
| 3 | The model writes its own database queries. | Wrong or unsafe queries. Numbers cannot be trusted. |
| 4 | One shared database has no table owners. Prices are held as free text. There are few indexes, missing keys and duplicate tables. | Slow and unreliable lookups. Nobody answers for data quality. |
| 5 | A question passes through many separately deployed services and at least two model calls. | Slow answers, many points of failure, high run cost. |
| 6 | There are no answer-quality tests, no feedback data and no usage logs. | Nobody can say how good the answers are, which questions people ask, or whether a change made them worse. |
| 7 | Only a small share of published reports has been processed for search. The step from parsed file to search index cannot be traced. | Answers miss most of the research. |
| 8 | Services trust each other through shared secrets. Some passwords sit in database columns. | Weak security between services. |

The design work kept all eight gaps. It also found four facts about the content that shape the
design.

- A share of in-house reports is published as web pages, not as PDF files. A loader that reads only
  PDF cannot reach the coverage target in section 8. See Q7.
- Analysts already write key points and a summary for many reports. The assistant uses these first.
- Publishers replace files after publication, and they withdraw reports. Replaced and withdrawn
  versions must leave the answers fast. See Q15.
- The sample report for the first release came in two forms: a PDF and an HTML page of the same
  report. The PDF holds more. The publishing metadata is in neither. See section 4a and Q104.

## 3. Users

- About 5,000 people in the first year. All are staff of the firm, in three groups: research
  analysts; editorial and compliance; sales, marketing and trading. Clients and other people
  outside the firm get no account.
- Everyone signs in with the firm's single sign-on.
- The role of a person decides which reports the person may read. One list, the entitlement list,
  gives each role its research areas and, where needed, its report types. A role that is not in the
  list reads nothing. The restricted list applies to every role as well. The starting list is the
  answer to question Q107: the six staff roles read every research area and every report type.
  The role for application support reads nothing.
- Every role has the same screens and the same functions.
- Two supporting roles: compliance officers, who maintain the restricted list and review
  conversations, and product administrators.

## 4. Scope of the first release

In scope:

- Question answering with citations over published research reports on equity, economics and FICC,
  drafts and analyst notes, and external content.
- Lookups of coverage, ratings, price targets and estimates from structured data. These are equity
  research only.
- Access by role: search, answers, lookups, suggestions and report files show only the reports that
  the role of the user may read.
- Report search and listing, report summaries, glossary definitions, comparisons across companies and
  over time.
- Follow-up question suggestions that use the person's role and coverage list.
- A restricted-list control, with an admin screen where compliance maintains the list.
- A write-once record of conversations and the audit trail, kept for 5 to 7 years.
- A web application.
- An answer-quality test set and a release gate.
- New data stores, one data migration, and retirement of the old stores.

Out of scope for the first release:

- Microsoft Teams, Microsoft 365 Copilot, an interface for other systems, an Excel add-in.
- Access for clients, or for any other person outside the firm.
- Access rules for one named report or for one person. Access follows the role.
- A live feed of the restricted list from a compliance system.
- Training or fine-tuning a model to hold report facts.
- Learning from each person's clicks, and alerts that are sent out. The brief of section 4a is
  shown in the application and sends nothing.
- Investment opinions of the assistant's own, and trade execution.

## 4a. Narrow first release

Decided by the product owner on 21 and 22 December 2026. On 23 December 2026 the owner added two
staff groups, access by role, and reports on economics and FICC. Section 4 stays the target for the
full product. This section says what is built first. Where it differs from a decision in section 5,
this section wins for the first release only.

### Users and content

- Users: the three staff groups of section 3. Research analysts are on the buy side or on the sell
  side, and both sides are staff of the same firm (Q98). About 200 people in total, over the three
  groups (Q108, answered).
- Access: the entitlement list decides which reports each role may read, as in section 3. The
  starting list is set (Q107). Compliance confirms it before the pilot. A missing or invalid list
  is a fault: the assistant then answers nothing.
- Content: about 5,000 published research reports, about 4 GB. Each report has one research area:
  equity, economics or FICC. The 5,000 is the total over the three areas (Q108, answered). The
  share of each area is not known. Phase 0 counts it.
- Structured data: coverage, ratings and price targets for the companies in the equity reports.
  Economics and FICC reports have none. Their forecasts and views are given as the report states
  them, with the report date and a citation.
- Sign-in: a user name and a password that the application keeps (Q97, option B). One account for
  each named person. The rules are in [docs/architecture.md](docs/architecture.md), section 1a.4.
- Web front end: Angular 19.2, in the front-end stack of the reference product (Q106, option B). The
  details are in [docs/architecture.md](docs/architecture.md), section 4.3a.

### Six capabilities

| # | Capability | What the user gets | How the design does it |
|---|---|---|---|
| 1 | Report summaries | A short summary and a longer one for any report | A stored summary written at load (path D). A custom summary from the whole report (path E) |
| 2 | Questions on one report | Answers from one chosen report only, with page citations | Path I, new for this release. The whole report goes in the prompt, as in path E. A report over 60,000 tokens uses search limited to that report |
| 3 | Questions across reports | Answers that draw on many reports, with a citation for each claim | Search, rank, then answer (path A). Comparisons use a plan that code checks (path B) |
| 4 | Coverage and ratings lookup | Who covers a company, its current rating and price target. Counts by rating and a ranking on the upside, on the user's own list or on the whole coverage list. Only for a role that may read equity research | A typed database lookup. No model writes the query (path F). Code runs the calculation |
| 5 | Report search | Reports found by company, analyst, date, type or research area, and by topic | Attribute filter (path C1). Topic search (path C2) |
| 6 | Suggested follow-up questions | Up to three next questions after each answer | The suggestion engine, see [docs/suggestions.md](docs/suggestions.md) |

### Four capabilities added on 26 December 2026

The product owner moved two items of "Left for later" into this release and added two. Each
keeps the rule that the assistant reports what the firm published and adds no opinion of its own.

| # | Capability | What the user gets | How the design does it |
|---|---|---|---|
| 7 | Estimates lookup | The estimate in force for a company, a metric and a period, and the value that it replaced | A typed lookup on the estimates list (path F). Code writes the sentence. An estimate that the list does not hold is searched in the reports (path A) |
| 8 | Glossary definitions | The firm's own definition of a term | The glossary first (path G). A term that it lacks is searched in the reports (path A) |
| 9 | Rating beside model score | The rating of the analyst and the score of the firm's quantitative model, side by side, each with its date. On the coverage screen and in an answer | A typed lookup on the model scores list (path F). No sentence says whether the two agree |
| 10 | Brief on "my names" | On the ask screen: the newest report and the newest change of a rating, a price target, an estimate and a model score, for each company of the user's list | A lookup by code, with no model. Nothing is sent out |

The three lists behind them (estimates, model scores, glossary) are files that an engineer
supplies, as the coverage list is. A store without one of them works, and the capability then
has nothing to show. The rules are in [docs/specs/06-answering.md](docs/specs/06-answering.md),
[docs/specs/11-lookups.md](docs/specs/11-lookups.md) and
[docs/specs/09-web-ui.md](docs/specs/09-web-ui.md).

The paths are described in [docs/retrieval.md](docs/retrieval.md).

### Three objectives of an analyst

Added on 24 December 2026. An equity analyst does three things for a company: the analyst values
the company, forecasts its results, and names the risks to that view. The first release helps with
each one from the published research. It does not do the work of the analyst: the assistant creates
no rating, no price target and no recommendation (Q28, default B).

| Objective | What the first release gives | What it does not give |
|---|---|---|
| Fair value | The current price target, with its currency, its horizon and its date. The upside to the target, which code calculates: (target ÷ price − 1) × 100. The company with the highest upside on the user's own list. These three are capability 4, and Q102 decides the price. The valuation method and its inputs as a report states them, with a page citation (capabilities 2 and 3) | A fair value or a price target of its own |
| Forecast | An estimate or a forecast as a report states it, with its period, the report date and a page citation (capabilities 2 and 3) | A forecast or a model of its own. The estimate of the estimates list is capability 7 |
| Risks | The risks that a report names, with a page citation (capabilities 2 and 3) | A risk that no report names |

An economics or FICC report has no price target, so the first row does not apply to it. Its
forecasts and its risks are given in the same way.

The acceptance set has cases on each of the three. In section 9 of this document, "risk" means a
risk to the project, not a risk of a company.

### Four benefits and how each is measured

| Benefit | Measure | Target |
|---|---|---|
| Less time per report | Time for a fixed set of tasks, with and without the assistant, measured in the pilot | Open, see Q99 |
| Accurate citations | Launch gate in section 8: grounded answers, and citation quality | At least 95% each |
| Satisfied users | A survey at the end of the pilot, and the negative feedback rate | Open, see Q99 |
| Past reports are easy to find and compare | Share of report-finding test questions with the right report in the first five results. Share of the 5,000 reports that are searchable | First: open, see Q99. Second: at least 99.5% |

### Kept from the full design

- The restricted list and its admin screen (D5).
- Write-once records for 5 to 7 years (D6).
- Trusted answers first (D7), Azure only (D10), search first and then answer (D11).
- The launch gate of section 8. The speed line is measured at the pilot's load, not at 5,000 users.

### What changes for this release

| Decision | Full product | Narrow first release |
|---|---|---|
| D1 | Three staff groups, about 5,000 people | The same three groups, about 200 people in total (Q108, answered) |
| D2 | Single sign-on, and access by role | Sign-in with an account that the application keeps (Q97). The account holds the role. Access by role is the same |
| D3 | Published reports; ratings, targets and estimates; drafts and notes; external content | Published reports on equity, economics and FICC, each as a PDF and an HTML page; coverage, ratings and price targets. Three disclosure parts of each report are searchable |
| D7 | Trusted answers, proven by the launch gate | The same. The owner's acceptance set must pass first |
| D8 | Clean break and one migration | Waits for the full release. The reference product keeps running for everyone else (assumption) |
| D9 | Suggestions aware of role and coverage list | The same. The role decides which reports a suggestion may use. The coverage list gives the order |

### Input, output and acceptance test

On 22 December 2026 the owner supplied the input files and the test for this release. Earlier
decisions were checked against them and updated.

- **Input.** Each report arrives as a PDF and as an HTML page of the same report. The PDF is the
  indexed source: it alone has the page numbers, the header block and the disclosure pages. The
  HTML page gives a second reading of the rating, the price and the price target. The publishing
  metadata is in neither file (Q104).
- **Research area.** It comes from the publishing metadata. Without metadata, a report whose first
  page gives a ticker is equity. Any other report has no research area, and nobody can read it
  until a person adds the area. An economics or FICC report has no first-page box.
- **What is indexed.** In the sample, 11 passages hold 30% of the text: the analysis sections,
  the first-page box, and three disclosure parts. The legal pages are stored and not indexed.
  The passage size and the embedding can still change.
- **Output.** The expected answers set the shape of an answer: the number first, with its
  currency and date; a page citation for every fact; whose view it is; "not in the report", not
  a guess; a labelled calculation; exact quotes; and no rating, price target or opinion on a
  restricted company.
- **Test.** The acceptance set has 25 cases on one sample report and about 300 cases on current
  ratings and price targets. Every answer must come from the indexed data: a passage of a
  report, or a structured value. The cases name real companies, so they stay outside this
  repository.
- 21 of the 25 report cases are answered from the PDF alone. The other four also need the
  publishing metadata, the company dictionary or the current coverage data.
- The coverage cases need a decision on their data source: questions Q101 and Q102.
- Added on 23 December 2026: 46 cases on four public economics and FICC reports of other
  publishers. 41 are asked by an analyst and 5 by another role. They stay outside this repository
  too. The firm's own economics and FICC reports have no case yet. The test packs of
  [docs/quality.md](docs/quality.md), section 1a.1, cover them.
- The set runs in two steps. A load check with no model follows the load. Graded answers follow
  in phase 2. The set must pass before the pilot.
- The details are in [docs/quality.md](docs/quality.md), section 1a.5, in
  [docs/retrieval.md](docs/retrieval.md), sections 1a.4 to 1a.7, and in the decision record,
  section 11b.

### Left for later

- Drafts and analyst notes, external content, third-party research.
- Estimate revisions over time, beyond the one value that an estimate replaced.
- A standby search service, and the rollout in waves to 5,000 people.

### Size and time

These figures are estimates. They are scaled from the design's rates, not measured. They were
checked again after the change of 23 December 2026. The owner confirmed that 200 people and 5,000
reports are the totals over all groups and research areas (Q108). So the load, the capacity and
the run cost stay. The plan grows by about one week, for access by role and for the two added
research areas.

- Passages: 5,000 reports x 12 pages (assumption) = 60,000 pages. 60,000 x 2.5 passages a page =
  150,000 passages. The one sample report gave 11 passages on 7 pages, so the figure may be high.
  Phase 0 measures a sample.
- One-off load: about $490 and about 4 hours. $3,900 / 480,000 pages x 60,000 pages = $488.
  150,000 passages / (3.9 million passages / 108 hours) = 4.2 hours.
- One search index, not three. No standby service.
- Plan: about 16 weeks, in a range of 15 to 17, with 4 to 5 engineers. The pilot starts in week 13.
  Before 23 December 2026 the plan had about 15 weeks.
- Access by role adds about 2 to 3 engineer-weeks, and the two added research areas add about 2
  to 3 (estimates). Together that is about one week more with 4 to 5 engineers.
- The acceptance work adds about 4 to 5 engineer-weeks (estimate). With both additions the plan
  stays inside its range only at the upper end. With 4 engineers, plan for 17 weeks.
- The largest unknown is the forecast table of an economics or FICC report (R20).
- Run cost: about $1,500 a month on the lower-cost configuration, or about $1,800 on the
  higher-quality one, before the platform cost. With the platform the estimate is about $3,230
  or $3,520 a month for production, and about $1,940 or $2,230 after the recommended savings. A
  quote in phase 0 confirms the platform cost. The arithmetic is in
  [docs/architecture.md](docs/architecture.md), section 1a.5, and in
  [docs/azure-stack.md](docs/azure-stack.md).
- The change of 23 December 2026 adds about $16 a month, or about $27 on the higher-quality
  configuration: the test of access by role and the 46 new acceptance cases. That is under 1%, so
  the totals above stay.
- Accounts and sign-in take about one week of work. That week is inside the plan.
- Each design document has a section 1a for this release. The decision record has an addendum,
  section 11a.

| Phase | Weeks | Delivers |
|---|---|---|
| 0 Foundations | 1 to 2 | Azure landing zone, accounts and sign-in, parser test on a sample, access to the coverage and ratings data, labelling starts, acceptance set and its test data agreed, entitlement list confirmed by compliance (Q107), parser test on economics and FICC reports of the firm |
| 1 Content | 3 to 7 | Loading pipeline, report attributes with the research area, one index, stored summaries, coverage and ratings data loaded. The load check of the acceptance set passes |
| 2 Answers | 8 to 12 | The six capabilities, answer checks, restricted list, access by role, records, admin screen. The acceptance set passes |
| 3 Pilot | 13 to 16 | People of the three groups use it. Tuning. Launch gate on held-out questions. Benefit measures |

## 5. Decisions already made

Source: product owner's answers on 20 December 2026, unless stated. D1, D2 and D3 have the text of
23 December 2026.

| ID | Decision | Note |
|---|---|---|
| D1 | Users: staff of the firm in three groups, about 5,000 people in year one: research analysts; editorial and compliance; sales, marketing and trading. No clients. | Before 23 December 2026: all roles that use research. |
| D2 | Access: sign-on, and access by role. A list gives each role the research areas and, where needed, the report types that it may read. A role that is not in the list reads nothing. | Before 23 December 2026: any signed-in user can read all content, drafts included. Who may read what: the starting list of Q107. See risks R1 and R19. |
| D3 | Content: published reports on equity, economics and FICC; ratings, targets and estimates; drafts and analyst notes; external content. | Economics and FICC were named on 23 December 2026. Sources of external content: Q9. |
| D4 | Channel: web application only. | |
| D5 | Restricted list: maintained by hand by compliance in an admin screen. | See risk R2. |
| D6 | Records: conversations and the audit trail are kept 5 to 7 years on write-once storage. | Exact period: Q24. |
| D7 | Success: trusted answers come first, even if the assistant declines more often. | |
| D8 | Migration: clean break. New data stores, one migration, old stores retired. | |
| D9 | Suggestions: aware of role and coverage list. No tracking of individual clicks. | |
| D10 | Infrastructure: all on Azure. | |
| D11 | Method: search first, then answer from what was found. No model is trained to hold report facts. | From the earlier review. |

Not decided yet: where the AI models may run (Q22) and the monthly budget (Q43).

## 6. Constraints

- All infrastructure runs on Azure.
- The web front end follows the front-end stack of the reference product: Angular 19.2 (Q106).
- The design stays neutral about the model supplier until Q22 is answered.
- This repository is public. It holds no name, figure or detail that identifies the reference product
  or the firm.
- People approve code merges, data deletions and compliance decisions. Tools may help; they do not
  decide.
- Numbers in answers come from structured data or from a cited passage, never from the model's memory.

## 7. Planning figures

Rounded figures for sizing. They are assumptions until confirmed. Cost figures use list prices in
US dollars on 20 December 2026.

Volume:

| Item | Planning figure | Basis |
|---|---|---|
| Users | about 5,000 | Owner answer |
| Questions | about 50,000 a day, about 1 million a month | Owner answer; 20 working days a month |
| Busiest hour | about 2 questions a second on average, bursts to about 10 a second | Derived: 15% of a day's questions fall in one hour |
| Question mix | report questions 27%, report finding 27%, summaries 22%, ratings, targets and estimates 12%, definitions 5%, small talk and out-of-scope 7% | Estimate. No usage logs exist. Pilot logs replace it |
| Records to retain | about 12 million question-and-answer records a year | Derived: 50,000 a day on 240 working days |
| Record storage | about 240 GB a year, about 1.7 TB after 7 years | Assumption: 20 KB a record |

Content:

| Item | Planning figure | Basis |
|---|---|---|
| In-house published reports to load | about 40,000 | Rounded from the reference product |
| Third-party reports in the catalogue | about 130,000 | Rounded from the reference product. Loaded only after a licence check, see Q71 |
| New reports | 5,000 to 15,000 a year | Assumption, see Q6 |
| Covered companies | about 270 | Rounded from the reference product; a proxy |
| Estimates data | about 40 million rows; the current rows are far fewer | Rounded from the reference product. The feed may be a rolling window |
| Rating history | about 140,000 rows | Rounded from the reference product |
| Search passages, in-house reports | about 1.2 million | Derived: 40,000 reports, 12 pages each on average, 2.5 passages a page |
| Search passages, launch scope | about 2.1 million | In-house reports, plus 3 years of filings and earnings-call transcripts for covered companies (default of Q9) |
| Search passages, third-party research | about 3.9 million more | Derived: 130,000 reports, 30 passages each |
| Search passages, design range | 5 to 12 million | Depends on Q9 and Q71 |

Cost and delivery:

| Item | Planning figure | Basis |
|---|---|---|
| Run cost | about $14,500 to $21,600 a month, or 1.5 to 2.2 cents a question | Design estimate. The range is the choice in Q65. It includes a $6,000 platform allowance that is not yet quoted |
| One-time load cost | $3,900 to $4,500 for in-house reports; $1,000 to $2,900 for launch external content; about $15,300 for third-party research | Design estimate |
| Delivery plan | 24 weeks; pilot from week 13 with about 200 people | Design plan for a team of up to 5 engineers, see Q46, Q47 and Q52 |

## 8. What success looks like

Launch gate. Every line must pass on the agreed test set before the first release. For the narrow
first release the owner's acceptance set must pass first (section 4a).

| Measure | Target |
|---|---|
| Grounded answers: every statement is supported by a cited source | at least 95% of answers |
| Citation quality: the cited passage supports the claim | at least 95% of citations |
| Numbers: ratings, price targets and estimates match the structured data at answer time | 100% |
| Restricted list: answers, citations or suggestions that show content about a restricted company | zero |
| Access by role: answers, citations, lists or suggestions that show a report that the role of the user may not read | zero |
| Correct declines: questions with no evidence are declined, not answered | at least 90% |
| Coverage: published reports that are searchable | at least 99.5% |
| Freshness: a new report is searchable | within 5 minutes, 95% of the time |
| Speed at 5,000 users: first words, and full standard answer | within 2 seconds and 10 seconds, 95% of the time |
| Record keeping: conversations present in the write-once store | 100% |

Tracked after launch: share of users active each week, time saved per person, share of suggestions
clicked, share of clicked suggestions that end in a decline (target under 5%), negative feedback
rate, cost per question.

The targets are defaults. Q33 confirms them. Q63 and Q68 say how two of them are measured.
One open point: the loss of a region can lose up to 15 minutes of records, which conflicts with the
100% record-keeping target. Compliance must accept this in writing (R14, Q90).

## 9. Risks

R1 to R7 are from draft 1. R8 to R17 were added after research and design. R18 was added with the
front-end decision of 23 December 2026, and R19 and R20 with the decisions on access and content of
the same day. The design documents keep a separate risk register with its own numbers, see
`docs/governance.md`. An R number in this document always means the list below.

| ID | Risk | Linked question |
|---|---|---|
| R1 | Drafts can become visible to roles outside the research department, if the list of D2 gives them access (D2 with D3). Unpublished research seen there can breach information-barrier and fair-dissemination rules. | Q1, Q76, Q107 |
| R2 | A list kept by hand can lag the real restricted list (D5). During the lag, restricted content can be shown. The assistant and the publishing platform can also treat a restricted company differently. | Q20, Q21, Q77, Q78 |
| R3 | Licences for external content, third-party research and vendor data may not allow use in an assistant open to 5,000 users. | Q10, Q71 |
| R4 | The model hosting rule is not decided. The choice of model can change late. A European data zone has no paid way today to buy extra speed for the planned answer models. | Q22, Q23, Q86 |
| R5 | No budget is set. The design estimate is about $14,500 to $21,600 a month at list prices. Real usage can differ. | Q43, Q65 |
| R6 | A clean break needs a working feed for every kind of structured data. | Q12 |
| R7 | There is no log of real questions to build the test set from. | Q35, Q36 |
| R8 | Pay-per-use model capacity has no guaranteed speed. The speed targets in section 8 can fail under load. | Q41, Q63, Q64, Q87 |
| R9 | The PDF reader can misread pages with several columns, and a share of in-house reports are web pages. Either can break the coverage target. | Q7, Q75 |
| R10 | No usage logs exist. The question mix, the volume and the cost are estimates until the pilot. | Q36, Q43 |
| R11 | The automatic check that a cited passage supports a sentence has no measured accuracy yet. | Q33, Q68 |
| R12 | Index storage per passage is not measured yet. The search index can be larger and cost more than planned. | Q71 |
| R13 | Model versions retire on fixed dates, the first in late 2027. A missed date stops the service. | Q88 |
| R14 | The loss of a region can lose up to 15 minutes of conversation records. | Q42, Q90 |
| R15 | Labelling the test set is slow. It needs analysts from the first weeks. | Q35, Q69 |
| R16 | The score scale of the search ranker can shift when its model is updated. The evidence threshold then moves. | Q33 |
| R17 | Two choices cannot be undone: the retention lock, and customer-managed keys on the search index. | Q79, Q80 |
| R18 | The web front end uses Angular 19, to match the reference product. That version gets no more fixes from its maintainers, security fixes included. | Q106 |
| R19 | Sales, marketing and trading read research in the same application as analysts (D1). A wrong row in the entitlement list shows a role a report that it may not read. With the starting list of Q107 every staff role reads every published report, so the list separates no group from another until compliance narrows it. A missing or invalid list stops every answer. | Q107 |
| R20 | No economics or FICC report of the firm has been read. Four public reports of other publishers were read on 23 December 2026 ([docs/retrieval.md](docs/retrieval.md), section 1a.8). They show three hard points: forecast tables with many columns, pages with two columns, and names of data vendors and markets that match a company. The parser has read them since, and gives the forecast tables as cells. The share of these reports and the content of their publishing metadata are assumptions. | Q104 |

## 10. Open questions

How to answer: reply with the number and the letter, for example `Q1 B`. Or fill in the
`Answer` line under each question. The note at the top of this file has the details.

Each question has a tag:

- **Blocking**: answer before the design is frozen.
- **Important**: answer before the build starts.
- **Later**: answer before go-live.

If a question has no answer, the default applies.

Groups A to G (Q1 to Q61) are from draft 1. Their options are unchanged. Group H (Q62 to Q108) is
new.

### A. Users and access

**Q1 · Blocking.** Has compliance approved showing unpublished drafts and analyst notes to every signed-in role, including sales and trading?
- A. Yes, approved in writing.
- B. Not asked yet. Keep decision D2, and get approval before launch.
- C. No. Limit drafts to research roles.
- D. No. Leave drafts out of the first release.
- Default: B. Answer: ___
- Note, 23 December 2026: option B names the first form of D2, in which every signed-in user reads every draft. With access by role (D2 as it stands now), a role reads a draft only if the entitlement list allows it (Q107).
- Why it matters: this is risk R1. The design keeps one switch on the drafts collection, so C or D is a setting, not a rebuild.

**Q2 · Blocking.** Are all users in the firm's own Microsoft Entra directory?
- A. Yes, all are employees or contractors.
- B. Yes, plus guest accounts from affiliated companies.
- C. No, some users are external clients.
- D. Not known.
- Default: A. Answer: not C (product owner, 23 December 2026): clients get no account. A or B is still open.
- Why it matters: external users change network exposure, sign-on, disclosures and the quality bar.

**Q3 · Important.** Which special roles does the product need besides "user"?
- A. None.
- B. Compliance officer (restricted list, conversation review) and product administrator.
- C. B, plus a research content owner who approves the glossary, suggestion templates and standard answers.
- D. Other: ___
- Default: C. Answer: ___
- Note, 23 December 2026: the role "user" is now six roles in three groups (D1): analyst; editorial and compliance officer; sales, marketing and trading. The product administrator is the seventh role. Research management has no role of its own. The design gives its people the role analyst (assumption).
- Why it matters: each role needs screens, permissions and an owner.

**Q4 · Important.** Where do a person's role and coverage list come from, for the suggestions?
- A. Directory attributes (department, job title) plus the analyst-to-company coverage data.
- B. A feed from the human-resources system.
- C. People choose their own sectors and watch list in the application.
- D. A and C together.
- Default: D. Answer: ___
- Why it matters: suggestions that ignore the person's sector are noise. Since 23 December 2026 the role also decides access (D2), so a wrong role in the source gives a person the wrong reports. People never choose their own role, also not with option C or D.

### B. Content and data

**Q5 · Important.** How much published history should be loaded?
- A. All of it (about 40,000 reports).
- B. The last 5 years.
- C. The last 2 years.
- D. New publications only.
- Default: A. Answer: ___
- Why it matters: loading all history costs little, and older reports rank lower by date.

**Q6 · Important.** How many new reports are published each year?
- A. Fewer than 5,000.
- B. 5,000 to 15,000.
- C. 15,000 to 50,000.
- D. More than 50,000.
- Default: B. Answer: ___
- Why it matters: sets the size of the loading pipeline and the growth of the search index.

**Q7 · Blocking.** Which file formats must be read?
- A. PDF only.
- B. PDF, plus a metadata feed from the publishing system.
- C. PDF, web pages and Office files (Word, PowerPoint, Excel).
- D. C, plus audio or video.
- Default: B. Answer: ___
- Why it matters: each format needs its own parser and tests. The sample for the first release came as a PDF and an HTML page of the same report (Q104).

**Q8 · Blocking.** Where do drafts and analyst notes live today?
- A. In the research authoring system, which has an interface.
- B. In SharePoint or shared drives.
- C. In email or personal notebooks.
- D. Nowhere central. People upload them to the assistant.
- Default: D. Answer: ___
- Why it matters: decides which connector to build, and who owns the content.

**Q9 · Blocking.** Which external content is in the first release? Choose all that apply.
- A. Company filings.
- B. Earnings-call transcripts.
- C. News.
- D. Research or data from third parties.
- Default: A and B, for covered companies, last 3 years. Answer: ___
- Why it matters: decides whether the search index holds about 1 million or more than 10 million passages, and how much licence work there is.

**Q10 · Blocking.** Do the licences for external content and vendor data allow use in an AI assistant open to all 5,000 users?
- A. Yes, checked in the contracts.
- B. Not checked yet.
- C. Only for some sources.
- D. No.
- Default: B. Until checked, only public filings are loaded. Answer: ___
- Why it matters: this is risk R3.

**Q11 · Important.** Which languages must the assistant handle?
- A. English only.
- B. English plus up to three named languages.
- C. Many languages, with questions in one language answered from content in another.
- Default: A. Answer: ___
- Why it matters: affects the choice of search model and the test set.

**Q12 · Blocking.** After the one-time migration, what feeds the new data stores?
- A. Direct feeds from the systems of record (publishing system, estimates provider, security master).
- B. The existing batch jobs, pointed at the new stores.
- C. Not known.
- Default: A. Answer: ___
- Why it matters: this is risk R6. A clean break fails if any feed is missing.

**Q13 · Important.** Whose estimates must the assistant show?
- A. The firm's own analysts' estimates only.
- B. The firm's own estimates plus vendor consensus.
- C. Vendor consensus only.
- Default: B. Answer: ___
- Why it matters: vendor data carries licence limits and must be labelled.

**Q14 · Important.** How fast must a new report, rating change or target change show in answers?
- A. Within 5 minutes.
- B. Within 1 hour.
- C. The next day.
- Default: A. Answer: ___
- Why it matters: a stale rating in an answer is a trust failure.

**Q15 · Important.** How fast must a withdrawn or corrected report disappear from answers?
- A. Within 5 minutes.
- B. Within 1 hour.
- C. The same day.
- Default: A. Answer: ___
- Why it matters: decides how caches and the search index are cleared.

**Q16 · Important.** How important are questions about numbers in tables and charts inside reports?
- A. Critical. Most questions are about numbers.
- B. Tables are important. Charts are useful.
- C. Minor.
- Default: B. Answer: ___
- Why it matters: reading charts needs an extra model step for every page with a chart.

**Q17 · Later.** Must the assistant answer about past views?
- A. Yes, "as of" any past date.
- B. Latest view by default, history on request.
- C. Latest view only.
- Default: B. Answer: ___
- Why it matters: decides how superseded reports are kept and ranked.

**Q18 · Important.** When the firm's research and external content disagree, what leads the answer?
- A. The firm's view first. External content is shown separately and labelled.
- B. Equal weight, both labelled.
- C. External content only when the person asks for it.
- Default: A. Answer: ___
- Why it matters: decides ranking rules and how answers are laid out.

### C. Compliance and security

**Q19 · Blocking.** Which jurisdictions apply to the users and the research?
- A. United States.
- B. European Union and United Kingdom.
- C. Asia-Pacific.
- D. More than one of these.
- Default: D, with the strictest rule applied. Answer: ___
- Why it matters: record keeping, disclosures and AI rules differ by jurisdiction.

**Q20 · Blocking.** What should the assistant do when a question is about a restricted company?
- A. Block all content about it and say that the company is restricted.
- B. Block all content and give a neutral reply that no content is available.
- C. Show published research, but block new summaries and comparisons.
- D. Show a warning only.
- Default: A. Answer: ___
- Why it matters: some firms require B, so that the reply does not reveal the restriction.

**Q21 · Blocking.** Who updates the restricted list, and how fast must a change apply?
- A. Compliance officers. Applies within 1 minute. A second person approves each change.
- B. Compliance officers. Applies within 1 minute. No second approval.
- C. Applies within 15 minutes.
- D. Applies the next day.
- Default: A. Answer: ___
- Why it matters: this is risk R2.

**Q22 · Blocking.** Which rule applies to where the AI models may run? Not decided in the interview.
- A. Any model offered on Azure, with processing in an approved geography.
- B. Microsoft-hosted OpenAI models only, with processing in an approved geography.
- C. Any model offered on Azure, with global processing.
- D. Another rule: ___
- Default: A, with a design that can switch supplier. Answer: ___
- Why it matters: this is risk R4. It decides which models can be tested.

**Q23 · Blocking.** In which geography must the data stay?
- A. United States.
- B. European Union.
- C. United Kingdom.
- D. More than one, with data kept apart by region.
- Default: one geography, the firm's home. Answer: ___
- Why it matters: decides the Azure regions and whether a second deployment is needed.

**Q24 · Important.** What is the exact retention period, and what is kept?
- A. 7 years: questions, answers, sources shown, model and prompt versions, safety decisions.
- B. 6 years, same content.
- C. 5 years, same content.
- D. Questions and answers only.
- Default: A. Answer: ___
- Why it matters: decides storage size and what an auditor can reconstruct.

**Q25 · Important.** What happens when a person types personal data into the chat?
- A. Block the message and explain why.
- B. Allow it. Mask it in logs and analytics. Keep it in the write-once record.
- C. Allow it with no masking.
- Default: B. Answer: ___
- Why it matters: the reference product had this check switched off.

**Q26 · Important.** How does compliance review conversations?
- A. A sampled review queue inside the product.
- B. A feed to the firm's existing surveillance tool.
- C. Both.
- D. No review.
- Default: A. Answer: ___
- Why it matters: supervision rules can require review of what staff are shown.

**Q27 · Important.** Must research disclosures go with answers?
- A. Yes. Every answer links to the disclosures of each cited report and carries a standard notice.
- B. A standard notice only.
- C. None, because use is internal.
- Default: A. Answer: ___
- Why it matters: content taken from a report can still need that report's disclosures.

**Q28 · Blocking.** May the assistant give views of its own?
- A. No. It reports published views with attribution only.
- B. It may compare and summarise views across reports, but never creates a rating, target or recommendation.
- C. It may give its own opinion, labelled as AI-generated.
- Default: B. Answer: ___
- Why it matters: an AI-made recommendation can count as research that nobody approved.

**Q29 · Later.** Who holds the encryption keys?
- A. Microsoft-managed keys.
- B. Customer-managed keys for all data stores.
- C. Customer-managed keys for the records store only.
- Default: A. Answer: ___
- Why it matters: customer-managed keys add operating work and failure modes.

**Q30 · Important.** From which networks can people reach the application?
- A. The corporate network only.
- B. The internet, behind a web firewall and conditional-access rules.
- C. Both.
- Default: A. Answer: ___
- Why it matters: decides the entry point and the attack surface.

**Q31 · Important.** Does the firm's model risk process cover the assistant?
- A. Yes, with full validation before launch.
- B. Yes, with a lighter review as a tool.
- C. Not known.
- Default: C. The project prepares the evidence for A. Answer: ___
- Why it matters: validation can add months if it starts late.

**Q32 · Later.** Does the write-once record override a staff member's request to erase personal data?
- A. Yes, confirmed by legal.
- B. The person's identity is replaced by a code after a set time.
- C. Not checked.
- Default: C. Answer: ___
- Why it matters: record-keeping rules and privacy rules pull in opposite directions.

### D. Quality and success

**Q33 · Blocking.** Which launch gate applies?
- A. The targets in section 8.
- B. Lower targets: 90% where section 8 says 95%.
- C. Targets are set after a pilot gives a baseline.
- Default: A. Answer: ___
- Why it matters: the gate decides when the first release may go live.

**Q34 · Important.** What should the assistant do when the evidence is weak?
- A. Decline, and say what is missing.
- B. Answer, with a clear warning.
- C. Ask one clarifying question, then decline if evidence is still weak.
- Default: C. Answer: ___
- Why it matters: D7 puts trust first, so the assistant must not guess.

**Q35 · Blocking.** Who labels the test set?
- A. Nobody is assigned.
- B. Two or three analysts for a few hours a week, plus a compliance reviewer.
- C. A dedicated review group.
- Default: B. Answer: ___
- Why it matters: without expert labels there is no gate. This is risk R7.

**Q36 · Important.** Are real questions available to build the test set?
- A. Yes, question logs exist and can be used.
- B. Logs exist, but need approval.
- C. No. Questions are collected in interviews and in the pilot.
- Default: C. Answer: ___
- Why it matters: a test set of invented questions tests the wrong thing.

**Q37 · Important.** Where may numbers in answers come from?
- A. Structured data only.
- B. Structured data first. Report text and tables are allowed with a citation.
- C. B, plus values read from charts.
- Default: B. Answer: ___
- Why it matters: values read from charts are the least reliable.

**Q38 · Later.** How detailed are citations?
- A. The passage is highlighted on the page.
- B. A link to the page.
- C. A link to the document.
- Default: A. Answer: ___
- Why it matters: people trust what they can check in seconds.

**Q39 · Later.** What feedback can people give?
- A. Thumbs up or down, with a reason.
- B. A, plus "report an error", sent to the content owner.
- C. None.
- Default: B. Answer: ___
- Why it matters: the reference product collected no feedback.

### E. Service levels and cost

**Q40 · Important.** Which availability target applies?
- A. 99.9% at all hours.
- B. 99.9% during market hours of every region, best effort otherwise.
- C. 99.5%.
- D. 99.95%.
- Default: A. Answer: ___
- Why it matters: higher targets need more copies of each service.

**Q41 · Important.** Which speed target applies, 95% of the time?
- A. First words in 2 seconds, standard answer in 10 seconds, multi-step answer in 30 seconds.
- B. Faster: 1, 5 and 15 seconds.
- C. Slower: 5, 20 and 60 seconds.
- Default: A. Answer: ___
- Why it matters: speed targets limit how many checks can run before the answer shows.

**Q42 · Important.** Which disaster-recovery target applies?
- A. A second region. Service back within 4 hours. At most 15 minutes of data lost.
- B. Service back within 1 hour. At most 5 minutes of data lost.
- C. Service back within 24 hours.
- D. No second region.
- Default: A. Answer: ___
- Why it matters: decides what runs in a second region, and the cost of it.

**Q43 · Blocking.** What is the monthly Azure run-cost envelope at 5,000 users? Not answered in the interview.
- A. Under $25,000.
- B. $25,000 to $75,000.
- C. $75,000 to $200,000.
- D. Not constrained yet. Design for quality and report cost per question.
- Default: D. Answer: ___
- Why it matters: this is risk R5. It decides which model answers and how much checking each answer gets.

**Q44 · Later.** When is the load highest?
- A. At market open and in earnings season.
- B. Flat through the day and year.
- C. Not known.
- Default: A. Answer: ___
- Why it matters: capacity is sized for the peak, not the average.

**Q45 · Later.** How much growth should the design allow for in 3 years?
- A. Twice the users, three times the content.
- B. Five times both.
- C. No growth.
- Default: A. Answer: ___
- Why it matters: decides how much headroom to buy now.

### F. Delivery and technology

**Q46 · Important.** What is the delivery expectation?
- A. Pilot in about 3 months, then a phased rollout.
- B. Pilot in 6 to 8 weeks with a narrow scope.
- C. One release in 6 months or more.
- D. No fixed date. The launch gate decides.
- Default: A. Answer: ___
- Why it matters: decides what is cut from the first release.

**Q47 · Important.** Who is in the pilot?
- A. About 50 analysts in one sector.
- B. About 200 people in mixed roles.
- C. All users at once.
- Default: B. Answer: ___
- Why it matters: the pilot supplies the real questions for the test set.

**Q48 · Important.** Which Azure compute standard applies?
- A. Azure Container Apps.
- B. Azure Kubernetes Service, run by a platform team.
- C. Azure App Service.
- D. No standard.
- Default: A. Answer: ___
- Why it matters: the design has one application service and one background worker either way.

**Q49 · Important.** Which programming language does the team prefer?
- A. Python.
- B. .NET.
- C. TypeScript.
- D. No preference.
- Default: A. Answer: ___
- Why it matters: decides libraries, hiring and code reuse.

**Q50 · Later.** Which tools define and ship the infrastructure?
- A. Bicep and GitHub Actions.
- B. Terraform and GitHub Actions.
- C. Terraform and Azure DevOps.
- D. Another standard: ___
- Default: A. Answer: ___
- Why it matters: all infrastructure is defined as code from day one.

**Q51 · Important.** Which shared services already exist and must be reused? Choose all that apply.
- A. An enterprise API gateway.
- B. Central logging and security monitoring.
- C. A data catalogue.
- D. None.
- Default: D. Answer: ___
- Why it matters: reuse saves build work but adds dependencies on other teams.

**Q52 · Later.** How large is the build team?
- A. Up to 5 engineers.
- B. 6 to 12 engineers.
- C. More than 12 engineers.
- Default: A. Answer: ___
- Why it matters: a small team can run few services well.

**Q53 · Important.** When may the old data stores and services be switched off?
- A. At cut-over.
- B. After 3 months in read-only mode.
- C. B, and an archive copy is kept for the retention period.
- Default: B. Answer: ___
- Why it matters: decides the rollback plan.

**Q54 · Later.** Are conversations from the reference product migrated?
- A. No.
- B. Yes.
- Default: A. Answer: ___
- Why it matters: the reference product deleted idle conversations, so little exists.

### G. Assistant behaviour

**Q55 · Important.** What does the assistant remember?
- A. The current session only.
- B. Saved conversations that the person can reopen.
- C. B, plus the person's preferences.
- Default: B. Answer: ___
- Why it matters: D6 keeps a record in any case. This question is about what the person sees.

**Q56 · Important.** Is multi-step analysis in the first release? Example: compare three companies over four quarters.
- A. Yes, with limits on steps and time.
- B. In a later release.
- C. No.
- Default: A. Answer: ___
- Why it matters: multi-step answers cost several times more and take longer.

**Q57 · Later.** Which outputs are needed? Choose all that apply.
- A. Answers with citations.
- B. Report summaries.
- C. Comparison tables.
- D. Export to Excel or Word.
- Default: A, B and C. Answer: ___
- Why it matters: each output type needs its own quality checks.

**Q58 · Important.** May people upload their own files to ask about?
- A. No.
- B. Yes. Files stay private to the person and are removed after the session.
- C. Yes. Files are saved and shared.
- Default: B if Q8 is D, otherwise A. Answer: ___
- Why it matters: uploaded files skip the normal publishing checks.

**Q59 · Later.** Where do suggestions appear?
- A. Three after each answer.
- B. A, plus starter questions on the home screen.
- C. B, plus type-ahead for company names and tickers.
- Default: C. Answer: ___
- Why it matters: decides the screens and the data each one needs.

**Q60 · Later.** Who owns the suggestion templates?
- A. Research management.
- B. The product team, with review by research.
- C. Nobody. Suggestions are written by the model only.
- Default: B. Answer: ___
- Why it matters: templates need an owner to stay useful.

**Q61 · Later.** What is the product name?
- A. Analyst Insights AI.
- B. Another name that contains "Analyst" and "AI".
- C. Decide after a trademark check.
- Default: C, with A as the working name. Answer: ___
- Why it matters: no name has been checked for trademarks.

### H. Added after research and design

These questions come from the research notes and from the architecture design. Where one refines an
earlier question, it says so. The earlier question keeps its number and its answer.

#### Answers and quality

**Q62 · Blocking.** When may a person see the words of an answer?
- A. Sentence by sentence. Each sentence shows only after it has passed its checks.
- B. All at once. The whole answer is held until every check has passed.
- C. While the model writes. Words that fail a check are corrected or removed afterwards.
- Default: A. Answer: ___
- Why it matters: C shows unchecked text, which breaks D7. B is safe, but the person waits about 7 seconds with nothing to read.

**Q63 · Blocking.** What counts as "first words within 2 seconds" in the launch gate?
- A. A source line written by code: what was searched and which documents were found.
- B. The first checked sentence of the answer.
- C. The first words from the model, before any check.
- Default: A. Answer: ___
- Why it matters: by the design budget the first checked sentence arrives after about 2.6 seconds, so B fails the gate. C breaks D7.

**Q64 · Important.** The strongest answer model reasons before it writes. By the design budget it needs about 10.4 seconds for a standard answer and misses the 10-second target. What gives?
- A. Use a strong model with reasoning switched off.
- B. Keep reasoning. Relax the target to 15 seconds.
- C. Keep reasoning. Buy reserved capacity for speed.
- D. Keep reasoning. Pay a higher price per use for priority processing, where the data zone offers it.
- Default: A. Answer: ___
- Why it matters: A meets the speed budget at no extra cost. B changes the launch gate. C and D add a large monthly cost. Priority processing alone doubles the price per use.

**Q65 · Important.** Which model configuration answers at launch?
- A. Lower-cost: a mid-tier answer model that reads 10 passages. About $14,500 a month in total.
- B. Higher-quality: a top-tier answer model that reads 20 passages. About $21,600 a month in total.
- C. Higher-quality for multi-step answers and custom summaries only.
- D. The test set decides. Higher-quality is used only if it gains 2 points or more on a headline measure.
- Default: D. Answer: ___
- Why it matters: the higher-quality configuration costs about $7,100 a month more, so it must earn its place. The answer also narrows Q43.

**Q66 · Later.** What happens to a sentence that fails a check?
- A. Drop it and show a notice. Stop the answer after two dropped sentences.
- B. Decline the whole answer at the first failed sentence.
- C. Ask the model to repair the sentence once. Drop it if it fails again.
- Default: A. Answer: ___
- Why it matters: A keeps the supported part of the answer. C adds delay and gives a wrong sentence a second chance to pass.

**Q67 · Later.** What happens when a term is not in the glossary?
- A. Search the research and cite it. If nothing is found, decline and send the term to the content owner.
- B. Decline at once.
- C. Answer from the model's general knowledge, labelled as unsourced.
- Default: A. Answer: ___
- Why it matters: C is friendlier for simple definitions, but it conflicts with D11.

**Q68 · Important.** Which statistic must meet the launch-gate targets?
- A. The lower confidence bound (one-sided, 95%).
- B. The observed rate on the test set.
- C. The observed rate at launch, and the lower bound within 3 months.
- Default: A. Answer: ___
- Why it matters: on 350 answerable test questions, A needs 340 good answers to show 95%. B needs 333, and the true rate can then be under 95%.

**Q69 · Important.** How large is the expert-labelled test set at launch?
- A. About 150 questions.
- B. About 500 questions, half of them labelled by two people.
- C. 1,000 questions or more.
- D. No fixed set. Rely on feedback after launch.
- Default: B. Answer: ___
- Why it matters: with 150 questions the measured accuracy is uncertain by about 8 points either way. That is too coarse to compare design options. Generated test packs for numbers, the restricted list and attacks come on top and need little expert time. Q35 names the people who label. For the first release the owner has supplied an acceptance set of about 325 cases (section 4a). It comes on top.

**Q70 · Later.** Must the first release answer broad theme questions across the whole library? Example: what analysts are saying about a sector.
- A. No. Questions at company and report level only.
- B. Yes, limited to a filtered set of reports, such as one sector in one quarter.
- C. Yes, with a dedicated theme index across all reports.
- Default: A. Answer: ___
- Why it matters: a theme index costs far more to build and keep current than ordinary search. The design adds one only when theme questions pass about 5% of logged questions.

#### Content

**Q71 · Later.** The catalogue also holds about 130,000 reports from third-party partners. When are they loaded?
- A. After the licence check and after the full rollout.
- B. At launch, for each partner whose licence is cleared.
- C. Never.
- Default: A. Answer: ___
- Why it matters: they add about 3.9 million passages to the search index. The one-time load costs about $15,300 and runs for about 108 hours. This is option D of Q9, asked on its own because of its size.

**Q72 · Important.** Which documents count for a question about the current view on a company?
- A. Documents from the last 12 months. If nothing is found, one wider search runs and the answer is labelled as older.
- B. Only the latest report on each company.
- C. No time window. Every answer shows the dates.
- D. A window per report type, set by research management.
- Default: A. Answer: ___
- Why it matters: with C an old view can pass as the current one. B is a business rule that nobody has confirmed.

**Q73 · Important.** When a newer report gives a different view from an older report on the same company, what does the assistant show by default?
- A. Only the latest view.
- B. The latest view, plus a note that older views exist.
- C. All views, newest first, each with its date.
- D. The person chooses each time.
- Default: B. Answer: ___
- Why it matters: stale evidence mixed with current evidence lowers answer accuracy, so the default must be explicit. Q17 covers history on request.

**Q74 · Later.** Are the legal disclosure sections of reports searchable?
- A. No. They are left out of search. Answers still link to the disclosures of each cited report.
- B. Left out by default. Included only when the person asks about disclosures.
- C. Yes, like any other text.
- Default: A. Answer: ___
- Why it matters: long, repeated legal text crowds useful passages out of the results. The design stores the sections, so B is a setting, not a rebuild.

**Q75 · Important.** How is the service that reads PDF reports chosen?
- A. Azure AI Content Understanding, with no test.
- B. Azure AI Document Intelligence layout, with no test.
- C. Test both on about 40 of our own reports in the first weeks, then decide.
- Default: C. Answer: ___
- Why it matters: a wrong reading order or a lost table causes wrong answers that no later step can repair. A costs half as much per page as B and also describes charts, but no accuracy figure is published for it. The test needs sample reports from the content owner.

#### Compliance and records

**Q76 · Blocking.** What happens with drafts and analyst notes at the pilot, if compliance approval of D2 is still open?
- A. They stay switched off. Authors start to upload them at rollout, after approval.
- B. Authors upload from the pilot on. Only named research roles can see them.
- C. Authors upload from the pilot on. Every signed-in user can see them, as the first form of D2 said.
- D. The pilot waits for the approval.
- Default: A. Answer: ___
- Why it matters: this is risk R1. Each content collection has its own switch and starts off, so opening drafts later is a setting, not a rebuild.

**Q77 · Blocking.** The publishing platform already holds restriction periods for companies. Should the assistant use them next to the list that compliance keeps by hand?
- A. No. The manual list is the only source (D5).
- B. The manual list is the only control. A daily report shows compliance where the two sources differ.
- C. Both apply. A company is restricted if either source says so.
- D. The platform's periods replace the manual list.
- Default: B. Answer: ___
- Why it matters: this is risk R2. C closes the gap when the manual list lags, but it needs a tested feed and an owner for that feed.

**Q78 · Blocking.** During a restriction period the publishing platform hides the rating, price target and estimates of a company. Should the assistant match that, or block everything?
- A. Block all content about the company, as answered in Q20.
- B. Match the platform. Published text stays available. Rating, price target and estimates are hidden, with a notice.
- C. B for quiet periods. A for entries on the restricted list.
- Default: A. Answer: ___
- Why it matters: different behaviour in two channels confuses people and can breach information-barrier rules. A is the stricter choice, so the assistant is never the weaker channel.

**Q79 · Blocking.** When is the retention period locked on the write-once store?
- A. From the first day of the pilot, at 7 years.
- B. Unlocked during the pilot. Locked before the full rollout.
- C. From the first day of the pilot, at 5 years.
- Default: B. Answer: ___
- Why it matters: a locked period can never be shortened. Legal must confirm the period in Q24 before the lock.

**Q80 · Blocking.** Must the search index be encrypted with keys that the firm controls?
- A. No. Microsoft-managed keys are accepted.
- B. Yes. Firm policy requires customer-managed keys.
- C. Not known. Security confirms before the first index is built.
- Default: A, unless firm policy requires B. Answer: ___
- Why it matters: on the search service this choice is made when the first index is created. It cannot be added or undone later, and a lost key makes the index unusable. Q29 asks the same for the other stores and can wait longer.

**Q81 · Important.** How much human review of answers is required?
- A. No approval before an answer is shown. A risk-based sample is reviewed afterwards.
- B. A, plus a person approves any answer before it is sent to a client.
- C. A person approves every answer before it is shown.
- Default: A. Answer: ___
- Why it matters: the level of review sets the staffing cost and the evidence of supervision that the firm can show a regulator. In the design a second model re-checks about 2% of answers a day, and people review 10% of answers that cite drafts. Q26 covers the review tool.

**Q82 · Important.** What rule applies when an answer is copied or exported out of the assistant?
- A. No export. Answers are read in the assistant only.
- B. Copy and export are allowed. The AI label, the sources and the disclosure links travel with the text, and each export is recorded.
- C. B, plus sending to clients from the assistant after a person approves.
- Default: B. Answer: ___
- Why it matters: once an answer leaves the tool it is a distributed communication. It needs its label, its disclosures and a record. Q57 decides which export formats exist.

**Q83 · Important.** How are people told that their conversations are recorded and may be reviewed?
- A. A notice at first use and in the acceptable-use policy.
- B. A, plus each person confirms the notice once. The confirmation is recorded.
- C. B, plus consultation with employee representatives where local law requires it.
- D. Not checked with legal yet.
- Default: B. Legal confirms whether C applies. Answer: ___
- Why it matters: D6 records every conversation, and Q26 lets compliance review them. Some jurisdictions require notice, consent or consultation before staff are monitored.

#### Suggestions

**Q84 · Important.** May the system keep anonymous click counts to tune the suggestions?
- A. No counts at all.
- B. Yes. Totals per role, suggestion kind and template only, and only for groups of 20 people or more. No profile per person.
- C. Yes, and popular questions from colleagues are shown as suggestions.
- Default: B. Answer: ___
- Why it matters: D9 forbids tracking of individual clicks. With no counts at all, nobody can tell which templates help. C can reveal one team's work to another across an information barrier. B needs a sign-off from compliance.

#### Platform and operations

**Q85 · Important.** May preview features of the cloud platform be used?
- A. No. Only generally available features, everywhere.
- B. Only in tests and evaluation. Never on the path that answers users.
- C. Yes, on the live path if they add clear value.
- Default: B. Answer: ___
- Why it matters: preview features have no service-level agreement and can change or end at short notice. Some useful ones are still preview, such as query rewriting and multi-step retrieval with a stored access filter.

**Q86 · Important.** May a second AI model supplier process the firm's data, as a fallback or as a challenger?
- A. No. Only models operated by Microsoft.
- B. Yes, but only models that run fully inside Azure, in the approved data zone.
- C. Yes, with any hosting option.
- Default: B. Answer: ___
- Why it matters: a second supplier is its own data processor with its own contract terms. Today the main alternative offers in-zone processing in the United States only. Q22 sets the main rule. This question decides whether a fallback exists.

**Q87 · Important.** How is capacity for the answer model paid for at launch?
- A. Pay per use only.
- B. Pay per use now. Reserved capacity is added only if the weekly speed test fails twice and the cheaper fixes are used up.
- C. Reserved capacity from day one, with pay-per-use overflow.
- Default: B. Answer: ___
- Why it matters: reserved capacity buys predictable speed, not lower cost. Sized for the busiest hour it costs more than $50,000 a month and would be about 19% used. It pays for itself only near full use.

**Q88 · Important.** What happens when the platform retires a model version?
- A. Versions stay fixed. A replacement goes live only after it passes the launch gate. Work starts 120 days ahead.
- B. Versions stay fixed until the retirement date, then move automatically.
- C. Always move to the newest version automatically.
- Default: A. Answer: ___
- Why it matters: with B or C a model that nobody tested can answer users. With A a missed date stops the service, so the date needs an owner. Model versions now live 12 to 18 months. The first planned retirement is in late 2027. This is risk R13.

**Q89 · Later.** Is a central gateway needed in front of the AI models now?
- A. No. One application uses the models. Add a gateway later.
- B. Yes. Several teams or applications will share the same model capacity.
- C. Yes. Automatic failover between model deployments is needed from the start.
- Default: A. Answer: ___
- Why it matters: a gateway is one more part to run and pay for. It earns its place when capacity is shared. Q51 asks whether an enterprise gateway already exists.

**Q90 · Important.** How is the service protected against the loss of a whole Azure region?
- A. No second region. One region with three zones.
- B. A warm standby in a second region, switched on by people. Up to 15 minutes of records can be lost, and compliance accepts this in writing.
- C. A live copy in a second region with automatic failover.
- D. B, but no answer is shown until its record is safe in both regions.
- Default: B. Answer: ___
- Why it matters: the search service does not copy itself across regions. Each step up roughly doubles its run cost and adds operating work. Q42 sets the recovery targets. This question sets the method and the accepted loss of records, which is risk R14.

**Q91 · Important.** Which accessibility standard must the web application meet?
- A. Web Content Accessibility Guidelines (WCAG) 2.2, level AA.
- B. WCAG 2.1, level AA.
- C. The firm's own standard: ___
- D. No formal standard.
- Default: A. Answer: ___
- Why it matters: the standard shapes the screens, including how streamed answers and citations work with a screen reader. It is cheaper to build in than to add later.

**Q92 · Later.** Which devices must the web application support?
- A. Desktop browsers on firm-managed computers only.
- B. A, plus tablets.
- C. B, plus phones.
- Default: A. Answer: ___
- Why it matters: each device class adds design and test work. Phones also raise the question of access from outside the corporate network, see Q30.

**Q93 · Important.** Which support and on-call model applies?
- A. Business hours only. Outside them the assistant declines by itself when a control fails.
- B. An engineer is on call at all hours for control failures: restricted list, records and policy. Other problems wait for business hours.
- C. Full support at all hours in every region.
- Default: B. Answer: ___
- Why it matters: the default of Q40 is 99.9% at all hours, and the default team has up to 5 engineers (Q52). A failed restricted-list test pages a person and switches the assistant to decline mode.

**Q94 · Later.** What training do people get before first use?
- A. None. Tips inside the application only.
- B. A short required module: what the assistant can and cannot do, how to check a citation, how to report an error.
- C. B, plus live sessions per role.
- Default: B. Answer: ___
- Why it matters: people who trust answers too much stop checking citations. A short module also gives the firm proof that every user was told the limits.

**Q95 · Later.** Which security test is required before go-live?
- A. An internal security review only.
- B. An independent penetration test before the full rollout, with prompt-injection attacks in scope. Repeated every year.
- C. B, and also before the pilot.
- Default: B. Answer: ___
- Why it matters: the assistant reads external documents and holds unpublished research. A test must be booked weeks ahead, and its findings can delay the rollout.

**Q96 · Important.** Do the contracts with the cloud and model suppliers cover the terms the firm needs?
- A. Yes. Legal has confirmed: no training on firm data, audit rights, data location and an exit plan.
- B. Not checked yet.
- C. Some terms are missing.
- Default: B. Answer: ___
- Why it matters: the firm's supplier register needs these terms, and outsourcing rules for financial firms can require them. A missing term found late can block the launch.

#### Narrow first release

**Q97 · Blocking.** How do people sign in for the narrow first release (section 4a)?
- A. The firm's single sign-on, switched on in the hosting platform. No roles and no groups.
- B. A user name and a password that the application keeps.
- C. No sign-in. Access from the firm's network only.
- Default: A. Answer: B (product owner, 22 December 2026). The safeguards are in [docs/architecture.md](docs/architecture.md), section 1a.4. One point stays open for compliance: the same passwords guard the admin screen, where the restricted list is changed ([docs/governance.md](docs/governance.md), section 1a.2).
- Why it matters: the records (D6) must name the person who asked. Limits per person and ownership of a conversation need an identity. Option A is a platform setting and needs no sign-in code. Option B is more work and is weaker: passwords must be stored, reset and removed by hand when a person leaves. Option C fits only a demonstration on public documents.

**Q98 · Blocking.** Who are the buy-side analysts in the narrow first release?
- A. Staff of the same firm, on the same sign-on as the sell-side analysts.
- B. Staff of a separate unit behind an information barrier.
- C. People outside the firm, such as clients.
- Default: A. Answer: same firm, so not C (product owner, 22 December 2026). Whether an information barrier separates the two groups (A or B) is still open. Recommendation: build as for option B. Each account and each record stores the side, buy or sell. No filter uses it yet. Compliance confirms A or B in writing before the pilot. It does not change the plan for the first release.
- Why it matters: with published reports only, option A needs no separation. Option B needs separate access from the day drafts or unpublished notes are added. Option C is a client-facing product: it needs client entitlements and an external sign-in, and the plan in section 4a does not cover it.

**Q99 · Important.** Which targets apply to the benefits in section 4a?
- A. Time: at least 30% less time on a fixed task set. Satisfaction: at least 4 of 5 in the pilot survey. Finding: the right report in the first five results for at least 90% of report-finding test questions.
- B. Measure all three in the pilot, then set the targets.
- C. Other targets: ___
- Default: B. Answer: ___
- Why it matters: accurate citations already have a launch-gate target. The other three benefits have none, so the pilot could end with no agreed way to say whether it worked.

**Q100 · Important.** After the first load, does the content of the narrow first release change?
- A. No. Reports, ratings and price targets stay as first loaded. Every rating is shown with its date.
- B. Yes. Each newly published in-house report loads, and each rating change loads.
- C. Rating and price target changes load. New reports do not.
- Default: C. Answer: ___
- Why it matters: a "current rating" must be current, or the analyst is misled. Option C keeps it current at almost no cost, because structured data needs no model call. Option B adds up to about $140 a month and needs the publication feed in phase 1. With options A and C the starter questions have no new report events to show.

**Q101 · Blocking.** In the acceptance test, where do the current rating and price target of a company come from?
- A. From the PDFs only: the first-page box of the newest report on the company in the corpus.
- B. From a coverage list loaded as structured data. The first-page boxes give the history and are compared with the list.
- C. Other: ___
- Default: B. Answer: A (29 December 2026). Ratings, prices and price targets come from the PDFs only. No coverage list is loaded in the live application.
- Why it matters: about 300 acceptance cases ask for a current rating and price target. With option A a case passes only if the corpus holds a report as new as the date on which the expected answers were captured, for every covered company. With option B the test needs one more input file, and the answers are current. The cases on the sample report are answered from the PDF with both options.

**Q102 · Blocking.** Which price is used for "upside to target"?
- A. The price printed in the newest report, with its date.
- B. The price in the coverage list, with its date.
- C. The assistant gives no upside.
- Default: B if Q101 has answer B, else A. Answer: A, as Q101 has answer A (29 December 2026).
- Why it matters: the expected answers use the prices of the capture date. No PDF holds them. With option A the upside differs from the expected answer for every company whose newest report is older than that date, so those expected values must be recalculated.

**Q103 · Important.** May an answer name a company as restricted?
- A. Yes, with the ticker and the word "restricted" only: in a decline, and as "not counted" in a count on an analyst's list.
- B. In a decline only. A count leaves restricted companies out and does not name them.
- C. No. The assistant says only that it cannot answer.
- Default: A. Compliance confirms. Answer: ___
- Why it matters: the acceptance set expects option A. Before it, the design was option B: a question on a restricted company is declined with the reason "Restricted", and nothing is shown about a restricted company that the user did not name. With option B the count cases that list restricted companies must change. With option C the restricted cases must change as well.

**Q104 · Important.** What arrives for each report besides the PDF?
- A. The HTML page of the report, and a publishing metadata record: report number, publication time, report type, research area, sector, ticker and lead analyst.
- B. The HTML page only.
- C. Nothing. The PDF arrives alone.
- Default: A. Answer: ___
- Why it matters: in the sample, the HTML page holds the analysis text, the rating, the price and the price target. It holds no title, author, date, report type or disclosure page, and no other metadata. The PDF prints the date and no time. The publication time decides which of two reports of one day is newer, and one acceptance case expects it. With option B or C the loader reads the type, sector and ticker from the first page of the PDF, and the time is unknown. The research area decides who may read the report (D2). With option B or C every economics and FICC report stays hidden until a person adds its area, because nothing on the page gives it for certain.

**Q105 · Important.** For a sell-side analyst, what are "my names"?
- A. The analyst's companies in the coverage list.
- B. The companies where the analyst is the lead author of the newest report.
- C. A list that the analyst keeps in the application.
- Default: A if Q101 has answer B, else B. Answer: ___
- Why it matters: about 40 acceptance cases ask about "my names". The test asks each from a test account that is linked to one analyst. A buy-side analyst keeps the list in the application, as this release already has it. So does a user of any other role.

**Q106 · Important.** Which front-end stack does the web application use?
- A. A supported framework that the build team chooses.
- B. The front-end stack of the reference product: Angular 19.2 with NgModules, hash routing and the same UI libraries.
- C. The same framework in a supported version: Angular 21 or 22.
- Default: A. Answer: B (product owner, 23 December 2026). The details are in [docs/architecture.md](docs/architecture.md), section 4.3a, and in the decision record, section 11c. One point stays open: the date of the move to a supported Angular version (R18).
- Why it matters: with option B one team maintains both front ends with the same skills and libraries. Angular 19 gets no more fixes from its maintainers, security fixes included, so option B needs a dependency scan on every release and a planned upgrade. Option C has those fixes, and differs from the version of the reference product.

**Q107 · Important.** Which research areas and report types may each role read?
- A. Every role reads every research area and every report type.
- B. A table with one line for each role: analyst, editorial, compliance officer, sales, marketing, trading, administrator. Each line names research areas (equity, economics, FICC) and, where needed, report types: ___
- C. Analysts, editorial and compliance read everything. The other roles read: ___
- Default: none is safe, so no access is given. A role that is not in the list reads nothing, and with no list the assistant answers no question. Answer: B (product owner, 23 December 2026). The starting list: analyst, editorial, compliance officer, sales, marketing and trading read every research area and every report type. Administrator has no line and reads nothing. Compliance confirms the list before the pilot. The first release loads published reports only, so the list gives no role a draft.
- Why it matters: the list decides what sales, marketing and trading see (R19). The build needs no answer, because the list is data and not code. The acceptance test and the pilot need one: the test accounts are analysts and must be able to read equity research. The design assumes that compliance approves the list.

**Q108 · Important.** Do the planning figures of the narrow first release still hold with the added staff groups and research areas?
- A. Yes. About 200 people and about 5,000 reports are the totals over all groups and all research areas.
- B. No. People: ___. Reports: ___, of which economics ___ and FICC ___.
- Default: A. Answer: A (product owner, 23 December 2026). The load, the capacity and the run cost of section 4a stay. The plan has about one more week for the added work.
- Why it matters: the load, the capacity, the run cost and the plan of section 4a rest on these two figures. With option B they must be calculated again. With both options the team needs sample reports of the firm on economics and on FICC in phase 0, to test the loader on their layout (R20). Four public reports of other publishers were read for the design on 23 December 2026.

## 10a. Where the design differs from a default

The design documents were written before these questions were answered. In eleven places the design assumes something other than the default above. Your answer decides which one stands.

| Question | Default in this file | What the design assumes today |
|---|---|---|
| Q7 | PDF, plus a metadata feed | Also reads in-house reports that are published as web pages |
| Q14 | New reports, ratings and targets show within 5 minutes | A time target for reports only; none set for ratings, targets or estimates |
| Q21 | A second person approves each restricted-list change | Adding a company needs one officer; removing one needs two |
| Q25 | Allow personal data and mask it in logs | Block a question that holds a government identifier or a bank or card number |
| Q34 | Ask one clarifying question, then decline | Ask only when the question itself is unclear; weak evidence gets one wider search, then a decline |
| Q38 | The passage is highlighted on the page | A link to the page range. The report view can also highlight the passage ([docs/architecture.md](docs/architecture.md), section 4.3a) |
| Q39 | Thumbs, a reason, and "report an error" | Thumbs and a reason |
| Q45 | Twice the users, three times the content in 3 years | No growth target set |
| Q54 | Old conversations are not migrated | Old conversations are exported once to write-once storage |
| Q60 | The product team owns suggestion templates | Research management owns them |
| Q95 | Independent penetration test, repeated every year | A test before launch; no repeat frequency set |

## 11. Related documents

- [docs/architecture.md](docs/architecture.md): the target architecture, with components, data stores, flows, capacity and cost.
- [docs/azure-stack.md](docs/azure-stack.md): each Azure service with its tier and size, the monthly cost and the ways to lower it.
- [docs/deployment.md](docs/deployment.md): how to create and update the proof of concept on Azure.
- [docs/retrieval.md](docs/retrieval.md): how documents are split, embedded and searched, and which method answers each question type.
- [docs/suggestions.md](docs/suggestions.md): how follow-up suggestions are made, filtered and measured.
- [docs/adr/0001-target-architecture.md](docs/adr/0001-target-architecture.md): the architecture decision record, with the options compared and the reasons.
- [docs/nfr.md](docs/nfr.md): the non-functional requirements, with targets and how each is measured.
- [docs/quality.md](docs/quality.md): the output quality checks, the test set and the release gate.
- [docs/governance.md](docs/governance.md): roles, decision rights, change control and the risk register.
- [docs/maintenance.md](docs/maintenance.md): routine tasks, runbooks, model retirements and index rebuilds.
- [docs/contracts.md](docs/contracts.md): the build contract of the first release. Its 16 specifications are in `docs/specs/`. Access by role is [specification 13](docs/specs/13-users-and-entitlements.md), and economics and FICC are [specification 14](docs/specs/14-economics-and-ficc.md).
