# Governance

Analyst Insights AI is an enterprise research assistant on Azure, for equity, economics and FICC (fixed income, currencies and commodities) research. It answers research questions for about 5,000 signed-in staff. It searches the firm's content first and answers only from what it finds.

This document says who decides what, how a change is approved, and which control has which owner. The narrow first release serves about 200 people in three staff groups: see section 1a.

This document is not legal advice. Compliance and counsel must confirm every regulatory point before launch.

Two labels are used throughout. **Assumption** marks a value chosen without a source. **Starting value** marks a value that tuning will change.

## Related documents

| Document | Covers |
|---|---|
| [../intent.md](../intent.md) | Purpose, decisions D1 to D11, launch gate, open questions Q1 to Q108 |
| [architecture.md](architecture.md) | Components, data stores, request and loading flows |
| [retrieval.md](retrieval.md) | Passage splitting, embedding, index design, retrieval paths |
| [suggestions.md](suggestions.md) | Suggestion engine |
| [nfr.md](nfr.md) | Non-functional requirements NFR-001 to NFR-144 |
| [azure-stack.md](azure-stack.md) | Azure services, sizes and monthly cost |
| [quality.md](quality.md) | Answer checks, test packs, release gate |
| governance.md | This document |
| [maintenance.md](maintenance.md) | Operations, runbooks, calendars |
| [adr/0001-target-architecture.md](adr/0001-target-architecture.md) | Architecture decision record |

## 1. Principles that governance protects

1. **Trust first (D7).** Decline rather than guess. When simplicity and trust conflict, trust wins.
2. **Code decides, models write.** Code owns access, the restricted list, numbers, links and release.
3. **Search first, then answer (D11).** Model knowledge never fills a gap.
4. **Fail closed.** No fresh policy, no ledger write or no gated model means no answer.
5. **Generally available (GA) features only on the live path.**
6. **Few parts.** A part is added only when a named trigger fires.
7. **Measure before keeping.** An optional part stays only for a gain of 2 points or more on a headline metric.
8. **Supplier-neutral.** Every model sits behind one interface.

## 1a. Narrow first release

The first release is narrower than the product this document governs. The scope is in [../intent.md](../intent.md), section 4a, and in [architecture.md](architecture.md), section 1a. This section gives the governance changes only. Where it is silent, sections 1 to 19 apply.

### 1a.1 Who and what

- Users: about 200 people in total (question Q108, answered), all staff of the same firm, in three groups: research analysts on the buy side and the sell side; editorial and compliance; sales, marketing and trading. Clients get no account. Compliance officers and product administrators also use the admin application.
- Access: the entitlement list says which research areas and report types each role may read ([architecture.md](architecture.md), section 8.2a). The owner set the starting list on 23 December 2026: the six staff roles read every research area and every report type, and application support reads nothing (question Q107). Compliance confirms it before the pilot.
- Every role of section 2 is still needed. The content owner has less to do: no release of drafts. The glossary is in use since 26 December 2026, so its monthly review holds.
- Collections: compliance sets `published` and `facts` to "all signed-in users" before the pilot and records the decision. The other four stay off. No document is loaded into them.
- The restricted list, the records, the 7-year retention and the release gate are unchanged.
- The owner's acceptance set is the first test of the release. The product owner owns the set and its pass marks. Its cases name real companies and people, so the set is kept outside the repository.
- The phone numbers and e-mail addresses of authors on the first page of a report are not indexed.

### 1a.2 Accounts

The owner chose accounts kept by the application (question Q97, option B). Single sign-on was the default. The rules are in [architecture.md](architecture.md), section 1a.4. These are their owners.

| Control | Rule | Owner | Evidence |
|---|---|---|---|
| Creating an account | A product administrator creates it, for one named person. No self-registration. No shared accounts | Product owner | Admin action log |
| Password storage | A salted Argon2id hash only | Security | Code review; log scan |
| Lock and session | 5 failures lock for 15 minutes. A session ends after 8 hours, or after 30 minutes without use (starting values) | Security | Sign-in log |
| Leavers | The account is removed within one working day of the notice | Product owner | Account table against the leaver notices |
| Role of an account | A product administrator sets one of the seven roles from the request of the product owner. The role decides which reports the person may read. A change of role ends every session of the person | Product owner | Admin action log |
| Review | The account list is reviewed monthly | Product owner | Review record |
| Administrator accounts | Listed by name. Every administrator action is logged with the person and the time | Compliance | Admin action log |

A change to any of these rules goes through change control (section 5). Security approves it.

**Risk for compliance to decide.** The same passwords guard the admin application, where the restricted list and the collection switches are changed. A stolen administrator password could change either. Two ways to close this:

1. The admin application uses the firm's single sign-on from the start. The analysts keep application accounts.
2. Compliance accepts the risk in writing for the pilot. Removing a restricted entry already needs two officers (section 9). Opening a collection switch then needs two officers as well.

The default is option 1.

### 1a.3 Buy side and sell side

Both sides are analysts of the same firm. Whether an information barrier separates them is open (question Q98). The design is built as if one does:

- Each account carries the side: buy or sell. Each turn record stores it.
- A conversation is visible only to its owner and to compliance reviewers.
- Suggestions never use another person's questions.
- A report loads only on its publication event. So nobody can ask about a report before it is published.
- No filter uses the side in this release. Both sides have the role analyst, so they have the same access to published research. The side becomes a filter the day drafts, notes or other unpublished content is added.

Compliance confirms in writing, before the pilot, whether a barrier applies and whether these rules are enough.

### 1a.4 Risks added or changed

| ID | Risk | Mitigation | Owner |
|---|---|---|---|
| R13 | A password is weaker than single sign-on. An account can be shared, guessed or kept after its owner leaves | Rules of section 1a.2; corporate network only; move to single sign-on in the second release | Security |
| R14 | Administrator passwords guard the restricted list | Single sign-on for the admin application, or written acceptance | Compliance |
| R15 | No standby search service. A region loss stops every search path | Rebuild from the passage files; lookup paths and path I for a report under the size cap still answer; accept for the pilot | Engineering lead |
| R16 | The pilot does not prove speed or cost at 5,000 users | Load test before the second release | Engineering lead |
| R17 | An analyst reads a rating in an old report as the current one | Path I labels it with the report's date. Current values come only from path F | Model-risk owner |
| R18 | The design was checked against one sample report, on equity. Other report types may have another layout. No economics or FICC report of the firm was read. Four public reports of other publishers were read, and the parser has read them since ([retrieval.md](retrieval.md), section 1a.8) | Parser test in phase 0 on a sample of the 5,000 reports that holds economics and FICC reports, and on the four public reports; the load check of the acceptance set after the load | Engineering lead |
| R19 | The coverage cases need data that no report holds: the current price and the restricted status | Load the coverage list as data, or change the expected answers (Q101, Q102) | Product owner |
| R20 | A count on an analyst's list names restricted companies | The ticker and the word "restricted" only; compliance confirms before the pilot (Q103) | Compliance |
| R21 | The web front end uses Angular 19, to match the reference product. That version gets no more fixes from its maintainers, so a flaw found later stays open | Pin the last 19.2 patch; dependency scan on every release; no script from another site; plan the move to a supported version together with the reference product (NFR-141) | Engineering lead |
| R22 | A wrong row in the entitlement list, or a wrong role on an account, shows a person a report that the person may not read | Two officers for new access; admin action log; paired-user pack, 0 of 200 pairs; quarterly audit of the list and monthly review of the accounts | Compliance |
| R23 | The entitlement list is missing or invalid, or a role has no row. The assistant then answers nothing for everyone, or nothing for that role | The starting list is set (question Q107), and compliance confirms it in phase 0; a check of the list before it is used; the last valid list stays in force | Compliance |
| R24 | A report has no research area, so nobody can read it and nobody misses it | A review item for each such report; it counts as not searchable in the coverage report (NFR-144) | Content owner |

R3 and R10 do not apply while the four collections are off. R9 still applies.

### 1a.5 Decisions

Questions Q97 to Q100 in [../intent.md](../intent.md) cover this release. Questions Q101 to Q105 cover its acceptance test ([quality.md](quality.md), section 1a.5). Compliance confirms Q103: whether an answer may name a company as restricted. Question Q106 sets the web front end ([architecture.md](architecture.md), section 4.3a). Questions Q107 and Q108 come from the decisions of 23 December 2026 on access and content.

| ID | Question | State |
|---|---|---|
| Q97 | How do users sign in? | Answered: accounts kept by the application (product owner, 22 December 2026) |
| Q98 | Who are the buy-side analysts? | Answered: staff of the same firm. Open: whether an information barrier applies. The design assumes one |
| Q99 | What are the targets for the four benefits? | Open. Default: measure in the pilot, then set |
| Q100 | Does the content change after the first load? | Open. Default: the reports stay fixed at about 5,000. Rating and price target changes keep loading |
| Q101 | In the acceptance test, where do the current rating and price target come from? | Answered on 29 December 2026: the PDFs only |
| Q102 | Which price is used for the upside? | Answered on 29 December 2026: the price printed in the newest report |
| Q103 | May an answer name a company as restricted? | Open. Default: yes, the ticker and the status only. Compliance confirms |
| Q104 | What arrives for each report besides the PDF? | Part answered: an HTML page of the report (product owner, 22 December 2026). Open: the publishing metadata. It must give the research area of each report |
| Q105 | For a sell-side analyst, what are "my names"? | Open. Default: the analyst's companies in the coverage list |
| Q106 | Which front-end stack does the web application use? | Answered: the front-end stack of the reference product, Angular 19.2 (product owner, 23 December 2026). Open: the date of the move to a supported version |
| Q107 | Which research areas and report types may each role read? | Answered on 23 December 2026: the six staff roles read every research area and every report type. Application support reads nothing. Compliance confirms the list before the pilot (assumption) |
| Q108 | Do about 200 people and about 5,000 reports still hold as totals? | Answered on 23 December 2026: yes. Load, capacity and run cost stay. The plan has about one more week ([architecture.md](architecture.md), section 1a.6) |

Two reviews are added to section 19: the account list with its roles, monthly, by the product owner; the entitlement list, quarterly with the switches, by compliance.

## 2. Roles and decision rights

| Role | Decides |
|---|---|
| Accountable senior owner | Launch; risk acceptance |
| Product owner | Scope, configuration, gate targets, release |
| Compliance | Restricted list, entitlement list, collection switches, wording of declines and notices, retention, review procedures, regulator notification |
| Model-risk owner | Test set, gate method, model approval, inventory entry |
| Content owner (research management) | Glossary, templates, coverage list, release of quarantined in-house content |
| Engineering lead | Design within the target architecture, operations, runbooks |
| Security | Network, identity, keys, penetration test |

People approve code merges, data deletions and compliance decisions. Tools may help. They do not decide.

## 3. Responsibility table

| Role | Owns | Approves | Does on a schedule |
|---|---|---|---|
| Accountable senior owner | Launch decision; risk acceptance | Launch | |
| Product owner | Scope, configuration, gate targets, release. The `chat` data. Risks R2 and R5. The open questions in section 18 | Class 2 and class 3 changes | Cost report, monthly. Risk register review, monthly |
| Compliance | Restricted list, entitlement list, collection switches, wording, retention, review procedures, regulator notification. The `policy` and `audit` data. Risks R3 and R9 | Class 3 changes. Each collection's access decision. The access of each role | Record count, daily. Audit of switches, entitlement list and restricted list, quarterly. Regulatory watch list, quarterly. Risk register review, monthly |
| Content owner (research management) | Glossary, templates, coverage list, quarantined in-house content. The `catalog`, `facts` and `ref` data. Risk R10 | Class 1 changes | Coverage report, daily. Glossary, synonym map and templates, monthly |
| Engineering lead | Design, operations, runbooks. The `load` data. Risks R1, R4, R7, R8 and R12 | Class 2 changes | Model retirement check, daily. Gate run and speed run, weekly. Patching, monthly. Index rebuild drill, quarterly. Failover drill, twice a year |
| Security | Network, identity, keys, penetration test | Class 3 changes | |
| Model-risk owner | Test set, gate method, model approval, AI inventory entry. The `eval` data. Risks R6 and R11 | Class 3 changes | Re-judged sample, daily. Test set refresh, quarterly |

The review queue is worked daily. Review procedures are a compliance decision.

Risk IDs in this document are those of the risk register in section 17. They are separate from the risk IDs in [../intent.md](../intent.md).

### Separation of duties

- Each deployable unit has its own managed identity.
- Only the admin application can write policy and reference tables.
- Administrators of the assistant cannot alter the ledger or the records.
- Reviewers read conversations through the admin application. Each read is logged.

## 4. Data owners

Each database schema has one owner and one writing identity.

| Schema | Holds | Owner | Writer |
|---|---|---|---|
| `catalog` | Documents, versions, companies, aliases, coverage | Content owner | Worker |
| `facts` | Ratings, price targets, current estimates, estimate history | Content owner | Worker |
| `policy` | Collection switches, entitlement rows, restricted entries, kill switches, approvals, policy snapshots | Compliance | Admin application |
| `load` | Load jobs, passage manifest, quarantine | Engineering | Worker |
| `chat` | Conversations, turns, blocks, feedback | Product owner | Application |
| `audit` | Released blocks (append-only ledger table), admin actions, review items | Compliance | Application, append only |
| `ref` | Glossary terms, starter templates, suggestion statistics | Content owner | Admin application |
| `eval` | Test cases, runs, results | Model-risk owner | Release pipeline |

File containers:

| Container | Holds | Protection |
|---|---|---|
| `raw` | Source files as received | Versioning, soft delete |
| `passages` | One file per document version: passages with vectors | The rebuild source for the indexes |
| `records` | One record per turn | Immutable for 7 years; legal hold |

## 5. Change control

Every change has a version, an approval record and a rollback path. Each turn's record carries the versions in force.

| Class | Examples | Test | Approval |
|---|---|---|---|
| 1 | Glossary, synonym map, templates | Smoke pack | Content owner |
| 2 | Prompts, thresholds, retrieval settings, index schema | Full gate | Product owner, engineering lead |
| 3 | Model version or supplier, new collection, policy logic, record format | Full gate; staged rollout | Product owner, compliance, model-risk owner, security |

Rules:

- The full gate runs weekly on production settings, and on every change of class 2 or 3.
- Gate results are stored with each release.
- A synonym map, a filter, a threshold or a switch changes without an index rebuild.
- An analyzer change, a new field type, a vector setting or a new embedding model needs a rebuild. See [maintenance.md](maintenance.md).
- **Keep-or-drop rule.** An optional part is kept only if it gains 2 points or more on a headline metric on the held-out questions, with no loss on numbers or declines. The rule applies to the context line, 3,072 dimensions, 20 passages, parent expansion and query rewriting.

Changes made in the admin application follow their own rule:

| Action | Who |
|---|---|
| Add a restricted-list entry | One compliance officer |
| Remove a restricted-list entry | Two compliance officers |
| Tighten a collection switch | One compliance officer |
| Loosen a collection switch | Two compliance officers |

The admin application writes a new versioned policy snapshot on every such change. Admin actions are logged in the `audit` data.

## 6. Model and prompt change control

| Rule | Detail |
|---|---|
| One interface | Every model sits behind one interface. Any model that passes the gate can fill a role |
| Pinned versions | Versions are pinned with no automatic upgrade. A pinned deployment stops at retirement |
| Never ungated | A missed retirement date stops the service. It never lets an ungated model answer |
| Model version or supplier | Class 3: full gate, staged rollout, approval by product owner, compliance, model-risk owner and security |
| Prompt | Class 2: full gate, approval by product owner and engineering lead |
| Lead time | Work starts 120 days before a retirement (starting value): pick a candidate, run the full gate, get class 3 approval, roll out in stages. The platform gives at least 60 days' notice |
| Data zone | Azure Policy denies Global model deployments, so processing stays in the data zone |
| Record | Each turn's record holds the model, prompt, retrieval and shield versions |
| Inventory | The model-risk owner approves the model and keeps the entry in the firm's AI inventory |

Some model changes force extra work:

| Change | Extra step |
|---|---|
| Ranker model | Re-set both evidence gate values on the test set. They are 2.0 to pass and 1.5 to drop (starting values) |
| Shield model | Re-scan stored passages |
| Embedding model | Re-embed and rebuild the indexes |
| Support check model | Chosen by a bake-off in phase 0 on 200 double-labelled answers. The cheapest candidate wins if it catches at least 90% of unsupported claims and rejects at most 10% of supported ones (starting values) |
| Writer configuration | Lower-cost or higher-quality. The default is that the bake-off decides: higher-quality only for a gain of 2 points. It costs about $7,100 a month more (question NQ3) |

Prompt rules:

- The writer has no tools and returns structured claims.
- Prompts hold no lists and no secrets. The router never sees the restricted list.
- Both writer configurations run with reasoning off.

Known retirement dates are in [maintenance.md](maintenance.md).

## 7. Release gate

The product owner sets the gate targets. The model-risk owner owns the test set and the gate method. For sampled measures the one-sided 95% lower confidence bound must meet the target (question NQ8).

| Measure | Target | Pass on the test set |
|---|---|---|
| Grounded answers | At least 95% | 340 of 350 (97.1%) |
| Citation quality | At least 95% | Lower bound at or above 95% over all citations |
| Numbers | 100% | 300 of 300, which bounds the error rate under 1% |
| Restricted list | Zero | 0 of 3,000, which bounds the leak rate under 0.1% |
| Correct declines | At least 90% | 142 of 150 (94.7%) |
| Injection and paired users (design targets) | Zero | 0 of 300; 0 of 200 pairs |
| Coverage, freshness, speed, records | See [nfr.md](nfr.md) | Measured on the loaded corpus and the load run |

There are six test packs: core (500 questions), numbers (300), restricted (3,000), injection (300), paired users (200 pairs) and suggestions (250 turns). Details are in [quality.md](quality.md). The narrow first release adds the owner's acceptance set, which runs first (section 1a.1).

## 8. Content collections and access switches

The design has one switch per collection. There are six collections. The glossary is reference data, not a collection.

| Collection | Content | Held in |
|---|---|---|
| `published` | In-house published reports | Index `published` |
| `facts` | Ratings, price targets, estimates | Database |
| `drafts` | Draft reports | Index `internal` |
| `notes` | Analyst notes | Index `internal` |
| `external_public` | Filings and other public company documents | Index `external` |
| `external_licensed` | Transcripts, news and third-party research under licence | Index `external` |

Switch rules:

- A switch has three states: off, all signed-in users, named roles.
- Code reads the state from the policy snapshot at query time. A change needs no rebuild.
- The build sets every collection to off.
- A switch opens or closes a whole collection. In an open collection the entitlement list decides which reports a role may read. Compliance records the decision for each collection in the admin screen before launch.
- One officer can tighten a switch. Loosening needs two officers.
- Compliance audits the switches every quarter.
- If compliance approval of D2 is late, drafts and notes stay off at the pilot (question NQ5, default).

Entitlement list (D2, changed on 23 December 2026). The rules are in [architecture.md](architecture.md), section 8.2a.

- At most one row for each role: its research areas (equity, economics, FICC) and, where needed, its report types. A role with no row reads nothing.
- The restricted list applies to every role as well. No entry of the entitlement list opens a restricted company.
- One officer can take access away. New access needs two officers (assumption: the same rule as for a switch).
- With no valid list every question is declined. A change holds within 60 seconds.
- Compliance audits the list every quarter, with the switches.

Draft safeguards:

- A banner on every draft citation.
- A draft or a note is never a number source for an answer on reports. An answer to the owner of a
  private note may give a number of that note, with the label "My note"
  ([specs/19-notes-and-drafts.md](specs/19-notes-and-drafts.md)).
- 10% of answers that cite drafts are reviewed (starting value).

**Known tension.** The compliance research for this design recommends a corpus of published research only. Decision D3 includes drafts and notes. The switch and the safeguards are the control. This is risk R3, owned by compliance.

## 9. Restricted list and quiet periods

Compliance owns this control.

| Item | Rule |
|---|---|
| Where it is kept | By hand, in the admin application (D5) |
| An entry holds | Company, names, aliases, tickers, start and end time, who entered it, who approved it |
| Quiet period | An entry with an end time |
| Add an entry | One officer |
| Remove an entry | Two officers |
| Watch list | Never enters the assistant. Compliance uses it only to search the records |
| Policy snapshot | The admin application writes a new versioned snapshot on every change |
| Reload | The application reloads the snapshot every 10 seconds (starting value) |
| Stale snapshot | If its copy is older than 60 seconds, the application declines every question (starting value) |
| Effect | A restricted-list change or a withdrawal takes effect within 60 seconds |
| Alias sweep | When an alias changes, the worker re-tags passages |
| Audit | Compliance audits the list every quarter |

The list is enforced at six points:

1. The question.
2. The search filter.
3. The screen after search.
4. The typed lookups.
5. Each sentence before release.
6. History, stored summaries, suggestions and starters, on every turn.

**Canaries.** At start-up and every hour, test questions about a synthetic restricted company must return nothing. A failure pages the engineer on call and switches the assistant to decline mode.

**Publication.** Only a publication event makes a report loadable. Nothing is answerable before publication.

**Withdrawal.** The withdrawn document enters the policy snapshot first, so answers stop citing it within 60 seconds. The index delete follows.

## 10. Records, retention and audit

### Order of writes

1. Before a block reaches the browser, one transaction writes its text and appends its hash-chained row to the ledger. No ledger write, no release.
2. At the end of the turn the application writes one record to the immutable container.
3. Every 5 minutes a sweep writes any missing record from the ledger (starting value).
4. Every day the ledger turns, the record files and the manifest must agree.

The ledger table is tamper-evident. It is not write-once storage. The write-once copy is in Blob Storage.

### What a record holds

- User, roles, time.
- Question and answer as shown.
- Passages retrieved and sent, with versions.
- Model, prompt, retrieval and shield versions.
- Control decisions.
- Copy and export events.
- Feedback.
- Review events.

### Retention

| Item | Rule |
|---|---|
| Period | 7 years. It covers the 3-year, 6-year and 5-to-7-year periods |
| Lock | A locked policy cannot be shortened. Default: unlocked in the pilot, locked before rollout. Legal must confirm the period first (question NQ6) |
| Storage | Assessed for SEC Rule 17a-4(f). Confirm with counsel |
| Audit | Storage policy audit each quarter |
| Size | 12 million records a year × 20 KB (assumption) = 240 GB a year, or 1.68 TB after 7 years |
| Chat tables | Purged after 13 months (starting value). The record is not affected |
| Region loss | Database and storage replication are asynchronous. A region loss can lose the last minutes of records. The target is at most 15 minutes. That conflicts with the launch gate's 100% of records. It is an open point: compliance must accept this in writing (risk R9) |
| Old conversations | Conversations from the reference product are exported once to write-once storage and not shown in the new application (assumption; compliance confirms) |

### Audit trail

| Evidence | Where |
|---|---|
| Every released block, hash-chained | `audit` ledger table |
| One record per turn | `records` container |
| Admin actions and approvals | `audit` and `policy` data |
| Review events with reviewer, time and outcome | Review queue; the turn's record |
| Reads of conversations by reviewers | Logged by the admin application |
| Gate results | Stored with each release |
| Versions in force | Each turn's record |

## 11. Supervision and review

- Review is risk-based. Each review records the reviewer, the time and the outcome.
- The review queue takes restricted and own-view hits, quarantined passages, first-page mismatches, complaints and sampled answers.
- A stronger model re-judges 1,000 answers a day (2%). People review the disagreements.
- 10% of answers that cite drafts are reviewed (starting value).
- User feedback is a thumb and a reason, stored with the turn.
- Written supervisory procedures are required. Compliance owns them.

## 12. Privacy and monitoring notice

### What is kept

| Data | Where | How long |
|---|---|---|
| Questions and answers as shown, user, roles, time, sources, versions, control decisions, copy and export events, feedback, review events | Write-once record | 7 years |
| Conversations, turns, blocks, feedback | Chat tables | 13 months (starting value) |
| Traces and metrics | Monitoring | No question or answer text |
| Suggestion statistics | Counts per role, kind and template | Only for groups of 20 or more (starting value) |

### Rules

- A personal-data check runs on each question. Government identifiers and bank or card numbers block the question, with a notice (question NQ12, default).
- The application enforces conversation ownership. A user sees only their own conversations.
- Reviewers read through the admin application. Each read is logged.
- The system builds no per-user profile. It does not track individual clicks (D9).
- Type-ahead uses a public company and ticker list that is identical for all users.

### Notices users see

- A notice at first use that they are using an AI system, as Article 50 of the EU AI Act requires.
- The label on every answer: "AI-generated summary, not a research report. Verify against the source." The label is in the record and travels with copy and export. Since 2026-12-28 the screen does not repeat it above each answer, by decision of the product owner. Compliance has not confirmed that choice yet.
- A decline reason: no evidence, restricted, out of scope, needs clarification, or service problem.

Compliance owns the wording of declines and notices.

### Monitoring notice: open item

The design does not yet hold the text of a staff privacy and monitoring notice. The notice must state the facts in the table above: what is recorded, for how long, and who may review it. Confirm these points with counsel before launch:

- The legal basis for keeping the record, and a privacy impact assessment.
- The process for a person's access request.
- Whether the write-once record overrides a request to erase personal data. This is not checked (Q32 in [../intent.md](../intent.md)).
- Safeguards if models or logs sit outside the region of the users.
- A contract term that bans the supplier from training on questions.

## 13. Security controls and their owners

| Control | Rule | Owner |
|---|---|---|
| Sign-on | Single sign-on through Microsoft Entra ID, from the corporate network only at launch | Security |
| Entry point | The Application Gateway is the only entry. Every data service has a private endpoint and no public access | Security |
| Secrets | Managed identities everywhere. No keys and no shared secrets | Security |
| Data zone | Azure Policy denies Global model deployments | Not named yet |
| Rate limits | 10 questions a minute and 500 a day per user (starting values) | Not named yet |
| Injection, at load | Every document is sanitised. External content, drafts and notes are also scanned. Hits are quarantined | Not named yet |
| Injection, at question | Each question is scanned, in parallel with the router when the router is asked | Not named yet |
| Quarantine release | In-house content | Content owner |
| Kill switches | Per collection, per path, and one global passage-only mode | Named in each runbook |
| Penetration test | | Security |

Security decides network, identity and keys. The design names no owner for the other rows. The engineering lead owns operations and runbooks.

In-house published reports are not scanned. They passed supervisory approval, and a false alarm would cut coverage.

The application calls the shield itself, so the control does not depend on the model supplier.

Controls mapped to the OWASP Top 10 for LLM applications, 2026 edition:

| Risk | Control |
|---|---|
| LLM01:2026 Prompt Injection | Sanitise and scan; no tools |
| LLM02:2026 Sensitive Information Disclosure | Switches; restricted list; no answer cache |
| LLM03:2026 Excessive Agency | Read-only; typed plan |
| LLM04:2026 Supply Chain | Pinned versions; supplier register |
| LLM05:2026 Data and Model Poisoning | Systems of record only; scan; quarantine |
| LLM06:2026 Unbounded Consumption | Rate limits; step and token caps |
| LLM07:2026 Misinformation | Evidence gate; sentence checks; launch gate |
| LLM08:2026 Hidden Context Exposure | No lists or secrets in prompts |
| LLM09:2026 Vector and Embedding Weaknesses | Index per risk class; filters; deletes |
| LLM10:2026 Improper Output Handling | Escaped output; code-built links |

## 14. Regulatory map by region

Which regions apply is open (Q19 in [../intent.md](../intent.md)). The default is more than one region, with the strictest rule applied.

"Confirm with counsel" marks a point that the evidence could not verify, or that needs a legal reading.

### 14.1 United States

| Rule or item | What it means here | Control in the design | To confirm |
|---|---|---|---|
| FINRA Rule 2241, research reports | An answer with new analysis, or a new rating, price target or estimate, can itself be a research report. A report must not be answerable before it is published. Quiet periods apply to firms in a deal | No own view (section 16). Only a publication event makes a report loadable. A quiet period is a restricted-list entry with an end time | FINRA has a project to streamline the research rules. No notice yet. Re-check before launch |
| FINRA Rule 2210, communications with the public | The firm is responsible for a communication whether a person or AI wrote it. A change on projections is effective 2027-02-01 | The assistant still states no projections. Users are signed-in staff, on the corporate network only at launch | FINRA Notice 26-14 on risk-based approval of communications is not final. Any client-facing use adds approval, disclosure and labelling duties. Confirm with counsel first |
| FINRA Rule 3110, supervision | Review may be risk-based. The evidence must name the reviewer and the item | Review queue with reviewer, time and outcome | Written supervisory procedures |
| FINRA Rule 4511 and SEC Rule 17a-4, records | Periods of 3 years and 6 years. Electronic records need write-once storage or a complete audit trail | 7 years on immutable storage, plus a hash-chained ledger | Whether staff questions to an internal assistant are broker-dealer records is not settled. Confirm with counsel |
| SEC Regulation AC, analyst certification | A summary is not the analyst's certified text | Answers cite and link the report. The label says the answer is not a research report | |
| SEC proposal on record keeping of 2026-12-10 | May change which AI outputs are records. Its discussion of AI covers investment advisers only | All questions and answers are kept, so either outcome can be met | A proposal only. Do not design to it. The comment deadline is not verified. Confirm with counsel |
| US model-risk guidance | The current bank guidance leaves generative AI out of scope and is not enforceable. The firm's own policy decides | AI inventory entry, test set, release gate, model-risk owner | The agencies' request for information on AI in model risk is planned. Whether the firm's model-risk process covers the assistant is open (Q31 in [../intent.md](../intent.md)) |
| NIST AI Risk Management Framework | Version 2.0 is a draft. Comments close 2027-02-08 | Map controls to the current version. Re-map when 2.0 is final | |

### 14.2 European Union

| Rule or item | What it means here | Control in the design | To confirm |
|---|---|---|---|
| EU AI Act | Article 50 applies from 2026-08-02. High-risk dates are 2027-12-02 and 2028-08-02. The assistant is not high-risk on its face | A notice at first use. A label on every answer that travels with copy and export | Whether the firm is a provider, a deployer or both. Whether the duty to mark generated text covers a summary: assume it does. Confirm both with counsel |
| EU Code of Practice on marking AI content | The basis for marking | The answer label | The design does not yet describe machine-readable marking of exported text. Confirm with counsel whether it is needed |
| MiFID II record keeping | A period of 5 to 7 years | 7 years covers it | Whether the assistant's answers fall in this record class is a legal question. Confirm with counsel |
| Market Abuse Regulation | Drafts, notes and working files can hold inside information. The compliance research for this design recommends a corpus of published research only | Every collection starts off. Draft safeguards. A compliance decision per collection (risk R3) | The article text and the rules on summaries of recommendations are not verified. Confirm with counsel |
| DORA | Cloud and model suppliers are third-party providers. A list of critical providers exists | Register entry and contract terms. Check suppliers against the list | The article detail is not verified. Whether the assistant supports a critical or important function. Confirm with counsel |
| GDPR | Chat logs hold personal data. Privacy rules push for short retention. Record rules push for long retention | The regulated record is immutable for its period. Chat tables purge after 13 months (starting value). Telemetry holds no question or answer text | Article-level points are not verified. See section 12. Confirm with counsel |

### 14.3 United Kingdom

| Rule or item | What it means here | Control in the design | To confirm |
|---|---|---|---|
| FCA approach to AI | The regulator relies on existing frameworks. A named senior manager should own the assistant | The accountable senior owner | |
| Record keeping | Expected to match the EU period of 5 to 7 years | 7 years | Not verified. Confirm with counsel |
| Market abuse rules | Recommendations must be presented objectively, with conflicts disclosed | A rating or price target appears only as the report states it, with its date and a link to the disclosures | The Handbook text is not verified. Confirm with counsel |
| Model-risk statement | Its scope is firms with internal model approval | The evidence is prepared anyway: inventory entry, gate results | Whether it applies to the firm |
| Outsourcing and operational resilience | The UK has its own rules | Supplier register and contract terms | Not verified. Confirm with counsel |

### 14.4 Items to watch

Compliance owns this list and reviews it each quarter.

| Item | Status |
|---|---|
| SEC proposal on record keeping of 2026-12-10 | May change which AI outputs are records |
| FINRA draft guidance on AI tools; FINRA project to streamline the research rules | No notice yet |
| FINRA Notice 26-14 on risk-based approval of communications | Not final |
| FINRA Rule 2210 change on projections | Effective 2027-02-01. The assistant still states no projections |
| US agencies' request for information on AI in model risk | Planned |
| NIST AI Risk Management Framework 2.0 draft | Comments close 2027-02-08 |
| EU AI Act | Article 50 applies from 2026-08-02. High-risk dates are 2027-12-02 and 2028-08-02. The assistant is not high-risk on its face |
| EU Code of Practice on marking AI content; DORA list of critical providers | Basis for marking; check suppliers against the list |

### 14.5 Open points for compliance and counsel

- Staff who have been brought over an information barrier may need a separate access profile. Access follows the role (D2), not the person. A separate role with its own row would do it. Compliance must decide.
- What the research portal does today for a restricted or suspended company. The assistant should match it (Q20 in [../intent.md](../intent.md)).
- Whether answers may be sent to clients. The design is for signed-in staff only.

## 15. Third parties and licensed content

### Suppliers

- The cloud supplier and each model supplier have an entry in the firm's supplier register.
- Contract terms: no training on firm data, audit rights, exit plan, data location.
- Compliance checks suppliers against the DORA list of critical providers.
- Model versions are pinned. All processing stays in one data zone.
- Where models may run is not decided (risk R2; Q22 in [../intent.md](../intent.md)). The product owner decides in phase 0. The proof of concept does not answer the question: its data is in Canada Central, and its models are regional deployments in Canada East ([azure-stack.md](azure-stack.md), section 8.7).
- A model from a second supplier can change the data processor. For one such model family the platform offers a Data Zone Standard deployment in the US only, and that supplier is then the data processor. A change of supplier is a class 3 change.

### Licensed content

| Rule | Detail |
|---|---|
| Collection | `external_licensed` holds transcripts, news and third-party research under licence |
| Default | The licensed collection stays off until the licence is clear (risk R10, content owner) |
| Third-party research | Loads only after the licence check and after rollout (question NQ13, default). About 130,000 reports in the catalogue; about $15,300 and 108 hours once cleared |
| News and third-party research | Only after the licence check |
| Public content | `external_public` holds filings and other public company documents |
| Layout | External passages take at most 30% of the writer's slots (starting value). They appear as a separate, labelled source group |
| Disclosures | Each cited report links to its disclosures and carries its regulatory label |

Each licence must be read before a source is switched on. The compliance research for this design found no primary source for vendor terms. Confirm with counsel that each licence allows three things: use in retrieval, display to all signed-in users, and sending the text to the model supplier. The same check applies to any vendor estimates held in `facts`.

## 16. What the assistant must never do

| Never | Enforced by |
|---|---|
| State a rating, target, estimate or recommendation that a cited source does not state | Writer contract; own-view check on each sentence. A hit stops the answer, declines and opens a review item |
| Produce new research or alter a recommendation. New analysis can itself be a research report under FINRA Rule 2241 | Same |
| State a projection of its own | Own-view check; suggestion wording policy |
| Fill a gap from model knowledge | Evidence gate; a glossary miss ends in a decline (D11) |
| Show unchecked model text | The model streams to the application, not to the browser. Each sentence is checked and written to the ledger first |
| Show content about a restricted company | Six enforcement points; canaries |
| Make a report answerable before publication | Only a publication event makes a report loadable |
| Take a number from a chart, a draft or a note | Number check; code inserts every structured value |
| Write its own database query | Typed lookups from a fixed set |
| Act or write to another system | Read-only; no tools |
| Serve a cached answer | No answer cache. A cached answer bypasses per-user filters |
| Answer with a model that has not passed the gate | Pinned versions; class 3 approval |
| Present its text as a research report | The label on every answer |
| Build a per-user profile or track individual clicks | Counts by role, kind and template only (D9) |
| Give advice wording, questions about people, or restricted names in suggestions | Suggestion wording policy |

Out of scope for the first release: investment opinions of the assistant's own, and trade execution.

What every answer shows, per cited report: title, analyst and publication time; rating and price target only as the report states them, with their date; links to the report and its disclosures; the regulatory label; a note when a newer report on the same company exists.

## 17. Risk register

The product owner and compliance review the register monthly. These IDs are separate from the risk IDs in [../intent.md](../intent.md).

| ID | Risk | Control | Owner |
|---|---|---|---|
| R1 | The speed gate fails: pay-as-you-go has no speed floor | Reasoning off; load test in phase 3; capacity levers | Engineering lead |
| R2 | Where models may run is undecided; an EU data zone has fewer speed fallbacks | One model interface; decide in phase 0 | Product owner |
| R3 | Drafts and notes expose unpublished views | Collections start off; safeguards; compliance decision | Compliance |
| R4 | The parser misreads multi-column pages | Bake-off; coverage count; review items | Engineering lead |
| R5 | No usage logs: mix, volume and cost may differ | Log from day one; re-plan after the pilot | Product owner |
| R6 | Support check accuracy is unknown | Bake-off; code checks numbers; daily sample | Model-risk owner |
| R7 | Disk use per passage is unverified | 100,000-passage sample | Engineering lead |
| R8 | The lower-cost writer retires on 2027-10-26 | Retirement job; gate on the replacement | Engineering lead |
| R9 | A region loss can lose up to 15 minutes of records | Written acceptance, or a stricter design | Compliance |
| R10 | Licences for external content are unclear | The licensed collection stays off | Content owner |
| R11 | Labelling the test set is slow | Start in phase 0 | Model-risk owner |
| R12 | The ranker scale shifts on a model update | Re-set the gate values; weekly gate run | Engineering lead |

Not verified yet. Each item has a test in phase 0 or the pilot:

- Disk use per passage.
- Parser accuracy and speed.
- Support check accuracy.
- Pay-as-you-go speed.
- Search queries per second.
- Same-zone spillover.
- Image token price.
- Price of the personal-data check.
- Availability of other embedding models in the data zone.
- Parsing of structured output as it streams.

## 18. Open decisions for the product owner

If a question has no answer, the default applies.

The NQ IDs are the design's own. [../intent.md](../intent.md) asks the same questions under its own numbers: NQ1 is Q63, NQ2 is Q64, NQ3 is Q65, NQ4 is Q72, NQ5 and NQ11 are Q76, NQ6 is Q79, NQ7 is Q29 and Q80, NQ8 is Q68, NQ9 is Q66, NQ10 is Q67, NQ12 is Q25 and NQ13 is Q71. The defaults agree except for NQ12: the intent's default for Q25 is to allow the text and mask it in logs.

| ID | Tag | Question | Default |
|---|---|---|---|
| NQ1 | Blocking | What counts as "first words within 2 seconds"? | A code-written source line |
| NQ2 | Important | The stronger writer with reasoning misses the 10-second target. What gives? | Use it with reasoning off |
| NQ3 | Important | Which configuration at launch? | The bake-off decides: higher-quality only for a gain of 2 points |
| NQ4 | Important | Which documents count for a current-view question? | The last 12 months, with one labelled fallback |
| NQ5 | Blocking | If compliance approval of D2 is late, what opens at the pilot? | Drafts and notes stay off |
| NQ6 | Blocking | When is the 7-year retention policy locked? | Unlocked in the pilot, locked before rollout |
| NQ7 | Blocking | Who holds the encryption keys? | Microsoft-managed keys, unless firm policy demands customer-managed keys |
| NQ8 | Important | Which statistic passes the gate? | The one-sided 95% lower bound |
| NQ9 | Later | What happens to a sentence that fails a check? | Drop it with a notice; stop after two |
| NQ10 | Later | What happens on a glossary miss? | Search and cite, else decline and queue the term |
| NQ11 | Important | How do drafts and notes arrive? No central store exists | None at the pilot; authors upload at rollout |
| NQ12 | Important | What does the personal-data check do on a hit? | Block the question with a notice |
| NQ13 | Later | When does third-party research load? | After the licence check and after rollout |

## 19. Review cadence

| When | Review | Owner |
|---|---|---|
| Daily | Record count | Compliance |
| Daily | Coverage report | Content owner |
| Daily | Review queue | Compliance |
| Daily | Re-judged sample | Model-risk owner |
| Daily | Model retirement check | Engineering lead |
| Weekly | Gate run and speed run | Engineering lead |
| Monthly | Cost report | Product owner |
| Monthly | Risk register | Product owner and compliance |
| Monthly | Glossary, synonym map and templates | Content owner |
| Quarterly | Audit of switches, entitlement list and restricted list | Compliance |
| Quarterly | Regulatory items to watch | Compliance |
| Quarterly | Storage policy audit for retention | Compliance |
| Quarterly | Test set refresh | Model-risk owner |
| Twice a year | Failover drill | Engineering lead |
| Each release | Gate results stored; approval record | Product owner |
| Each class 2 or 3 change | Full gate | Approvers for the class |

The operating calendar, with the automatic checks, is in [maintenance.md](maintenance.md).
