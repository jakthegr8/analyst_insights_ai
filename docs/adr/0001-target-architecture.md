# ADR 0001: Target architecture for Analyst Insights AI

| Field | Value |
|---|---|
| Status | Proposed |
| Date | 2026-12-20. Addendum for the narrow first release: 2026-12-22 (section 11a). Addendum for the web front end: 2026-12-23 (section 11c). Addendum for access by role and for economics and FICC research: 2026-12-23 (section 11d) |
| Owner | Product owner (to be named) |
| Scope | The whole target architecture: retrieval, answer checks, compliance controls, platform, cost |
| Detail | [Architecture](../architecture.md), [retrieval](../retrieval.md), [suggestions](../suggestions.md), [non-functional requirements](../nfr.md), [quality](../quality.md), [governance](../governance.md), [maintenance](../maintenance.md), [intent](../../intent.md) |

Reading notes:

- Prices are list prices in US dollars on 2026-12-20.
- "Assumption" marks a value chosen without a source. "Starting value" marks a value that tuning will change.
- A **document** is one loaded item. A **passage** is one unit of a document in the search index. A **collection** is a group of documents with one access switch. The **writer** is the model that writes answers. The **router** is the small model call that classifies a question. A **decline** is a reply that says the assistant cannot answer.
- RAG means retrieval-augmented generation. GA means generally available.

## 1. Context

### 1.1 Product goal

Analyst Insights AI answers research questions for about 5,000 signed-in staff. It searches the firm's content first and answers only from what it finds. Every claim carries a citation. It also summarises reports, looks up ratings, price targets and estimates, explains terms and suggests next questions.

It replaces an existing assistant, called "the reference product" here. The reference product works, but it cannot be trusted enough for wide use. The [intent](../../intent.md) puts trusted answers first, even if the assistant declines more often (decision D7).

### 1.2 Gaps of the reference product

A review found nine gaps. The intent lists the same findings in eight rows. This record uses nine.

| # | Gap | Effect |
|---|---|---|
| 1 | No restricted-list control on the chat path | Content about a restricted company can be shown |
| 2 | Personal-data check off | Questions are not screened for personal data |
| 3 | Idle conversations deleted; no durable record | No record for supervision or audit |
| 4 | A model wrote the database queries | Wrong or unsafe queries. Numbers cannot be trusted |
| 5 | One shared database with no types and no owners | Unreliable lookups. Nobody answers for data quality |
| 6 | A long chain of services with several model calls per question | Slow answers, many points of failure, high run cost |
| 7 | No evaluation and no usable feedback loop | Nobody can say how good the answers are |
| 8 | Only a small share of reports processed; a parsed file could not be traced to its index entries | Answers miss most of the research |
| 9 | Shared secrets | Weak security between services |

Three facts about the content also shape the design:

- A share of in-house reports is published as web pages, not as PDF files.
- Analysts already write key points and summaries for many reports.
- Publishers replace files after publication and withdraw reports.

### 1.3 Constraints

| Constraint | Source |
|---|---|
| About 5,000 signed-in staff, every role | D1 |
| Single sign-on. All signed-in users read all content. One switch per collection. Changed on 2026-12-23: access follows the role (section 11d) | D2 |
| Content: published reports, structured facts, drafts and notes, external content | D3 |
| Web application only | D4 |
| Restricted list kept by hand in an admin screen | D5 |
| Conversations and audit trail kept 5 to 7 years on write-once storage | D6 |
| Trusted answers first; a launch gate | D7 |
| Clean break: new stores, one migration | D8 |
| Suggestions use role and coverage list. No individual click tracking | D9 |
| All on Azure | D10 |
| Search first, then answer. No model is trained to hold report facts | D11 |
| The design stays neutral about the model supplier | Intent, constraints |
| Numbers come from structured data or a cited passage, never from the model's memory | Intent, constraints |
| The team has up to 5 engineers. The pilot starts in about 3 months | Intent defaults |

Not decided yet: where the models may run (intent question Q22) and the monthly budget (Q43).

### 1.4 Planning volumes

These are rounded planning figures. They are assumptions until confirmed.

| Figure | Value |
|---|---|
| Users | 5,000 |
| Questions | 50,000 a day; about 2 a second in the busiest hour; bursts to about 10 a second |
| Questions a month | 1.0 million (12 million ÷ 12) |
| In-house published reports | about 40,000 |
| Third-party reports in the catalogue | about 130,000 |
| New reports a year | 5,000 to 15,000 (assumption) |
| Covered companies | about 270 (proxy) |
| Estimates feed | about 40 million rows; may be a rolling window; live rows are far fewer |
| Rating history | about 140,000 rows |
| Passages | about 1.2 million in-house; about 5 million with third-party research; size for 5 to 12 million |
| Launch scope | 2.1 million passages |
| Question-and-answer records | about 12 million a year |

No usage logs exist. The question mix below is an estimate. The split inside each band is an assumption. Pilot logs replace these figures.

| Question type | Share | Path |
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

## 2. Decision drivers

The "Weight" column gives the order of precedence that the design states. The numeric weights used to score the options are in section 4. The first two rows are the stated rule: when simplicity and trust conflict, trust wins; when two options are equal on trust, the simpler wins.

| # | Driver | Source | Weight |
|---|---|---|---|
| 1 | Trust: decline rather than guess. Code owns access, the restricted list, numbers, links and release | D7, D11 | First. Wins every conflict |
| 2 | Few parts that a team of up to 5 can run | Design principle | Second. Breaks ties when trust is equal |
| 3 | Compliance control: restricted list, collection switches, records for 7 years | D2, D5, D6 | Must hold. Fail closed |
| 4 | The launch gate: quality, coverage, freshness, speed, records | Intent, launch gate | Must pass before the first release |
| 5 | GA features only on the live path | Design principle | Hard rule |
| 6 | Supplier-neutral: every model sits behind one interface | Intent; Q22 is open | Hard rule |
| 7 | All on Azure, inside one approved data zone; clean break | D10, D8 | Hard rule |
| 8 | Cost per question | Q43 is open | Reported monthly, not capped. An optional part stays only for a gain of 2 points or more on a headline metric |

## 3. Options considered

### 3.1 Four design options

A design review scored four options.

| Option | Name | Shape |
|---|---|---|
| A | Baseline | Two deployable units. Search, database, file storage, a cache and a message queue. Passages of 200 to 400 tokens with parent sections. One repair attempt when a check fails. Older reports stay searchable at lower rank |
| B | Simplicity-first | One container image run as two units. One search index and one database. No cache, no message queue, no API gateway. Each part left out has a trigger that adds it |
| C | Quality-first | One service with a router and seven paths. Three indexes. The writer returns claims and each claim is checked. 10 or 20 passages to the writer. Large test packs |
| D | Risk-first | Three units, one of them a separate control service, plus an outbound firewall. A policy filter built from a live snapshot. Three indexes by risk class. A ledger write before release. A writer without tools |

### 3.2 Alternatives rejected inside the design

These are retrieval and product patterns. Every option above had to take a position on them.

| Alternative | What it is |
|---|---|
| Microsoft-managed Copilot-style RAG as the whole product | A managed assistant licensed per user |
| Naive RAG | Fixed-size pieces, vector search only |
| Agentic retrieval for every question | A model plans sub-queries and calls tools in a loop |
| Graph RAG at launch | A graph of entities and themes over the whole corpus |
| Fine-tuning | Training a model to hold report facts |
| Model-written database queries (text-to-SQL) | A model writes the query for each question |
| Keeping the reference product's shape | The chain of services, the shared database and the existing index |

## 4. Scores

A design review scored four options. Three reviewers scored each option from 1 (poor) to 10 (excellent) on seven criteria: one reviewer for engineering and operations, one for retrieval quality, one for compliance and security. Each reviewer's scores were combined with the weights below, and the table shows the mean of the three weighted scores. The record keeps the mean per option, not the score per criterion.

| Criterion | Weight |
|---|---|
| Trust: correct, cited answers and safe declines | 30% |
| Compliance control | 15% |
| Fit to the intent and its decisions | 15% |
| Operability by a small team | 15% |
| Scale | 10% |
| Cost | 10% |
| Strength of evidence | 5% |

| Rank | Option | Mean score | Gap to the top |
|---|---|---|---|
| 1 | D Risk-first | 7.53 | |
| 2 | B Simplicity-first | 7.52 | 0.01 |
| 3 | C Quality-first | 7.27 | 0.26 |
| 4 | A Baseline | 4.08 | 3.45 |

How to read this:

- The top two are 0.01 apart. That gap is too small to rank them. The scores do not pick a winner between D and B.
- C is 0.26 below the top. It is close, not beaten.
- Only the baseline is clearly behind.

## 5. Decision

We build a blend, not one option. It takes the controls of the risk-first option (7.53), the platform of the simplicity-first option (7.52), and the claim format and test packs of the quality-first option (7.27). The top two are strong in different places. Trust parts come from the risk-first option. The platform is the simpler one wherever trust is equal.

The blend itself was not scored. Its case rests on the reasons in section 6, not on a score of its own.

The design in five points:

1. **Retrieval.** The main path is advanced RAG: hybrid search, a ranker and hard filters over passages that follow document structure. Ratings, price targets and estimates come from typed database lookups. A summary of one document comes from a stored summary or from the whole document in the prompt. Comparisons use a typed plan that code validates.
2. **Trust.** The writer returns claims, each tied to a passage or a fact. Code inserts every structured number and checks each sentence before the user sees it. An evidence gate declines when search finds too little.
3. **Compliance.** Six enforcement points apply the restricted list from a policy snapshot at most 60 seconds old. One switch per collection controls access by role. Every released block goes to a ledger first. One write-once record per turn is kept for 7 years.
4. **Small platform.** One container image runs as three container apps: application, worker and admin application. There is one database, one search service plus a standby, and pay-as-you-go models. The live path uses GA features only.
5. **Cost.** At 1.0 million questions a month the lower-cost configuration costs about $14,500 a month ($0.0145 a question). The higher-quality configuration costs about $21,600 ($0.0216 a question).

Pattern per question type. Budgets are seconds at the 95th percentile. Costs are per question, lower-cost / higher-quality. Every step time is an assumption.

| Path | Question type | Pattern | Share | Budget | Cost |
|---|---|---|---|---|---|
| A | Report question | Advanced RAG | 24% | Source line 1.15; first checked sentence 2.6; full answer 7.1 | $0.0136 / $0.0361 |
| B | Multi-step | Typed plan of at most 4 steps over advanced RAG and structured lookups | 3% | 13.9; limit 30 | $0.0247 / $0.0497 |
| C1 | Report finding by attributes | Structured lookup on the catalogue | 13.5% | 0.8 | $0.0011 |
| C2 | Report finding by topic | Advanced RAG over key points, summaries and titles | 13.5% | 1.15 | $0.0041 |
| D | Summary, stored | Stored summary | 17.6% | 0.8 | $0.0011 |
| E | Summary, custom | Long-context answering, capped at 60,000 tokens | 4.4% | 11.85; target 20 | $0.0160 / $0.0302 |
| F | Coverage fact | Structured lookup from a fixed set | 12% | 0.8 | $0.0011 |
| G | Definition | Glossary, then advanced RAG, then decline | 3.5% hit; 1.5% miss | 0.8 on a hit | $0.0011 on a hit; path A cost on a miss |
| H | Small talk and sensitive | Fixed replies | 7% | 0.7 | $0.0006 |

The weighted cost per question is $0.0060 (lower-cost) or $0.0131 (higher-quality) before search, loading, sampling and platform costs.

Two writer configurations are priced. Both run the writer with reasoning off.

| Role | Lower-cost | Higher-quality |
|---|---|---|
| Router, plan, suggestions, table descriptions | `gpt-6-luna` | Same |
| Writer | `gpt-6.1-terra` | `gpt-6-sol` |
| Passages to the writer, path A | 10 | 20 |
| Support check | `Microsoft-Decision-1.1` | Same |
| Embedding | `text-embedding-3-large` at 1,024 dimensions | Same |

These models are the priced reference. Any model that passes the gate can fill a role.

Not built at launch: a message queue, a cache, an API gateway, reserved model capacity, a fast lane for loading, agentic retrieval, query rewriting, a graph index and an outbound firewall. Each has a named trigger (section 9).

Details: [architecture](../architecture.md), [retrieval](../retrieval.md), [suggestions](../suggestions.md), [quality](../quality.md).

## 6. Why this architecture is the best fit

### 6.1 Gap by gap against the reference product

| # | Gap | What the design does | Evidence or test |
|---|---|---|---|
| 1 | No restricted-list control on the chat path | Six enforcement points: the question; the search filter; the screen after search; the typed lookups; each sentence before release; history, stored summaries, suggestions and starters on every turn. The application reloads the policy snapshot every 10 seconds. If its copy is older than 60 seconds, it declines every question | A pack of 3,000 generated cases must show nothing: 0 of 3,000, which bounds the leak rate under 0.1%. Canaries run at start-up and every hour. A failure switches the assistant to decline mode |
| 2 | Personal-data check off | A personal-data check runs on each question, in parallel with the router. Government identifiers and bank or card numbers block the question | Telemetry holds no question or answer text. Chat tables purge after 13 months (starting value) |
| 3 | Idle conversations deleted; no durable record | Before a block reaches the browser, one transaction writes its text and appends a hash-chained row to the ledger. No ledger write, no release. One immutable record per turn is kept for 7 years, with legal hold | A sweep every 5 minutes writes any missing record. A daily count checks ledger turns, record files and the manifest. Storage: 240 GB a year, 1.68 TB after 7 years, at 20 KB a turn (assumption) |
| 4 | A model wrote the database queries | Typed lookups from a fixed set: current rating, rating history, price target, estimate, estimate revisions, coverage list. Code writes the answer with its "as of" date and link | The numbers pack must pass 300 of 300, which bounds the error rate under 1%. Budget 0.8 seconds, $0.0011 a question |
| 5 | One shared database with no types and no owners | One database with eight schemas of typed tables. Each schema has one owner and one writing identity | Only the admin application can write policy and reference tables |
| 6 | A long chain of services with several model calls per question | One container image runs as three container apps. Code runs each path. Paths C1, C2, D, F, G on a hit and H use no writer call. They carry 13.5 + 13.5 + 17.6 + 12 + 3.5 + 7 = 67.1% of the planning mix | Lookup paths have a budget of 0.7 to 1.15 seconds. Note: the standard path still makes four model calls (router, writer, support check, suggestions). The gain is fewer services and fewer writer calls, not fewer calls on a report question |
| 7 | No evaluation and no usable feedback loop | Six test packs and a release gate. The gate uses the one-sided 95% lower confidence bound, not the observed rate. The full gate runs weekly and on every class 2 or 3 change | Grounded answers need 340 of 350 (97.1%). On the observed rate 333 of 350 would pass, with a true rate that may be under 95%. A stronger model re-judges 1,000 answers a day (2%). Thumbs and a reason are stored with the turn |
| 8 | Only a small share of reports processed; no trace from file to index | One pipeline loads every document. Every passage carries `document_id`, `version` and `load_job_id`. The passage count in the index must equal the manifest. Web-page reports use a digital parse path | Coverage target: at least 99.5% of in-scope reports searchable, counted daily. Every failure has a row with a reason. Without the digital path the 99.5% target cannot be met |
| 9 | Shared secrets | Managed identities everywhere. No keys and no shared secrets. Each container app has its own identity. Every data service has a private endpoint | A policy scan in the release pipeline checks for shared secrets and public data endpoints |

### 6.2 Option by option against the four design options

| Option | Score | What the decision takes from it | What the decision leaves out, and why |
|---|---|---|---|
| D Risk-first | 7.53 | The controls: policy snapshot, six enforcement points, three indexes by risk class, sentence release, ledger before release, a writer without tools, fail closed | The separate control service and the outbound firewall: an admin container app from the same image gives equal trust with fewer parts. The stronger writer with reasoning: with 200 reasoning tokens (assumption) its first sentence arrives at 5.9 seconds and its full answer at 10.4 seconds, so both speed targets miss. Its default of drafts for research roles only: that departs from D2 as written, so every collection starts off instead |
| B Simplicity-first | 7.52 | The platform: one image, the database as the loading queue, no cache, no API gateway, no message queue, and a trigger for each part left out | The single index. Three indexes by risk class mean a filter bug cannot cross classes, removing a reader role is a hard stop, and each class gets its own 50 reranked passages. The price is $0.001 per extra query |
| C Quality-first | 7.27 | The claim format and the test packs | Its recency rule, "the newest report of the same type wins": that is a business rule nobody confirmed. The design uses a 12-month window with one labelled fallback. Twenty passages to the writer are not assumed: they stay only for a gain of 2 points or more |
| A Baseline | 4.08 | Parts that the chosen design also has: fixed lookups, no model-written queries, three indexes with one schema | The cache of answers: a cached answer bypasses per-user filters. The message queue: the load is 63 documents a day. Passages of 200 to 400 tokens with parent expansion: in one study a parent-child retriever scored 0.13 page recall against 0.34 for plain vector search. The repair attempt: it adds delay and gives a wrong sentence a second chance to pass. Older versions kept at lower rank: deleted passages cannot leak |

Plain statement on the scores: D and B are 0.01 apart, so the score does not choose between them. The choice of D's controls rests on driver 1 (trust wins conflicts). The choice of B's platform rests on driver 2 (the simpler wins when trust is equal). C scored 0.26 lower, yet its claim format is the base of every run-time check. Taking parts from all three is the reason no single option was chosen.

### 6.3 Against the alternatives rejected inside the design

| Alternative | Verdict | Evidence | Why |
|---|---|---|---|
| Microsoft-managed Copilot-style RAG as the whole product | Rejected | $30 per user per month: 5,000 × 30 × 12 = $1.8 million a year. The managed "On Your Data" feature retired on 2026-10-14. The design's run cost is about $14,500 to $21,600 a month | The firm cannot control splitting, filters, release checks, restricted-list points or the record format. Control is the reason. Cost is secondary |
| Naive RAG | Rejected | 65.3% on a finance benchmark in 2026; 19% on a shared index in 2023 | It misses tickers and exact terms. It has no filters and no decline rule |
| Advanced RAG (chosen for text questions) | Chosen | Recall at 5 of 0.816 against 0.587 for vector search alone. Filters lifted accuracy from 62% to 76% | Best measured recall for text facts |
| Agentic retrieval for every question | Not on the live path | It is GA at minimal, low and medium effort. Its stored filter is preview, so a request without a filter returns unfiltered results. An alias cannot be its target. No latency figure is published | It fails open on access. Multi-step questions are 3% of the mix and use a typed plan of at most 4 steps. The model never sees results and then asks for more, so nothing loops |
| Graph RAG at launch | Deferred | It wins 72 to 83% of comparisons on comprehensiveness for corpus-wide theme questions | No question type in the mix needs it. The trigger is theme questions passing 5% of logged questions (assumption) |
| Fine-tuning | Excluded | No figure. Training a model on report facts is excluded by D11, and the evidence agrees | Model knowledge is never a source. Numbers must match structured data 100% |
| Model-written database queries | Rejected | Accuracy is now high | No one reviews each query, and access rules move into the model. It was gap 4 of the reference product. Fixed, parameterised queries are complete, exact and auditable |
| Long-context answering for every question | Used for one case only | 79% against 50% for RAG on single documents. RAG leads by 3.68 points at 128,000 tokens | Chosen for custom summaries of one document, capped at 60,000 tokens. It is not the main path |
| Keeping the reference product's shape | Rejected | Not scored. D8 requires a clean break | Gaps 4, 5, 6, 8 and 9 are structural. Old passages and vectors do not move, because the old link from file to index cannot be traced. Every document is parsed again |

Other evidence behind the design:

- A model judge accepted 87 wrong numbers that a rule checker rejected. So code checks numbers.
- Claim-level checks cut unsupported statements by 68% in one self-reported study.
- For tables, number match was 22.2% with a summary alone and 39.5% with the original context. So the index holds both.
- Time decay cut relevant hits by about 17 points in one study. So filters handle recency, not ranking.
- Reserved model capacity would need 190 units at $54,340 a month (US data zone) and run at 19% use. Break-even is 99% use. Pay-as-you-go writer spend is about $10,500 a month.

### 6.4 Where the case is weak

- The top two options are 0.01 apart. The blend was not scored.
- The drivers in section 2 carry no numeric weights, and no score per criterion was recorded.
- No public study uses sell-side research reports. The test set is the only direct evidence. Every effect size above comes from other material.
- Every step time is an assumption. Pay-as-you-go deployments have no speed floor. The pilot load test replaces these figures.
- The question mix is an estimate with no usage logs behind it.
- There is no accuracy evidence for the support check model in this use. A bake-off on 200 double-labelled answers decides.
- The first checked sentence takes 2.6 seconds by budget. The 2-second gate passes only if the code-written source line counts as "first words" (question NQ1).

## 7. Consequences

### 7.1 Good

- Nothing unchecked reaches the browser. Each sentence passes ten checks, then the ledger, then release.
- Controls fail closed. No fresh policy, no ledger write or no gated model means no answer.
- A restricted-list change or a withdrawal takes effect within 60 seconds.
- Compliance changes a collection switch with no rebuild.
- Few parts: three container apps from one image, one database, one search service plus a standby.
- The search indexes rebuild from stored passage files. A schema change needs no new parse and no new embedding.
- About two thirds of the planning mix (67.1%) is answered without a writer call, in about a second by budget.
- Run cost is about $14,500 or $21,600 a month. No reserved capacity is bought.
- A model or supplier can change behind one interface, through a class 3 change with a full gate run.
- The index holds 9.3 million passages on one partition. Launch scope is 2.1 million.

### 7.2 Bad

- The assistant declines more often. Dropped sentences shorten answers. After two dropped sentences an answer stops. D7 accepts this.
- Text arrives later than a raw stream. The first checked sentence is at 2.6 seconds by budget, against a 2-second gate.
- Speed is not guaranteed. Pay-as-you-go has no speed floor. In an EU data zone the speed gate has no paid fallback for these writers.
- The stronger writer with reasoning is excluded on speed.
- Three indexes cost more ranker requests: $0.003 for one search of three indexes, and 1.41 ranked requests a question.
- No cache of answers exists, so every question pays its full cost.
- A region loss can lose the last minutes of records. The target is at most 15 minutes. That conflicts with the launch gate's 100% of records. It is an open point: compliance must accept this in writing.
- Fail closed cuts both ways. A stale policy snapshot or a ledger outage stops every answer.
- Versions are pinned. A missed retirement date stops the service.
- Multi-step questions are capped at 4 steps. Corpus-wide theme questions are not served well.
- The test set needs expert labelling: 500 core questions, 250 of them double-labelled.
- The restricted list is still kept by hand. The 60-second effect starts only when an officer enters the change.

### 7.3 Neutral

- All services are on Azure, inside one data zone. The application is web only.
- Two writer configurations are priced. A bake-off decides which one launches: the higher-quality one must gain 2 points to earn about $7,100 a month more.
- Every collection starts off. Compliance records the D2 decision per collection before launch.
- In-house published reports are not scanned by the shield. They passed supervisory approval, and a false alarm would cut coverage.
- Thresholds are starting values. Each ranker change re-sets the evidence gate values on the test set.
- Old conversations are exported once to write-once storage and not shown in the new application (assumption; compliance confirms).
- Delivery is planned over 24 weeks. The pilot starts in week 13 with about 200 users of mixed roles.

## 8. Risks and mitigations

These IDs belong to the design's risk register. The intent keeps its own list, R1 to R18. See [governance](../governance.md).

| ID | Risk | Mitigation | Owner |
|---|---|---|---|
| R1 | The speed gate fails: pay-as-you-go has no speed floor | Reasoning off; load test in the pilot; cheaper levers first (shorter prompts, fewer passages, priority processing), then reserved capacity | Engineering lead |
| R2 | Where models may run is undecided; an EU data zone has fewer speed fallbacks | One model interface; decide in phase 0 | Product owner |
| R3 | Drafts and notes expose unpublished views | Collections start off; draft banner; a draft is never a number source; 10% of answers that cite drafts are reviewed (starting value); compliance decision | Compliance |
| R4 | The parser misreads multi-column pages | Bake-off on 40 in-house reports; coverage count; review items | Engineering lead |
| R5 | No usage logs: mix, volume and cost may differ | Log from day one; re-plan after the pilot | Product owner |
| R6 | Support check accuracy is unknown | Bake-off; code checks numbers; daily sample | Model-risk owner |
| R7 | Disk use per passage is unverified | 100,000-passage sample | Engineering lead |
| R8 | The lower-cost writer retires on 2027-10-26 | Daily retirement job; work on the replacement starts by 2027-06-28; gate on the replacement | Engineering lead |
| R9 | A region loss can lose up to 15 minutes of records | Written acceptance, or a stricter design | Compliance |
| R10 | Licences for external content are unclear | The licensed collection stays off | Content owner |
| R11 | Labelling the test set is slow | Start in phase 0 | Model-risk owner |
| R12 | The ranker scale shifts on a model update | Re-set the gate values; weekly gate run | Engineering lead |

## 9. What would make us revisit this decision

Parts left out, and the trigger that adds each one:

| Part left out | Trigger |
|---|---|
| Agentic retrieval; query rewriting | The feature and its filter are GA, and it gains 2 points on the gate |
| Graph index | Corpus-wide theme questions pass 5% of logged questions (assumption) |
| Reserved model capacity | The weekly speed run fails twice in a row and the cheaper levers are used up. Start with the 15-unit minimum: $4,290 a month in the US data zone, $4,680 in the EU data zone |
| Fast lane for loading | The freshness target fails. Only for in-house published reports, never for tables or numbers |
| Second search partition | Disk passes 112 GB, or 6.5 million passages |
| Message queue | A second consumer, or a loading volume the database queue cannot serve |
| Cache, never a cache of answers | A measured speed or cost problem |
| API gateway | A second application shares the model quota |
| Outbound firewall | The firm's network standard demands it |

Events that reopen the decision itself:

- The launch gate fails on the test set or on the load run.
- Pilot logs show a question mix far from section 1.4. Cost, capacity and the pattern per question type are then re-planned.
- The answer to Q22 puts the models in an EU data zone, where the priced writers have no reserved or priority option.
- A budget is set (Q43) below the modelled cost.
- A phase 0 test fails: the parser bake-off, the support check bake-off (it must catch at least 90% of unsupported claims and reject at most 10% of supported ones, starting values), or the disk measurement.
- The structured output cannot be parsed as it streams. The fallback is one claim per line.
- NQ1 is answered so that the first checked sentence must arrive within 2 seconds.
- Compliance does not accept the 15-minute record loss on a region failure.
- A pending rule proposal on record keeping, dated 2026-12-10, changes which AI outputs are records.

## 10. Sub-decisions

| ID | Decision | Choice | Alternatives | Why the choice wins |
|---|---|---|---|---|
| B1 | Base design | Controls of the risk-first option (7.53) on the platform of the simplicity-first option (7.52), with the claim format and test packs of the quality-first option (7.27) | Any one option alone | The top two are 0.01 apart and strong in different places. Trust parts come from the top-ranked one. The platform is simpler where trust is equal |
| B2 | Retrieval pattern | Advanced RAG, structured lookups, long context for one document, typed plan | Naive RAG, managed Copilot, agentic retrieval, graph RAG, text-to-SQL | Section 6.3 |
| B3 | Index layout | Three indexes by risk class, one schema | One index with six collections | A filter bug cannot cross classes. Removing a reader role is a hard stop. Each class gets its own 50 reranked passages. Cost: $0.001 per extra query |
| B4 | Vectors | 1,024 dimensions, scalar quantization, originals kept | 3,072 with binary quantization; an older model fixed at 1,536 | One partition holds 9.3 million passages. The challenger must gain 2 points |
| B5 | Passages and extra units | Structure-aware, 400 to 800 tokens; analyst key points; one document summary | Fixed, semantic or proposition splitting; section summaries; context line | Evidence on splitting (see [retrieval](../retrieval.md)). The extras have no measured gain yet |
| B6 | Parser | Content Understanding after a bake-off; digital path for web pages | Document Intelligence layout | Half the price, and it describes figures |
| B7 | Loading queue and fast lane | Database queue; no fast lane | Service Bus with Event Grid; index before tagging | 63 documents a day. Unscanned content must not be searchable |
| B8 | Question embedding | In the application | Inside the search service | A failure there fails the whole query |
| B9 | Writer output and numbers | Structured claims, no tools; code inserts and checks numbers | Free text with inline citations; a model judge for numbers | Code can check each claim. A judge accepted 87 wrong numbers |
| B10 | Support check | `Microsoft-Decision-1.1` behind an interface, confirmed by bake-off | Platform groundedness detection; the writer as judge | The first is preview and retiring. No accuracy evidence exists, so the bake-off decides |
| B11 | Streaming | Sentence release; source line as first words; failed sentences dropped; no repair call | Stream unchecked text; no streaming; repair call | Unchecked text breaks D7. No streaming fails the 2-second gate. A repair call adds delay and no trust |
| B12 | Multi-step | Typed plan, at most 4 steps, validated by code | Agentic loop; Azure agentic retrieval | Nothing loops, and the access filter cannot be skipped |
| B13 | Recency | Filters and labels; 12-month window with one labelled fallback; replaced versions deleted | Time decay; "the newest report of the same type wins"; keep old versions and filter | Decay cut relevant hits by 17 points. The second is a business rule nobody confirmed. Deleted passages cannot leak |
| B14 | Glossary miss | Search, then decline and queue the term | Answer from model knowledge with a label | D11 |
| B15 | Injection | Sanitise all; scan external content, drafts, notes and questions with our own shield calls | Deployment guardrail alone | Its limit is 5 documents and 10,000 characters, and not every supplier has one |
| B16 | Restricted list | Snapshot every 10 s; decline after 60 s; six points; canaries | A check at search only | One missed path leaks |
| B17 | Switches and drafts | Built as D2 says; every collection starts off; compliance records each decision | Default drafts to research roles | That default departs from D2 as written |
| B18 | Records | Ledger row before release; one immutable record per turn; sweep | Write only at the end; show nothing if the write fails | Fail-closed per block, and it fits sentence release |
| B19 | Edge, admin, cache | Application Gateway; admin as a separate container app from the same image; no cache | Outbound firewall; separate control service; answer cache | Equal trust with fewer parts. A cached answer bypasses per-user filters |
| B20 | Writers and capacity | Two configurations, both with reasoning off; no reserved capacity | `gpt-6.1-sol` with reasoning; 190 reserved units | Reasoning misses the speed gate by budget: 10.4 s. Reserved use would be 19%, and break-even is 99% |
| B21 | Lifecycle and recovery | Pinned versions; work 120 days ahead; passage files as rebuild source; warm standby search service | Automatic upgrade; single region | An ungated model must never answer. The standby protects the 4-hour target |
| B22 | Gate | One-sided 95% lower bound; six test packs | Observed rate | On the observed rate 333 of 350 would pass, with a true rate that may be under 95% |
| B23 | Suggestions | Separate call, four filters, counts by role only | Suggestions inside the writer call; per-user learning | It never blocks the answer. D9 |

## 11. Open questions that could change the decision

Two questions from the [intent](../../intent.md) are not decided: where the models may run (Q22) and the monthly budget (Q43). Two more bear on the controls: compliance approval of drafts for every role (Q1) and licences for external content (Q10).

The design raised these new questions for the product owner. If a question has no answer, the default applies.

| ID | Tag | Question | Options | Default and reason |
|---|---|---|---|---|
| NQ1 | Blocking | What counts as "first words within 2 seconds"? | A. A code-written source line. B. The first checked sentence. C. Unchecked model text, corrected later | A. B takes 2.6 s by budget. C breaks D7 |
| NQ2 | Important | The stronger writer with reasoning misses the 10-second target. What gives? | A. Use it with reasoning off. B. Keep reasoning; relax the target to 15 s. C. Keep reasoning; buy reserved capacity. D. Priority processing, US data zone only | A. It meets the budget at no extra cost |
| NQ3 | Important | Which configuration at launch? | A. Lower-cost. B. Higher-quality. C. Higher-quality for paths B and E only. D. The bake-off decides: higher-quality only for a gain of 2 points | D. It costs about $7,100 a month more, so it must earn it |
| NQ4 | Important | Which documents count for a current-view question? | A. The last 12 months, with one labelled fallback. B. Only the latest report per company. C. No window; show dates. D. A window per report type, set by research management | A. B is a business rule nobody confirmed. C lets old views pass as current |
| NQ5 | Blocking | If compliance approval of D2 is late, what opens at the pilot? | A. Drafts and notes stay off. B. Drafts for named research roles. C. Everything, as D2 says. D. Delay the pilot | A. Trust first. The switch opens them later with no rebuild |
| NQ6 | Blocking | When is the 7-year retention policy locked? | A. From the first pilot day. B. Unlocked in the pilot, locked before rollout. C. Locked at 5 years | B. A lock cannot be shortened, and legal must confirm the period first |
| NQ7 | Blocking | Who holds the encryption keys? | A. Microsoft-managed keys. B. Customer-managed keys on search, storage and database. C. Customer-managed keys on storage and database only | A, unless firm policy demands B. On search the choice is final at creation, and a lost key makes the index unusable |
| NQ8 | Important | Which statistic passes the gate? | A. The one-sided 95% lower bound. B. The observed rate. C. The observed rate at launch, the lower bound within 3 months | A. It needs 340 of 350, not 333 |
| NQ9 | Later | What happens to a sentence that fails a check? | A. Drop it with a notice; stop after two. B. Decline the whole answer at the first failure. C. One repair call, then drop | A. It keeps the supported part of the answer |
| NQ10 | Later | What happens on a glossary miss? | A. Search and cite, else decline and queue the term. B. Decline at once. C. Answer from model knowledge with a label | A. C conflicts with D11 |
| NQ11 | Important | How do drafts and notes arrive? No central store exists | A. None at the pilot; authors upload at rollout. B. Authors upload from the pilot on. C. Connect the authoring tool | A. It keeps the pilot small |
| NQ12 | Important | What does the personal-data check do on a hit? | A. Block the question with a notice. B. Warn only. C. No check | A. The reference product had the check off |
| NQ13 | Later | When does third-party research load? | A. After the licence check and after rollout. B. At launch where a licence is cleared. C. Never | A. About $15,300 and 108 hours once cleared |

Not verified yet. Each item has a test in phase 0 or the pilot:

- disk use per passage
- parser accuracy and speed
- support check accuracy
- pay-as-you-go speed
- search queries per second
- same-zone spillover
- image token price
- price of the personal-data check
- availability of other embedding models in the data zone
- parsing of structured output as it streams

## 11a. Addendum: narrow first release (2026-12-22)

### Decision

The product is delivered in stages. The first release is narrow. The target architecture of section 5 does not change. The first release builds part of it.

| Topic | First release |
|---|---|
| Users | Research analysts on the buy side and the sell side, staff of the same firm. About 200 (assumption). Changed on 2026-12-23: section 11d |
| Content | About 5,000 published reports, about 4 GB. Coverage, ratings and price targets |
| Capabilities | Report summaries; questions on one report; questions across reports; coverage and ratings lookup; report search; suggested follow-up questions |
| Sign-in | Accounts kept by the application |
| Plan | About 15 weeks with 4 to 5 engineers. The pilot starts in week 12 |

Detail: [architecture](../architecture.md), section 1a, and the section 1a of each other design document.

### Why the architecture still fits

- A smaller scope removes parts. It does not change them. One index of three is created. Two of six collections are on. Path G is off. Changed on 2026-12-26: path G is on ([intent](../../intent.md), section 4a).
- The trust and compliance controls do not depend on size: the sentence checks, the restricted list, the ledger and the records. They are built in full, so the second release adds content and users, not controls.
- The lookup and summary paths already cover three of the six capabilities.
- One path is new: path I, a question on one report. It reuses the long-context pattern of path E and the checks of path A.

### Alternatives

| Alternative | Why it lost |
|---|---|
| Build the full product first, in 24 weeks | Users wait longer. Drafts, external content and all roles carry the most open compliance questions |
| A simpler design for the small scope: naive RAG, no ledger, no checks | It would be faster to build. It would not meet D6 or D7, and the second release would be a rebuild |
| A demonstration on a managed assistant | It shows the idea in 2 to 3 weeks. It gives no records, no restricted list and no checked numbers |

### Sub-decisions

| ID | Decision | Choice | Alternatives | Why the choice wins |
|---|---|---|---|---|
| B24 | Staging | A narrow first release, then the rest | One release | Value in about 15 weeks; the pilot gives the usage data that R5 lacks |
| B25 | Sign-in | Accounts kept by the application. Owner decision | Single sign-on; no sign-in | The owner chose it for speed of delivery. No sign-in would break D6, which needs a named person on every record. The design's recommendation was single sign-on |
| B26 | Question on one report | The screen sets the scope. The whole report goes into the prompt up to 60,000 tokens. A longer report is searched with a filter | Let the router guess the scope; always search | The analyst has chosen the evidence, so no guess is needed. A whole report loses no context |
| B27 | Two analyst groups | Store the side on each account and each record. No filter yet | Ignore the groups; separate indexes | Costs one field now. Avoids a rebuild if an information barrier applies |
| B28 | Standby search service | None in the first release | Keep the standby | $491 a month and a second load path, for 200 pilot users. The index rebuilds from the passage files |

### Consequences

Good:

- Analysts get the six capabilities in about 15 weeks, not 24.
- Run cost before the platform is about $1,500 or $1,800 a month. With the platform it is about $3,230 or $3,520 ([stack and cost](../azure-stack.md)).
- The highest-risk content is not loaded: drafts, notes and external content.
- The pilot gives real usage logs for the second release.

Bad:

- A password is a weaker control than single sign-on. Compliance must accept in writing that passwords guard the admin application, or that application uses single sign-on.
- A region loss stops every search path until the index is rebuilt.
- Estimates and definitions are declined. Analysts will ask for both. Changed on 2026-12-26: both are answered, from a list first and else from the reports ([intent](../../intent.md), section 4a).
- The release does not prove speed or cost at 5,000 users, the defences for external content and drafts, or the migration.

Neutral:

- The second release needs its own plan. Section 10.2 of the architecture is its base. It is re-based after the pilot.
- The move to single sign-on changes how a person proves who they are. The account key is the staff identifier, so the records do not change.

## 11b. Addendum: input files, expected answers and acceptance test (2026-12-22)

### What was learned

The owner supplied the input and the test for the narrow first release: one sample report as a PDF and as an HTML page, and a set of questions with the expected answers. Every earlier decision was checked against them.

| Fact | Effect |
|---|---|
| A report arrives as a PDF and as an HTML page of the same report. The HTML page holds the analysis text and the rating box, and nothing else | The PDF is the indexed source (B29) |
| In the sample, about two pages are analysis and about five are disclosure and legal text. Four test cases are answered only from the disclosure pages | Three disclosure parts are indexed (B30) |
| The rating on the first page of the PDF has no label | Code reads the box. No model does (B31) |
| The publishing metadata is in neither file | Open: question Q104 |
| About 300 test cases ask for a current rating, price target or upside. A report states only the values of its own date | Open: questions Q101 and Q102 |
| The expected answers have a fixed shape | Twelve answer rules (B33) |

### Decision

The target architecture of section 5 does not change. The owner's acceptance set becomes the first test of the narrow first release. Six earlier sub-decisions are refined. Seven are added.

### Earlier sub-decisions that change

| ID | Was | Now |
|---|---|---|
| B5 | Passages of 400 to 800 tokens | The same target for a long section. A section under 400 tokens is one passage, and sections are not merged. The disclosure rule changes: see B30. Changed on 2026-12-26: small sections below one first-level heading are joined ([specification 04](../specs/04-loading.md)) |
| B6 | PDF through the parser; web pages on a digital path | The same. Where a report has both forms, the PDF is indexed and the HTML page is read for the rating box only |
| B13 | No rule that the newest report wins | The same for report prose. For ratings and price targets the newest value is the current view, and the answer says what it replaced |
| B14 | A glossary miss searches, then declines | The same. A question on the rating scale is answered from the disclosure passages |
| B16 | Nothing is shown about a restricted company | The same, with one exception that compliance must confirm: a count on the analyst's own list may give the ticker and the word "restricted" (Q103) |
| B22 | Six test packs; a gate on a one-sided 95% lower bound | The same. The acceptance set runs first, with its own pass marks |

### Sub-decisions

| ID | Decision | Choice | Alternatives | Why the choice wins |
|---|---|---|---|---|
| B29 | Two forms of one report | Index the PDF. Read the HTML page for the rating box only | Index the HTML page; index both | Only the PDF has page numbers, the header block and the disclosure pages. The PDF holds 57 of 57 expected values of the sample cases. The HTML page holds 40. Both forms would double the passages |
| B30 | Disclosure pages | Index the rating scale, the disclosure footnotes and the ratings distribution with their own kind. Search them only for two question types and on path I | Keep all disclosure text out of search; put it into ordinary search | Four test cases need them. In ordinary search the same text from every report would crowd out the analysis |
| B31 | Rating, price target and price of a report | Code reads the first-page box into typed rows, from the PDF and from the HTML page, and compares the two | The writer reads the box from a passage; a feed only | The rating has no label in the PDF. Typed rows give the rating history and feed the number check |
| B32 | Acceptance test | The owner's set, in two steps: a load check with no model, then graded answers. Every answer must cite indexed data | The six packs alone | The owner tests with it. The load check finds a missing value before any model runs |
| B33 | Shape of an answer | Twelve rules: whose view, exact quotes, sources that disagree, a wrong premise, a gap in the history, "not in the report", a labelled calculation, the currency of a bare amount, relative dates | Leave the shape to the writer prompt | The expected answers fail an answer on each of these points. Code checks what code can check |
| B34 | Counts and screens on an analyst's list | Two more typed lookups on path F. Code runs the upside calculation. The account is linked to an analyst | The writer counts; a model-written query | About 40 test cases. Model-written queries were gap 3 of the reference product |
| B35 | Passage size and embedding | Not fixed by the test. The starting values of B4 and B5 stand until the acceptance set and the packs are run | Tune them now on one sample | One report is not enough to tune them. The owner said that both will change. The acceptance set fixes what must be retrievable |

Detail: [retrieval](../retrieval.md), sections 1a.4 to 1a.7, and [quality](../quality.md), section 1a.5.

### Consequences

Good:

- The test is known before the build starts. Each case maps to a part of the report and to an answer path.
- 21 of the 25 report cases need only the PDF.
- A load fault shows at the end of phase 1, not in the pilot.

Bad:

- About 4 to 5 engineer-weeks of work are added (estimate). The plan stays inside its range of 14 to 16 weeks only at the upper end.
- The coverage cases cannot pass on PDFs alone. The current price and the restricted status are in no report. A coverage list must be loaded, or about 260 expected upside values must be calculated again (Q101, Q102).
- One sample report was read. Other report types may have another layout.

Neutral:

- Compliance must confirm the status line for a restricted company in a count (Q103).
- Five questions are open: Q101 to Q105 in the [intent](../../intent.md).

## 11c. Addendum: web front end (2026-12-23)

### What was decided

The product owner decided that the web front end follows the front-end stack of the reference product: Angular 19.2, built the same way and with the same UI libraries (question Q106 in the [intent](../../intent.md)). Before this, the design named no front-end technology.

### Decision

The target architecture of section 5 does not change. The front end is an Angular 19.2 single-page application. It is built to static files, and the application serves them from its own origin. Six sub-decisions are added.

### Why

- One team can maintain the front end of the reference product and this one with the same skills, the same libraries and the same build tools.
- A screen or a component can move between the two front ends without a rewrite.
- No Azure service is added. The answer checks, the flows and the cost stay as they are.

### Alternatives

| Alternative | Why not chosen |
|---|---|
| React with Vite | A second front-end stack for the same team to learn and maintain |
| Next.js | It adds a Node.js server in production. The design has one Python application, and pages behind a sign-in need no server-side rendering |
| Angular 21 or 22, the supported versions | They have security fixes. They differ from the version of the reference product, so the two front ends could not share libraries until that product moves too |
| Angular 19.2 with standalone components and signals | The same version, built another way. The reference product uses NgModules, so shared code would need two forms |
| Pages rendered by the Python application | No second language. It does not fit the streamed answer or the report view, and no component of the reference product could be reused |

### Sub-decisions

| ID | Decision | Choice | Alternatives | Why the choice wins |
|---|---|---|---|---|
| B36 | Front-end framework | Angular 19.2, pinned to its last patch | React with Vite; Next.js; Angular 21 or 22 | The owner's decision: one stack with the reference product |
| B37 | Structure | NgModules with `standalone: false`; one lazy feature module for each screen; hash routing; template-driven forms; state in components and services | Standalone components; path routing; reactive forms; a store library | The same build as the reference product. Hash routing needs no fallback route on the server. Five screens need no store |
| B38 | UI libraries | Angular Material, ng-bootstrap, ng-select, ngx-ui-loader and ngx-extended-pdf-viewer, each at the newest release that accepts Angular 19.2 | One library only; components written by the team | The same five as the reference product. Material is the first choice. ng-bootstrap is used only where a screen needs it |
| B39 | Hosting | Static files, served by the application from its own origin | A separate static web service; a Node.js server | No new service and no cost. One origin, so the session cookie needs no cross-origin rule |
| B40 | Answer stream in the browser | A POST creates the turn. `EventSource` reads the released blocks as server-sent events | WebSocket; polling | One direction is enough. It is plain HTTPS, with no second protocol. The question stays out of the address |
| B41 | Report view | The PDF viewer library shows the report in the page. Its text search highlights the cited passage | The browser's own PDF view in a frame; a link that opens the file | The browser's own view gives no reliable way to highlight a passage. The citation stays beside the answer |

Detail: [architecture](../architecture.md), section 4.3a.

### Consequences

Good:

- One front-end stack for both products.
- No change to the platform, its cost or the answer path.
- The report view can highlight the cited passage. That is the default of question Q38.

Bad:

- Angular 19 gets no more fixes from its maintainers, security fixes included. Only versions 21 and 22 are supported. The owner accepted this. The controls are a pinned last patch, a dependency scan on every release and a planned move to a supported version (risk R21 in [governance](../governance.md)).
- Five UI libraries are more to patch than one. Two of them, Material and Bootstrap, style the same kinds of widget.

Neutral:

- Node.js is needed at build time only.
- B11 does not change: the model streams to the application, and the browser gets checked text only.
- The date of the move to a supported Angular version is open.

## 11d. Addendum: access by role, and economics and FICC research (2026-12-23)

### What was decided

The product owner made two decisions. They change D1, D2 and D3 of the [intent](../../intent.md) for the first release and for the full product.

| Topic | Before | Now |
|---|---|---|
| Users of the first release | Research analysts only | Three staff groups: research analysts; editorial and compliance; sales, marketing and trading. No clients |
| Access | Every signed-in user reads all content. No rule for a single report | A list gives each role its research areas and, where needed, its report types. A role that is not in the list reads nothing |
| Content | Equity research | Equity, economics and FICC (fixed income, currencies and commodities) research |

### Decision

The target architecture of section 5 does not change. No service is added. Access by role is two more clauses in the filter builder and one function for every other way to a report. The list is part of the policy snapshot. Five sub-decisions are added.

### Earlier sub-decisions that change

| ID | Was | Now |
|---|---|---|
| B17 | Switches built as D2 says: every signed-in user for every collection | A switch opens a collection. The entitlement list then limits each role. Both must allow a report |
| B27 | Store the side of an analyst. No filter yet | The same. The side is `none` for every role but analyst |
| B31 | Code reads the first-page box of a report | The same, for equity reports only |

### Sub-decisions

| ID | Decision | Choice | Alternatives | Why the choice wins |
|---|---|---|---|---|
| B42 | Unit of access | Role × research area and, where needed, report type | A rule for each person; a rule for each report; an index for each group | At most seven rows, so compliance can read and approve the whole list. A rule for each person or report needs upkeep with every hire and every report. More indexes would copy the same passages |
| B43 | Default | No row, no research area or no valid list means no access | Open unless closed | Fail closed, as for the restricted list. A forgotten row is noticed at once. A forgotten ban is not |
| B44 | Where access is decided | In code, before the search, from the policy snapshot. One function serves search, lookups, files and suggestions | A filter after the search; a rule in the prompt | A passage that is never found cannot leak. A model does not enforce access |
| B45 | What a user without access sees | The same reply as for a report that does not exist | "You have no access to this report" | A title or a count of a hidden report is already information |
| B46 | Economics and FICC reports | The same loader, index and paths, with no first-page box. The research area comes from the publishing metadata, never from a guess | A separate index or pipeline; a model that classifies the report | The text, the citations and the checks are the same. A wrong guess of the area would be a wrong access |

Detail: [architecture](../architecture.md), section 8.2a; [retrieval](../retrieval.md), section 1a.8; [quality](../quality.md), section 1a.1; specifications [13](../specs/13-users-and-entitlements.md) and [14](../specs/14-economics-and-ficc.md).

### Consequences

Good:

- Sales, marketing, trading and editorial staff can use the first release.
- A change of access is a change of one row. It holds within 60 seconds and needs no rebuild.
- The day another research area is added, it is one more value.

Bad:

- The starting list gives the six staff roles every published report (question Q107, answered on 23 December 2026). So the list separates no staff group from another until compliance narrows it. A missing or invalid list still stops every answer.
- A report with no publishing metadata and no ticker is hidden until a person adds its research area.
- No economics or FICC report of the firm was read. Four public reports of other publishers were read on 23 December 2026, and the acceptance set has 46 cases on them. The parser was not run on them. Changed on 2026-12-26: the parser has read them, and gives the forecast tables as cells. The forecast table with many columns is the hard case ([retrieval](../retrieval.md), section 1a.8).
- The plan grows by about one week: about 16 weeks, and the pilot starts in week 13. This replaces the 15 weeks and the week 12 of section 11a, and the range of section 11b. The size and the run cost stay, because 200 people and 5,000 reports are totals (question Q108, answered on 23 December 2026). The added tests cost about $16 or $27 a month.

Neutral:

- The paired-user pack runs in the first release after all: it compares roles.
- Whether the list also covers external content is open. Those collections are off in the first release.

## 12. Related documents

| Document | Covers |
|---|---|
| [Intent](../../intent.md) | Purpose, decisions D1 to D11, launch gate, open questions |
| [Architecture](../architecture.md) | Target architecture |
| [Retrieval](../retrieval.md) | Splitting, embedding, retrieval patterns |
| [Suggestions](../suggestions.md) | Suggestion engine |
| [Non-functional requirements](../nfr.md) | Targets and how they are measured |
| [Stack and cost](../azure-stack.md) | Azure services, sizes, monthly cost |
| [Quality](../quality.md) | Output quality checks and the release gate |
| [Governance](../governance.md) | Roles, change control, risk register |
| [Maintenance](../maintenance.md) | Operations, model retirements, index rebuilds, triggers |
