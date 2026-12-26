# Azure stack, size and monthly cost

Status: draft 1, 23 December 2026. Section 8.7, on what runs today, is of 26 December 2026. Scope: the narrow first release of Analyst Insights AI.

This page lists each Azure service of the design with its tier, its size and its settings. It then gives the monthly cost and the ways to lower it. The design itself is in [architecture.md](architecture.md). This page adds no component. It sets sizes that the design left open, and it replaces the line "Platform: not estimated" of [architecture.md](architecture.md), section 1a.5.

Four HTML pages show the same content with an architecture diagram, the flows and the Azure service icons:

- [azure-stack-as-designed.html](azure-stack-as-designed.html): version A, the design as written. About $3,230 a month.
- [azure-stack-with-savings.html](azure-stack-with-savings.html): version B, with the seven savings of section 5.1. About $1,940 a month.
- [azure-stack-poc.html](azure-stack-poc.html): version C, the simple proof of concept of section 8. Every function of the design. About $102 a month. The first load costs about $390.
- [azure-stack-poc-with-savings.html](azure-stack-poc-with-savings.html): version D, version C with the savings of section 9, at load and each month. About $25 a month. The first load costs about $14.

## Contents

1. [Basis](#1-basis)
2. [Stack and size](#2-stack-and-size)
3. [Capacity against need](#3-capacity-against-need)
4. [Monthly cost](#4-monthly-cost)
5. [Ways to reduce the cost](#5-ways-to-reduce-the-cost)
6. [Not included](#6-not-included)
7. [Not verified](#7-not-verified)
8. [Version C: simple proof of concept](#8-version-c-simple-proof-of-concept)
9. [Version D: proof of concept with savings](#9-version-d-proof-of-concept-with-savings)

## 1. Basis

| Item | Value |
|---|---|
| Users | About 200 people in three staff groups (question Q108 in [../intent.md](../intent.md), answered). Access follows the role ([architecture.md](architecture.md), section 8.2a). It needs no extra service |
| Questions | 2,000 a day; 40,000 a month; 24 a minute in bursts |
| Content | About 5,000 reports, about 4 GB; 150,000 passages (assumption) |
| Region | East US 2 for the service. Central US for the database replica. Both are assumptions: the hosting rule is open (question Q22 in [../intent.md](../intent.md)) |
| Prices | The Azure retail price list, read on 23 December 2026. Pay-as-you-go, US dollars, 730 hours a month. No tax, no enterprise discount |
| Model prices | As in [architecture.md](architecture.md), section 9.3. Not read again for this page |

A size marked "starting value" is the first setting. The load test of the pilot confirms it or changes it.

## 2. Stack and size

Production. Every service is in one virtual network or behind a private endpoint. No data service has public access.

| Layer | Azure service | Tier and size | Settings |
|---|---|---|---|
| Edge | Application Gateway | WAF v2. Autoscale from 1 to 3 instances (starting value) | Zone-redundant. Private front end: corporate network only. Web application firewall in prevention mode with the managed rule set. TLS certificate from Key Vault |
| Compute | Azure Container Apps | One environment with workload profiles; the Consumption profile | Zone-redundant. Internal ingress only. One container image, three apps |
| Compute: application | Container app | 2 to 6 replicas × 1 vCPU and 2 GiB (starting value) | Always at least 2 replicas. Scales on concurrent requests |
| Compute: worker | Container app | 0 to 2 replicas × 2 vCPU and 4 GiB (starting value) | Starts on waiting load jobs and on schedules. About 60 running hours a month (assumption) |
| Compute: admin application | Container app | 1 replica × 0.5 vCPU and 1 GiB | Sign-on through the firm's Entra ID (default of [governance.md](governance.md), section 1a.2) |
| Web front end | None. Not an Azure service | Static files in the container image | An Angular 19.2 single-page application, served by the application ([architecture.md](architecture.md), section 4.3a). No extra cost. Node.js at build time only |
| Search | Foundry IQ (Azure AI Search) | Standard S1. 3 replicas × 1 partition = 3 search units | One index, `published`, behind an alias. Hybrid search. Vectors of 1,024 dimensions, HNSW, scalar quantization, originals kept for rescoring. Semantic ranker on, paid per request. No standby service |
| Models | Azure OpenAI in Microsoft Foundry | Data Zone Standard, pay-as-you-go. Quota of 400,000 tokens a minute for each deployment (starting value) | Router and suggestions: `gpt-6-luna`. Writer: `gpt-6.1-terra` (lower-cost) or `gpt-6-sol` (higher-quality). Embedding: `text-embedding-3-large` at 1,024 dimensions. No reserved capacity |
| Support check | Microsoft Foundry | `Microsoft-Decision-1.1`, pay-as-you-go | One call for each claim |
| Shield | Azure AI Content Safety | Standard, paid per 1,000 text records | Prompt Shields on every question |
| Personal-data check | Azure AI Language | Standard, paid per 1,000 text records | On every question |
| Parser | Azure AI Content Understanding | Standard document extraction, paid per page | Used at load only |
| Database | Azure SQL Database | General Purpose, provisioned, standard-series, 2 vCores, 32 GB (starting value) | Zone-redundant. Ledger tables. Nine schemas. Sign-in with managed identities only. Point-in-time restore of 7 days (starting value) |
| Database replica | Azure SQL Database | The same size, in the second region | Active geo-replication. It gives the limit of 15 minutes of lost records (NFR-068) |
| Files and records | Azure Blob Storage | General-purpose v2, hot tier, RA-GZRS. About 15 GB in year 1; about 72 GB after 7 years | Containers `raw`, `passages` and `records`. `records` is write-once with a retention of 7 years |
| Secrets | Azure Key Vault | Standard | The TLS certificate and the few secrets that remain. Each app has its own managed identity |
| Network | Virtual network | 3 subnets: gateway, apps, private endpoints. 8 private endpoints and 8 private DNS zones (estimate) | Endpoints for search, models (2), database, files, Key Vault, registry and monitoring |
| Registry | Azure Container Registry | Premium | Premium is the only tier with a private endpoint |
| Monitoring | Azure Monitor: Log Analytics and Application Insights | Pay-as-you-go. About 20 GB of logs a month (assumption). 30 days kept | Traces, metrics, alerts and the cost alert |
| Rules | Azure Policy | No charge | Denies Global model deployments and public network access |
| Delivery | Bicep templates, GitHub Actions | Not an Azure charge | Infrastructure and releases |

The link from the corporate network to the virtual network is the firm's existing network hub (assumption). It is not sized here.

## 3. Capacity against need

| Part | Need | Capacity of the size above |
|---|---|---|
| Search disk | 2.6 GB; 5.2 GB during a side-by-side rebuild | 160 GB for each partition |
| Search vector memory | 0.18 GB | 35 GB for each partition |
| Ranker | 0.56 requests a second at burst | 57 a second: 3 units × 3 at once ÷ 0.158 s |
| Model quota | 276,000 tokens a minute, if every question in a burst sends a whole report | 400,000 tokens a minute |
| Application | About 4 answers streaming at once: 24 a minute × about 10 s | 2 replicas. The load test sets the number for one replica |
| Database | Small. To be measured in the pilot | 32 GB, 2 vCores |
| Records | 9.6 GB a year | No practical limit |

The search service is far larger than the need. That is the first saving of section 5.

## 4. Monthly cost

Rows are rounded to the dollar. Totals use the values before rounding. So a total can differ from the sum of its rows by $1.

### 4.1 Production

| Item | Lower-cost | Higher-quality | Arithmetic |
|---|---|---|---|
| Questions | $240 | $524 | 40,000 × $0.0060 or $0.0131 |
| Search service | $736 | $736 | 3 units × $0.336 × 730 |
| Sampled re-judging | $24 | $24 | 40 a day × $0.03 × 20 days |
| Gate runs | $492 | $492 | 4 runs × 4,100 cases × $0.03, upper bound |
| Loading new content | $0 | $0 | A fixed corpus (question Q100, default) |
| **Subtotal: as in architecture.md, section 1a.5** | **$1,492** | **$1,776** | |
| Personal-data check | $40 | $40 | 40,000 text records × $1.00 for each 1,000. Not counted before |
| Acceptance set runs | $39 | $39 | 4 runs × 325 cases × $0.03, upper bound. Not counted before |
| Gateway | $368 | $368 | Fixed $0.36 × 730 = $262.80. One instance holds 10 capacity units: 10 × $0.0144 × 730 = $105.12 |
| Container apps | $210 | $210 | Application $157.68: 2 × 2,628,000 s × ($0.000024 + 2 GiB × $0.000003). Admin $39.42. Worker $12.96 for 60 hours |
| Database, primary | $509 | $509 | Compute $0.304434 × 730 = $222.24. Licence 2 × $0.099966 × 730 = $145.95. Zone redundancy $0.18266 × 730 = $133.34. Storage 32 GB × $0.23 = $7.36 |
| Database, replica | $417 | $417 | Compute $0.36532 × 730 = $266.68. Licence $145.95. Storage 32 GB × $0.138 = $4.42 |
| Files and records | $2 | $2 | 15 GB × $0.05175, and operations |
| Key Vault | $1 | $1 | $0.03 for each 10,000 operations |
| Private endpoints and DNS zones | $62 | $62 | 8 × $0.01 × 730 = $58.40. 8 × $0.50 = $4.00 |
| Container registry | $51 | $51 | $1.6666 a day × 30.4 days, and 5 GB of images |
| Monitoring | $41 | $41 | 20 GB − 5 GB free = 15 GB × $2.76 |
| **Subtotal: platform** | **$1,662** | **$1,662** | Gateway to monitoring |
| **Total, production** | **$3,233, about $3,230** | **$3,517, about $3,520** | |
| **For each question** | **8.1 cents** | **8.8 cents** | ÷ 40,000 |

- The container apps are priced as busy for the whole month. Azure bills a replica that serves no request at one eighth of the processor rate. So the real figure is lower, by up to about $80.
- The estimate for the full product was 1.5 to 2.2 cents a question. The pilot costs more for each question because most of the cost does not move with the number of questions.
- Added by the change of 23 December 2026, and not in the table: about $16 a month, or about $27 with the higher-quality writer. The paired-user pack now asks 400 questions a run: 4 runs × 400 × $0.0060 or $0.0131 = $10 or $21. The 46 acceptance cases on economics and FICC reports: 4 runs × 46 × $0.03 = $6. That is under 1% of the total. The gate-run line is an upper bound with more room than that (section 5.1, saving S2). So the totals and the four pages stay as they are.

### 4.2 Test environment

The design does not yet name its environments ([maintenance.md](maintenance.md), section 2). This page assumes one test environment. The gate runs and the acceptance set run there. Their cost is already in section 4.1.

| Item | Size | A month |
|---|---|---|
| Search | Basic, 1 replica | $74 |
| Database | General Purpose serverless, 0.5 to 2 vCores, pauses after 1 hour. About 100 running hours | $56 |
| Container apps | The three apps, all scale to zero | $11 |
| Private endpoints | 6 | $44 |
| Monitoring | 5 GB | $14 |
| Files, Key Vault | | $2 |
| Model calls of the developers | Allowance (assumption) | $50 |
| **Total** | | **$250** |

It has no gateway and no replica. It shares the registry of production.

### 4.3 Totals

| | Lower-cost | Higher-quality |
|---|---|---|
| Production | $3,233 | $3,517 |
| Test environment | $250 | $250 |
| **All, a month** | **$3,483, about $3,480** | **$3,767, about $3,770** |
| For each user, a month | $17 | $19 |

One-off: the first load of the 5,000 reports costs about $490, or about $560 with the higher-quality writer ([architecture.md](architecture.md), section 1a.5).

### 4.4 Where the money goes

Production, lower-cost configuration.

| Part | A month | Share |
|---|---|---|
| Database, with its replica | $926 | 29% |
| Search service | $736 | 23% |
| Testing: gate runs, acceptance set, re-judging | $555 | 17% |
| Gateway | $368 | 11% |
| Questions: every model call | $240 | 7% |
| Container apps | $210 | 6% |
| Everything else | $198 | 6% |

The model calls are 7% of the bill. So a cheaper model saves little. The savings are in the services that run all month and in the test runs.

## 5. Ways to reduce the cost

The savings are against the production cost of section 4.1. The rounding rule of section 4 applies.

### 5.1 Recommended: no requirement changes

| ID | Change | Saves a month | Effect |
|---|---|---|---|
| S1 | Run the search service on the Basic tier: 3 replicas × 1 partition | $515 | 3 × $0.101 × 730 = $221. Basic gives 15 GB of disk and 5 GB of vector memory for each partition, against a need of 5.2 GB and 0.18 GB. The ranker handles 38 requests a second, against 0.56. Three replicas keep the read-write service level. The tier can be raised to S1 in place later |
| S2 | Grade by code where code can grade | $398 | The restricted pack has 3,000 cases and one rule: nothing is shown. Code checks that. The exact, numeric and coverage cases of the acceptance set are also checked by code. Judge calls left: 1,100 a gate run and 9 an acceptance run |
| S3 | Send the judge calls as batch jobs | $79 | A Data Zone Batch deployment costs half. The result can take up to 24 hours. So a gate run takes a day longer |
| S4 | Make the database replica a standby replica | $146 | A replica that only waits for a failover pays no licence. It cannot serve reads. The design does not read from it |
| S5 | Let the gateway scale from 0 instances | $95 | Only the capacity units in use are billed: about 1. Microsoft states that the gateway stays highly available. A burst after a quiet time has less spare capacity for a few minutes |
| S6 | Let the admin application scale to zero | $37 | The first page after a quiet time takes some seconds. A handful of people use it |
| S7 | Put the container logs on the Basic logs plan; keep 1 trace in 5 of the good answers | $23 | $0.50 a GB, not $2.76. Every decline and every failure keeps its trace. The write-once record of each turn is not a log and is not touched |
| | **Total** | **$1,292** | |

Production then costs **$1,941 a month** on the lower-cost configuration, or **$2,225** on the higher-quality one. That is 40% less on the lower-cost configuration.

### 5.2 Needs a decision: a requirement changes

| ID | Change | Saves a month | What changes | Who decides |
|---|---|---|---|---|
| D1 | Search with 2 replicas | $74 on Basic; $245 on S1 | Queries keep their service level. Index writes have none. With a fixed corpus there are few writes. NFR-024 changes | Engineering lead |
| D2 | Database primary without zone redundancy | $137 | The loss of one zone needs a failover to the replica, started by people | Engineering lead |
| D3 | No database replica in the pilot | $271 after S4; $417 before | A region loss is then repaired from a backup copy. More than 15 minutes of records can be lost, which breaks NFR-068 | Compliance, in writing |
| D4 | No gateway; the apps are reached on their internal address | $273 after S5; $368 before | The web application firewall is gone. Access is still from the corporate network only | Security |
| D5 | Application replicas of 0.5 vCPU and 1 GiB | $79 | Half the headroom for each replica | Engineering lead, after the load test |
| D6 | Registry on the Basic tier | $46 | No private endpoint. Images are pulled over the public address with a managed identity | Security |
| | **Total** | **$880** | | |

With every one of these, production costs about $1,060 a month. The design does not recommend D3, D4 or D6: each one removes a control. D5 is the safest, once the load test is done.

### 5.3 After the pilot

- **Commit for one year.** A reservation for the database lowers its compute price by 35%: about $78 a month on the primary. A savings plan for the container apps lowers the processor price by 15%. Do neither during the build, because the sizes are still starting values.
- **Keep the lower-cost writer** unless the bake-off shows a gain of 2 points (open decision NQ3). The higher-quality writer adds $284 a month here, and about $7,100 a month at the size of the full product.
- **Remove the test environment between test rounds.** Its apps and its database already stop when idle. Its search service and its private endpoints do not: $118 a month. The templates build them again, and a reload of the test index follows.

### 5.4 To test in phase 0

The search service has a second pricing model, named Serverless. It bills compute units by the hour ($0.24) and stored data ($0.20 a GB a month). An index can hold 10 GB, against a need of 2.6 GB. It cannot be changed to another tier later. How many compute units this load uses is not known, so no saving is claimed.

### 5.5 Not worth doing

| Idea | Why not |
|---|---|
| Reserved model capacity | The smallest block costs $4,290 a month. All model calls cost $240 to $524 |
| A smaller embedding or stronger vector compression | Vector memory is 0.18 GB. It does not set the tier |
| A cheaper model for every role | The model calls are 7% of the bill. The risk is in answer quality |
| The Free search tier | No service level, and too small |

## 6. Not included

- Tax, an enterprise discount and a Microsoft support plan.
- The link from the corporate network: the network hub, its gateway and its firewall. They are assumed to exist.
- Microsoft Defender for Cloud, DDoS Network Protection and a security log service. The design does not name them. Security decides.
- Entra ID licences, GitHub and the cost of people.
- A second test environment or a separate development environment.

## 7. Not verified

| Item | Status |
|---|---|
| Region | Not decided (Q22). Prices differ by region. Central US is about 20% dearer than East US 2 for database compute |
| Model prices | Taken from [architecture.md](architecture.md), section 9.3. Not read again for this page |
| Fit of the Basic search tier | Depends on the disk use for each passage. Phase 0 measures it on a sample |
| Database size and load | Starting values. The pilot measures them |
| Log volume of 20 GB a month | Assumption |
| Running hours of the worker | Assumption |
| Count of private endpoints and DNS zones | Estimate. The landing zone sets it |
| Standby replica | The Microsoft page does not say if the feature is generally available |
| Judge calls for each test pack | The split of S2 is a proposal. The model-risk owner confirms it |
| The whole estimate | No bill exists yet. The first month's bill replaces this page's numbers |

## 8. Version C: simple proof of concept

Version C is the smallest Azure stack that keeps every function and every answer check of the design. The input, the full load, the question paths, the checks on each question and the acceptance set do not change. It gives up speed, scale, the private network, the ledger, the second region and monitoring (section 8.5). It is a proof of concept, not a production design. Its data services have public endpoints. Do not open it to real users, and do not load content that is not already published to clients.

### 8.1 Basis

| Item | Value |
|---|---|
| Users | About 20 testers (assumption) |
| Questions | 2,000 a month (assumption). They include four runs of the acceptance set: 1,300 questions |
| Reports | 4,000 in total. The estimate adds no report after the load. Each report is a PDF and its HTML page. About 3.2 GB, 48,000 pages and 120,000 passages |
| Other input | The publishing metadata, the coverage list, the restricted list, the entitlement list and the company names, as files |
| Region | East US 2 (assumption of this estimate). The running environment is in Canada: section 8.7 |

### 8.2 Stack and size

Four Azure services are created. The table is the design. Section 8.7 lists what the running
environment has in its place.

| Layer | Azure service | Tier and size | Settings |
|---|---|---|---|
| Compute | Azure App Service: one plan, one web app | Basic B1, Linux, 1 instance: 1 vCPU and 1.75 GB | One Python application, deployed as code. No container image. It also serves the web front end as static files. Always on. HTTPS only. Access limited to the firm's IP ranges. A managed identity |
| Load job | The same App Service plan | The same code, started by hand | Runs once: about 3.5 hours for 4,000 reports. Calls the parser and the models, writes the passages and the index, then verifies the counts |
| Models | One Microsoft Foundry resource: Azure OpenAI models | Data Zone Standard, pay-as-you-go | The four deployments of version A: router, writer, embedding and support check |
| Checks on each question | The same Foundry resource: Prompt Shields and the personal-data check | Paid per call. About $3 a month | Both run on every question, as in versions A and B |
| Parser | The same Foundry resource: Azure AI Content Understanding | Standard document extraction, paid per page | Used at load only: about 48,000 pages. It gives the reading order, each table with its rows and columns, and the text of a scanned page |
| Search | Azure AI Search | Basic, 1 replica × 1 partition | One index: the passages, with the report attributes as filter fields. Hybrid search and the ranker. One synonym map of 42 research abbreviations. One replica has no service level agreement |
| Files, lists, records | Azure Blob Storage | Hot tier, locally redundant, about 6 GB | Containers `raw`, `passages`, `facts` and `records`. Blob versioning on |

The index needs about 4.2 GB of disk and 0.14 GB of vector memory. One Basic partition gives 15 GB and 5 GB.

### 8.3 Monthly cost

| Item | A month | Arithmetic |
|---|---|---|
| Questions: every model call | $12 | 2,000 × $0.0060. That is the weighted question of [architecture.md](architecture.md), section 9.5. It includes the Prompt Shields call |
| Personal-data check | $2 | 2,000 text records at $1.00 per 1,000 |
| Search service | $74 | 1 × $0.101 × 730 hours |
| App Service plan | $12 | $0.017 × 730 hours |
| Files and records | $1 | About 6 GB at $0.0184 a GB, rounded up |
| Acceptance set runs | $1 | 4 runs × 9 judge calls × $0.03 |
| **Total** | **$102** | Each extra 1,000 questions adds about $7. The higher-quality writer adds $14 |

One-off: the first load of the 4,000 reports costs about $390. That is parse 240 + context 48 + chart descriptions 37 + table descriptions 3 + summaries 55 + summary checks 3 + embedding 8, with the unit costs of [architecture.md](architecture.md), section 9.7. So the first month costs about $492.

The search service and the App Service plan are $86 of the $102. Versions A and B are production at 40,000 questions a month. So $102 against $3,233 is not a like-for-like saving.

### 8.4 What stays the same

- **Input.** Each report is a PDF and its HTML page. The publishing metadata and the lists come as files.
- **Loading.** The same parser, the same splitting rules, the same table and chart descriptions, the same checked summaries, the same embedding model and the same index design.
- **Answers.** The same question paths, Prompt Shields, personal-data check, evidence gate, sentence checks, support check, citations and suggestions.
- **Screens.** The same web front end: the Angular 19.2 application of [architecture.md](architecture.md), section 4.3a. It is built before the deployment, so App Service needs no Node.js.
- **Test.** The same acceptance set, the same load check and the same pass marks ([quality.md](quality.md), section 1a.5).

### 8.5 What version C leaves out

The rows below change speed, scale, security, records and operations. They do not change how an answer is made or checked. One row limits the content: no new report arrives by itself after the load.

| Part left out | Version C does this | Risk | Add it back |
|---|---|---|---|
| Private network | Public endpoints. The app signs in with its managed identity. Keys are switched off | A data service can be reached from the internet by any identity of the tenant that holds a role on it | Before real users, and before content that is not already published to clients |
| Gateway and web firewall | The HTTPS endpoint of App Service, open to the firm's IP ranges only | No web firewall | Before real users |
| Database and ledger | The lists are files that the app holds in memory. Each turn is saved as a file | No tamper-proof ledger. No write-once records. A change of the restricted list or of the entitlement list needs a file upload. The app reads the new file within 10 seconds | Before compliance sign-off |
| Second region and zones | No standby, one instance, locally redundant storage. The models can be in another region than the rest, which is no standby: each region is needed | An outage of either region stops the service | Before a service level is promised |
| Monitoring | The log stream of App Service and the record file of each turn | No alerts and no traces | First. Log Analytics has no charge up to 5 GB a month |
| Admin application | An engineer replaces a list file. Blob versions keep the old file | No record of who approved a change of the restricted list or of the access of a role | Before the restricted list or the access of a role changes often |
| Container Apps and registry | One App Service plan with one instance | No autoscale. Answers are slower when several testers ask at once. Enough for about 20 testers | When the testers become users |
| Test packs and test environment | The acceptance set only: 325 cases | No proof at scale for the restricted list, for attacks or for numbers | Before launch |
| Link to the publishing system | An engineer copies the first reports once. A fetch tool copies new reports from one SharePoint folder: an engineer starts it, and then the load | No new report arrives by itself. The tool did not run on a real site yet | If the set must grow |
| Key Vault, Azure Policy, delivery pipeline | No stored keys. Terraform files and one deployment script, run by hand | A setting can drift | Before a second environment exists |

The application code is the same in every version. To go from version C to version B, add the parts in this order: monitoring, the private network, the database with its ledger, the gateway, the test packs with their test environment, then the second region.

### 8.6 Not verified

- Public endpoints for a proof of concept: the firm's security owner must accept them.
- Load time and memory on one B1 instance. The rate of 1,200 documents an hour comes from the larger worker of the design. A load on the machine of an engineer ran at 720 to 1,080 reports an hour.
- The load job on the App Service plan: not built. A load runs on the machine of an engineer.
- The memory of one B1 instance with 4,000 reports. With 275 reports it is 77% full (section 8.7).
- The monthly bill. No full month has passed.

### 8.7 The running environment

The proof of concept runs on Azure since 24 December 2026, and in its present regions since 26 December 2026. It differs from the design in section 8.2 in these points. The guide is [deployment.md](deployment.md).

| Part | Design | Running since 26 December 2026 |
|---|---|---|
| Regions | One: East US 2 | Two. Canada Central: storage, search, web application and parser. Canada East: the models, Prompt Shields and the personal-data check. No region had all of them for this subscription |
| Foundry resources | One | Two: one for the models, one for the parser |
| Kind of the model deployments | Data Zone Standard | Standard: a request is processed in the region of the resource |
| Router, planner, suggestions | `gpt-6-luna` | `gpt-4.1-mini` 2025-04-14 |
| Support check | `Microsoft-Decision-1.1` | `gpt-4.1-mini` 2025-04-14 |
| Descriptions and summaries at load | Not named in section 8.2 | `gpt-4.1-mini` 2025-04-14, the same deployment as the questions |
| Writer | `gpt-6.1-terra` or `gpt-6-sol` | `gpt-4o` 2024-11-20 |
| Embedding | `text-embedding-3-large` | The same |
| Reports | 4,000, each a PDF and its HTML page | 275, PDF only, with 7,910 passages |

The models are the ones that the subscription has a quota for. By the model list of Azure, both chat models retire on 14 April 2027. On 26 December 2026 the regions offered `gpt-6-luna` and `gpt-5.1` with a price by token only as a Global deployment, which may process a request in any region, and the quota for both was 0. A change of the writer or of the router needs a quota, a decision on where text may be processed, and a run of the acceptance set.

The list prices of the search service, of the B1 plan on Linux and of the three models are the same in Canada as in Sweden Central, read on 26 December 2026.

Measured on 25 and 26 December 2026. The questions ran for the most part before the move to Canada, on the same models, sizes and prices. A test of 204 search questions gave the same result in both places. Three answers after the move are too few to show a difference in time.

| Measure | Value | Against the design |
|---|---|---|
| Model cost of a question that the reports answer | $0.014 on average, 69 questions. The support check and the embedding are not in it | $0.0060 in section 8.3, a weighted question with the design models |
| Model cost over all questions | $0.008 on average, 176 questions, declined ones and lookups included | The same line |
| Time of an answer, without the suggestions | 3.5 s in the middle, 5.0 s for 9 of 10 | |
| Index on disk | 144 MB for 7,910 passages, so about 2.2 GB for 120,000 | 4.2 GB. One Basic partition gives 15 GB |
| Vectors in memory | 8.7 MB, so about 0.13 GB for 120,000 passages | 0.14 GB |
| Memory of the B1 instance | 77% on average, 84% at most | Not estimated |
| Cost of a load | The parser is about 70%, the models about 30%, over 1,620 pages | 62% for the parser |
| Index filled again from the passage files | 13 minutes for 275 reports, with no parser and no model call | |

At $0.008 a question, 2,000 questions a month cost about $17 and the support checks, not $12. The two fixed services, the search service and the App Service plan, do not change.

## 9. Version D: proof of concept with savings

Version D is version C with savings at the first load and savings each month. It runs on the same four Azure services. It costs about $25 a month in place of $102, and its first load costs about $14 in place of about $390. Version D loses some function and some answer quality (section 9.3). The warning of section 8 applies.

### 9.1 The savings

| When | Saving | Saves | Arithmetic |
|---|---|---|---|
| Once, at load | Code reads the PDF text. No layout parser | $288 | Parse 240 + context 48 |
| Once, at load | No chart descriptions | $37 | 19,200 charts × $0.001925 |
| Once, at load | Summaries on first use, not at load | $58 | Summaries 55 + summary checks 3. The cost moves to the questions line: up to $5 a month |
| Each month | Search on the Serverless tier, in place of one Basic unit | $68 | $73.73 − $5.64. Serverless: 4.2 GB × $0.20 + 20 Compute Unit hours × $0.24 |
| Each month | No Prompt Shields and no personal-data check | $3 | 2,000 × ($0.000375 + $0.001) |
| Each month | App Service plan on the Free tier. The B1 size for the load and on 4 acceptance-run days | $11 | $12.41 − 4 days × $0.41 |
| | **Once, at the first load** | **$380** | $383 less $2.40 for the index load on the Serverless tier (10 Compute Unit hours × $0.24) and $0.82 for two days on the B1 size |
| | **Each month** | **$77** | $68.09 + $2.75 + $10.78 − up to $4.75 for summaries on first use |

The Free tier (F1) of App Service on Linux has no charge. It gives a shared machine with 60 CPU minutes a day, 3 in any 5 minutes, and 1 GB of memory. It has no Always On setting and no service level agreement. One day on the B1 size costs $0.41: 24 hours × $0.017. Version D uses the B1 size for the load, with two days allowed, and on the four acceptance-run days of a month.

The set is fixed at 4,000 reports, so the index does not grow. It needs about 4.2 GB of disk and 0.14 GB of vector storage. The Serverless tier allows 10 GB for an index and 3 GB for its vectors.

Five rows of the stack in section 8.2 change:

| Layer | Azure service | Tier and size | Settings |
|---|---|---|---|
| Compute | Azure App Service: one plan, one web app | Free F1, Linux: a shared machine, 60 CPU minutes a day and 1 GB. Basic B1 for the load and on the four acceptance-run days | Not always on: the app unloads after 20 idle minutes. The other settings do not change |
| Load job | The same App Service plan | The same code, started by hand | Runs once, with the plan on the B1 size. Reads the text of each PDF in code. The time is not measured |
| PDF text, in place of the parser | Code in the load job: the open-source library pdfplumber. Not an Azure service | No charge | The text of each page with its page number and font names. A table is found by its ruling lines. No OCR. Bold lead-ins and the headings of the HTML page give the section starts |
| Search | Azure AI Search | Serverless tier. Paid for each GB stored ($0.20 a month) and each Compute Unit hour used ($0.24) | The same index, hybrid search, compressed vectors and semantic ranker. No compute charge when idle: the index goes inactive after 10 minutes with no request, and the next query is slower. Limits: 10 GB for an index, and 4 ranker requests at a time |
| Checks on each question | None | No charge | Prompt Shields and the personal-data check are not run. The content filter of each model deployment stays on |

### 9.2 Cost against version C

| Item | Version C | Version D | Arithmetic for version D |
|---|---|---|---|
| Questions: every model call | $12 | $16 | 2,000 × ($0.0060 − $0.000375 for the shield call) = $11.25, plus up to $4.75 for summaries written on first use: 2,000 × 17.6% × ($0.01375 + $0.00084 − $0.0011) |
| Personal-data check | $2 | none | Not run |
| Search service | $74 | $6 | Storage 4.2 GB × $0.20 = $0.84. Compute: an allowance of 20 Compute Unit hours × $0.24 = $4.80 |
| App Service plan | $12 | $2 | Free tier: no charge. Four acceptance-run days on the B1 size: 4 × 24 hours × $0.017 = $1.63 |
| Files and records | $1 | $1 | No change |
| Acceptance set runs | $1 | $1 | No change |
| **Total, a month** | **$102** | **$25** | Each extra 1,000 questions adds up to $8 in model calls, plus search compute. The higher-quality writer adds $19 |
| First load, once | $390 | $14 | Table descriptions 3 + embedding 8 + index load on the Serverless tier 2 + two days on the B1 size 1 |
| **First month, with the load** | **$492** | **$39** | $25.35 + $14.11 |

The search line of version D is an allowance, not a measurement. Microsoft gives no Compute Unit figure for a hybrid query. Its one example is a request of 0.000067 Compute Unit hours. Above about 300 Compute Unit hours a month, one Basic unit at $74 costs less than the Serverless tier.

### 9.3 What version D loses against version C

Each row of section 8.5 applies to version D. These six rows are added:

| Part left out | Version D does this | Risk | Add it back |
|---|---|---|---|
| Dedicated search service | The Serverless tier of the same service, paid by use | The first query after 10 idle minutes is slower. The compute use is not measured, so the bill can differ. At most 4 ranker requests run at a time. The search tier of versions A and B stays untested. A move to a Basic service needs a new service and one rebuild of the index from the passage files | If the compute passes about 300 Compute Unit hours a month. One Basic unit costs $74 a month |
| Prompt Shields and personal-data check | Not run. The content filter of each model deployment stays on | Less protection against a prompt attack. Personal data in a question is saved in the record as typed | Before real users. About $3 a month |
| Plan with its own machine | The Free tier of App Service: a shared machine. The plan moves to the B1 size for the load and on the four acceptance-run days | At most 60 CPU minutes a day and 3 in any 5 minutes. The CPU use of a question is not measured. The app unloads after 20 idle minutes, so the first question after is slower. No service level agreement. Microsoft does not support the Free tier for production | If the CPU limit is reached. A day on B1 costs $0.41. The whole month costs $12 |
| Layout parser | Code reads the text layer of the PDF with an open-source library. A table is found by its ruling lines only | A table with no ruling lines becomes plain text lines, so a number can come from the wrong column. A scanned page gives no text. The columns of a page can mix. The production parser stays untested | Before answers from tables are judged. About $290 for 4,000 reports |
| Chart descriptions | Not made. The caption of a chart stays in the text | A question on what a chart shows finds no evidence and is declined. No number is lost: a chart is never a number source | When testers ask about charts. About $37 |
| Summaries at load | Written and checked on the first summary question for a report, then kept | The first summary of a report takes some seconds longer. Report finding by topic has no summary to search until one is written: it searches titles, key points and passages | When report finding by topic is tested. About $58 |

To get version C back, keep the plan on the B1 size, create a Basic search service, turn on the two checks and run one new load of about $390.

### 9.4 Not verified

- Each item of section 8.6, but for two: the load rate and the fit of the Basic search tier. The load job of version D reads the PDF text on its one vCPU, and its time is not measured.
- The CPU use of a question on the Free tier: not measured. The limit is 60 CPU minutes a day and 3 in any 5 minutes. The pages read do not state what happens at the limit.
- A managed identity on the Free tier: the pages read do not state it. The fallback is the B1 size all month.
- The compute use of the Serverless search tier: not measured. 20 Compute Unit hours a month and 10 at load are allowances.
- The Serverless search tier: the pages read do not state its release status, its regions or access with a managed identity. The price list has its meters for East US 2. The fallback for access is a key in an app setting.
- Plain PDF text on reports other than the sample. On the sample report it held every expected value of the report cases, read with another PDF text tool. The library named here was not run.
- The share of tables with no ruling lines and of scanned pages in the 4,000 reports: not counted.
- The cost of summaries on first use is an upper bound: every summary question meets a new report.
