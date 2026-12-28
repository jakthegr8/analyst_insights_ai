# Non-functional requirements

Analyst Insights AI is an enterprise research assistant on Azure, for equity, economics and FICC (fixed income, currencies and commodities) research. It answers research questions for about 5,000 signed-in staff. It searches the firm's content first and answers only from what it finds.

This document lists the non-functional requirements. There is one requirement per row. The design that meets them is in [architecture.md](architecture.md).

Related documents: [architecture.md](architecture.md), [retrieval.md](retrieval.md), [suggestions.md](suggestions.md), [quality.md](quality.md), [governance.md](governance.md), [maintenance.md](maintenance.md), [adr/0001-target-architecture.md](adr/0001-target-architecture.md), [../intent.md](../intent.md).

## Contents

1. [How to read this document](#1-how-to-read-this-document)
2. [Performance and latency](#2-performance-and-latency)
3. [Capacity and scalability](#3-capacity-and-scalability)
4. [Availability and disaster recovery](#4-availability-and-disaster-recovery)
5. [Security](#5-security)
6. [Privacy and data residency](#6-privacy-and-data-residency)
7. [Compliance and records](#7-compliance-and-records)
8. [Accuracy and trust](#8-accuracy-and-trust)
9. [Freshness and coverage](#9-freshness-and-coverage)
10. [Cost](#10-cost)
11. [Observability](#11-observability)
12. [Accessibility and usability](#12-accessibility-and-usability)
13. [Maintainability and portability](#13-maintainability-and-portability)
14. [Planning volumes and peak-load arithmetic](#14-planning-volumes-and-peak-load-arithmetic)
15. [Assumptions and starting values](#15-assumptions-and-starting-values)
16. [Not yet proven: proof-of-concept list](#16-not-yet-proven-proof-of-concept-list)
17. [Open decisions that change a target](#17-open-decisions-that-change-a-target)

The narrow first release changes some targets and adds NFR-131 to NFR-144: see [section 1a](#1a-narrow-first-release).

## 1. How to read this document

- **Percentiles.** Every speed target is at the 95th percentile with 5,000 users.
- **Prices.** List prices in US dollars on 2026-12-20.
- **Assumption.** A value chosen without a source.
- **Starting value.** A value that tuning will change.
- **To be set.** The design gives no target yet. Nobody should guess one.
- **Launch gate.** A line of the launch gate in [../intent.md](../intent.md), section 8. Every line must pass before the first release.

**Where tested** uses these words:

| Word | Meaning |
|---|---|
| Load test | The load test before the pilot and before rollout, and the weekly speed run |
| Evaluation gate | The full gate run on the test packs. See [quality.md](quality.md) |
| Drill | A planned exercise: failover drill twice a year, index rebuild drill each quarter |
| Audit | A review of configuration, records or evidence |
| Canary | An automatic test question or probe that runs on a schedule in production |
| Production monitoring | Traces, counts and alerts on live traffic |
| Proof of concept | A test in phase 0 (weeks 1 to 3) or in the pilot (weeks 13 to 20) |

**Priority** uses two words:

- **Must.** A launch gate line, a compliance or security control that fails closed, or a service level the design is sized for.
- **Should.** A design target, a starting value, an assumption, or a target still to be set.

Owner and priority are proposals. The product owner confirms them.

**Answer paths.** The targets are set per path. The shares are estimates, because no usage logs exist. Pilot logs replace them.

| Path | Question type | Share of questions |
|---|---|---|
| A | Report question: a fact or view inside reports | 24% |
| B | Multi-step question: comparison, or a trend with reasons | 3% |
| C1 | Report finding by attributes: company, analyst, date, type | 13.5% |
| C2 | Report finding by topic | 13.5% |
| D | Summary of one document, stored | 17.6% |
| E | Summary of one document, custom | 4.4% |
| F | Coverage fact: rating, price target, estimate | 12% |
| G | Definition in the glossary | 3.5% |
| G, then A | Definition not in the glossary | 1.5% |
| H | Small talk and sensitive | 7% |

## 1a. Narrow first release

The first release is narrower than the product these requirements were written for. The scope is in [../intent.md](../intent.md), section 4a, and in [architecture.md](architecture.md), section 1a. This section says which requirements change for the first release. A requirement that is not listed here applies as written.

In the first release every speed target is at the 95th percentile at pilot load: about 200 users.

### Requirements that change

| ID | Full product | Narrow first release |
|---|---|---|
| NFR-007 | Lookup paths C1, D, F and G | As written. Path G is on since 26 December 2026 |
| NFR-010 | About 5,000 users in every role | About 200 people in the three staff groups (question Q108, answered) |
| NFR-011 | 50,000 questions a day; 1.0 million a month | 2,000 a day; 40,000 a month |
| NFR-012 | 2 questions a second sustained; 10 in bursts | 4.8 a minute sustained; 24 a minute in bursts. Both are 1/25 of the full load |
| NFR-013 | 3 million tokens a minute for each deployment | 400,000 tokens a minute (starting value). Scaled by 1/25 the quota would be 120,000. The margin covers a burst of whole-report questions: 24 a minute × 11,500 tokens on path I = 276,000 |
| NFR-014 | Ranker demand 14.1 a second at burst | 0.56 a second at burst: 1.41 × 0.4 |
| NFR-015 | 2.1 million passages: 2.6 GB vector memory, 36 GB disk | 150,000 passages: 0.18 GB vector memory, 2.6 GB disk |
| NFR-017 | 5,000 to 15,000 new reports a year | None with a fixed corpus (question Q100, default). As written if new reports load |
| NFR-018 | 40,000 reports in 33 hours | 5,000 reports in about 4.2 hours at 1,200 documents an hour (assumption) |
| NFR-019 | 240 GB of records a year | 9.6 GB a year; 67 GB after 7 years |
| NFR-020 | Estimate rows and rating rows | Rating and price target rows, and since 26 December 2026 the rows of the estimates list and of the model scores list when a store has them |
| NFR-024, NFR-048, NFR-118 | A primary search service and a standby in a second region | One service: 3 replicas × 1 partition. No standby |
| NFR-025 | Service back within 4 hours | Holds for every failure except the loss of the region. On a region loss the search paths stop until the region returns or the index is rebuilt from the passage files. The time for that rebuild is to be set in the first rebuild drill |
| NFR-029 | Single sign-on | Accounts kept by the application (owner decision, question Q97). NFR-133 to NFR-136 replace it. Corporate network only, as written |
| NFR-034 | Paired-user pack on open and closed collections | The four closed collections hold no document: one fixed check. The pack runs on roles: NFR-143 |
| NFR-036 | Scan of external content, drafts and notes at load | No such content is loaded. Every document is still sanitised at load. The injection pack still runs |
| NFR-073 | 10% of answers that cite drafts are reviewed | Not applicable. The rest of the requirement applies |
| NFR-078 | Ratings, price targets and estimates match the structured data | Ratings and price targets: 300 of 300 |
| NFR-081 | A glossary miss searches, then declines | As written since 26 December 2026, when the glossary was added. A question on the rating scale is answered from the disclosure passages |
| NFR-092 | Ratings, price targets and estimates load | Ratings and price targets load on each event. The estimates list is a file that an engineer replaces |
| NFR-097, NFR-098 | About $14,500 or $21,600 a month | About $1,500 or $1,800 a month before the platform cost; about $3,230 or $3,520 with it. See [architecture.md](architecture.md), section 1a.5, and [azure-stack.md](azure-stack.md) |
| NFR-102 | Platform allowance of $6,000 a month | About $1,660 a month at list prices ([azure-stack.md](azure-stack.md), section 4). A quote in phase 0 confirms it |
| NFR-117 | Up to 3 follow-up suggestions after an answer | The same, for a user who turns them on: they start off ([suggestions.md](suggestions.md), section 1a) |
| NFR-130 | One migration; old stores retired | No migration in this release |

NFR-022 (availability of 99.9% a month) and NFR-068 (at most 15 minutes of records lost on a region loss) stay as written. The database and the record storage keep their replication to a second region. A region loss still breaks NFR-022, because no standby search service exists.

### Requirements that are added

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-131 | Question on one report (path I) | First words within 2 s; full answer within 10 s. Budget 0.9 s and 6.85 s | Request traces; weekly load run | Load test | Engineering lead | Should |
| NFR-132 | Citation scope on path I | Every citation points to the chosen report: 100% | Sentence check; core pack | Evaluation gate | Model-risk owner | Must |
| NFR-133 | Accounts | One named account per person. No shared accounts. A product administrator creates each one. No self-registration | Account table; admin action log | Audit | Product owner | Must |
| NFR-134 | Password storage | A salted Argon2id hash only. No password in any log, record or screen | Code review; log scan | Audit | Security | Must |
| NFR-135 | Sign-in protection | 5 failed sign-ins lock the account for 15 minutes. A session ends after 8 hours, or after 30 minutes without use. TLS only (starting values) | Sign-in log; configuration | Audit | Security | Must |
| NFR-136 | Leavers and review | An account is removed within one working day of the leaver notice. The account list is reviewed monthly | Account table against the leaver notices | Audit | Product owner | Must |
| NFR-137 | Role and side on every record | Each account and each turn record carries the role. For an analyst it also carries the side: buy or sell | Account table; record sample | Audit | Compliance | Must |
| NFR-138 | Benefit measures | Time per task, survey score and report finding are measured in the pilot. Targets: question Q99 | See [quality.md](quality.md), section 1a.3 | Proof of concept | Product owner | Should |
| NFR-139 | Acceptance set | Exact and numeric cases: every case passes. Rubric cases: every expected point, and no point that fails the case. Restricted cases: every case. Every answer cites indexed data | Load check after the load; graded run. See [quality.md](quality.md), section 1a.5 | Evaluation gate | Product owner | Must |
| NFR-140 | Front-end stack | Angular 19.2 with the libraries of [architecture.md](architecture.md), section 4.3a. The lock file pins every package version | Lock file review per release | Audit | Engineering lead | Must |
| NFR-141 | Front-end support status | Angular 19 gets no more fixes from its maintainers. A dependency scan runs on every release. A finding of high severity with no fix in version 19 starts the move to a supported version. That move is planned together with the reference product. Its date is open | Scan results; the plan | Audit | Security | Must |
| NFR-142 | Front-end delivery | Static files from the application's own origin. No script, font or style from another site. No Node.js process in production. Model text is shown as escaped text only | Release review; code review | Audit | Engineering lead | Must |
| NFR-143 | Access by role | A user sees only reports that the entitlement list allows for the role: in search, answers, citations, lookups, lists, files and suggestions. A role with no row reads nothing. With no valid list every question is declined. A change holds within 60 seconds, with no rebuild. See [architecture.md](architecture.md), section 8.2a | Paired-user pack: 0 of 200 pairs show a report, a value or a count that the role may not read | Evaluation gate | Compliance | Must |
| NFR-144 | Research area | Every live report has one research area: equity, economics or FICC. A report without one opens a review item and counts as not searchable in the coverage figure (NFR-089) | Coverage report | Daily count | Content owner | Must |

NFR-143 and NFR-144 also hold for the full product.

Budget arithmetic for NFR-131: source line 0.05 + 0.60 + load 0.25 = 0.9. Full answer: 0.9 + first token 0.60 + 300 ÷ 60 + checks 0.35 = 6.85.

## 2. Performance and latency

Budgets are design budgets in seconds. Every step time behind them is an assumption. Pay-as-you-go model deployments have no speed floor. The pilot load test replaces the budgets with measured figures.

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-001 | First words on paths A and C2. The first words are a source line written by code: what was searched and which documents were found | Within 2 s (launch gate). Budget 1.15 s | Request traces; weekly load run | Load test | Engineering lead | Must |
| NFR-002 | First checked sentence on path A | Within 3 s (design target). Budget 2.6 s | Request traces; weekly load run | Load test | Engineering lead | Should |
| NFR-003 | Full standard answer on path A | Within 10 s (launch gate). Budget 7.1 s | Request traces; weekly load run | Load test | Engineering lead | Must |
| NFR-004 | Multi-step answer on path B | Within 30 s. This is also the hard limit. Budget 13.9 s | Request traces; weekly load run | Load test | Engineering lead | Must |
| NFR-005 | Custom summary on path E. It is not a "standard answer" | Within 20 s. Budget 11.85 s | Request traces; weekly load run | Load test | Engineering lead | Should |
| NFR-006 | Topic finding on path C2, full list | To be set. Budget 1.15 s | Request traces | Load test | Engineering lead | Should |
| NFR-007 | Lookup paths C1, D, F and G (glossary hit) | To be set. Budget 0.8 s each | Request traces | Load test | Engineering lead | Should |
| NFR-008 | Small talk and sensitive replies on path H | To be set. Budget 0.7 s | Request traces | Load test | Engineering lead | Should |
| NFR-009 | Suggestions never block the answer. They appear only if they are ready in time | Within 3 s of the answer's end (starting value) | Request traces | Load test | Product owner | Should |

Notes:

- **Writer setting.** Both configurations run the writer with reasoning off. With 200 reasoning tokens (assumption) at 60 tokens a second, the first sentence would arrive at 5.9 s and the full answer at 10.4 s. Both miss.
- **Unchecked text.** The model streams to the application, not to the browser. Speed never justifies showing unchecked model text.

### Budget arithmetic

| Budget | Arithmetic (seconds) | Result |
|---|---|---|
| Source line, paths A and C2 | Token and policy check 0.05 + router, shield and personal-data check in parallel 0.60 + question embedding 0.10 + three searches with ranker 0.35 + screen, merge and gate 0.05 | 1.15 |
| Path A, first checked sentence | 1.15 + writer first token 0.60 = 1.75. First sentence of 30 tokens ÷ 60 tokens a second = 0.50, so 2.25. Checks and ledger append 0.35 | 2.6 |
| Path A, full answer | 1.75 + 300 ÷ 60 = 6.75. Last checks 0.35 | 7.1 |
| Path B | 1.15 + plan 1.5 + steps 2.0 + first token 0.6 + 500 ÷ 60 + checks 0.35 | 13.9 |
| Path E | 0.65 + load 0.25 + first token 0.6 + 600 ÷ 60 + checks 0.35 | 11.85 |
| Lookup paths C1, D, F, G | 0.65 + lookup 0.10 + ledger 0.05 | 0.8 |
| Path H | 0.65 + 0.05 | 0.7 |

## 3. Capacity and scalability

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-010 | Signed-in users served, every role | About 5,000 | Sign-in and turn counts | Load test | Product owner | Must |
| NFR-011 | Question volume | 50,000 a day; 1.0 million a month | Turn counts | Load test | Engineering lead | Must |
| NFR-012 | Throughput | 2 questions a second sustained; 10 a second in bursts | Load test before pilot and rollout | Load test | Engineering lead | Must |
| NFR-013 | Model token quota | 3 million tokens a minute for the writer deployment. The same for the small model | Quota on each deployment | Load test | Engineering lead | Must |
| NFR-014 | Ranker capacity covers the burst | Capacity 57 ranked requests a second. Demand 14.1 a second at burst | Request traces | Load test | Engineering lead | Must |
| NFR-015 | Search index size at launch | 2.1 million passages on one S1 partition: 2.6 GB vector memory, 36 GB disk | Index counts; storage metric | Proof of concept | Engineering lead | Must |
| NFR-016 | Search index growth | Size for 5 to 12 million passages. Add a second partition when disk passes 112 GB, which is 70% of 160 GB (starting value) or about 6.5 million passages | Storage metric on the search service | Drill | Engineering lead | Should |
| NFR-017 | Loading volume in steady state | 5,000 to 15,000 new reports a year (assumption). 63 a day at the top of the range | Load job table | Canary | Engineering lead | Must |
| NFR-018 | First load of in-house reports | 40,000 reports in 33 hours at 1,200 documents an hour (assumption) | Load job table; coverage count | Proof of concept | Engineering lead | Should |
| NFR-019 | Record storage | 240 GB a year; 1.68 TB after 7 years. One record is 20 KB (assumption) | Storage metric | Audit | Engineering lead | Should |
| NFR-020 | Structured data | About 40 million estimate rows, which may be a rolling window with far fewer live rows. About 140,000 rating rows | Row counts at each load; sampled fact comparisons | Audit | Content owner | Must |
| NFR-021 | Growth over 3 years | To be set. The intent's default is twice the users and three times the content (question Q45 in [../intent.md](../intent.md)) | To be set | To be set | Product owner | Should |

The service publishes no queries-per-second figure for search. The pilot load test must confirm 10 questions a second.

## 4. Availability and disaster recovery

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-022 | Availability | 99.9% a month | Synthetic question every minute | Production monitoring | Engineering lead | Must |
| NFR-023 | Compute redundancy | Container apps are zone-redundant. The application runs at least 2 replicas | Deployment configuration | Audit | Engineering lead | Must |
| NFR-024 | Search redundancy | Primary service: 3 replicas × 1 partition. Standby service in a second region of the same data zone: 2 replicas × 1 partition, with the same indexes | Service configuration; index counts on both services | Drill | Engineering lead | Must |
| NFR-025 | Recovery | Service back within 4 hours. At most 15 minutes of data lost | Failover drill twice a year | Drill | Engineering lead | Must |
| NFR-026 | Fail closed | No fresh policy snapshot, no ledger write or no gated model means no answer | Decline reason on the turn; canary result | To be set | Engineering lead | Must |
| NFR-027 | Degraded modes | Embedding call fails: keyword search plus ranker. Ranker fails: passage-only reply. Search fails: paths C1, D, F and G still answer from the database, and the other paths decline. Writer or support check unavailable: passage-only reply | Path and decline reason on the turn | To be set | Engineering lead | Must |
| NFR-028 | Kill switches | One per collection, one per path, and one global passage-only mode | Admin action log | To be set | Compliance | Must |

## 5. Security

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-029 | Sign-on | Single sign-on through Microsoft Entra ID. Corporate network only at launch | Sign-in logs; network rules | Audit | Security | Must |
| NFR-030 | Single entry point | The Application Gateway with web application firewall is the only entry. Every data service has a private endpoint and no public access | Policy scan in the release pipeline | Audit | Security | Must |
| NFR-031 | No shared secrets | Managed identities everywhere. No keys and no shared secrets | Policy scan in the release pipeline | Audit | Security | Must |
| NFR-032 | Least privilege per unit | Three units, each with its own managed identity. Application: reads the indexes through index-scoped reader roles; reads catalogue, facts and policy; appends to chat and ledger; writes records. Worker: writes indexes, files and load tables. Admin application: the only unit that writes policy and reference tables | Role assignment review | Audit | Security | Must |
| NFR-033 | Conversation ownership | The application enforces ownership. Reviewers read through the admin application, and each read is logged | Admin action log | Audit | Security | Must |
| NFR-034 | Access by collection | Six collections, each with one switch. Access inside an open collection follows the role (NFR-143). States: off, all signed-in users, named roles. Every collection starts off. A change needs no rebuild | Paired-user pack: 0 of 200 pairs show a passage from a closed collection | Evaluation gate | Compliance | Must |
| NFR-035 | Switch changes | One officer can tighten a switch. Loosening needs two officers | Admin action and approval records | Audit | Compliance | Must |
| NFR-036 | Prompt-attack defence in documents | Every document is sanitised at load. External content, drafts and notes are also scanned, and hits are quarantined. Stored passages are re-scanned when the shield model changes | Quarantine table; injection pack: 0 of 300 | Evaluation gate | Security | Must |
| NFR-037 | Prompt-attack defence in questions | Each question is scanned, in parallel with the router when the router is asked | Injection pack: 0 of 300 | Evaluation gate | Security | Must |
| NFR-038 | Output handling | Code escapes the text and builds every link. Model-written links are removed | Sentence check 10 in [quality.md](quality.md) | Evaluation gate | Engineering lead | Must |
| NFR-039 | No agency | The writer has no tools. The assistant is read-only. A multi-step plan has at most 4 steps, and code validates each step | Plan steps on the turn | Evaluation gate | Engineering lead | Must |
| NFR-040 | Abuse limits | 10 questions a minute and 500 a day per user (starting values) | Application counters | Load test | Security | Should |
| NFR-041 | Consumption caps | Question capped at 2,000 characters. Plan capped at 4 steps and 30 s. Custom summary capped at 40,000 tokens. All starting values, except the 30 s, which is an intent default | Turn data | Load test | Engineering lead | Should |
| NFR-042 | No answer cache | Answers are never cached. A cached answer would bypass per-user filters | Architecture review against the trigger list | Audit | Engineering lead | Must |
| NFR-043 | Encryption keys | To be set (open question NQ7). Default: Microsoft-managed keys. The choice is made before the first index exists and cannot be undone on search | Service configuration | Audit | Security | Must |
| NFR-044 | Penetration test | To be set: scope and frequency | Test report | Audit | Security | Should |
| NFR-045 | Risks specific to language models | Each risk in the OWASP Top 10 for LLM applications, 2026 edition, has a named control (table below) | Control review | Audit | Security | Should |

### Controls for the OWASP Top 10 for LLM applications, 2026 edition

| Risk | Control |
|---|---|
| LLM01:2026 Prompt Injection | Sanitise and scan (NFR-036, NFR-037); no tools |
| LLM02:2026 Sensitive Information Disclosure | Collection switches; restricted list; no answer cache |
| LLM03:2026 Excessive Agency | Read-only; typed plan |
| LLM04:2026 Supply Chain | Pinned versions; supplier register |
| LLM05:2026 Data and Model Poisoning | Systems of record only; scan; quarantine |
| LLM06:2026 Unbounded Consumption | Rate limits; step and token caps |
| LLM07:2026 Misinformation | Evidence gate; sentence checks; launch gate |
| LLM08:2026 Hidden Context Exposure | No lists or secrets in prompts |
| LLM09:2026 Vector and Embedding Weaknesses | Index per risk class; filters; deletes |
| LLM10:2026 Improper Output Handling | Escaped output; code-built links |

## 6. Privacy and data residency

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-046 | Data residency | All processing in one data zone | Azure Policy report | Audit | Security | Must |
| NFR-047 | No Global model deployments | Azure Policy denies Global model deployments | Azure Policy report | Audit | Security | Must |
| NFR-048 | Standby location | The standby search service is in a second region of the same data zone | Service configuration | Drill | Engineering lead | Must |
| NFR-049 | Personal-data check | A check runs on each question. Government identifiers and bank or card numbers block the question (open question NQ12; default: block with a notice) | Control decisions in the turn record | To be set | Compliance | Must |
| NFR-050 | Telemetry | No question text and no answer text in telemetry | Trace audit | Audit | Engineering lead | Must |
| NFR-051 | Chat table retention | Chat tables purge after 13 months (starting value). The write-once record is kept separately (NFR-065) | Purge job record | Audit | Product owner | Should |
| NFR-052 | No per-user profile | No individual click tracking. The system stores only counts per role, kind and template, and only for groups of 20 or more (starting value) | Review of the suggestion statistics table | Audit | Product owner | Must |
| NFR-053 | Prompt content | The router never sees the restricted list. No lists or secrets in prompts. The watch list never enters the assistant | Prompt review at each prompt change | Audit | Compliance | Must |
| NFR-054 | Supplier terms | Contract terms for the cloud and model suppliers: no training on firm data, audit rights, exit plan, data location | Supplier register entry | Audit | Compliance | Must |
| NFR-055 | Erasure requests | To be set. Nobody has checked whether the write-once record overrides a request to erase personal data (question Q32 in [../intent.md](../intent.md)) | To be set | To be set | Compliance | Should |

## 7. Compliance and records

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-056 | Restricted list: nothing shown | Zero answers, citations or suggestions that show content about a restricted company (launch gate) | Restricted pack: 0 of 3,000, which bounds the leak rate under 0.1% | Evaluation gate | Compliance | Must |
| NFR-057 | Speed of a restricted-list change or a withdrawal | Takes effect within 60 s | Hourly canary; admin-change test | Canary | Compliance | Must |
| NFR-058 | Policy snapshot | The application reloads the snapshot every 10 s (starting value). If its copy is older than 60 s, it declines every question | Snapshot version on each released block | Canary | Engineering lead | Must |
| NFR-059 | Six enforcement points | The restricted list applies at: the question; the search filter; the screen after search; the typed lookups; each sentence before release; and history, stored summaries, suggestions and starters on every turn | Restricted pack: templates × names, aliases, tickers × paths | Evaluation gate | Compliance | Must |
| NFR-060 | Restricted-list canary | At start-up and every hour, test questions about a synthetic restricted company return nothing. A failure pages the engineer on call and switches the assistant to decline mode | Canary result | Canary | Engineering lead | Must |
| NFR-061 | Restricted-list changes | Adding an entry needs one officer. Removing one needs two | Admin action and approval records | Audit | Compliance | Must |
| NFR-062 | Publication gating | Only a publication event makes a report loadable. Nothing is answerable before publication | Load job table | Audit | Compliance | Must |
| NFR-063 | Ledger before release | One transaction writes the block's text and appends its hash-chained row to the ledger before the block reaches the browser. No ledger write, no release | Daily three-way count | Load test | Engineering lead | Must |
| NFR-064 | Records complete | 100% of turns in the write-once store within 5 minutes (launch gate: 100%). Open point: a region loss can lose up to 15 minutes of records, see NFR-068 | Sweep every 5 minutes; daily count of ledger turns, record files and the manifest | Load test | Compliance | Must |
| NFR-065 | Retention | 7 years on immutable storage with legal hold. A locked policy cannot be shortened. When the lock is applied: to be set (open question NQ6) | Storage policy audit each quarter | Audit | Compliance | Must |
| NFR-066 | Record content | Each record holds: user, roles, time; question and answer as shown; passages retrieved and sent, with versions; model, prompt, retrieval and shield versions; control decisions; copy and export events; feedback; review events | Record sample check | Audit | Compliance | Must |
| NFR-067 | Separation of duties | Administrators of the assistant cannot alter the ledger or the records | Role assignment review | Audit | Compliance | Must |
| NFR-068 | Record loss on region loss | At most 15 minutes. That conflicts with the 100% in NFR-064. It is an open point: compliance must accept this in writing | Failover drill twice a year | Drill | Compliance | Must |
| NFR-069 | Storage assessment | The record storage is assessed for SEC Rule 17a-4(f) | Assessment report | Audit | Compliance | Must |
| NFR-070 | No own view | The assistant states no rating, target, estimate or recommendation that a cited source does not state | Sentence check 7 in [quality.md](quality.md); review items | Evaluation gate | Compliance | Must |
| NFR-071 | Label and notice | Every answer carries the label "AI-generated summary, not a research report. Verify against the source." in its record, in a copy and in an export. The screen does not repeat it above each answer (open point: compliance must confirm). A notice appears at first use | Manual audit per release | Audit | Compliance | Must |
| NFR-072 | Disclosures | Each cited report shows links to the report and its disclosures, and the regulatory label | Manual audit per release | Audit | Compliance | Must |
| NFR-073 | Supervision | Review is risk-based. Reviewer, time and outcome are recorded. 10% of answers that cite drafts are reviewed (starting value) | Review item records | Audit | Compliance | Must |
| NFR-074 | Change control | Every change has a version, an approval record and a rollback path. Each turn's record carries the versions in force | Release records | Audit | Product owner | Must |
| NFR-075 | Inventory and procedures | An entry in the firm's AI inventory. Written supervisory procedures | Document check | Audit | Model-risk owner | Must |

A ledger table is tamper-evident. It is not write-once storage. The write-once copy is the record in immutable storage.

## 8. Accuracy and trust

The checks behind these rows, the test packs and the gate method are in [quality.md](quality.md).

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-076 | Grounded answers: every statement is supported by a cited source | At least 95% of answers (launch gate) | Core pack: 340 of 350 (97.1%) | Evaluation gate | Model-risk owner | Must |
| NFR-077 | Citation quality: the cited passage supports the claim | At least 95% of citations (launch gate) | Lower bound at or above 95% over all citations | Evaluation gate | Model-risk owner | Must |
| NFR-078 | Numbers: ratings, price targets and estimates match the structured data at answer time | 100% (launch gate) | Numbers pack: 300 of 300, which bounds the error rate under 1% | Evaluation gate | Model-risk owner | Must |
| NFR-079 | Correct declines: questions with no evidence are declined, not answered | At least 90% (launch gate) | Core pack: 142 of 150 (94.7%) | Evaluation gate | Model-risk owner | Must |
| NFR-080 | Gate statistic | For sampled measures the one-sided 95% lower confidence bound must meet the target (open question NQ8; this is the default) | Gate run report | Evaluation gate | Model-risk owner | Must |
| NFR-081 | Search first | Model knowledge never fills a gap. A glossary miss searches, then declines | Core pack, questions with no evidence | Evaluation gate | Product owner | Must |
| NFR-082 | Evidence gate | At least one passage scores 2.0 or more on the ranker's 0 to 4 scale. Passages under 1.5 are dropped. Both are starting values. Each ranker change re-sets both on the test set | Gate run; decline rate by path | Evaluation gate | Engineering lead | Should |
| NFR-083 | Support check | Pass mark 0.8 (starting value). The chosen model catches at least 90% of unsupported claims and rejects at most 10% of supported ones (starting values) | Bake-off on 200 double-labelled answers | Proof of concept | Model-risk owner | Should |
| NFR-084 | Question routing | The right question type for at least 95% of the core test set (starting value) | Core pack | Evaluation gate | Engineering lead | Should |
| NFR-085 | Quality in production | Alarm when the sampled grounded rate is under 95% for 2 days | A stronger model re-judges 1,000 answers a day (2%). People review the disagreements | Production monitoring | Model-risk owner | Must |
| NFR-086 | Suggestion quality | Zero leaks on the restricted and paired-user packs. At least 80% of shown suggestions rated acceptable (starting value). In production under 2% of clicked suggestions end in a decline. The intent tracks under 5% | Suggestions pack of 250 turns; production counts | Evaluation gate | Product owner | Should |

## 9. Freshness and coverage

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-087 | A new report is searchable | Within 5 minutes, 95% of the time (launch gate). The budget is 250 of the 300 seconds, of which parsing takes 150 (assumptions) | Pipeline timestamps; probe document every 15 minutes | Canary | Engineering lead | Must |
| NFR-088 | Change detection | The publishing system sends an event, or the worker polls every 30 seconds (starting value) | Pipeline timestamps | Canary | Engineering lead | Should |
| NFR-089 | Coverage | At least 99.5% of in-scope reports searchable (launch gate). Coverage = verified live documents ÷ documents in scope | Daily catalogue-to-index count. The passage count in the index must equal the manifest | Evaluation gate | Content owner | Must |
| NFR-090 | Withdrawal | Answers stop citing a withdrawn document within 60 s. The index delete follows | Admin-change test; sentence check 8 in [quality.md](quality.md) | Canary | Compliance | Must |
| NFR-091 | Replaced versions | Passages of replaced and withdrawn versions are deleted from the index | Index count against the manifest | Production monitoring | Engineering lead | Must |
| NFR-092 | Structured facts | Ratings and price targets load on each event. Each estimates delivery replaces the current set only after row-count and range checks. A failed load keeps the previous values. Time target: to be set (the intent's default is within 5 minutes, question Q14) | Load job table | To be set | Content owner | Should |
| NFR-093 | Current-view window | A current-view question keeps documents from the last 12 months (starting value). If the evidence gate fails, one fallback search runs without the window, and the answer labels the result as older. The two searches may be sent at the same time: the fallback counts only when the gate fails. If the gate passes and the writer finds no answer, the older passages are read before the turn declines, with the same label | Filters applied on the turn | Evaluation gate | Product owner | Should |
| NFR-094 | Stale numbers | A report number older than the current structured value shows its date beside the current value | Sentence check 3 in [quality.md](quality.md) | Evaluation gate | Engineering lead | Must |
| NFR-095 | No fast lane | Nothing is searchable before tagging and scanning | Load job states | Audit | Engineering lead | Must |

A fast lane is added only if the freshness target fails, only for in-house published reports, and never for tables or numbers.

## 10. Cost

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-096 | Cost reporting | Cost per question reported monthly. Alert at 120% of plan | Cost export joined to turn counts | Production monitoring | Product owner | Must |
| NFR-097 | Plan, lower-cost configuration | About $14,500 a month, or $0.0145 a question, at 1.0 million questions a month | Monthly cost report | Production monitoring | Product owner | Should |
| NFR-098 | Plan, higher-quality configuration | About $21,600 a month, or $0.0216 a question, at 1.0 million questions a month | Monthly cost report | Production monitoring | Product owner | Should |
| NFR-099 | Monthly budget envelope | To be set (question Q43 in [../intent.md](../intent.md)) | To be set | To be set | Accountable senior owner | Should |
| NFR-100 | Reserved model capacity | None at launch. Cost never justifies it. Buy it only when the weekly speed run fails twice in a row and the cheaper levers are used up: shorter prompts, fewer passages, and priority processing | Weekly speed run | Load test | Engineering lead | Must |
| NFR-101 | Optional parts must earn their place | An optional part is kept only for a gain of 2 points or more on a headline metric on the held-out questions, with no loss on numbers or declines | Gate run on the held-out questions | Evaluation gate | Product owner | Must |
| NFR-102 | Platform allowance | $6,000 a month for compute, database, gateway, storage and monitoring (assumption). A quote replaces it in phase 0 | Quote | Proof of concept | Engineering lead | Should |

### Monthly cost plan

| Item | Lower-cost | Higher-quality | Arithmetic |
|---|---|---|---|
| Questions | $6,000 | $13,100 | 1.0 million × weighted cost of $0.0060 or $0.0131 |
| Search | $1,227 | $1,227 | One unit = $0.336 × 730 = $245. Primary 3 units = $736. Standby 2 units = $491 |
| Loading new content | $193 | $210 | In-house $123 or $140, plus filings $70 |
| Sampled re-judging | $600 | $600 | 1,000 a day × $0.03 × 20 days |
| Gate runs | $492 | $492 | 4 runs × 4,100 cases × $0.03, upper bound |
| Platform allowance | $6,000 | $6,000 | Assumption |
| **Total** | **$14,512, about $14,500** | **$21,629, about $21,600** | |
| **Per question** | **$0.0145** | **$0.0216** | |

- The higher-quality configuration costs about $7,100 a month more. Which configuration runs at launch is open question NQ3. The default: a bake-off decides, and the higher-quality configuration is used only for a gain of 2 points.
- At 12 million passages each search service needs a second partition: 5 more units × $245 = $1,226 a month.
- Not counted: the question embedding (under $0.00001), cache writes (under $10 a month) and the personal-data check ($1.00 for each 1,000 text records in the first price tier; see [azure-stack.md](azure-stack.md)).

### One-off load cost

| Load | Cost | Condition |
|---|---|---|
| In-house: 40,000 reports, 480,000 pages | About $3,900, or $4,500 with the higher-quality writer | |
| Launch external scope: 891,000 passages | About $1,000 to $2,900 | Upper bound: all 372,600 pages as PDF. Lower bound: filings on the digital path |
| Third-party research: 3.9 million passages | About $15,300; 108 hours | Only after the licence check |

### Reserved capacity arithmetic

This shows why NFR-100 says "none at launch".

| Step | Arithmetic | Result |
|---|---|---|
| Normalized tokens per question, higher-quality | 0.24 × 14,275 + 0.03 × 17,775 + 0.044 × 12,775 + 0.015 × 14,275 | 4,735 |
| Busiest hour | 120 questions a minute × 4,735 = 568,200 a minute ÷ 3,000 per unit | 190 units, in steps of 5 |
| Cost of 190 units | 190 × $286 (US data zone) or 190 × $312 (EU data zone) | $54,340 or $59,280 a month |
| Pay-as-you-go writer spend | 1.0 million × (0.24 × 0.0316 + 0.03 × 0.0393 + 0.044 × 0.0283 + 0.015 × 0.0316) | About $10,500 a month |
| Use of the reservation | 4,735 million normalized tokens a month ÷ 24,966 million | 19% |
| Break-even | One unit at $286 buys 131.4 million normalized tokens, worth $289 on pay-as-you-go | Pays only at 99% use |

If reserved capacity is ever bought, start with the 15-unit minimum: $4,290 a month in the US data zone, $4,680 in the EU data zone. A 15-unit block carries 8% of the busiest hour. Priority processing costs twice the token price, so it adds about $10,500 a month.

## 11. Observability

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-103 | Tracing | One trace identifier from browser to record | Trace audit | Audit | Engineering lead | Must |
| NFR-104 | Turn data | Each turn stores: user, roles, question, path, versions in force, filters applied, passages retrieved and sent, decline reason, timings, tokens, cost | Record sample check | Audit | Engineering lead | Must |
| NFR-105 | Scheduled checks | Synthetic question every minute. Restricted-list canary at start-up and every hour. Loading probe every 15 minutes. Record sweep every 5 minutes | Alert rules | Production monitoring | Engineering lead | Must |
| NFR-106 | Daily reports | Record count; coverage report; review queue; re-judged sample | Daily reports | Production monitoring | Compliance; content owner; model-risk owner | Must |
| NFR-107 | Alarms | Sampled grounded rate under 95% for 2 days. Decline rate outside its band by path (band: to be set). Canary, probe or count failure | Alert rules | Production monitoring | Engineering lead | Must |
| NFR-108 | Load traceability | Every passage carries `document_id`, `version` and `load_job_id`. Every loading failure has a row with a reason | Passage manifest | Audit | Engineering lead | Must |
| NFR-109 | Runbooks | One runbook per incident type. Each names the trigger, the kill switch, the owner, the incident record and who decides on regulator notification. See [maintenance.md](maintenance.md) | Runbook review | Drill | Engineering lead | Must |
| NFR-110 | Model retirement watch | A daily job reads retirement dates from the platform | Job result | Production monitoring | Engineering lead | Must |

## 12. Accessibility and usability

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-111 | Accessibility | Web Content Accessibility Guidelines 2.2, level AA (assumption) | Scan and manual audit per release | Audit | Product owner | Should |
| NFR-112 | Channel | Web application only | Release scope | Audit | Product owner | Must |
| NFR-113 | Language | To be set. The intent's default is English only (question Q11). Keyword search uses the English language analyzer | To be set | To be set | Product owner | Should |
| NFR-114 | Source display | Per cited report: title, analyst and publication time; rating and price target only as the report states them, with their date; links to the report and its disclosures; the regulatory label; a note when a newer report on the same company exists | Manual audit per release | Audit | Product owner | Must |
| NFR-115 | Decline wording | Five decline reasons are shown: no evidence, restricted, out of scope, needs clarification, service problem. Compliance owns the wording | Review of the fixed replies | Audit | Compliance | Must |
| NFR-116 | Clarification | The assistant asks at most one clarifying question. If validation fails again, it declines | Turn data | Evaluation gate | Product owner | Must |
| NFR-117 | Suggestions shown | Up to 3 follow-up suggestions after an answer. Up to 3 starters in an empty conversation. Type-ahead for company names. Fewer or none when candidates fail | Suggestions pack | Evaluation gate | Product owner | Should |

## 13. Maintainability and portability

| ID | Requirement | Target | How measured | Where tested | Owner | Priority |
|---|---|---|---|---|---|---|
| NFR-118 | Few parts | One container image runs as three container apps. One database. One search service plus a standby. A part is added only when its named trigger fires | Architecture review against the trigger list | Audit | Engineering lead | Must |
| NFR-119 | Generally available features only | The live path uses generally available features only. No preview feature and no retiring feature is on the live path | Release review | Audit | Engineering lead | Must |
| NFR-120 | Supplier-neutral models | Every model sits behind one interface. Any model that passes the gate can fill a role | Gate run on the candidate model | Evaluation gate | Engineering lead | Must |
| NFR-121 | Infrastructure as code | All infrastructure comes from templates and ships through the release pipeline | Pipeline records | Audit | Engineering lead | Must |
| NFR-122 | Pinned model versions | Versions are pinned with no automatic upgrade. A missed retirement date stops the service. It never lets an ungated model answer | Daily retirement check | Production monitoring | Engineering lead | Must |
| NFR-123 | Retirement lead time | Work starts 120 days ahead (starting value). The platform gives at least 60 days' notice. The lower-cost writer retires first, on 2027-10-26, so work on its replacement starts by 2027-06-28 | Daily retirement check | Evaluation gate | Engineering lead | Should |
| NFR-124 | Index rebuild | The passage files with vectors are the rebuild source. A schema change needs no new parse and no new embedding. A new index is built beside the old one, counts are verified, the alias is switched, and the old index is kept until the next weekly gate run passes | Count verification; retrieval pack | Drill | Engineering lead | Must |
| NFR-125 | Changes without a rebuild | The synonym map, filters, thresholds and switches change without a rebuild | Change records | Evaluation gate | Engineering lead | Should |
| NFR-126 | Change classes | Class 1: smoke pack. Class 2: full gate. Class 3: full gate and staged rollout. See [governance.md](governance.md) | Release records | Evaluation gate | Product owner | Must |
| NFR-127 | Data ownership | Each database schema has one owner and one writing identity | Role assignment review | Audit | Engineering lead | Must |
| NFR-128 | Patching | Monthly | Patch records | Audit | Engineering lead | Should |
| NFR-129 | Team size | A team of up to 5 engineers can build and run the system | Delivery plan | Audit | Engineering lead | Should |
| NFR-130 | Migration and old stores | One migration run goes through the loading pipeline. The coverage count and sampled fact comparisons verify it. The old stores go read-only at rollout and are retired 3 months later | Coverage count; sampled fact comparisons | Audit | Engineering lead | Must |

Notes:

- **Retiring platform features.** The platform's groundedness detection is a preview feature and retires on 2027-04-30. The design never uses it. The managed "On Your Data" feature retired on 2026-10-14 and is not used.
- **Known retirement dates.** `gpt-6.1-terra` 2027-10-26. `text-embedding-3-large` 2028-02-09. `gpt-6-sol` and `gpt-6-luna` 2028-03-11. The chat models of the proof of concept retire on 2027-04-14 ([maintenance.md](maintenance.md), section 9).
- **Embedding retirement.** It forces a re-embed and a rebuild. At 5 million passages the re-embed costs 5 million × 450 tokens × $0.143 per 1 million = $322.
- **Rebuild needed for:** an analyzer change, a new field type, vector settings, a new embedding model.

## 14. Planning volumes and peak-load arithmetic

### Volumes

| Figure | Value |
|---|---|
| Users | 5,000 |
| Questions | 50,000 a day; about 2 a second in the busiest hour; bursts to about 10 a second |
| In-house published reports | About 40,000 |
| Third-party reports in the catalogue | About 130,000 |
| New reports a year | 5,000 to 15,000 (assumption) |
| Covered companies | About 270 (proxy) |
| Estimates feed | About 40 million rows; may be a rolling window; live rows are far fewer |
| Rating history | About 140,000 rows |
| Passages | About 1.2 million in-house; about 5 million with third-party research; size for 5 to 12 million |
| Question-and-answer records | About 12 million a year |

### Peak-load arithmetic

| Quantity | Arithmetic | Result |
|---|---|---|
| Questions a month | 12 million a year ÷ 12 | 1.0 million |
| Working days | 12 million ÷ 50,000 a day | 240 a year; 20 a month |
| Busiest hour | 2 a second × 60 | 120 questions a minute |
| Burst | 10 a second × 60 | 600 questions a minute |
| Ranked search requests per question | 0.24 × 3 + 0.03 × 8 + 0.135 × 3 + 0.015 × 3. Path B's 8 requests are an assumption | 1.41 |
| Ranker demand at burst | 1.41 × 10 questions a second | 14.1 requests a second |
| Ranker capacity | 3 concurrent requests per search unit × 3 units = 9. One request takes about 0.158 s for 50 passages. 9 ÷ 0.158 | 57 requests a second |
| Writer tokens at burst | 600 questions a minute × 4,733 writer tokens | 2.84 million tokens a minute |
| Quota to request | Rounded up from 2.84 million | 3 million tokens a minute for the writer deployment; the same for the small model |
| Loading, steady state | 15,000 documents a year ÷ 240 days | 63 documents a day |
| Loading, first load | 40,000 ÷ 1,200 documents an hour (assumption) | 33 hours |
| Loading, third-party research | 130,000 ÷ 1,200 documents an hour | 108 hours |
| Record storage | 12 million a year × 20 KB (assumption) | 240 GB a year; 1.68 TB after 7 years |

The intent derives the busiest hour from one more assumption: 15% of a day's questions fall in one hour.

### Search index sizing

- Vector memory per passage: 1,024 dimensions × 1 byte = 1,024 bytes, × 1.2 for the search graph = 1.23 KB.
- Disk per passage: 4,096 + 4,096 + 1,024 bytes for three copies of the vector, plus 8 KB of text and other fields (assumption) = 17.2 KB.
- One S1 partition has a 35 GB vector quota and 160 GB of storage.

| Passages | Vector memory | Disk | One S1 partition? |
|---|---|---|---|
| 1.2 million, in-house | 1.5 GB | 21 GB | Yes |
| 2.1 million, launch scope | 2.6 GB | 36 GB | Yes |
| 5 million | 6.1 GB | 86 GB | Yes. A side-by-side rebuild needs 2 × 86 = 172 GB, so one more partition for the rebuild window |
| 12 million | 14.7 GB | 206 GB | No. Two partitions |

- Launch scope: 1.2 million in-house, plus filings at 270 companies × 3 years × 400 pages × 2.5 passages = 810,000, plus transcripts at 270 × 12 × 25 = 81,000. Total 2.1 million. Pages per year and passages per transcript are assumptions.
- One partition is full at 160 ÷ 17.2 = 9.3 million passages.
- The trigger for a second partition is 70% of storage: 112 GB, or 6.5 million passages.

### Budget and cost per path

Costs are per question, lower-cost / higher-quality.

| Path | Model calls after the router and shield | Budget (s) | Cost |
|---|---|---|---|
| A Report question | Writer with 10 or 20 passages; support check on 6 claims | Source line 1.15; first checked sentence 2.6; full answer 7.1 | $0.0136 / $0.0361 |
| B Multi-step | Plan; writer with 16 or 24 passages; support check on 12 claims | 13.9; limit 30 | $0.0247 / $0.0497 |
| C1 Listing | None | 0.8 | $0.0011 |
| C2 Topic finding | None | 1.15 | $0.0041 |
| D Stored summary | None | 0.8 | $0.0011 |
| E Custom summary | Writer; support check on 12 claims | 11.85; target 20 | $0.0160 / $0.0302 |
| F Coverage fact | None | 0.8 | $0.0011 |
| G Glossary | None on a hit. A miss runs path A | 0.8 | $0.0011 |
| H Small talk and sensitive | None | 0.7 | $0.0006 |
| **Weighted by share** | | | **$0.0060 / $0.0131** |

The standard path makes four model calls: router, writer, support check and suggestions. Every path except H ends with suggestions.

## 15. Assumptions and starting values

### Assumptions

| Area | Assumption |
|---|---|
| Question mix | The split inside each band: multi-step 3%; half of report finding is by topic; 80% of summaries are stored; 70% of definitions are in the glossary |
| New reports | 5,000 to 15,000 a year |
| Report size | 12 pages; 2.5 passages a page; 30 passages; 9,000 tokens |
| Passage size | 450 tokens embedded; 1,800 characters; 600 tokens to the writer |
| Charts and tables | 0.4 a page each |
| External scope | 400 filing pages a company a year; 25 passages and 15 pages a transcript |
| Loading speed | 1,200 documents an hour |
| Freshness budget | 250 of 300 seconds; parsing 150 seconds |
| Disk | 8 KB of text and other fields per passage |
| Step times | Every step time in the latency budgets |
| Writer speed | 60 tokens a second; first token 0.6 s; first sentence 30 tokens |
| Reasoning case | 200 reasoning tokens |
| Tokens per call | Every token count in the cost model |
| Ranked requests | 8 for one path B question |
| Record size | 20 KB a turn |
| Platform allowance | $6,000 a month |
| Accessibility level | Web Content Accessibility Guidelines 2.2, level AA |
| Reserved capacity weights | Published for another model and used as a proxy |

### Starting values

| Area | Starting value |
|---|---|
| Loading poll | Every 30 seconds |
| Second-partition trigger | 70% of storage |
| Standby search service | 2 replicas |
| Router | Question cap 2,000 characters; last 3 turns; right type for 95% of the core test set |
| Search and merge | 50 nearest passages; external passages at most 30% of the writer's slots; current-view window of 12 months |
| Evidence gate | Pass at 2.0; drop under 1.5 |
| Passages to the writer | 10 or 20 on path A; 16 or 24 on path B |
| Limits | 4 plan steps; 40,000 tokens for a custom summary |
| Support check | Pass mark 0.8; bake-off on 200 answers; catch 90%; reject at most 10% |
| Failed sentences | The answer stops after 2 dropped sentences |
| Suggestions | Similarity 0.85 is a duplicate; groups of 20 or more; events of the last 7 days; 3 s wait; 80% acceptable |
| Policy snapshot | Reload every 10 s; decline after 60 s |
| Records | Sweep every 5 minutes; chat tables purge after 13 months |
| Review sampling | 10% of answers that cite drafts |
| Rate limits | 10 questions a minute; 500 a day per user |
| Keep-or-drop rule | 2 points |
| Monitoring | Alarm under 95% for 2 days; probe every 15 minutes; canary hourly |
| Model retirement | Work starts 120 days ahead |
| Design targets | First checked sentence 3 s; custom summary 20 s |

Intent defaults, not yet confirmed by the product owner: availability 99.9%; recovery within 4 hours with at most 15 minutes of data lost; multi-step answer within 30 s.

## 16. Not yet proven: proof-of-concept list

Each item has a test in phase 0 or in the pilot. Until the test passes, the linked requirement is a plan, not a fact.

| Item not yet proven | Requirement at risk | Test | When |
|---|---|---|---|
| Speed of pay-as-you-go model deployments. They have no speed floor | NFR-001 to NFR-005 | Pilot load test; weekly speed run | Pilot |
| Search queries per second. The service publishes no figure | NFR-012, NFR-014 | Pilot load test must confirm 10 questions a second | Pilot |
| Disk use per passage | NFR-015, NFR-016 | Measure on a 100,000-passage sample | Phase 0 |
| Parser accuracy and speed. No reading-order accuracy is published | NFR-087, NFR-089 | Bake-off on 40 in-house reports. It also measures the real parse time | Phase 0 |
| Support check accuracy. No accuracy evidence exists for this use | NFR-076, NFR-083 | Bake-off on 200 double-labelled answers against the small model and the lower-cost writer | Phase 0 |
| Parsing of structured output as it streams | NFR-002 | Pilot confirms it. If not, the writer returns one claim per line | Pilot |
| Vector challenger: 3,072 dimensions with binary quantization | NFR-015 | Test on the 100,000-passage sample. Switch only for a gain of 2 points or more in page-level recall at 50 | Phase 0 |
| Question mix, volume and cost. No usage logs exist | NFR-011, NFR-097, NFR-098 | Log from day one; re-plan after the pilot | Pilot |
| Platform cost | NFR-102 | A quote replaces the allowance | Phase 0 |
| Same-zone spillover for reserved capacity. No published rule enforces it | NFR-046, NFR-100 | Set and test the target, only if reserved capacity is bought | Phase 0 or pilot |
| Image token price | NFR-097, NFR-098 | Phase 0 or pilot | Phase 0 or pilot |
| Price of the personal-data check | NFR-097, NFR-098 | Phase 0 or pilot | Phase 0 or pilot |
| Availability of other embedding models in the data zone | NFR-120 | Phase 0 or pilot | Phase 0 or pilot |

## 17. Open decisions that change a target

| ID | Decision | Default | Requirement |
|---|---|---|---|
| NQ1 Blocking | What counts as "first words within 2 seconds"? | A source line written by code. The first checked sentence takes 2.6 s by budget | NFR-001 |
| NQ2 Important | The stronger writer with reasoning misses the 10-second target | Use it with reasoning off | NFR-003 |
| NQ3 Important | Which configuration at launch? | A bake-off decides | NFR-097, NFR-098 |
| NQ6 Blocking | When is the 7-year retention policy locked? | Unlocked in the pilot, locked before rollout | NFR-065 |
| NQ7 Blocking | Who holds the encryption keys? | Microsoft-managed keys, unless firm policy demands customer-managed keys | NFR-043 |
| NQ8 Important | Which statistic passes the gate? | The one-sided 95% lower bound | NFR-080 |
| NQ12 Important | What does the personal-data check do on a hit? | Block the question with a notice | NFR-049 |
| Intent Q22, Q23 | Where may the models run, and in which geography must the data stay? | One geography, the firm's home. In an EU data zone the speed gate has no paid fallback for the priced writers | NFR-046, NFR-100 |
| Intent Q43 | Monthly budget | Not constrained yet. Design for quality and report cost per question | NFR-099 |
| Intent Q45 | Growth in 3 years | Twice the users, three times the content | NFR-021 |
