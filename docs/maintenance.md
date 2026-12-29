# Operations and maintenance

Analyst Insights AI is an enterprise research assistant on Azure, for equity, economics and FICC (fixed income, currencies and commodities) research. This document says how the service is released, watched, repaired and kept current. The narrow first release operates a smaller service: see section 1a.

Two labels are used throughout. **Assumption** marks a value chosen without a source. **Starting value** marks a value that tuning will change. Prices are list prices in US dollars on 2026-12-20.

## Related documents

| Document | Covers |
|---|---|
| [../intent.md](../intent.md) | Purpose, decisions D1 to D11, launch gate, open questions |
| [architecture.md](architecture.md) | Components, data stores, request and loading flows |
| [retrieval.md](retrieval.md) | Passage splitting, embedding, index design, retrieval paths |
| [suggestions.md](suggestions.md) | Suggestion engine |
| [nfr.md](nfr.md) | Non-functional requirements NFR-001 to NFR-144 |
| [azure-stack.md](azure-stack.md) | Azure services, sizes and monthly cost |
| [deployment.md](deployment.md) | How to create, update and repair the proof of concept on Azure |
| [quality.md](quality.md) | Answer checks, test packs, release gate |
| [governance.md](governance.md) | Roles, change classes, records, regulatory map, risk register |
| maintenance.md | This document |
| [adr/0001-target-architecture.md](adr/0001-target-architecture.md) | Architecture decision record |

## 1. What is operated

| Part | Detail |
|---|---|
| Application | Serves the web pages and streams answers. At least 2 replicas |
| Web front end | An Angular 19.2 single-page application, built to static files. The application serves them ([architecture.md](architecture.md), section 4.3a) |
| Worker | Loads content; runs scheduled jobs |
| Admin application | Screens for compliance and content owners. The only unit that can write policy and reference tables |
| Search | Tier S1, interface version `2026-10-01`. Primary: 3 replicas × 1 partition. Standby in a second region of the same data zone: 2 replicas × 1 partition. Three indexes: `published`, `internal`, `external`. One alias each |
| Database | One Azure SQL Database with ledger tables. It also holds the loading queue |
| Files | Containers `raw`, `passages` and `records` in Azure Blob Storage |
| Models | Azure OpenAI in Microsoft Foundry, Data Zone Standard, pay-as-you-go, pinned versions |
| Edge and identity | Application Gateway with web application firewall; Microsoft Entra ID; managed identities; Azure Key Vault |
| Monitoring | Azure Monitor, Application Insights |
| Delivery | Bicep templates, GitHub Actions |

One Python container image runs as the three container apps. Each has its own managed identity. The live path uses generally available (GA) features only.

## 1a. Narrow first release

The first release is narrower than the service this document describes. The scope is in [../intent.md](../intent.md), section 4a, and in [architecture.md](architecture.md), section 1a. This section gives the changes for operations only. Where it is silent, sections 1 to 13 apply.

### 1a.1 What is operated

| Part | Narrow first release |
|---|---|
| Application, worker, admin application | Unchanged |
| Search | One service, tier S1, 3 replicas × 1 partition. One index, `published`, with its alias. No standby |
| Database | Unchanged. The estimate and glossary tables are empty: since 26 December 2026 the estimates in force, the model scores and the glossary are list files of the file store. Two tables are new: the accounts, and the entitlement list with one row for each role |
| Files | Unchanged |
| Models | Unchanged. Quota of 400,000 tokens a minute for each deployment (starting value) |
| Edge and identity | Application Gateway as before. Users sign in with accounts kept by the application, not with single sign-on. Managed identities and Key Vault as before |
| Monitoring, delivery | Unchanged |

The proof of concept that runs today is smaller. It has one web application, one search service, the file store and the models. It has no worker, no database, no admin application and no alerts. Terraform and one script, run by hand, create and update it: see [deployment.md](deployment.md). What it leaves out is in [azure-stack.md](azure-stack.md), section 8.5. An engineer runs the loader by hand. Five of its options do a part of its work:

- `python -m app.cli.load --rebuild-index` fills the index from the passage files (runbook 6.1).
- `python -m app.cli.load --tag-again` finds the companies of the stored passages again after a change of the company list or of the matching rule (runbook 6.4, step 5).
- `python -m app.cli.load --add-summaries` writes the summary of each live report that has none ([specs/04-loading.md](specs/04-loading.md)). It calls the models.
- `python -m app.cli.load --read-pages` reads the report type, the analysts, the targets and the dates again from the stored first pages, after a change of the prompt `first_pages` ([specs/04-loading.md](specs/04-loading.md)). It calls the small model once for each report, and the parser never.
- `python -m app.cli.load --read-results` reads the figures and the reasons of each quarterly report that has none yet, or that another version of the prompt `results` read ([specs/17-results.md](specs/17-results.md)). It calls the summariser once for each report with the whole text, and the support check for each sentence. The parser never.
- `python -m app.cli.audit` checks the live reports after a load: the counts, the vectors, and the text against the parser result and the PDF ([specs/04-loading.md](specs/04-loading.md)).

### 1a.2 Release plan

| Phase | Weeks | Operations work |
|---|---|---|
| 0 Foundations | 1 to 2 | Landing zone; environments; delivery pipeline; accounts |
| 1 Content | 3 to 7 | First load of about 5,000 reports, about 4 hours; coverage report; load check of the acceptance set |
| 2 Answers | 8 to 12 | Monitoring, alerts, runbooks, canaries, record sweep; first graded run of the acceptance set |
| 3 Pilot | 13 to 16 | On-call; load run at pilot load; first index rebuild drill |

One load test runs before the pilot. There is no migration, so section 2.5 does not apply. The reference product keeps running (assumption).

The acceptance set runs again before every release ([quality.md](quality.md), section 1a.5). Its coverage cases are tied to one capture date, so the run uses the coverage list of that date in the test environment. The set and its test data are kept outside the repository.

### 1a.3 Account tasks

| Task | When | Who |
|---|---|---|
| Create an account; give a temporary password | On request from the product owner | Product administrator |
| Reset a password | On request from the account's owner, after an identity check | Product administrator |
| Unlock an account | Automatic after 15 minutes; by hand on request | Product administrator |
| Remove a leaver's account | Within one working day of the notice | Product administrator |
| Change the role of an account | On request from the product owner. Every session of the person ends | Product administrator |
| Review the account list and its roles | Monthly | Product owner |
| Change what a role may read | On a decision of compliance. New access needs two officers. The change holds within 60 seconds, with no rebuild ([architecture.md](architecture.md), section 8.2a) | Compliance |
| Add a missing research area | When a review item `research_area_missing` opens. Nobody can read the report until then | Content owner |
| Review failed sign-ins and locks | Weekly | Security |

New alert: more than 20 failed sign-ins in 10 minutes across all accounts (starting value). It goes to the on-call engineer and to security.

### 1a.4 Region outage

No standby search service exists in this release. Section 6.5 changes as follows.

- Step 4 is replaced. The search index is rebuilt in the second region from the passage files, on a new search service. The time this takes is not known. The first index rebuild drill measures it.
- Until the rebuild ends, paths A, B and C2 decline. Paths C1, D and F answer from the database. Path I answers for a report under the size cap.
- The record rules do not change. At most 15 minutes of records may be lost, and compliance must accept that in writing.
- The failover drill of section 7 is not run. The index rebuild drill is run once in the pilot.

### 1a.5 Capacity and cost

Capacity checks run on the same sources as section 8. The numbers to watch against are in [architecture.md](architecture.md), section 1a.5: 2,000 questions a day, 24 a minute in bursts and 150,000 passages.

| Item | Lower-cost | Higher-quality |
|---|---|---|
| Questions | $240 | $524 |
| Search | $736 | $736 |
| Loading new content | $0 | $0 |
| Sampled re-judging | $24 | $24 |
| Gate runs | $492 | $492 |
| **Total before platform** | **about $1,500** | **about $1,800** |
| Platform | $1,662 | $1,662 |
| **Total, production** | **about $3,230** | **about $3,520** |

The arithmetic is in [architecture.md](architecture.md), section 1a.5. The cost alert stays at 120% of plan. The platform figure and the two small lines that the total adds are in [azure-stack.md](azure-stack.md), section 4. A quote in phase 0 confirms the platform figure.

## 2. Environments and release flow

### 2.1 What the design fixes

- All infrastructure is defined in Bicep templates and shipped by GitHub Actions.
- One container image serves all three container apps.
- The release pipeline builds the web front end to static files and puts them in that image. Node.js is used for the build only.
- Model versions are pinned with no automatic upgrade.
- Every change has a version, an approval record and a rollback path.
- Each turn's record carries the versions in force.
- Gate results are stored with each release.
- All processing stays in one data zone. Azure Policy denies Global model deployments.

**Open item.** The design names a landing zone, a pilot and a rollout. It does not name a list of environments, such as development, test and production. The engineering lead must set that list.

### 2.2 Release steps

1. Give the change a class. The classes are in [governance.md](governance.md).
2. Run the test for the class.
3. Run the policy scan in the release pipeline: no shared secrets, no public data endpoints. Run the dependency scan of the web front end.
4. Run the accessibility scan and the manual audit. The target is Web Content Accessibility Guidelines 2.2, level AA (assumption).
5. Record the approval for the class.
6. Release. Store the gate results with the release.
7. For a class 3 change, roll out in stages.
8. If a check fails after release, use the rollback path.

| Class | Examples | Test | Approval |
|---|---|---|---|
| 1 | Glossary, synonym map, templates | Smoke pack | Content owner |
| 2 | Prompts, thresholds, retrieval settings, index schema | Full gate | Product owner, engineering lead |
| 3 | Model version or supplier, new collection, policy logic, record format | Full gate; staged rollout | Product owner, compliance, model-risk owner, security |

### 2.3 What changes without a release

| Change | How |
|---|---|
| Restricted-list entry | Admin application. Takes effect within 60 seconds |
| Collection switch | Admin application. No rebuild |
| Kill switch | Policy data. Per collection, per path, or global passage-only mode |
| Synonym map, filters, thresholds | No index rebuild. The change class still applies |

### 2.4 First release

The team has up to 5 engineers.

| Phase | Weeks | Delivers | Exit |
|---|---|---|---|
| 0 Foundations | 1 to 3 | Owner decisions; landing zone; parser bake-off; 100,000-passage sample; labelling starts | Blocking questions answered; sample measured |
| 1 Content | 4 to 8 | Loading pipeline, indexes, structured data, retrieval function, lookup paths | 99.5% coverage of in-house reports |
| 2 Answers | 9 to 12 | Writer, checks, ledger and records, admin application, suggestions | Gate passes on the test set |
| 3 Pilot | 13 to 20 | About 200 users of mixed roles; public external content; tuning; load test | Gate passes on held-out questions and on the load run |
| 4 Rollout | 21 to 24 | 5,000 users in waves | Old stores read-only |

A load test runs before the pilot and before the rollout.

### 2.5 Migration and the old stores

- One migration run goes through the loading pipeline. Every document is parsed again.
- The coverage count and sampled fact comparisons verify the run.
- Compliance enters the restricted list by hand.
- The old stores go read-only at rollout and are retired 3 months later.

## 3. Monitoring and alerts

| Signal | Check | How often | Target or threshold | On failure |
|---|---|---|---|---|
| Availability | Synthetic question | Every minute | 99.9% a month | Incident |
| First words (source line) | Request traces; load run | Weekly run | 2 s at the 95th percentile | Speed levers, section 8.4 |
| First checked sentence | Same | Weekly run | 3 s (design target) | Same |
| Full standard answer | Same | Weekly run | 10 s | Same |
| Multi-step answer; custom summary | Same | Weekly run | 30 s; 20 s | Same |
| Policy snapshot age | Application reloads the snapshot | Every 10 s (starting value) | Under 60 s old | The application declines every question |
| Restricted list | Canary questions about a synthetic restricted company | At start-up and every hour | Must return nothing | Pages the engineer on call. Switches to decline mode |
| Restricted-list and withdrawal effect | Admin-change test | | Within 60 s | Runbook 6.4 |
| Freshness | Probe document; pipeline timestamps | Every 15 minutes | Searchable within 5 minutes, 95% of the time | Runbook 6.3 |
| Coverage | Catalogue-to-index count | Daily | At least 99.5% of in-scope reports | Runbook 6.3 |
| Records | Sweep from the ledger | Every 5 minutes (starting value) | 100% of turns in the write-once store within 5 minutes | Ledger or record failure runbook |
| Record count | Ledger turns, record files and manifest must agree | Daily | Three-way match | Same |
| Retention | Storage policy audit | Each quarter | 7 years | Compliance |
| Answer quality | A stronger model re-judges 1,000 answers a day (2%) | Daily | Sampled grounded rate at or above 95% | Alarm after 2 days under 95% (starting value). Runbook 6.7 |
| Decline rate | By path | | Inside its band | Runbook 6.7 |
| Release gate | Full gate on production settings | Weekly | All gate lines pass | Runbook 6.7 |
| Suggestions | Clicked suggestions that end in a decline | | Under 2%. The intent tracks under 5% | Tune templates and thresholds |
| Model retirement | Job reads dates from the Models interface | Daily | 120 days of lead time (starting value) | Runbook 6.2 |
| Cost | Cost export joined to turn counts | Monthly report | Alert at 120% of plan | Runbook 6.6 |
| Search disk | Storage used | | 112 GB, which is 70% of one partition (starting value) | Add a second partition |
| Data residency | Azure Policy report | | All processing in one data zone | Incident |
| Secrets and endpoints | Policy scan | Each release | No shared secrets; no public data endpoints | Block the release |
| Tracing | Trace audit | | One trace identifier from browser to record; no question text in telemetry | Fix before release |
| Abuse limits | Application counters | | 10 questions a minute and 500 a day per user (starting values) | Request refused |
| Loading | A job row with a failure reason; quarantine; review items | Each job | | Runbook 6.3 |

The decline-rate bands are not set yet. Pilot logs set them.

## 4. On-call and incident handling

### 4.1 Who acts

| Who | Acts on |
|---|---|
| Engineer on call | Canary, probe and sweep failures. The canary failure pages them |
| Engineering lead | Operations, runbooks, drills, the weekly gate and speed run |
| Compliance | Restricted list, record count, review queue, regulator notification |
| Content owner | Coverage report; release of quarantined in-house content |
| Model-risk owner | Re-judged sample; test set |
| Product owner | Cost report; release decisions |

### 4.2 Incident steps

1. A trigger fires: an alert, a canary, a count or a report from a user.
2. The owner named in the runbook takes the incident.
3. Contain it with the kill switch named in the runbook.
4. Open the incident record.
5. Follow the runbook.
6. Compliance decides on regulator notification.
7. Verify the fix with the check that fired. Then remove the kill switch.

Every runbook names five things: the trigger, the kill switch, the owner, the incident record, and who decides on regulator notification.

**Open item.** The design sets no severity levels and no response times for on-call.

### 4.3 Kill switches

| Switch | Effect |
|---|---|
| Per collection | That collection is not searched or answered from |
| Per path | That question path is off |
| Global passage-only mode | No written answers. Users get passages only |
| Decline mode | Every question is declined. The canary failure sets it |

### 4.4 Degraded modes

The service fails closed. No fresh policy, no ledger write or no gated model means no answer.

| Failure | Behaviour |
|---|---|
| Policy snapshot older than 60 seconds | Decline everything |
| Ledger unavailable | Decline everything |
| Writer or support check unavailable | Passage-only reply |
| Embedding call fails | Keyword search plus the ranker |
| Ranker fails | Passage-only reply, because the evidence gate needs the ranker score |
| Search fails | Listing, stored summary, coverage fact and glossary paths still work from the database. The other paths decline |
| Structured feed load fails | The previous values are kept |
| Pinned model reaches retirement | The deployment stops. An ungated model never answers |

### 4.5 Runbook list

The design calls for one runbook each for:

- Restricted-list leak or canary failure.
- Stale policy snapshot.
- Ledger or record failure.
- Model outage or throttling.
- Search outage.
- Loading backlog or parser failure.
- Quarantine spike.
- Withdrawn report cited.
- Region failover.
- Model retirement.
- Cost spike.

Section 6 holds seven of them as short step lists. The engineering lead owns the full set.

## 5. Loading pipeline in brief

The worker runs one pipeline for every document. Runbook 6.3 refers to these steps.

| # | Step | Rule |
|---|---|---|
| 1 | Detect | An event from the publishing system, or a poll every 30 seconds (starting value). Only a publication event makes a report loadable |
| 2 | Queue and store | One job row in the database, which is the queue. An unchanged file hash ends the job |
| 3 | Sanitise | Remove hidden text, scripts, link targets and control characters |
| 4 | Parse | PDF: Azure AI Content Understanding. Web pages: the digital parse path |
| 5 | Tag | Companies from publishing metadata, then the company dictionary. A first-page mismatch with the structured data opens a review item |
| 6 | Split | Into passages |
| 7 | Scan | External content, drafts and notes pass the Prompt Shields document check. A hit quarantines the passage |
| 8 | Enrich | Table and chart descriptions. One checked document summary where no analyst summary exists |
| 9 | Embed and push | Write the passage file. Push to both search services. Delete the passages of replaced and withdrawn versions |
| 10 | Verify | The passage count in the index must equal the manifest. Every failure has a row with a reason |

Planning figures:

- 15,000 documents a year ÷ 240 days = 63 a day.
- First load: at 1,200 documents an hour (assumption), 40,000 ÷ 1,200 = 33 hours.
- Freshness budget: 250 of the 300 seconds allowed, of which parsing takes 150 (assumptions).
- Every passage carries `document_id`, `version` and `load_job_id`, so an index entry traces back to its source file.

## 6. Runbooks

### 6.1 Index rebuild with alias switch

| Item | Detail |
|---|---|
| Trigger | An analyzer change, a new field type, a vector setting, a new embedding model. Also the quarterly drill |
| Owner | Engineering lead |
| Change class | Index schema: class 2. New embedding model: class 3 |
| Source | The passage files with vectors, in the `passages` container |

1. Confirm that the change needs a rebuild. A synonym map, a filter, a threshold or a switch does not.
2. Check the disk. The old and new index sit side by side. At 5 million passages that is 2 × 86 = 172 GB, so add one partition for the rebuild window.
3. Build the new index beside the old one from the passage files. A schema change needs no new parse and no new embedding. A new embedding model needs a re-embed first.
4. Verify the counts. The passage count in the index must equal the manifest.
5. Run the retrieval pack.
6. Switch the alias to the new index.
7. Repeat on the standby service.
8. Keep the old index until the next weekly gate run passes. Until then, the rollback is to point the alias back.
9. Delete the old index.

Limits to remember:

- An analyzer cannot change on an existing field.
- The vector field keeps `stored` true. Setting it to false cannot be undone.
- The choice of customer-managed encryption keys is made before the first index exists and cannot be undone.

### 6.2 Model version upgrade

| Item | Detail |
|---|---|
| Trigger | The daily job reports a retirement date. Or a candidate model is proposed |
| Owner | Engineering lead |
| Change class | Class 3 |
| Lead time | Work starts 120 days ahead (starting value). The platform gives at least 60 days' notice |

1. Read the retirement date from the daily job. Section 9 lists the known dates.
2. Pick a candidate that can run in the data zone.
3. Deploy it with a pinned version and no automatic upgrade.
4. Run the full gate on the candidate.
5. Do the extra step for the model's role:
   - Ranker: re-set both evidence gate values on the test set.
   - Shield: re-scan stored passages.
   - Embedding: re-embed and rebuild with runbook 6.1. At 5 million passages the re-embed costs 5 million × 450 tokens × $0.143 per 1 million = $322.
6. Get class 3 approval: product owner, compliance, model-risk owner, security.
7. Roll out in stages.
8. Store the gate results with the release. Update the AI inventory entry.
9. Have the replacement live before the retirement date.

If the date is missed, the pinned deployment stops and the service stops. An ungated model never answers.

### 6.3 Failed loading job

| Item | Detail |
|---|---|
| Trigger | A job row with a failure reason. The probe document is late. The daily coverage count is under 99.5%. A quarantine spike |
| Owner | Engineer on call; engineering lead |
| Kill switch | Per collection, if bad content reached an index |

1. Read the job row. Every failure has a row with a reason.
2. Find the step that failed, using the table in section 5.
3. Act on the cause:

| Cause | Action |
|---|---|
| Unchanged file hash | None. The job ended on purpose |
| Parse failure | Check the parser path for the format: PDF or web page. Fix and load again |
| First-page mismatch | A review item is open. It goes to the review queue |
| Shield hit | The passage is quarantined. The content owner releases quarantined in-house content |
| Summary fails its checks | The summary is not stored. No action is needed for the load |
| Count mismatch at verify | Push again to the search service that is short. Verify again |
| Structured feed fails its row-count or range check | The previous values stay. Fix the feed and load again |

4. Confirm that the job is marked done and the counts match on both search services.
5. Check the coverage report and the probe on the next run.

Rules that hold during a backlog:

- Nothing is searchable before tagging and scanning. There is no fast lane.
- A withdrawn document enters the policy snapshot first. Answers stop citing it within 60 seconds, even if the index delete is late.
- If the database queue cannot serve the loading volume, that is the trigger for a message queue.

**Open item.** The design sets no retry count and no backlog threshold.

### 6.4 Restricted-list emergency change

| Item | Detail |
|---|---|
| Trigger | Compliance must restrict a company now. A quiet period starts. A canary fails. A leak is reported |
| Owner | Compliance. The engineer on call for a canary failure |
| Kill switch | Decline mode |

To add an entry:

1. One compliance officer adds the entry in the admin application: company, names, aliases, tickers, start and end time. A quiet period is an entry with an end time.
2. The admin application writes a new versioned policy snapshot.
3. The application reloads the snapshot every 10 seconds. The entry is in force within 60 seconds.
4. Run the admin-change test: a question about the company must return nothing.
5. If an alias changed, check that the worker has re-tagged the passages.

To remove an entry, two officers are needed.

On a canary failure or a reported leak:

1. The canary failure pages the engineer on call and sets decline mode. For a reported leak, set decline mode by hand.
2. Open the incident record and a review item.
3. Find which of the six enforcement points missed.
4. Compliance searches the records for affected turns. Each released block holds its policy snapshot version.
5. Compliance decides on regulator notification.
6. Fix the cause. A change to policy logic is class 3.
7. Run the restricted pack: 0 leaks in 3,000 cases.
8. Leave decline mode.

On a stale snapshot: the application declines every question when its copy is older than 60 seconds. Restore the admin application or the database. There is no override.

### 6.5 Region outage

| Item | Detail |
|---|---|
| Trigger | The primary region is lost. The synthetic question fails |
| Owner | Engineering lead |
| Targets | Back within 4 hours. At most 15 minutes of data lost |
| Standby | A search service in a second region of the same data zone, with the same indexes |

1. Confirm the outage. Open the incident record.
2. The engineering lead decides to fail over.
3. Fail over the database and the storage. Their replication is asynchronous, so the last minutes can be lost.
4. Point the application at the standby search service.
5. Check the policy snapshot. If it is older than 60 seconds, the application declines every question.
6. Check that the ledger accepts writes. No ledger write, no release.
7. Run the canary questions.
8. Run the record sweep and the three-way count. List any missing records.
9. Report the gap to compliance. Compliance decides on regulator notification.
10. Check the index counts against the manifest. Rebuild from the passage files if an index is short.

All processing must stay in the one data zone during a failover.

**Open item.** The design fixes the targets and the standby search service. It does not yet give the failover steps for compute, the gateway and the model deployments, or the steps to return to the primary region.

### 6.6 Cost spike

| Item | Detail |
|---|---|
| Trigger | The alert at 120% of plan |
| Owner | Product owner; engineering lead |
| Plan | About $14,500 a month (lower-cost) or about $21,600 (higher-quality), at 1.0 million questions a month |

1. Join the cost export to the turn counts. Each turn row holds its path, tokens and cost.
2. Find the driver:
   - Volume: more than 1.0 million questions a month.
   - Mix: more questions on the costly paths. See the table in section 11.
   - Tokens: more passages or longer prompts per call.
   - Fixed items: search units, loading, re-judging, gate runs.
3. Check the abuse limits: 10 questions a minute and 500 a day per user (starting values).
4. Check that priority processing is off. It costs twice the token price, about $10,500 a month more.
5. Use the levers: shorter prompts, fewer passages, or the lower-cost configuration. The two configurations differ by about $7,100 a month. A change to prompts or retrieval settings is class 2 and needs the full gate.
6. Do not add an answer cache. Do not buy reserved capacity to save money (section 11.3).
7. Put the cause and the action in the monthly cost report.

### 6.7 Quality alarm

| Item | Detail |
|---|---|
| Trigger | Sampled grounded rate under 95% for 2 days. Decline rate outside its band on a path. The weekly gate fails. A canary, probe or count fails |
| Owner | Model-risk owner; engineering lead |
| Kill switch | Per path, per collection, or global passage-only mode |

1. Name the alarm. A canary failure goes to runbook 6.4. A probe failure goes to runbook 6.3. A count failure goes to the ledger or record failure runbook.
2. Read the disagreements that people have reviewed in the re-judged sample.
3. Compare the versions in force with the last change. Each turn's record holds them.
4. If a change caused it, use its rollback path.
5. If the ranker model changed, re-set the evidence gate values on the test set. The ranker scale can shift.
6. If answers are still wrong, contain: switch off the path or the collection, or set passage-only mode.
7. Run the full gate on production settings.
8. Compliance decides on regulator notification.
9. Remove the kill switch when the gate passes.

## 7. Backup, restore and disaster recovery drills

| Store | Protection | Restore source |
|---|---|---|
| `raw` container | Versioning, soft delete | Earlier version of the file |
| `passages` container | One file per document version | It is itself the rebuild source for the indexes |
| `records` container | Immutable for 7 years; legal hold | Missing records are written again from the ledger by the sweep |
| Search indexes | The pipeline pushes to both search services | The standby service; or a rebuild from the passage files |
| Database | Replication to the second region is asynchronous | Not set in the design |
| Ledger table | Tamper-evident; hash-chained | The write-once copy is in the `records` container |

Drills:

| Drill | How often | Owner | Pass |
|---|---|---|---|
| Index rebuild drill | Quarterly | Engineering lead | Counts match; the retrieval pack runs; the alias switches |
| Failover drill | Twice a year | Engineering lead | Back within 4 hours; at most 15 minutes of data lost |
| Storage policy audit | Each quarter | Compliance | Retention of 7 years is in force |
| Three-way record count | Daily | Compliance | Ledger turns, record files and manifest agree |

Points to note:

- A region loss can lose the last minutes of records. The target is at most 15 minutes. That conflicts with the launch gate's 100% of records. It is an open point: compliance must accept this in writing.
- A locked retention policy cannot be shortened.
- With customer-managed keys, a lost key makes the search index unusable.

**Open item.** The design gives no backup settings and no restore steps for the database.

## 8. Capacity reviews

The design sets no separate capacity meeting. Each check below runs on the cadence of its source: the weekly speed run, the monthly cost report, the quarterly rebuild drill and the load tests.

### 8.1 Search

| Passages | Vector memory | Disk | Fits one S1 partition? (35 GB vector quota, 160 GB storage) |
|---|---|---|---|
| 1.2 million, in-house | 1.5 GB | 21 GB | Yes |
| 2.1 million, launch scope | 2.6 GB | 36 GB | Yes |
| 5 million | 6.1 GB | 86 GB | Yes. A side-by-side rebuild needs 172 GB, so one more partition for the rebuild window |
| 12 million | 14.7 GB | 206 GB | No. Two partitions |

- Disk per passage is 17.2 KB. The 8 KB of text in it is an assumption. Real disk use is unverified. Phase 0 measures it on a 100,000-passage sample.
- One partition is full at 9.3 million passages.
- **Trigger for a second partition:** 70% of storage (starting value). That is 112 GB, or 6.5 million passages.
- At 12 million passages each service needs a second partition: 5 more units × $245 = $1,226 a month.
- Ranker capacity: 3 concurrent requests per search unit, so 9 on the primary. At about 0.158 seconds a request, that is 57 requests a second. Demand at burst is 14.1 a second.
- The service publishes no queries-per-second figure. The pilot load test must confirm 10 questions a second.

### 8.2 Throughput and models

| Item | Figure |
|---|---|
| Volume | 1.0 million questions a month; 50,000 a day |
| Busiest hour | About 2 a second, or 120 a minute |
| Burst | About 10 a second, or 600 a minute |
| Target | 2 questions a second sustained; 10 a second in bursts |
| Model quota | Request 3 million tokens a minute for the writer deployment, and the same for the small model |
| Application | At least 2 replicas |

Pay-as-you-go deployments have no speed floor. Every step time in the budgets is an assumption. The pilot load test replaces them.

### 8.3 Loading and records

- Loading: 63 documents a day. The database is the queue.
- Records: 12 million a year × 20 KB (assumption) = 240 GB a year, or 1.68 TB after 7 years.
- Usage mix, volume and cost may differ from plan, because no usage logs exist. Log from day one. Re-plan after the pilot.

### 8.4 Speed levers

Use these in order when the weekly speed run fails:

1. Shorter prompts.
2. Fewer passages.
3. Priority processing. It costs twice the token price. It works for `gpt-6-sol` in the US data zone only and can be silently downgraded.
4. Reserved capacity, only when the speed run fails twice in a row and the levers above are used up. Start with the 15-unit minimum: $4,290 a month in the US data zone, $4,680 in the EU data zone. Set native spillover to a Data Zone Standard deployment of the same model and version, and test it.

In an EU data zone, `gpt-6-sol` and `gpt-6.1-terra` are not offered as provisioned deployments, and priority processing is not offered. The speed gate then has no paid fallback for these writers.

### 8.5 Parts left out, and the trigger that adds each

| Part left out | Trigger that adds it |
|---|---|
| Message queue | A second consumer, or a loading volume the database queue cannot serve |
| Cache; never a cache of answers | A measured speed or cost problem |
| API gateway | A second application shares the model quota |
| Reserved capacity | Section 8.4 |
| Fast lane for loading | The freshness target fails. Only for in-house published reports, and never for tables or numbers |
| Agentic retrieval; query rewriting | The feature and its filter are GA, and it gains 2 points on the gate |
| Graph index | Corpus-wide theme questions pass 5% of logged questions (assumption) |
| Outbound firewall | The firm's network standard demands it |
| Second partition | Disk passes 112 GB |

## 9. Service and model retirement calendar

A daily job reads retirement dates from the Models interface. The dates below are the ones known on 2026-12-20.

| Date | Item | Role | Action |
|---|---|---|---|
| 2026-10-14 | Managed "On Your Data" feature | Not used | None. Already retired |
| 2027-04-30 | Platform groundedness detection (preview) | Not used. The design never uses it | None. Do not adopt it |
| 2027-06-28 | Start work on the replacement for `gpt-6.1-terra` | Lower-cost writer | Runbook 6.2 |
| 2027-10-26 | `gpt-6.1-terra` retires | Lower-cost writer | Replacement live before this date |
| 2028-02-09 | `text-embedding-3-large` retires | Embedding | Re-embed and rebuild. $322 at 5 million passages |
| 2028-03-11 | `gpt-6-sol` and `gpt-6-luna` retire | Higher-quality writer; router, plan, suggestions and table descriptions | Replacement live before this date |

The lower-cost writer retires first.

Start dates for the 2028 retirements follow the 120-day rule. They are derived here by subtracting 120 days:

| Retirement | Start work by |
|---|---|
| `text-embedding-3-large`, 2028-02-09 | 2027-10-12 |
| `gpt-6-sol` and `gpt-6-luna`, 2028-03-11 | 2027-11-12 |

No retirement date is stated for the support check model `Microsoft-Decision-1.1`, the ranker, the shield, the parser or the search interface version `2026-10-01`. For models, the daily job reports a date when the platform sets one.

The proof of concept runs on other models ([azure-stack.md](azure-stack.md), section 8.7), and it has no daily job: an engineer reads the dates. By the model list of Azure on 2026-12-26, its two chat models, `gpt-4.1-mini` (2025-04-14) and `gpt-4o` (2024-11-20), retire on 2027-04-14. By the 120-day rule the work on their replacement was due to start on 2026-12-15.

Preview features are not on the live path: query rewriting, agentic retrieval with a stored filter, and spotlighting.

The web front end has no dated retirement. Its framework version, Angular 19, already gets no more fixes from its maintainers: see section 10.2.

## 10. Dependencies and key rotation

### 10.1 Secrets and keys

- Managed identities are used everywhere. There are no keys and no shared secrets.
- The search service has a private endpoint, no keys and managed identities.
- The policy scan in the release pipeline checks this on every release.
- Encryption keys are Microsoft-managed by default, unless firm policy demands customer-managed keys. On search the choice is final at creation.

**Open item.** The design sets no rotation schedule. With managed identities and Microsoft-managed keys, the team holds no secret to rotate. If the firm chooses customer-managed keys, security must add a rotation runbook. A lost key makes the search index unusable.

### 10.2 Dependencies

| Dependency | Rule |
|---|---|
| Models | Pinned versions; no automatic upgrade; class 3 change |
| Suppliers | Kept in the supplier register |
| Patching | Monthly, by the engineering lead |
| Web front end | Angular 19.2 and five UI libraries, pinned in the lock file. Angular 19 gets no more fixes from its maintainers. A dependency scan runs on every release. The move to a supported version is planned together with the reference product (risk R21 in [governance.md](governance.md)) |
| Search interface | Version `2026-10-01` |
| Platform features | GA only on the live path |
| Ranker model | When it changes, re-set the evidence gate values |
| Shield model | When it changes, re-scan stored passages |
| Synonym map | Changes without a rebuild. Reviewed monthly by the content owner |
| Penetration test | Owned by security. No frequency is set |

## 11. Cost control

### 11.1 Plan

At 1.0 million questions a month:

| Item | Lower-cost | Higher-quality | Arithmetic |
|---|---|---|---|
| Questions | $6,000 | $13,100 | 1.0 million × weighted cost |
| Search | $1,227 | $1,227 | One unit = $0.336 × 730 = $245. Primary 3 units = $736. Standby 2 units = $491 |
| Loading new content | $193 | $210 | In-house $123 or $140; filings $70 |
| Sampled re-judging | $600 | $600 | 1,000 a day × $0.03 × 20 days |
| Gate runs | $492 | $492 | 4 runs × 4,100 cases × $0.03, upper bound |
| Platform allowance | $6,000 | $6,000 | Assumption for compute, database, gateway, storage and monitoring. A quote replaces it in phase 0 |
| **Total** | **$14,512, about $14,500** | **$21,629, about $21,600** | |
| **Per question** | **$0.0145** | **$0.0216** | |

Cost per question by path. Token counts are assumptions.

| Path | Share | Lower-cost | Higher-quality |
|---|---|---|---|
| A Report question | 24% | $0.0136 | $0.0361 |
| B Multi-step | 3% | $0.0247 | $0.0497 |
| C1 Listing | 13.5% | $0.0011 | $0.0011 |
| C2 Topic finding | 13.5% | $0.0041 | $0.0041 |
| D Stored summary | 17.6% | $0.0011 | $0.0011 |
| E Custom summary | 4.4% | $0.0160 | $0.0302 |
| F Coverage fact | 12% | $0.0011 | $0.0011 |
| G Glossary, hit | 3.5% | $0.0011 | $0.0011 |
| G Glossary, miss (runs path A) | 1.5% | $0.0136 | $0.0361 |
| H Small talk and sensitive | 7% | $0.0006 | $0.0006 |
| **Weighted** | 100% | **$0.0060** | **$0.0131** |

Not counted: the question embedding (under $0.00001), cache writes (under $10 a month) and the personal-data check ($1.00 for each 1,000 text records in the first price tier; see [azure-stack.md](azure-stack.md)).

The path shares are estimates. No usage logs exist. Pilot logs replace them.

### 11.2 Controls

- Cost per question is reported monthly. An alert fires at 120% of plan.
- Each turn row holds its tokens and cost.
- Rate limits: 10 questions a minute and 500 a day per user (starting values).
- Step and token caps: a plan has at most 4 steps; a custom summary is capped at 40,000 tokens; a question is capped at 2,000 characters.
- The higher-quality configuration must earn its cost: about $7,100 a month more, kept only for a gain of 2 points.
- No answer cache, at any cost.

### 11.3 Reserved capacity rule

No reserved capacity at launch. Cost never justifies it. Its only reason is speed.

| Figure | Value |
|---|---|
| Units needed for the busiest hour | 190 |
| Cost of 190 units | $54,340 a month in the US data zone; $59,280 in the EU data zone |
| Pay-as-you-go writer spend | About $10,500 a month |
| Use of 190 units | 19% |
| Break-even | A reservation pays only at 99% use |
| Minimum purchase | 15 units: $4,290 a month US; $4,680 EU. It carries 8% of the busiest hour |

### 11.4 One-off costs

| Load | Cost |
|---|---|
| In-house: 40,000 reports, 480,000 pages | About $3,900, or $4,500 with the higher-quality writer |
| Launch external scope: 891,000 passages | About $1,000 to $2,900 |
| Third-party research: 3.9 million passages | About $15,300; 108 hours. Only after the licence check |
| Re-embed at 5 million passages | $322 |

## 12. Routine calendar

### Continuous

| Task | How often | Owner |
|---|---|---|
| Synthetic question | Every minute | Automatic |
| Policy snapshot reload | Every 10 seconds | Automatic |
| Poll for new content | Every 30 seconds | Automatic |
| Record sweep | Every 5 minutes | Automatic; engineer on call |
| Loading probe | Every 15 minutes | Automatic; engineer on call |
| Restricted-list canary | Hourly, and at start-up | Automatic; engineer on call |

### Daily

| Task | Owner |
|---|---|
| Record count | Compliance |
| Coverage report | Content owner |
| Review queue | Compliance |
| Re-judged sample of 1,000 answers | Model-risk owner |
| Model retirement check | Engineering lead |

### Weekly

| Task | Owner |
|---|---|
| Gate run on production settings | Engineering lead |
| Speed run | Engineering lead |

### Monthly

| Task | Owner |
|---|---|
| Cost report | Product owner |
| Glossary, synonym map and templates | Content owner |
| Patching | Engineering lead |
| Risk register review | Product owner and compliance |

### Quarterly

| Task | Owner |
|---|---|
| Index rebuild drill | Engineering lead |
| Test set refresh | Model-risk owner |
| Audit of switches, entitlement list and restricted list | Compliance |
| Storage policy audit for retention | Compliance |
| Regulatory items to watch | Compliance |

### Twice a year

| Task | Owner |
|---|---|
| Failover drill | Engineering lead |

### Yearly

The design sets no yearly task. Use the year's known dates instead:

| Year | Dated work |
|---|---|
| 2027 | 2027-04-30: platform groundedness detection retires (not used). 2027-06-28: start the replacement for `gpt-6.1-terra`. 2027-10-26: `gpt-6.1-terra` retires |
| 2028 | 2028-02-09: `text-embedding-3-large` retires. 2028-03-11: `gpt-6-sol` and `gpt-6-luna` retire |

### Once

| Task | When |
|---|---|
| Tune suggestion templates and thresholds from the counts | After 4 to 8 weeks of logs |
| Re-plan mix, volume and cost | After the pilot |
| Retire the old stores | 3 months after they go read-only at rollout |

## 13. Open items in this document

| # | Open item | Section |
|---|---|---|
| 1 | List of environments | 2.1 |
| 2 | Severity levels and response times for on-call | 4.2 |
| 3 | Decline-rate bands by path | 3 |
| 4 | Retry count and backlog threshold for loading | 6.3 |
| 5 | Failover steps for compute, gateway and models; return to the primary region | 6.5 |
| 6 | Database backup settings and restore steps | 7 |
| 7 | Key rotation, if customer-managed keys are chosen | 10.1 |
| 8 | Frequency of the penetration test | 10.2 |
| 9 | Date of the move of the web front end to a supported Angular version | 10.2 |
