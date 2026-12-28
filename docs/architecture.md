# Analyst Insights AI: target architecture

Date: 2026-12-20. Updated 2026-12-22 and 2026-12-23 (web front end, section 4.3a; access by role and research areas, section 8.2a). Status: target architecture for the full product. The narrow first release builds part of it: see section 1a.

This document describes the target system on Azure: its parts, its data, its controls, its cost and its delivery plan. The product intent is in [../intent.md](../intent.md). Section 12 lists the sibling documents.

Conventions:

- Prices are list prices in US dollars on 2026-12-20.
- "Assumption" marks a value chosen without a source. "Starting value" marks a value that tuning will change.
- D1 to D11 are the product decisions in [../intent.md](../intent.md).
- The existing assistant is called "the reference product". It is a reference only. Every store in this design is new.

Terms:

| Term | Meaning |
|---|---|
| Document | One loaded item: a report, draft, note, filing or transcript |
| Passage | One unit of a document in the search index |
| Collection | A group of documents with one access switch |
| Writer | The model that writes answers |
| Router | The small model call that classifies a question |
| Decline | A reply that says the assistant cannot answer |
| GA | Generally available. Not preview |
| RAG | Retrieval-augmented generation: search first, then answer from what was found |

## 1. Summary

Analyst Insights AI answers research questions for about 5,000 signed-in staff. It searches the firm's content first and answers only from what it finds. It runs on Azure inside one approved data zone.

1. **Retrieval.** The main path is advanced RAG: hybrid search, a ranker and hard filters over passages that follow document structure. Ratings, price targets and estimates come from typed database lookups. A summary of one document comes from a stored summary or from the whole document in the prompt. Comparisons use a typed plan that code validates.
2. **Trust.** The writer returns claims, each tied to a passage or a fact. Code inserts every structured number and checks each sentence before the user sees it. An evidence gate declines when search finds too little.
3. **Compliance.** Six enforcement points apply the restricted list from a policy snapshot at most 60 seconds old. One switch per collection opens it, and an entitlement list says which reports each role may read (section 8.2a). Every released block goes to a ledger first. One write-once record per turn is kept for 7 years.
4. **Small platform.** One container image runs as three container apps, with one database, one search service plus a standby, and pay-as-you-go models. The live path uses GA features only.
5. **Cost.** At 1.0 million questions a month the lower-cost configuration costs about $14,500 a month and the higher-quality configuration about $21,600 (section 9).

## 1a. Narrow first release

The product owner narrowed the first release on 21 and 22 December 2026 ([../intent.md](../intent.md), section 4a). On 23 December 2026 the owner added two staff groups, access by role, and reports on economics and FICC (fixed income, currencies and commodities). Sections 1 to 12 stay the target for the full product. This section says which parts are built first and what differs. Where this section is silent, the full design applies.

### 1a.1 Scope

| Item | Full product | Narrow first release |
|---|---|---|
| Users | About 5,000 staff in three groups: research analysts; editorial and compliance; sales, marketing and trading. No clients | The same three groups. About 200 people in total (question Q108, answered). Analysts are on the buy side or on the sell side of the same firm. Product administrators as before |
| Access | A switch for each collection, and the entitlement list by role (section 8.2a) | The same list. `published` and `facts` are open; the list decides who reads which report |
| Content | Six collections | `published`: about 5,000 in-house published reports on equity, economics and FICC, about 4 GB. Each report arrives as a PDF and as an HTML page of the same report; the PDF is indexed (section 1a.3). `facts`: coverage, ratings and price targets. The other four collections stay off and are not loaded |
| Sign-in | Single sign-on | Accounts kept by the application (owner decision, Q97 option B). See section 1a.4 |
| Questions | 1.0 million a month | 40,000 a month: 200 people × 10 a day × 20 days. The 10 a day comes from 50,000 ÷ 5,000 |
| Paths | A to H | A, B, C1, C2, D, E, F and H, and path G since 26 December 2026. Path I is new |
| Search | Three indexes; a primary and a standby service | One index, `published`. One service. No standby |
| Migration | Clean break (D8) | None. The reference product keeps running for everyone else (assumption) |
| Plan | 24 weeks, up to 5 engineers | About 16 weeks, 4 to 5 engineers (section 1a.6) |
| Test | Six test packs and the launch gate | The same. The owner's acceptance set runs first ([quality.md](quality.md), section 1a.5) |

Unchanged: the restricted list and its six enforcement points, the ledger, the write-once record per turn for 7 years, the evidence gate, sentence release, the kill switches and the design principles of section 2. The ten sentence checks stay, with two additions: check 1 also checks quoted words, and check 6 allows one status line ([quality.md](quality.md), section 1a.5).

Where a section 1a of this or another design document says "the analyst", every user is meant. Only the side and the link to an analyst's companies belong to analysts alone.

### 1a.2 The six capabilities

| # | Capability | Path | Note |
|---|---|---|---|
| 1 | Report summaries, short and longer | D, E | Short: the stored summary. Longer: a custom summary from the whole report |
| 2 | Questions on one report | I | New. See below |
| 3 | Questions across reports | A, B | One index, so one search per question, not three |
| 4 | Coverage and ratings lookup | F | For a role with access to `equity` only. Current rating, rating history, price target and coverage list. Also the count by rating and a ranking on the upside, on the analyst's own list or on the whole coverage list; code runs the calculation. Since 26 December 2026 also the estimate of the estimates list, with the value that it replaced, and the score of the model scores list beside the rating. A question on an estimate that the list does not hold is answered from the reports, on path A |
| 5 | Report search | C1, C2 | By attributes from the catalogue; by topic from search |
| 6 | Suggested follow-up questions | All but H | See [suggestions.md](suggestions.md), section 1a |

**Path I: a question on one report.** The full specification is in [retrieval.md](retrieval.md), section 1a.

- The analyst opens a report from a result list, a citation or a summary, and asks with the scope "this report". The screen sets the scope. The router does not guess it.
- A report of up to 20,000 tokens goes into the prompt whole. A longer report uses path A with a filter on that one report.
- The writer, the sentence checks, the ledger and the record are the same as on path A. Every citation must point to the chosen report.
- Code answers a question about the rating or the price target, from the values that the report states, with the report date. When the question asks for the current values and those of the coverage list differ, a further sentence gives them.
- If the report does not hold the answer, the assistant declines and offers the same question across all reports.
- Budget: source line 0.9 s, first checked sentence 2.35 s, full answer 6.85 s. Cost: $0.0139 on the lower-cost configuration, $0.0264 on the higher-quality one.

**Path G is on since 26 December 2026.** A term that the glossary holds gets its stored definition, with no model. Any other question that asks for a definition runs path A, then declines. A question on the rating scale is answered from the disclosure passages of a report.

### 1a.3 Components and data

- **Units.** The three container apps of section 4.3 are unchanged.
- **Web front end.** An Angular 19.2 single-page application, in the front-end stack of the reference product (question Q106). The application serves it as static files. See section 4.3a.
- **Database.** Every schema of section 5.2 is created. `estimate_history` stays empty. Since 26 December 2026 the estimates in force, the model scores and the glossary are list files of the file store, as the coverage list is. One schema is new: `identity`, with the table `account` (section 1a.4). `facts` gains one table, `report_box`: one row for each equity report with the rating, the price target and its horizon, the price and its date, and the currency that the first page states.
- **Research area.** Each report has one: `equity`, `economics` or `ficc`. It is stored in the catalogue and on every passage. It comes from the publishing metadata. Without metadata, a report with a ticker in its first-page box is `equity`. Any other report has no area: a review item opens, and no role can read the report until the area is added. Details: [retrieval.md](retrieval.md), section 1a.8.
- **Catalogue.** Every author of a report is stored with a role. Phone numbers and e-mail addresses are not stored. The company key is ticker plus exchange. The content owner seeds the company dictionary with common names.
- **Input.** Each report arrives as a PDF and as an HTML page of the same report. The PDF is the indexed source. The HTML page gives a second reading of the first-page box. The publishing metadata is in neither file (question Q104).
- **Indexes.** Only `published` is created, with its alias. `internal` and `external` are not created.
- **Switches.** Compliance sets `published` and `facts` to "all signed-in users" before the pilot. The other four stay off. The entitlement list then limits each role to its research areas and report types (section 8.2a). The starting list gives the six staff roles every research area and every report type, and gives application support nothing (question Q107, answered). Compliance confirms it before the pilot.
- **Files.** The three containers of section 5.3. Records: 40,000 × 12 = 480,000 a year × 20 KB (assumption) = 9.6 GB a year, or 67 GB after 7 years.
- **Loading.** The pipeline of section 6 has three additions: the first-page box is read into `facts`, the HTML page is read for the same box, and three disclosure parts are indexed. The start corpus is 5,000 reports × 12 pages (assumption) = 60,000 pages, × 2.5 = 150,000 passages. The one sample report gave 11 passages on 7 pages, so the figure may be high. The result of the parser is stored for each file, so a later load of the same file calls no parser ([specification 4](specs/04-loading.md)). Whether new reports load after the start is question Q100. Its default: the reports stay fixed, and rating and price target changes keep loading. Every answer fits the capacity.
- **Publication.** A report loads only on its publication event. So nobody can ask about a report before it is published.
- **Ratings and price targets.** Code reads them from the first-page box of each equity report into `facts` ([retrieval.md](retrieval.md), section 1a.5). A coverage list can be loaded as a second source (question Q101).
- **Disclosure pages.** They are indexed with their own kind, so a question on the rating scale or on a disclosure has an answer ([retrieval.md](retrieval.md), section 1a.6).
- **Acceptance set.** The owner's questions and expected answers are the first test of this release ([quality.md](quality.md), section 1a.5).

### 1a.4 Sign-in, roles and the two sides

The owner chose accounts kept by the application. The design's default was the firm's single sign-on. Application accounts are the weaker control, so these rules apply. The numbers are starting values.

| Rule | Detail |
|---|---|
| One account per person | No shared accounts. D6 needs a named person on every record |
| Who creates an account | A product administrator. There is no self-registration |
| Password storage | A salted Argon2id hash only. The password is never logged and never shown |
| Password rule | At least 12 characters. A temporary password must be changed at the first sign-in |
| Failed sign-ins | 5 failures lock the account for 15 minutes. Each failure and each lock is logged |
| Session | A secure, HTTP-only cookie. It ends after 8 hours, or after 30 minutes without use |
| Network | The corporate network only, over TLS only (unchanged) |
| Reset | By a product administrator, with a temporary password |
| Leavers | The account is removed within one working day of the notice. The product owner reviews the account list monthly |
| Later move to single sign-on | The account key is the person's staff identifier, so every record stays tied to the same person |

`account` holds: `user_key`, `sign_in_name`, `password_hash`, `role` (analyst, editorial, compliance officer, sales, marketing, trading, administrator), `side` (buy or sell for an analyst, none for every other role), `analyst_key` (the analyst that "my names" refers to, if any), `status` (active, locked, removed), `creator_id` and `last_sign_in_at`. The product owner owns the table. The admin application is its only writer. The role decides which reports the person may read (section 8.2a). A change of role ends every session of the person, so the new access holds from the next sign-in. Managed identities still protect every call between services.

Open risk. The same passwords guard the admin application, where the restricted list is changed. Compliance must accept this in writing, or the admin application uses single sign-on from the start.

**Buy side and sell side.** Both sides are analysts of the same firm (Q98). Whether an information barrier separates them is not confirmed. The design assumes that one does. This costs almost nothing now and avoids a rebuild later.

- Each account carries `side`. Each turn record stores it.
- No filter uses `side` in the first release. Both sides have the role analyst, so they have the same access to published research.
- A conversation is visible only to its owner and, through the admin application, to compliance reviewers (unchanged).
- Suggestions never use another person's questions (unchanged). The stored counts hold no company names.
- The day drafts, notes or any unpublished content is added, `side` becomes a filter in the filter builder. No index rebuild is needed.
- Compliance confirms before the pilot whether a barrier applies.

### 1a.5 Capacity and cost

| Item | Value | Arithmetic |
|---|---|---|
| Questions | 2,000 a day; 40,000 a month | 200 × 10; × 20 days |
| Busiest hour; burst | 4.8 a minute; 24 a minute | 120 ÷ 25; 600 ÷ 25. The pilot has 1/25 of the users |
| Passages | 150,000 | 60,000 pages × 2.5 |
| Vector memory; disk | 0.18 GB; 2.6 GB | 150,000 × 1.23 KB; 150,000 × 17.2 KB |
| Search service | S1, 3 replicas × 1 partition. No standby | The read-write service level needs 3 replicas. A smaller tier may fit. Phase 0 checks it |
| Ranker demand at burst | 0.56 requests a second, against a capacity of 57 | 1.41 × 0.4 |
| One-off load | About $490, or about $560 with the higher-quality writer. About 4 hours | Parse 300 + context 60 + charts 24,000 × 0.001925 = 46 + tables 4 + summaries 5,000 × 0.01375 = 69 (or 138) + summary checks 4 + embedding 67.5 million tokens × 0.143 = 10. 5,000 ÷ 1,200 documents an hour (assumption) = 4.2 hours |

Monthly cost:

| Item | Lower-cost | Higher-quality | Arithmetic |
|---|---|---|---|
| Questions | $240 | $524 | 40,000 × $0.0060 or $0.0131. The mix is the full design's estimate. Ceiling: 40,000 × $0.0497 = $1,988 if every question took the dearest path |
| Search | $736 | $736 | 3 units × $245 |
| Loading new content | $0 | $0 | A fixed corpus (Q100, default). Up to $123 or $140 if every new in-house report loads |
| Sampled re-judging | $24 | $24 | 2% of 2,000 = 40 a day × $0.03 × 20 days |
| Gate runs | $492 | $492 | 4 runs × 4,100 cases × $0.03, upper bound |
| **Total before platform** | **$1,492, about $1,500** | **$1,776, about $1,800** | |
| Platform | $1,662 | $1,662 | Compute, database, gateway, storage and monitoring, at list prices: [azure-stack.md](azure-stack.md), section 4. The $6,000 allowance of section 9.6 was for the full product. A quote in phase 0 confirms the figure |
| **Total, production** | **about $3,230** | **about $3,520** | With the personal-data check ($40) and the acceptance set runs ($39). About $1,940 or $2,230 after the savings of [azure-stack.md](azure-stack.md), section 5.1 |

At this size the quality checks cost more than the questions.

**Checked again after the change of 23 December 2026.** The owner confirmed that 200 people and 5,000 reports are totals (question Q108). So the questions, the passages and the search service stay as above. Access by role is one more filter on a field of the index. It needs no service and no model call. Three items are new:

| Item | Cost | Arithmetic |
|---|---|---|
| Paired-user pack, now with questions | $10 a month, or $21 with the higher-quality writer | 4 runs × 400 turns × $0.0060 or $0.0131. Code checks the turns, so there is no judge call |
| Acceptance cases on economics and FICC reports | $6 a month | 4 runs × 46 cases × $0.03, upper bound |
| Charts in economics and FICC reports | Once: $19 for each 10,000 charts above the 24,000 of the load | 10,000 × $0.001925. The four sample reports hold more charts on a page than the equity sample ([retrieval.md](retrieval.md), section 1a.8). The share of these reports is not known |

Together that is about $16 or $27 a month, under 1% of the total. The totals above and the pages of [azure-stack.md](azure-stack.md) are not changed for it. The gate-run line is an upper bound with more room than that: it prices a judge call for each of the 3,000 restricted cases, and code checks those ([azure-stack.md](azure-stack.md), section 5.1, saving S2).

### 1a.6 Delivery plan

The plan is an estimate. It is not built from a task list.

| Phase | Weeks | Delivers | Exit |
|---|---|---|---|
| 0 Foundations | 1 to 2 | Landing zone; accounts and sign-in; parser test on a sample of the 5,000 reports; access to the coverage and ratings data; labelling starts; acceptance set and its test data agreed; entitlement list confirmed by compliance; parser test on the four economics and FICC sample reports and on such reports of the firm | Q97 to Q108 answered or defaulted; sample measured |
| 1 Content | 3 to 7 | Loading pipeline; report attributes with the research area; index `published`; stored summaries; coverage, ratings and price targets; retrieval function; paths C1, D and F; first-page box and disclosure parts | 99.5% of the 5,000 reports searchable; the load check of the acceptance set passes |
| 2 Answers | 8 to 12 | Paths A, B, C2, E and I; writer, checks, ledger and records; restricted list; access by role; admin application; suggestions; answer rules; count and screen on path F | The acceptance set passes; gate passes on the test set |
| 3 Pilot | 13 to 16 | About 200 people of the three groups; tuning; load run at pilot load; benefit measures | Gate passes on held-out questions and on the load run; benefit measures reported |

The acceptance work adds about 4 to 5 engineer-weeks (estimate): the two box readers, the disclosure parts, the count and the screen on path F, the answer rules and the test harness.

The change of 23 December 2026 adds about 4 to 6 engineer-weeks (estimate):

| Work | Engineer-weeks | What it holds |
|---|---|---|
| Access by role | 2 to 3 | Seven roles on the accounts; the entitlement list, its check and its place in the policy snapshot; one access function in search, the evidence gate, the lookups, the report routes, citations, suggestions and starters; the screen for the list in the admin application; the paired-user pack with 200 pairs |
| Economics and FICC reports | 2 to 3 | The research area from the publishing metadata to the index; the load without a first-page box; forecast tables with many columns and pages with two columns in the parser test; the filter on the search screen; starters with no company; test questions and acceptance cases for both areas |

With 4 to 5 engineers that is about one more week. The plan is now about 16 weeks, in a range of 15 to 17, and the pilot starts in week 13. Phase 1 has one more week, and phases 2 and 3 start one week later. With both additions the plan stays inside its range only at the upper end. With 4 engineers, plan for 17 weeks. The largest unknown is the forecast table: if the parser does not give its cells, the table work grows ([retrieval.md](retrieval.md), section 1a.8).

The plan and the cost of section 1a.5 were checked again on 23 December 2026, after the owner confirmed that 200 people and 5,000 reports are totals (question Q108).

The rest of the full product follows as a second release: the other collections, the history of the estimates, the standby service and the migration. The estimates in force and the glossary moved into this release on 26 December 2026. Section 10.2 is its plan. It is re-based after the pilot.

### 1a.7 What this release does not prove

- Speed and cost at 5,000 users. The pilot load is 1/25 of the full load.
- Defences for external content, drafts and notes. None is loaded.
- Failover to a standby search service. A region loss stops every search path until the region returns or the index is rebuilt from the passage files. Paths C1, D and F, and path I for a report under the size cap, still answer from the database and the passage files.
- The migration from the reference product.
- Answers on the firm's own economics and FICC reports, until such reports have been loaded and tested. Four public reports of other publishers were read, and the acceptance set has cases on them ([retrieval.md](retrieval.md), section 1a.8). The parser has read them, and their forecast tables come as cells.
- Answers on every type and layout of report of the firm. One sample report of the firm was read. 275 reports, most of them of other publishers, are loaded on Azure ([azure-stack.md](azure-stack.md), section 8.7), and only a sample of the answers on them was checked by a person.

## 2. Design principles

1. **Trust first (D7).** Decline rather than guess. When simplicity and trust conflict, trust wins. When two options are equal on trust, the simpler wins.
2. **Code decides, models write.** Code owns access, the restricted list, numbers, links and release.
3. **Search first, then answer (D11).** Model knowledge never fills a gap.
4. **Fail closed.** No fresh policy, no ledger write or no gated model means no answer.
5. **GA only on the live path.**
6. **Few parts.** A part is added only when a named trigger fires. The trigger list is in [maintenance.md](maintenance.md).
7. **Measure before keeping.** An optional part stays only for a gain of 2 points or more on a headline metric.
8. **Supplier-neutral.** Every model sits behind one interface.

## 3. Context

### 3.1 Gaps of the reference product

| # | Gap | Fixed in |
|---|---|---|
| 1 | No restricted-list control on the chat path | Section 8.3 |
| 2 | Personal-data check off | Section 8.6 |
| 3 | Idle conversations deleted; no durable record | Section 8.5 |
| 4 | A model wrote the database queries | Typed lookups, path F (section 7) |
| 5 | One shared database with no types and no owners | Section 5.2 |
| 6 | A long chain of services with several model calls per question | Section 4.3 |
| 7 | No evaluation and no usable feedback loop | [quality.md](quality.md) |
| 8 | Only a small share of reports processed; a parsed file could not be traced to its index entries | Section 6 |
| 9 | Shared secrets | Section 8.1 |

### 3.2 Facts about the content

Three facts about the content shape the design.

- A share of in-house reports is published as web pages, not as Portable Document Format (PDF) files.
- Analysts already write key points and summaries for many reports.
- Publishers replace files after publication and withdraw reports.

### 3.3 Planning figures

These are the only figures taken from the reference product. All are rounded.

| Figure | Value |
|---|---|
| Users | 5,000 |
| Questions | 50,000 a day; about 2 a second in the busiest hour; bursts to about 10 a second |
| In-house published reports | about 40,000 |
| Third-party reports in the catalogue | about 130,000 |
| New reports a year | 5,000 to 15,000 (assumption) |
| Covered companies | about 270 (proxy) |
| Estimates feed | about 40 million rows; may be a rolling window; live rows are far fewer |
| Rating history | about 140,000 rows |
| Passages | about 1.2 million in-house; about 5 million with third-party research; size for 5 to 12 million |
| Question-and-answer records | about 12 million a year |

Derived: 12 million ÷ 12 = 1.0 million questions a month. 12 million ÷ 50,000 = 240 working days a year, or 20 a month.

### 3.4 Question types and share

No usage logs exist, so the shares are estimates. The planning bands are: report questions 25 to 30%, report finding 25 to 30%, summaries 20 to 25%, coverage facts 10 to 15%, definitions about 5%, small talk and sensitive 5 to 10%. The split inside each band is an assumption. Pilot logs replace these figures.

| Question type | Share | Path (section 7) |
|---|---|---|
| Report question: a fact or view inside reports | 24% | A |
| Multi-step question: comparison, or a trend with reasons | 3% | B |
| Report finding by attributes: company, analyst, date, type | 13.5% | C1 |
| Report finding by topic | 13.5% | C2 |
| Summary of one document, stored | 17.6% | D |
| Summary of one document, custom | 4.4% | E |
| Coverage fact: rating, price target, estimate | 12% | F |
| Definition in the glossary | 3.5% | G |
| Definition not in the glossary | 1.5% | G, then A |
| Small talk and sensitive | 7% | H |

## 4. Architecture overview

### 4.1 Components

Every component is GA.

| Component | Azure service | Role |
|---|---|---|
| Sign-on | Microsoft Entra ID | Single sign-on; roles arrive in the token |
| Edge | Application Gateway with web application firewall | The only entry point |
| Compute | Azure Container Apps, zone-redundant | Runs the three container apps |
| Search | Foundry IQ (Azure AI Search), tier S1, interface version `2026-10-01` | Hybrid search, semantic ranker, aliases |
| Models | Azure OpenAI in Microsoft Foundry, Data Zone Standard, Responses interface | Router, writer, suggestions |
| Support check | `Microsoft-Decision-1.1` | Scores whether passages support a claim |
| Embedding | `text-embedding-3-large` | Vectors for passages and questions |
| Parser | Azure AI Content Understanding | Layout, tables and figures from PDF |
| Shield | Azure AI Content Safety, Prompt Shields | Finds attacks in questions and documents |
| Personal-data check | Azure AI Language | Screens questions |
| Database | Azure SQL Database with ledger tables | Catalogue, facts, policy, chat, ledger |
| Files and records | Azure Blob Storage with immutable storage | Source files, passage files, records |
| Identity | Managed identities, Azure Key Vault | No shared secrets |
| Monitoring | Azure Monitor, Application Insights | Traces, metrics, alerts |
| Resource rules | Azure Policy | Blocks Global model deployments |
| Delivery | Bicep templates, GitHub Actions | Infrastructure and releases |

### 4.2 Component diagram

```mermaid
flowchart LR
  ID["Microsoft Entra ID"] -->|"sign-on token with roles"| U["Staff browser on the corporate network"]
  U --> GW["Application Gateway with web application firewall"]
  subgraph ACA["Azure Container Apps: one image, three container apps"]
    APP["Application"]
    ADM["Admin application"]
    WRK["Worker"]
  end
  SRC["Publishing system, feeds, external sources"] --> WRK
  GW --> APP
  GW --> ADM
  subgraph AI["Model and AI services in one data zone"]
    LLM["Azure OpenAI in Microsoft Foundry: router, writer, suggestions, embedding"]
    SUP["Support check model"]
    SHD["Prompt Shields"]
    PII["Personal-data check"]
    CU["Content Understanding parser"]
  end
  subgraph DATA["Data stores behind private endpoints"]
    SQL["Azure SQL Database with ledger tables"]
    BLOB["Blob Storage: raw, passages, records"]
    S1["Search service, primary: three indexes"]
    S2["Search service, standby: same three indexes"]
  end
  APP -->|"reads and appends"| SQL
  APP -->|"writes records"| BLOB
  APP -->|"reads through index-scoped roles"| S1
  APP --> LLM
  APP --> SUP
  APP --> SHD
  APP --> PII
  ADM -->|"writes policy and reference tables"| SQL
  WRK -->|"writes load tables"| SQL
  WRK -->|"writes files"| BLOB
  WRK -->|"pushes passages"| S1
  WRK -->|"pushes passages"| S2
  WRK --> CU
  WRK --> SHD
  WRK --> LLM
```

Azure Monitor, Key Vault and Azure Policy serve every part. They are left out of the diagram.

A drawn version of this diagram, with a switch between the narrow first release and the full product, is in [architecture-diagram.html](architecture-diagram.html). Open the file in a browser. It can save the drawing as SVG or PNG.

### 4.3 Deployable units

One Python container image runs as three container apps. Each has its own managed identity.

| Unit | Does | Identity may |
|---|---|---|
| Application | Serves the web pages and streams answers. At least 2 replicas | Read the indexes through index-scoped reader roles; read catalogue, facts and policy; append to chat and ledger; write records |
| Worker | Loads content; runs scheduled jobs | Write indexes, files and load tables |
| Admin application | Screens for compliance and content owners | Write policy and reference tables. No other unit can |

The standard path makes four model calls: router, writer, support check and suggestions.

### 4.3a Web front end

Added on 2026-12-23. The product owner decided that the web front end follows the front-end stack of the reference product (question Q106 in [../intent.md](../intent.md)). One team can then maintain both front ends with the same skills and the same libraries. The reasons and the alternatives are in the [decision record](adr/0001-target-architecture.md), section 11c.

The front end is a single-page application. The release pipeline builds it to static files. The application serves these files and its API from one origin. No Azure service is added. No Node.js process runs in production.

| Part | Choice | Notes |
|---|---|---|
| Framework | Angular 19.2, pinned to the last 19.2 patch: 19.2.25 | TypeScript. This is Angular, not AngularJS |
| Structure | NgModules. Each component has `standalone: false` | One feature module for each screen, with code of its own (`loadChildren`): the first screen fetches its own, and the code of the others is fetched ahead |
| Screens | Sign-in, ask, chat, report, search and coverage | The front end shows the chat view. The classic view with its own ask screen is switched off, and its code stays ([specification 9](specs/09-web-ui.md)). The admin screens are feature modules of the same workspace. The admin application serves them |
| Routing | Hash routing: `RouterModule.forRoot(routes, { useHash: true })` | An address has the form `/#/ask`. The server needs no fallback route |
| Forms | Template-driven forms with `ngModel` | |
| State | Fields of a component, and services | No store library |
| Components | `@angular/material` 19.2.19 with `@angular/cdk` 19.2.19 | Autocomplete lists, a menu and the side bar |
| Lists with search | `@ng-select/ng-select` 14.9.0 | For filter lists. No screen has one yet |
| Load indicator | `ngx-ui-loader` 19.0.0 | Page loads and data loads. The progress row of an answer is the application's own component |
| Report view | `ngx-extended-pdf-viewer` 32.1.5 | Shows the report in the page. Its text search finds and highlights the cited passage (question Q38) |
| Bootstrap widgets | `@ng-bootstrap/ng-bootstrap` 18.0.0, with the Bootstrap style sheet. No screen has such a widget yet, so the page loads only the base rules of the sheet (`bootstrap-reboot`, 10 kB in place of 232 kB). The first such widget brings the whole sheet back in `web/angular.json` | Only where a screen needs a widget that Material does not have |
| Style | Global CSS variables carry the colours and sizes of the screen mockup over Material and Bootstrap. Motion uses CSS keyframes | One open-licence font, served by the application. No script, font or style comes from another site |
| Calls to the application | `HttpClient`, on the same origin | The session cookie of section 1a.4 needs no cross-origin rule |
| Request forgery | `HttpClient` copies the token of the `XSRF-TOKEN` cookie into the `X-XSRF-TOKEN` header of each changing request. The application checks it | The application sets the cookie at sign-in |
| Answer stream | A POST creates the turn. The browser then reads the released blocks as server-sent events with `EventSource` | The question is never in an address. Only checked text is sent (section 4.4) |
| Output | Text is bound with interpolation, which Angular escapes. Model text is never bound to `innerHTML` | Keeps check 10 of [quality.md](quality.md): escaped text, and links built by code |
| Build | Node.js at build time only: 18.19.1 or later in 18, 20.11.1 or later in 20, or 22. TypeScript 5.5 to 5.8 | The lock file pins every package |
| Tests | Unit tests with Karma and Jasmine. End-to-end tests with Playwright | The accessibility scan of the release runs on the built pages |

Each library version is the newest release whose stated range accepts Angular 19.2 (npm registry, read on 2026-12-23). One is older: `@ng-select/ng-select` 15.0.0 does not build on Angular 19.2.

The proof-of-concept versions C and D of [azure-stack.md](azure-stack.md) use the same front end. Their one Python application serves the static files.

**Known limit.** Angular 19 gets no more fixes from its maintainers, security fixes included. The Angular release page lists only versions 21 and 22 as supported (read on 2026-12-23). The owner accepted this to keep one stack with the reference product. Three controls apply: the last 19.2 patch is pinned, a dependency scan runs on every release, and the move to a supported version is planned together with the reference product (risk R21 in [governance.md](governance.md); NFR-141 in [nfr.md](nfr.md)).

### 4.4 Request flow

```mermaid
flowchart TD
  U["User in browser"] --> GW["Application Gateway"]
  GW --> APP["Application"]
  APP --> POL{"Policy snapshot under 60 s old?"}
  POL -- no --> DEC["Decline and record"]
  POL -- yes --> PAR["In parallel: router, shield, personal-data check"]
  PAR --> RSTCHK{"Restricted company or blocked input?"}
  RSTCHK -- yes --> DEC
  RSTCHK -- no --> RT{"Question type"}
  RT -- "coverage fact" --> FACT["Typed lookup in the database"]
  RT -- "listing, stored summary, glossary" --> LOOK["Catalogue or stored-text lookup"]
  RT -- "report question, topic finding" --> SRCH["Hybrid search with ranker"]
  RT -- "multi-step" --> PLAN["Typed plan, at most 4 steps"]
  RT -- "custom summary" --> DOC["Load one document"]
  PLAN --> SRCH
  PLAN --> FACT
  SRCH --> GATE{"Evidence gate"}
  GATE -- fail --> DEC
  GATE -- "pass, report question or multi-step" --> W["Writer returns claims"]
  GATE -- "pass, topic finding" --> CODE["Code writes the answer"]
  DOC --> W
  W --> CHK["Checks on each sentence"]
  FACT --> CODE["Code writes the answer"]
  LOOK --> CODE
  CHK --> LED["Append block to ledger"]
  CODE --> LED
  LED --> REL["Release block to browser"]
  REL --> SUG["Suggestions"]
  REL --> REC["Write-once record"]
```

- The policy check comes first. A stale snapshot declines every question.
- The model streams to the application, not to the browser. Unchecked model text never reaches the browser.
- Lookup answers are written by code. No model writes a database query.
- No block is released before its ledger row is written.

### 4.5 Loading flow

```mermaid
flowchart TD
  SRC["Publishing system, feeds, external sources"] --> DET["Worker gets an event or polls every 30 s"]
  DET --> JOB["Job row in the load table"]
  JOB --> RAW["Save and sanitise the source file"]
  RAW --> FMT{"Format"}
  FMT -- PDF --> CU["Content Understanding layout"]
  FMT -- "web page" --> DIG["Digital parse path"]
  CU --> TAG["Tag. Compare first-page box with structured data"]
  DIG --> TAG
  TAG --> SPLIT["Split into passages"]
  SPLIT --> EXT{"External, draft or note?"}
  EXT -- yes --> SCAN["Shield scan. Quarantine hits"]
  EXT -- no --> ENR["Table and chart descriptions. Checked summary"]
  SCAN --> ENR
  ENR --> EMB["Embed. Write passage file with vectors"]
  EMB --> PUSH["Push to both search services. Delete replaced versions"]
  PUSH --> VER["Verify counts. Mark job done"]
```

### 4.6 Not on the live path

| Feature | Status | Position |
|---|---|---|
| Query rewriting | Preview | Later option |
| Agentic retrieval with a stored filter | Preview (the stored filter) | Later option. A request without a filter returns unfiltered results, so it fails open on access |
| Spotlighting | Preview | Later option |
| Platform groundedness detection | Preview; retires on 2027-04-30 | Never used |

## 5. Data stores and data model

D8 requires a clean break. Every store is new.

### 5.1 Collections

The design has one switch per collection. There are six. Each starts off (section 8.2). The glossary is reference data, not a collection.

| Collection | Content (D3) | Held in |
|---|---|---|
| `published` | In-house published reports | Index `published` |
| `facts` | Ratings, price targets, estimates | Database |
| `drafts` | Draft reports | Index `internal` |
| `notes` | Analyst notes | Index `internal` |
| `external_public` | Filings and other public company documents | Index `external` |
| `external_licensed` | Transcripts, news and third-party research under licence | Index `external` |

### 5.2 Database

One Azure SQL Database holds typed tables. Each schema has one owner and one writing identity.

| Schema | Main tables | Owner | Writer |
|---|---|---|---|
| `catalog` | `document`, `document_version`, `company`, `company_alias`, `coverage` | Content owner | Worker |
| `facts` | `rating`, `target_value`, `estimate_current`, `estimate_history` | Content owner | Worker |
| `policy` | `collection_switch`, `entitlement`, `restricted_entry`, `kill_switch`, `approval`, `policy_snapshot` | Compliance | Admin application |
| `load` | `load_job`, `passage_manifest`, `quarantine` | Engineering | Worker |
| `chat` | `conversation`, `turn`, `block`, `feedback` | Product owner | Application |
| `audit` | `released_block` (append-only ledger table), `admin_action`, `review_item` | Compliance | Application, append only |
| `ref` | `glossary_term`, `starter_template`, `suggestion_stat` | Content owner | Admin application |
| `eval` | `test_case`, `run`, `result` | Model-risk owner | Release pipeline |

Key fields:

| Table | Fields |
|---|---|
| `document_version` | `document_id`, `version`, `published_at`, `file_hash`, `format`, `status` (live, replaced, withdrawn), `load_job_id` |
| `document` | The attributes of the report, with `research_area` (equity, economics, ficc, or null when unknown) and `doc_kind` |
| `estimate_current` | `company_key`, `metric`, `period`, `value`, `unit`, `currency`, `as_of`, `source_document_id` |
| `estimate_history` | As `estimate_current`, plus `load_id`. Append-only |
| `restricted_entry` | Company, names, aliases, tickers, `effective_from`, `effective_to`, `entered_by`, `approver_id` |
| `collection_switch` | `collection`, `state` (off, all signed-in users, named roles), `roles`, `editor_id`, `approver_id` |
| `entitlement` | `role`, `research_areas`, `doc_kinds` (a list, or null for every type), `editor_id`, `approver_id`. At most one row for each role |
| `turn` | User, roles, question, path, versions in force, filters applied, passages retrieved and sent, decline reason, timings, tokens, cost |
| `released_block` | `turn_id`, `block_seq`, `row_hash`, `prev_hash`, policy snapshot version, `released_at` |

A ledger table is tamper-evident. It is not write-once storage. The write-once copy is in Blob Storage.

### 5.3 Files

| Container | Holds | Protection |
|---|---|---|
| `raw` | Source files as received | Versioning, soft delete |
| `passages` | One file per document version: passages with vectors | The rebuild source for the indexes |
| `records` | One record per turn | Immutable for 7 years; legal hold |

Records: 12 million a year × 20 KB (assumption) = 240 GB a year, or 1.68 TB after 7 years.

### 5.4 Search indexes

One S1 search service holds three indexes, one per risk class: `published`, `internal` and `external`. They share one schema, described in [retrieval.md](retrieval.md). Each has one alias and one index-scoped reader role. A standby service in a second region of the same data zone holds the same indexes.

## 6. Loading pipeline

One pipeline loads every document. The worker runs it. Every passage carries `document_id`, `version` and `load_job_id`, so an index entry traces back to its source file.

### 6.1 Steps

| # | Step | Rule |
|---|---|---|
| 1 | Detect | The publishing system sends an event, or the worker polls every 30 seconds. Only a publication event makes a report loadable, so nothing is answerable before publication |
| 2 | Queue and store | One job row in the database, which is the queue: 15,000 documents a year ÷ 240 days = 63 a day. An unchanged file hash ends the job |
| 3 | Sanitise | Remove hidden text, scripts, link targets and control characters |
| 4 | Parse | PDF: Content Understanding returns headings, paragraphs, tables and figures in reading order. Web pages: the digital parse path |
| 5 | Tag | Companies come from publishing metadata first, then from the company dictionary. The research area comes from the publishing metadata (section 8.2a). A multi-company document is split by company first. The first-page box of an equity report (rating, price target) is compared with the structured data. A mismatch opens a review item |
| 6 | Split | See [retrieval.md](retrieval.md) |
| 7 | Scan | External content, drafts and notes pass the Prompt Shields document check. A hit quarantines the passage |
| 8 | Enrich | Table and chart descriptions. One document summary where no analyst-written summary exists. It must pass the number and support checks (section 7), or it is not stored |
| 9 | Embed and push | Embed. Write the passage file. Push to both search services. Delete the passages of replaced and withdrawn versions |
| 10 | Verify | The passage count in the index must equal the manifest. Coverage = verified live documents ÷ documents in scope. Every failure has a row with a reason |

### 6.2 Rules

- **Parser bake-off.** No reading-order accuracy is published for the parser. Phase 0 tests it on 40 in-house reports. The alternative, Document Intelligence layout, costs $10 per 1,000 pages against $5 and only crops figures.
- **Web-page reports.** The digital path bills $0.01 per 1,000 pages. Without it the 99.5% coverage target cannot be met.
- **Withdrawal.** The withdrawn document enters the policy snapshot first, so answers stop citing it within 60 seconds. The index delete follows.
- **Structured feeds.** Ratings and price targets load on each event. Each estimates delivery appends to the history and replaces the current set after row-count and range checks. A failed load keeps the previous values.
- **No fast lane.** Nothing is searchable before tagging and scanning. A fast lane is added only if the freshness target fails, only for in-house published reports, and never for tables or numbers.
- **Freshness.** The budget is 250 of the 300 seconds allowed, of which parsing takes 150 (assumptions). The bake-off measures the real parse time.
- **First load.** At 1,200 documents an hour (assumption) the in-house load takes 40,000 ÷ 1,200 = 33 hours.

## 7. Retrieval, answer checks and suggestions in brief

The full specifications are in [retrieval.md](retrieval.md) and [suggestions.md](suggestions.md). The test packs and the launch gate are in [quality.md](quality.md). This section gives only what the rest of this document needs.

- **Splitting.** Structure-aware passages of 400 to 800 tokens, with a cap of 1,024 and 12% overlap where a section is cut. Tables, charts, analyst-written key points and summaries are their own units. Code adds a short header to every passage.
- **Embedding.** `text-embedding-3-large` at 1,024 dimensions. The worker embeds passages. The application embeds each question. If that call fails, the query falls back to keyword search plus the ranker.
- **Question understanding.** Code finds companies and periods first. Then the router, one small-model call with reasoning off, returns a structured output. It never sees the restricted list.
- **Retrieval.** One shared function serves every search. One filter builder builds every filter. Each index gets keyword search plus one vector query for the 50 nearest passages. The semantic ranker reorders the top 50.
- **Evidence gate.** At least one passage must score 2.0 or more on the ranker's 0 to 4 scale. Passages under 1.5 are dropped. Both are starting values.
- **Answer writing.** The writer returns a list of claims. Each claim is one sentence tied to passages or facts. Code inserts structured values.
- **Checks before release.** Code runs ten checks on each sentence: citation, number, stale number, support, entity, restricted, own view, status, draft and output. The support pass mark is 0.8 (starting value). After two dropped sentences the answer stops with a decline notice.
- **Sentence release.** The first words are a code-written source line. Each checked sentence is appended to the ledger and then released.
- **Suggestions.** Up to 3 follow-ups after an answer, up to 3 starters in an empty conversation, and type-ahead for company names. The user turns the follow-ups on with a switch that starts off. One separate small-model call returns 3 to 4 candidates, and code makes more by rule. Four filters run in order. The call never blocks the answer. The system stores only counts per role, kind and template, and builds no per-user profile (D9).

Paths:

| Path | Question type | How it is answered |
|---|---|---|
| A | Report question | Advanced RAG: search, gate, writer with 10 or 20 passages, checks |
| B | Multi-step question | A typed plan of at most 4 steps, validated by code, over search and structured lookups |
| C1 | Report finding by attributes | Structured lookup on the catalogue. Code writes the full list |
| C2 | Report finding by topic | Search on key points, summaries and titles. Code writes the list |
| D | Summary, stored | The stored summary, checked once at load |
| E | Summary, custom | The whole document in the prompt, capped at 40,000 tokens |
| F | Coverage fact | Typed lookup from a fixed set. Code writes the answer with "as of" date and link |
| G | Definition | Glossary, then path A, then decline |
| H | Small talk and sensitive | Fixed reply or fixed decline |

Degraded modes:

| Failure | Behaviour |
|---|---|
| Policy snapshot stale, or ledger unavailable | Decline everything |
| Writer or support check unavailable | Passage-only reply |
| Embedding call fails | Keyword search plus ranker |
| Ranker fails | Passage-only reply, because the gate needs the ranker score |
| Search fails | Paths C1, D, F and G still work from the database. The other paths decline |

Kill switches exist per collection, per path, and as one global passage-only mode.

## 8. Security and compliance controls

### 8.1 Identity and network

- Single sign-on through Entra ID, from the corporate network only at launch.
- The Application Gateway is the only entry. Every data service has a private endpoint and no public access.
- Managed identities everywhere. No keys and no shared secrets.
- The application enforces conversation ownership. Reviewers read through the admin application, and each read is logged.
- Azure Policy denies Global model deployments, so processing stays in the data zone.
- Rate limits: 10 questions a minute and 500 a day per user (starting values).
- Encryption keys: Microsoft-managed keys by default (open question NQ7, section 11). On the search service, customer-managed keys must be chosen before the first index exists. The choice cannot be undone.

### 8.2 Collection switches (D2)

- States: off, all signed-in users, named roles. The filter builder reads the state from the policy snapshot at query time, so a change needs no rebuild.
- A switch opens or closes a whole collection. In an open collection the entitlement list of section 8.2a decides which reports a role may read. Both must allow a report.
- The build sets every collection to off. Compliance records the decision for each collection in the admin screen before launch.
- One officer can tighten a switch. Loosening needs two officers.
- Draft safeguards: a banner on every draft citation; a draft is never a number source; 10% of answers that cite drafts are reviewed (starting value).
- Tension. Compliance guidance recommends a corpus of published research only. D3 includes drafts and notes. The switch and the safeguards are the control. This is recorded as risk R3 in the design's risk register in [governance.md](governance.md): drafts and notes expose unpublished views. Its owner is compliance. The intent keeps its own risk list, where the same risk is R1.

### 8.2a Access by role (D2)

Added on 2026-12-23. The product owner decided that the role of a user decides which reports the user may read. Before, every signed-in user could read all content.

| Item | Rule |
|---|---|
| Users | Staff of the firm only, in three groups: research analysts (`analyst`); editorial and compliance (`editorial`, `compliance_officer`); sales, marketing and trading (`sales`, `marketing`, `trading`). Support has the role `administrator`. No client gets an account |
| The list | At most one row for each role: the research areas that it may read and, where needed, the report types. No row means no access |
| Research area | One for each report: `equity`, `economics` or `ficc`. No role can read a report without one |
| Ratings, price targets, estimates and coverage | Only for a role with `equity` |
| Where it applies | Search, the evidence gate, the typed lookups, report lists and filters, report files, citations, the newer-report note, suggestions and starters. One function decides in all of them |
| A report that the user may not read | It is treated as if it did not exist. No reply says that it exists |
| Restricted list | It applies to every role as well, compliance officers included |
| Earlier turns | The history shows a turn as it was shown at the time. A new turn, a lookup and a link use the access of that moment |
| Where it is kept | In the policy snapshot, so a change needs no rebuild and holds within 60 seconds. With no valid list every question is declined |
| Who changes it | Compliance, in the admin application. One officer can take access away. New access needs two officers, as for a switch (assumption) |

- Every role has the same screens and the same functions.
- The list covers in-house research: `published`, `facts`, `drafts` and `notes`. External content has no research area. Until the owner decides, its two collections follow their switch alone (assumption).
- In the proof of concept (version C) there is no admin application. The list is the file `facts/entitlements.jsonl`, and an engineer replaces it.
- The starting list (question Q107, answered on 2026-12-23): `analyst`, `editorial`, `compliance_officer`, `sales`, `marketing` and `trading` read every research area and every report type. `administrator` has no row and reads nothing. Compliance confirms the list before the pilot. With this list the access is the same for every staff role, so the list separates no group from another until compliance narrows it.
- The test is the paired-user pack: 0 of 200 pairs show a report that one of the two roles may not read ([quality.md](quality.md), section 1a.1).
- The rules in full, with their test scenarios: [specs/13-users-and-entitlements.md](specs/13-users-and-entitlements.md).

### 8.3 Restricted list (D5)

- Compliance keeps the list by hand in the admin application: company, names, aliases, tickers, start and end time. A quiet period is an entry with an end time. Adding an entry needs one officer. Removing one needs two.
- The watch list never enters the assistant. Compliance uses it only to search the records.
- **Policy snapshot.** The admin application writes a new versioned snapshot on every change. The application reloads it every 10 seconds. If its copy is older than 60 seconds, it declines every question.
- **Alias sweep.** When an alias changes, the worker re-tags passages.
- **Canaries.** At start-up and every hour, test questions about a synthetic restricted company must return nothing. A failure pages the engineer on call and switches the assistant to decline mode.

Six enforcement points:

| # | Point |
|---|---|
| 1 | The question |
| 2 | The search filter |
| 3 | The screen after search |
| 4 | The typed lookups |
| 5 | Each sentence before release |
| 6 | History, stored summaries, suggestions and starters on every turn |

### 8.4 Prompt injection

- Every document is sanitised at load. External content, drafts and notes are also scanned. Prompt Shields takes at most 5 documents and 10,000 characters a call, so about 5 passages. Hits are quarantined. Stored passages are re-scanned when the shield model changes.
- In-house published reports are not scanned. They passed supervisory approval, and a false alarm would cut coverage.
- Each question is scanned, in parallel with the router when the router is asked.
- The application calls the shield itself, so the control does not depend on the model supplier. Not every model supplier in Foundry offers a deployment guardrail.

### 8.5 Records (D6)

- **Order.** Before a block reaches the browser, one transaction writes its text and appends its hash-chained row to the ledger. No ledger write, no release.
- **Write-once copy.** At the end of the turn the application writes one record to the immutable container. Every 5 minutes a sweep writes any missing record from the ledger. Blob Storage does allow protected append writes. The ledger is used because it gives a transactional, fail-closed step.
- **Content.** User, roles, time; question and answer as shown; passages retrieved and sent, with versions; model, prompt, retrieval and shield versions; control decisions; copy and export events; feedback; review events.
- **Retention.** 7 years covers the 3-year, 6-year and 5-to-7-year legal periods. A locked policy cannot be shortened (open question NQ6, section 11). The storage is assessed for SEC Rule 17a-4(f).
- **Daily count.** Ledger turns, record files and the manifest must agree.
- **Separation of duties.** Administrators of the assistant cannot alter the ledger or the records.
- **Region loss.** Database and storage replication are asynchronous. A region loss can lose the last minutes of records. The target is at most 15 minutes. That conflicts with the launch gate's 100% of records. It is an open point: compliance must accept this in writing.

### 8.6 Personal data and supervision

- A personal-data check runs on each question. Government identifiers and bank or card numbers block the question (open question NQ12, section 11).
- Telemetry holds no question or answer text. Chat tables purge after 13 months (starting value).
- Review is risk-based, with reviewer, time and outcome recorded. The review queue takes restricted and own-view hits, quarantined passages, first-page mismatches, complaints and sampled answers.

### 8.7 OWASP Top 10 for LLM applications, 2026 edition

| Risk | Control |
|---|---|
| LLM01:2026 Prompt Injection | Section 8.4; no tools |
| LLM02:2026 Sensitive Information Disclosure | Switches; restricted list; no answer cache |
| LLM03:2026 Excessive Agency | Read-only; typed plan |
| LLM04:2026 Supply Chain | Pinned versions; supplier register |
| LLM05:2026 Data and Model Poisoning | Systems of record only; scan; quarantine |
| LLM06:2026 Unbounded Consumption | Rate limits; step and token caps |
| LLM07:2026 Misinformation | Evidence gate; sentence checks; launch gate |
| LLM08:2026 Hidden Context Exposure | No lists or secrets in prompts |
| LLM09:2026 Vector and Embedding Weaknesses | Index per risk class; filters; deletes |
| LLM10:2026 Improper Output Handling | Escaped output; code-built links |

Roles, change control and the regulatory watch list are in [governance.md](governance.md). Runbooks and scheduled tasks are in [maintenance.md](maintenance.md).

## 9. Capacity and cost model

Targets for speed, availability and recovery are in [nfr.md](nfr.md).

### 9.1 Volume

Query volume:

- 1.0 million questions a month. Busiest hour: 2 × 60 = 120 a minute. Burst: 600 a minute.
- Ranked requests per question: 0.24 × 3 + 0.03 × 8 + 0.135 × 3 + 0.015 × 3 = 1.41. Path B's 8 requests are an assumption.

Data volume:

| Item | Value | Basis |
|---|---|---|
| Report size | 12 pages; 2.5 passages a page; 30 passages; 9,000 tokens | 12 pages is an assumption. 1.2 million ÷ (40,000 × 12) = 2.5. 12 × 750 tokens (assumption) |
| Passage size | 450 tokens embedded; 1,800 characters; 600 tokens to the writer | Assumptions. 450 × 4 characters a token |
| Charts; tables | 0.4 a page each | Assumption |
| In-house passages | 1.2 million | Section 3.3 |
| Filings | 810,000 passages | 270 companies × 3 years × 400 pages × 2.5 passages. Pages per year are an assumption |
| Transcripts | 81,000 passages | 270 × 12 × 25. Passages per transcript are an assumption |
| Launch scope | 2.1 million passages; 891,000 external; 372,600 external pages | 1.2 million + 810,000 + 81,000. 324,000 + 270 × 12 × 15 pages (assumption) |
| Third-party research | 3.9 million passages; 1.56 million pages | 130,000 × 30; 130,000 × 12 |
| New documents | 63 a day | 15,000 a year ÷ 240 days |
| Records | 240 GB a year; 1.68 TB after 7 years | 12 million × 20 KB (assumption) |

### 9.2 Search capacity

The arithmetic is in [retrieval.md](retrieval.md). One S1 partition has a 35 GB vector quota and 160 GB of storage.

| Passages | Vector memory | Disk | One S1 partition? |
|---|---|---|---|
| 1.2 million, in-house | 1.5 GB | 21 GB | Yes |
| 2.1 million, launch scope | 2.6 GB | 36 GB | Yes |
| 5 million | 6.1 GB | 86 GB | Yes. A side-by-side rebuild needs 2 × 86 = 172 GB, so one more partition for the rebuild window |
| 12 million | 14.7 GB | 206 GB | No. Two partitions |

- Per passage: 1.23 KB of vector memory and 17.2 KB of disk. The disk figure includes 8 KB of text and other fields (assumption).
- One partition is full at 9.3 million passages. The trigger for a second partition is 70% of storage (starting value): 112 GB, or 6.5 million passages.
- Primary service: 3 replicas × 1 partition, which the read-write service level needs. Standby: 2 replicas × 1 partition.
- Ranker capacity: S1 allows 3 concurrent ranker requests per search unit, so 9 on the primary. One request takes about 0.158 seconds for 50 passages. Capacity is 9 ÷ 0.158 = 57 requests a second. Demand at burst is 1.41 × 10 = 14.1 a second.
- The service publishes no queries-per-second figure. The pilot load test must confirm 10 questions a second.
- Real disk use is unverified. Phase 0 measures it on a 100,000-passage sample.

### 9.3 Models and prices

Data Zone prices are Global prices plus 10%. Model prices are per 1 million tokens: input / cached input / output.

| Role | Lower-cost | Higher-quality |
|---|---|---|
| Router, plan, suggestions, table descriptions | `gpt-6-luna`: $0.11 / $0.011 / $0.55 | Same |
| Writer, reasoning off | `gpt-6.1-terra`: $1.10 / $0.055 / $5.50 | `gpt-6-sol`: $2.20 / $0.22 / $11.00 |
| Passages to the writer, path A | 10 | 20 |
| Support check | `Microsoft-Decision-1.1`: $0.05 input | Same |
| Embedding | `text-embedding-3-large`: $0.143 | Same |
| Ranker | $1.00 per 1,000 requests | Same |
| Shield | $0.375 per 1,000 text records of 1,000 characters | Same |

These models are the priced reference. Any model that passes the gate can fill a role. At least one other model family in Foundry has a Data Zone Standard deployment in the US only, and its supplier is then the data processor.

Both configurations run the writer with reasoning off. `gpt-6.1-sol` cannot switch reasoning off, and by budget it misses the speed targets. So the higher-quality writer is `gpt-6-sol` (open question NQ2, section 11).

### 9.4 Tokens and cost per call

Token counts are assumptions. A passage sent to the writer is 600 tokens.

| Call | Input | Cached | Output | Cost |
|---|---|---|---|---|
| Router | 1,700 | | 120 | (1,700 × 0.11 + 120 × 0.55) ÷ 1M = $0.00025 |
| Plan | 2,500 | | 400 | $0.0005 |
| Suggestions | 2,700 | | 250 | $0.00043 |
| Shield on the question | 1 text record | | | $0.000375 |
| Ranker, one search of three indexes | | | | 3 × $0.001 = $0.003 |
| Support check | 1,400 a claim | | | 6 claims $0.00042; 12 claims $0.00084 |
| Writer, path A, lower | 10 × 600 + 700 = 6,700 | 1,500 | 300 | (6,700 × 1.10 + 1,500 × 0.055 + 300 × 5.50) ÷ 1M = $0.0091 |
| Writer, path A, higher | 20 × 600 + 700 = 12,700 | 1,500 | 300 | $0.0316 |
| Writer, path B, lower | 16 × 600 + 800 = 10,400 | 1,500 | 500 | $0.0143 |
| Writer, path B, higher | 24 × 600 + 800 = 15,200 | 1,500 | 500 | $0.0393 |
| Writer, path E, lower | 9,000 + 700 = 9,700 | 1,500 | 600 | $0.0141 |
| Writer, path E, higher | 9,700 | 1,500 | 600 | $0.0283 |

### 9.5 Cost per question

| Path | Share | Lower-cost | Higher-quality |
|---|---|---|---|
| A | 24% | $0.0136 | $0.0361 |
| B | 3% | $0.0247 | $0.0497 |
| C1 | 13.5% | $0.0011 | $0.0011 |
| C2 | 13.5% | $0.0041 | $0.0041 |
| D | 17.6% | $0.0011 | $0.0011 |
| E | 4.4% | $0.0160 | $0.0302 |
| F | 12% | $0.0011 | $0.0011 |
| G, hit | 3.5% | $0.0011 | $0.0011 |
| G, miss (runs path A) | 1.5% | $0.0136 | $0.0361 |
| H | 7% | $0.0006 | $0.0006 |
| **Weighted** | 100% | **$0.0060** | **$0.0131** |

- Path A, lower = router 0.00025 + shield 0.000375 + ranker 0.003 + writer 0.0091 + support check 0.00042 + suggestions 0.00043 = $0.0136.
- Path B adds the plan and 8 ranker requests. Path E has no ranker. Paths C1, D, F and G = router + shield + suggestions. Path C2 adds the ranker. Path H = router + shield.
- Not counted: the question embedding (under $0.00001), cache writes (under $10 a month) and the personal-data check ($1.00 for each 1,000 text records in the first price tier; see [azure-stack.md](azure-stack.md)).

### 9.6 Monthly cost

| Item | Lower-cost | Higher-quality | Arithmetic |
|---|---|---|---|
| Questions | $6,000 | $13,100 | 1.0 million × weighted cost |
| Search | $1,227 | $1,227 | One unit = $0.336 × 730 = $245. Primary 3 units = $736. Standby 2 units = $491 |
| Loading new content | $193 | $210 | See below |
| Sampled re-judging | $600 | $600 | 1,000 a day × $0.03 × 20 days |
| Gate runs | $492 | $492 | 4 runs × 4,100 cases × $0.03, upper bound |
| Platform allowance | $6,000 | $6,000 | Assumption for compute, database, gateway, storage and monitoring. A quote replaces it in phase 0 |
| **Total** | **$14,512, about $14,500** | **$21,629, about $21,600** | |
| **Per question** | **$0.0145** | **$0.0216** | |

- The higher-quality configuration costs about $7,100 a month more.
- At 12 million passages each service needs a second partition: 5 more units × $245 = $1,226 a month.
- Re-judging one answer: (12,000 × 2.20 + 300 × 11.00) ÷ 1M = $0.03.
- Loading, in-house: 15,000 ÷ 12 = 1,250 documents × 12 pages (assumption) = 15,000 pages a month. Parse and context 15,000 × $6 ÷ 1,000 = $90. Charts $12, tables $1, summaries $17 or $34, summary checks $1, embedding $2. Total $123 or $140.
- Loading, filings: 270 × 400 ÷ 12 = 9,000 pages × $6 ÷ 1,000 = $54. Shield 22,500 passages × $0.000675 = $15. Embedding $1. Total $70.

### 9.7 One-off load cost

Unit costs:

| Item | Cost | Arithmetic |
|---|---|---|
| Parse | $5 per 1,000 pages | |
| Context | $1 per 1,000 pages | |
| Chart description | $0.001925 | (1,000 × 1.10 + 150 × 5.50) ÷ 1M. The image token price is unverified |
| Table description | $0.000165 | (1,000 × 0.11 + 100 × 0.55) ÷ 1M |
| Document summary | $0.01375, or $0.0275 on the higher-quality writer | (10,000 × 1.10 + 500 × 5.50) ÷ 1M |
| Summary check | $0.00084 | |
| Shield | $0.000675 a passage | 1.8 text records × $0.000375 |

Assumptions: 0.4 charts and 0.4 tables a page; an embedded passage of 450 tokens, or 1,800 characters.

| Load | Cost | Arithmetic |
|---|---|---|
| In-house: 40,000 reports, 480,000 pages | About $3,900, or $4,500 with the higher-quality writer | Parse 2,400 + context 480 + charts 192,000 × 0.001925 = 370 + tables 32 + summaries 550 (or 1,100) + summary checks 34 + embedding 540 million tokens × 0.143 = 77 |
| Launch external scope: 891,000 passages | About $1,000 to $2,900 | Upper bound, 372,600 pages as PDF: parse 1,863 + context 373 + tables 25 + shield 601 + embedding 57. Lower bound: filings on the digital path |
| Third-party research: 3.9 million passages | About $15,300; 108 hours | Parse 7,800 + context 1,560 + charts 1,201 + tables 103 + shield 2,633 + embedding 251 + summaries 1,788. Only after the licence check |

### 9.8 Reserved capacity rule

A provisioned throughput unit (PTU) is a fixed block of model capacity. One unit gives 3,000 normalized tokens a minute for `gpt-6-sol`. The weights are input 1.0, cached input 0.05 and output 5.0. They are published for `gpt-6.1-sol` and used here as a proxy.

- Normalized tokens per question, higher-quality: 0.24 × 14,275 + 0.03 × 17,775 + 0.044 × 12,775 + 0.015 × 14,275 = 4,735. Path A is 12,700 + 1,500 × 0.05 + 300 × 5 = 14,275.
- Busiest hour: 120 × 4,735 = 568,200 a minute ÷ 3,000 = 190 units, in steps of 5.
- Cost: 190 × $286 = $54,340 a month in the US data zone, or 190 × $312 = $59,280 in the EU data zone.
- Pay-as-you-go writer spend: 1.0 million × (0.24 × 0.0316 + 0.03 × 0.0393 + 0.044 × 0.0283 + 0.015 × 0.0316) = about $10,500 a month.
- Use: demand of 4,735 million normalized tokens a month ÷ capacity of 190 × 3,000 × 60 × 730 = 24,966 million = 19%.
- Break-even: one unit at $286 buys 131.4 million normalized tokens, worth 131.4 × $2.20 = $289 on pay-as-you-go. A reservation pays only at 99% use.

**Rule.** No reserved capacity at launch. Cost never justifies it. Its only reason is speed: the published speed targets apply to provisioned deployments only. Buy it only when the weekly speed run fails twice in a row and the cheaper levers are used up: shorter prompts, fewer passages, and priority processing.

- Priority processing costs twice the token price, so it adds about $10,500 a month. It works for `gpt-6-sol` in the US data zone only and can be silently downgraded.
- If reserved capacity is bought, start with the 15-unit minimum ($4,290 a month US, $4,680 EU). Set native spillover to a Data Zone Standard deployment of the same model and version.
- Same-zone spillover is not enforced by any published rule, so the team sets and tests the target.
- A 15-unit block carries 45,000 ÷ 568,200 = 8% of the busiest hour.

**EU data zone.** `gpt-6-sol` and `gpt-6.1-terra` are not offered as EU Data Zone Provisioned, and priority processing is not offered there. In an EU data zone the speed gate has no paid fallback for these writers.

**Quota.** Burst of 600 questions a minute × 4,733 writer tokens = 2.84 million tokens a minute. Request 3 million tokens a minute for the writer deployment and the same for the small model.

## 10. Migration and delivery phases

### 10.1 Migration (D8)

- **Moves:** source files; catalogue attributes, cleaned and typed; rating, price target and estimates history; the glossary.
- **Does not move:** old passages and vectors, because the old link from file to index cannot be traced. Every document is parsed again.
- Compliance enters the restricted list by hand (D5).
- Old conversations are exported once to write-once storage and not shown in the new application (assumption; compliance confirms).
- One migration run goes through the loading pipeline. The coverage count and sampled fact comparisons verify it.
- The old stores go read-only at rollout and are retired 3 months later.

### 10.2 Phases

The team has up to 5 engineers.

| Phase | Weeks | Delivers | Exit |
|---|---|---|---|
| 0 Foundations | 1 to 3 | Owner decisions; landing zone; parser bake-off; 100,000-passage sample; labelling starts | Blocking questions answered; sample measured |
| 1 Content | 4 to 8 | Loading pipeline, indexes, structured data, retrieval function, lookup paths | 99.5% coverage of in-house reports |
| 2 Answers | 9 to 12 | Writer, checks, ledger and records, admin application, suggestions | Gate passes on the test set |
| 3 Pilot | 13 to 20 | About 200 users of mixed roles; public external content; tuning; load test | Gate passes on held-out questions and on the load run |
| 4 Rollout | 21 to 24 | 5,000 users in waves | Old stores read-only |

The pilot starts in week 13: 13 × 7 = 91 days, about 3 months.

## 11. Open questions and unverified items

These questions for the product owner affect this document. Each has a default, so design can go on. Two owner decisions in [../intent.md](../intent.md) are also still open: where models may run, and the budget.

| ID | Tag | Question | Default and reason |
|---|---|---|---|
| NQ1 | Blocking | What counts as "first words within 2 seconds"? | A code-written source line. The first checked sentence takes 2.6 s by budget. Unchecked model text breaks D7 |
| NQ2 | Important | The stronger writer with reasoning misses the 10-second target. What gives? | Use it with reasoning off. It meets the budget at no extra cost |
| NQ3 | Important | Which configuration at launch? | The bake-off decides: higher-quality only for a gain of 2 points. It costs about $7,100 a month more, so it must earn it |
| NQ5 | Blocking | If compliance approval of D2 is late, what opens at the pilot? | Drafts and notes stay off. Trust first. The switch opens them later with no rebuild |
| NQ6 | Blocking | When is the 7-year retention policy locked? | Unlocked in the pilot, locked before rollout. A lock cannot be shortened, and legal must confirm the period first |
| NQ7 | Blocking | Who holds the encryption keys? | Microsoft-managed keys, unless firm policy demands customer-managed keys on search, storage and database. On search the choice is final at creation, and a lost key makes the index unusable |
| NQ11 | Important | How do drafts and notes arrive? No central store exists | None at the pilot; authors upload at rollout. It keeps the pilot small |
| NQ12 | Important | What does the personal-data check do on a hit? | Block the question with a notice. The reference product had the check off |
| NQ13 | Later | When does third-party research load? | After the licence check and after rollout. About $15,300 and 108 hours once cleared |

Not verified. Each item has a test in phase 0 or the pilot: disk use per passage; parser accuracy and speed; support check accuracy; pay-as-you-go speed; search queries per second; same-zone spillover; image token price; price of the personal-data check; availability of other embedding models in the data zone; parsing of structured output as it streams.

Not verified for the web front end (section 4.3a): server-sent events through the Application Gateway. The first build settled the other points. The front end builds in seconds. Its first load is 605 kB, about 156 kB as sent. The PDF viewer opens at a given page. The Bootstrap version is 5.3.9.

## 12. Related documents

| Document | Covers |
|---|---|
| [../intent.md](../intent.md) | Product intent, decisions D1 to D11, launch gate, owner questions |
| [adr/0001-target-architecture.md](adr/0001-target-architecture.md) | Architecture decision record: choices, alternatives and reasons |
| [retrieval.md](retrieval.md) | Splitting, embedding, index design, retrieval patterns, paths, answer checks |
| [suggestions.md](suggestions.md) | Suggestion engine |
| [nfr.md](nfr.md) | Non-functional requirements and how each is measured |
| [azure-stack.md](azure-stack.md) | Azure services, their sizes, the monthly cost and the ways to lower it |
| [quality.md](quality.md) | Output quality checks, test packs and the launch gate |
| [governance.md](governance.md) | Roles, change control, records and regulatory items |
| [maintenance.md](maintenance.md) | Tasks, runbooks, model retirements, index rebuilds, trigger list |
