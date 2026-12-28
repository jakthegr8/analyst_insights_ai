# Suggestion engine

This document describes how Analyst Insights AI suggests questions. It covers follow-up suggestions after an answer, starter questions in an empty conversation, and type-ahead for company names.

Related documents:

- [Product intent](../intent.md): decision D9 and the launch gate.
- [Architecture](architecture.md): components, request flow and data stores.
- [Retrieval](retrieval.md): the filter builder, the paths and the evidence gate.
- [Quality](quality.md): checks before release, test packs and the release gate.
- [Non-functional requirements](nfr.md): speed, availability and cost targets.
- [Governance](governance.md): roles, change classes and the risk register.
- [Maintenance](maintenance.md): operations, monitoring and the routine calendar.
- [Decision record](adr/0001-target-architecture.md): the decisions and the alternatives that lost.

Labels used here:

- **Assumption** marks a value chosen without a source.
- **Starting value** marks a value that tuning will change.

Terms:

- A **passage** is one unit of a document in the search index.
- A **collection** is a group of documents with one access switch.
- The **filter builder** is the one function that builds every search filter for a user.
- The **policy snapshot** is the versioned copy of the restricted list, the entitlement list, the collection switches and the withdrawn documents.
- A **decline** is a reply that says the assistant cannot answer.
- The **reference product** is the existing assistant that this product replaces.

## 1. Goal

The engine helps a person take the next useful step in a piece of research. It must never weaken trust in the assistant.

What the user sees:

- Up to 3 follow-up suggestions after an answer.
- Up to 3 starters in an empty conversation.
- Type-ahead for company names.

Decision D9 sets two limits. Suggestions use the person's role and coverage list. The system does not track individual clicks.

### What a good suggestion is

A good suggestion for an analyst has these properties.

| Property | Meaning |
|---|---|
| Answerable | The assistant can answer it now, for this user, from content this user can open |
| Grounded | It comes from the passages or facts of this turn. No passage or fact, no suggestion |
| New | It does not repeat the question, the answer or an earlier suggestion |
| Useful | It deepens, compares, quantifies or challenges what the answer said |
| Neutral | It asks for what the research says. It does not ask for advice or a projection |
| Relevant | Companies on the person's coverage list come first |

The assistant shows fewer suggestions, or none, when candidates fail. Weak suggestions harm more than none.

Each candidate has one **kind**:

| Kind | Purpose |
|---|---|
| Deepen | More detail on the same topic |
| Compare | The same point for another company or period |
| Quantify | The number behind a statement |
| Challenge | Risks or a counter-view |

## 1a. Narrow first release

The first release is narrower than the design in this document. The scope is in the [product intent](../intent.md), section 4a, and in the [architecture](architecture.md), section 1a. This section gives the changes for suggestions only. Where it is silent, sections 1 to 12 apply.

| Topic | Full design | Narrow first release |
|---|---|---|
| Roles | Every role that uses research | The same: analyst, editorial, compliance officer, sales, marketing, trading and administrator. The role decides which reports a suggestion may use ([architecture](architecture.md), section 8.2a). Every role gets the same templates |
| Where the role comes from | The sign-on token | The account kept by the application |
| Coverage list | The catalogue for analysts; a list the user keeps for other roles | The catalogue for sell-side analysts (question Q105 sets its source). A list the user keeps for buy-side analysts and for every other role, who have no coverage in the catalogue |
| Counts for tuning | Per role, kind and template | Per kind and template. The rule of 20 or more still applies. The counts hold no company names |
| Starters | Filled with events of the last 7 days | The same, if new reports and rating changes keep loading (question Q100). With a fixed corpus there are no report events, so starters use rating changes, the templates and the coverage list |
| Estimates | A suggestion may ask for an estimate | Since 26 December 2026 an estimates list may be loaded. No rule is added: the answerability check reads the type of the fact and not its value. A candidate on an estimate that the list does not hold can be shown, and its question is then searched in the reports |
| Glossary | A suggestion may ask for a definition | The glossary is on since 26 December 2026. No rule is added: like every candidate, one on a definition must name a passage of the call or a type of fact |
| Economics and FICC reports | As every report | A report with no company gets only starters that name no company. A role without `equity` gets no suggestion on a rating or a price target |

**After a question on one report (path I).** Starting values:

- Up to two suggestions stay inside the open report. Their answerability check runs on that report only.
- At most one suggestion widens the question to all reports. Its answerability check runs on the whole index.
- When the report did not hold the answer, the decline offers the same question across all reports. That offer counts as one of the three.

**The call and the ranking.** The first release changes six points of sections 3 and 8. The rules are in [specification 07](specs/07-suggestions.md).

- **A smaller call.** The suggester reads only the passages that the answer cites, with at most 600 characters of each, and returns 3 to 4 candidates. The prompt names each passage by a short name, and the reply uses that name. Measured on the first loaded reports: a call with every passage of the turn took 3 to 4.5 seconds and missed the wait of 3 seconds in more than half of the turns. A smaller prompt alone did not help, because the length of the reply is most of the time: a reply of 4 to 6 candidates with full passage keys took 3.2 seconds (median of 12 calls). A reply of 3 to 4 candidates with short names took 2.1 seconds (median of 16 calls, the slowest 2.4 seconds).
- **Rule-made candidates.** Code also makes candidates with no model call: fixed questions on the company of the turn and on the reports that the answer cites or lists, each made only when the lists hold what it asks for. They fill the places that the model leaves. So an answer has follow-ups also when the suggester is late or not there, and section 8 no longer ends with "shows none" for a turn with a company or a cited report.
- **Every answered turn.** A list of reports and a passage-only answer hold no sentence of a model, and a lookup answer rests on no passage, so the suggester is not called for them: they get the rule-made questions. For a list of reports that is one question for each of the first reports with a title of its own. In a test on the first loaded reports, a suggester with no passage to read made a question up. A stored summary is the passage of its own call. A small-talk reply gets the starter questions of its screen.
- **A score.** Code gives each candidate a score: far from the question, names a passage of the turn, names a company of the person's coverage list. A candidate under the floor is weak and is not shown. The candidates of the model come first, the best first, one per kind while other kinds have a candidate.
- **At least two.** When an answered turn has fewer than 2 suggestions, code fills the places up to 2 with the question on the key points of a report, the newest reports first. A question on one report gets none of these.
- **A switch.** The follow-ups are off until the user turns them on. While they are off, the server makes no suggestion call, and the turn ends without the wait. The user can then ask for the follow-ups of one answer.

**Unchanged.** One separate small-model call, the four filters in order, at most three shown, the restricted list on every turn, no per-user profile, no use of other users' questions, and type-ahead from the public company list.

**Phases.** The suggestion engine is built in phase 2 (weeks 8 to 12) and tuned in the pilot (weeks 13 to 16). The plan is in the [architecture](architecture.md), section 1a.6.

## 2. Inputs

### Allowed

| Input | Used for |
|---|---|
| The question and the answer of this turn | Candidate generation; de-duplication |
| Only the passages retrieved for this user in this turn | Candidate generation; answerability |
| Templates owned by research management | Extra candidates; starters |
| The role, from the sign-on token | Starters; ordering |
| The coverage list | Starters; ordering |
| Events of the last 7 days (Starting value), such as a new report or a rating change | Filling the starter templates |
| Counts per role, kind and template, for groups of 20 or more (Starting value) | Tuning templates and thresholds |
| A public company and ticker list, identical for all users | Type-ahead |

The coverage list comes from the catalogue for analysts. For other roles it comes from a list the user keeps.

### Not allowed

| Input | Why |
|---|---|
| Passages that this user's filters did not return | A suggestion could reveal content the user cannot open |
| Any filter wider than the user's own | The answerability check must see only what the user sees |
| A per-user profile or a history of one person's clicks | Decision D9 |
| Other users' questions | The research for this design names them as a leak path |
| Counts for groups under 20 (Starting value) | A small group can point to one person |
| The restricted list or the watch list in a prompt | No lists or secrets go into prompts. The watch list never enters the assistant |
| Cached suggestions shared between users | The design has no cache. A cached result bypasses per-user filters |
| Document titles or user questions as a type-ahead source | The presence of a name could reveal unpublished or restricted work |

## 3. Pipeline

```mermaid
flowchart TD
  ANS["Answer ends"] --> GEN["One small-model call returns 6 to 8 candidates"]
  TPL["Templates from research management"] --> POOL["Candidate pool"]
  GEN --> POOL
  POOL --> F1{"Filter 1: wording policy"}
  F1 -- fail --> DROP["Drop the candidate"]
  F1 -- pass --> F2{"Filter 2: duplicate at similarity 0.85 or more?"}
  F2 -- yes --> DROP
  F2 -- no --> F3{"Filter 3: answerable under the user's own filters now?"}
  F3 -- no --> DROP
  F3 -- yes --> F4["Filter 4: diversity, at most one per kind"]
  F4 --> ORD["Order: covered companies first"]
  ORD --> T{"Ready within 3 seconds of the answer's end?"}
  T -- no --> NONE["Show none"]
  T -- yes --> SHOW["Show up to 3, or fewer"]
  SHOW --> CLICK["A click becomes the next question and runs the full pipeline"]
```

### Step 1. Candidate generation

- The call starts after the answer ends. It never blocks the answer.
- It is one small-model call. It is separate from the writer call.
- It returns 6 to 8 candidates.
- Its input is the question, the answer and only the passages retrieved for this user in this turn.
- Templates owned by research management add candidates.
- Each candidate has three parts: text, a kind, and its supporting passage identifiers or fact types.

Every path ends with suggestions except a declined question. A small-talk reply (path H) shows the starter questions of its screen, also while the switch is off. The paths are in [retrieval.md](retrieval.md).

### Step 2. Filters

The filters run in this order.

| # | Filter | Rule |
|---|---|---|
| 1 | Wording policy | No advice wording. No restricted names. No questions about people. No projections |
| 2 | De-duplication | Compared with the question, the answer and earlier suggestions. Embedding similarity of 0.85 or more is a duplicate (Starting value) |
| 3 | Answerability | The supporting passages must pass the filter builder now. A fact-based candidate must have its fact. No extra model call |
| 4 | Diversity | At most one per kind |

### Step 3. Answerability under the user's own permissions

This check is the main guard against dead ends and leaks.

- The check uses the same filter builder as search. The filter builder is in [retrieval.md](retrieval.md).
- It runs at display time, so it uses the current policy snapshot.
- A passage fails if its collection is closed for the user's roles, if the entitlement list does not give the user's role its report, if its document is withdrawn or replaced, or if its company is restricted.
- A candidate that depends on a fact must have that fact in the structured data. A rating, a price target or a coverage row also needs a role that may read equity research.
- The check makes no model call.

### Step 4. Diversity and order

- At most one candidate per kind survives.
- Role and coverage list order the candidates. Covered companies come first.

### Step 5. Display

- The assistant shows up to 3 suggestions.
- It shows fewer, or none, when candidates fail.
- Suggestions appear only if they are ready within 3 seconds of the answer's end (Starting value).

### Step 6. Click

- A clicked suggestion becomes the next question in the conversation.
- It runs the full pipeline with every check: policy snapshot, router, shield, restricted list, evidence gate and sentence checks. See [quality.md](quality.md).
- Its supporting passages join the search candidates, so it does not dead-end.

## 4. Role and coverage awareness (D9)

| Item | Source |
|---|---|
| Role | The sign-on token |
| Coverage list, analysts | The catalogue |
| Coverage list, other roles | A list the user keeps |

Both items have two uses:

1. They fill the starter templates with events of the last 7 days (Starting value), such as a new report or a rating change.
2. They order the candidates, covered companies first.

### No individual click tracking

- A clicked suggestion becomes the next question in the conversation record, like any question.
- For learning, the system stores only counts per role, kind and template.
- It stores a count only for groups of 20 or more (Starting value).
- It builds no per-user profile.

The conversation record itself is not click tracking. Decision D6 requires a record of every question and answer.

## 5. Starters

- An empty conversation shows up to 3 starters.
- Starters come from templates. The role and the coverage list fill them.
- The content owner (research management) owns the templates and reviews them monthly.
- A template change is a class 1 change: smoke pack, approved by the content owner.
- The restricted list applies to starters on every turn. It is one of the six enforcement points.
- A new report sets off a starter only for a user whose role may read the report.

## 6. Type-ahead

- Type-ahead completes company names from a public company and ticker list.
- The list is identical for all users.
- The restricted list does not filter it, so it reveals nothing.
- A question about a restricted company is still declined. The restricted list applies to the question itself.

## 7. Safety rules

| Rule | How it is enforced |
|---|---|
| No advice-seeking wording | Filter 1. The answer path adds a second guard: the writer may state no rating, target, estimate or recommendation that a cited source does not state |
| No projections | Filter 1 |
| No questions about people | Filter 1 |
| No restricted names | Filter 1. Enforcement point 6 covers history, stored summaries, suggestions and starters on every turn |
| No leak of content the user cannot open | The generator sees only this user's passages of this turn. Filter 3 checks them again at display time |
| Fast effect of a restricted-list change or a withdrawal | The policy snapshot reloads every 10 seconds (Starting value). A copy older than 60 seconds declines every question |
| No shared results | No cache. Type-ahead uses one public list |
| No profile of a person | Counts only, for groups of 20 or more (Starting value) |
| A click gets no shortcut | A clicked suggestion runs every check, like a typed question |

Leading wording is a question that presupposes its conclusion. The research for this design says to block it with the advice-seeking wording. The architecture's filter 1 does not name it. See open question 1.

## 8. Latency and cost

**Rule: suggestions never delay the answer.**

- The call starts after the answer ends.
- Suggestions appear if they are ready within 3 seconds of the answer's end (Starting value). If they are late, the assistant shows none.
- The speed targets in [nfr.md](nfr.md) are measured on the answer. Suggestions are outside them.

Cost per call:

| Item | Value |
|---|---|
| Model role | The small model, also used for the router and the plan. The priced reference is `gpt-6-luna` |
| Price per 1 million tokens | $0.11 input, $0.011 cached input, $0.55 output |
| Input tokens | 2,700 (Assumption) |
| Output tokens | 250 (Assumption) |
| Cost | (2,700 × 0.11 + 250 × 0.55) ÷ 1M = $0.00043 a call |

This cost is already part of the cost per question of every path except path H.

## 9. Metrics and launch gates

### Before launch

The suggestions test pack has 250 turns. Reviewers label each shown suggestion against five failure types:

1. Misses the intent.
2. Too specific.
3. Asks what was just answered.
4. Duplicate of the question.
5. Duplicate of the answer.

| Gate | Target | Test pack |
|---|---|---|
| Restricted-list leaks | Zero | Restricted pack, 3,000 generated questions on a synthetic list |
| Leaks from closed content | Zero | Paired-users pack, 200 pairs: same question, one user with access and one without, by collection or by role |
| Shown suggestions rated acceptable | At least 80% (Starting value) | Suggestions pack, 250 turns |

The intent's launch gate also counts suggestions: zero answers, citations or suggestions may show content about a restricted company. The full gate is in [quality.md](quality.md).

### In production

| Metric | Target |
|---|---|
| Clicked suggestions that end in a decline | Under 2%. The intent tracks under 5% |
| Share of suggestions clicked | Tracked, as the intent asks. No target |
| Counts per role, kind and template | Stored for groups of 20 or more (Starting value) |

After 4 to 8 weeks of logs, templates and thresholds are tuned from the counts.

## 10. Delivery phases

| Phase | Weeks | Suggestion work | Exit |
|---|---|---|---|
| 0 Foundations | 1 to 3 | Labelling of the test set starts | Blocking questions answered |
| 1 Content | 4 to 8 | The retrieval function and the filter builder, which the answerability check reuses | 99.5% coverage of in-house reports |
| 2 Answers | 9 to 12 | The suggestion engine is built | The gate passes on the test set |
| 3 Pilot | 13 to 20 | About 200 users of mixed roles. Tuning | The gate passes on held-out questions and on the load run |
| 4 Rollout | 21 to 24 | 5,000 users in waves | Old stores read-only |

Not in the first release, by the intent: learning from each person's clicks, and proactive alerts.

## 11. Worked examples

All companies and questions here are invented.

### Example 1. Follow-ups after a report question

An analyst covers Company A. Company B is not on the analyst's coverage list. Company C is on the restricted list.

Question: "What does our latest report say about the margin outlook for Company A?"

The answer cites three passages of one report. The candidate pool holds seven candidates.

| # | Candidate | Kind | Result |
|---|---|---|---|
| 1 | "What reasons does the report give for the margin change at Company A?" | Deepen | Passes |
| 2 | "How does the margin view on Company A compare with the view on Company B?" | Compare | Passes |
| 3 | "What is the current operating margin estimate for Company A?" | Quantify | Passes. The fact exists |
| 4 | "Which risks to the margin view does the report list?" | Challenge | Passes |
| 5 | "Should I buy Company A?" | Deepen | Fails filter 1: advice wording |
| 6 | "Where will the share price of Company A be next year?" | Quantify | Fails filter 1: projection |
| 7 | "What is the margin outlook for Company A in our latest report?" | Deepen | Fails filter 2: duplicate of the question |

A candidate that named Company C would also fail filter 1.

Four candidates pass, one per kind. The assistant shows up to 3. Covered companies come first, so candidate 2 is last and is not shown.

### Example 2. Two users, one question

User 1 has the `drafts` collection on. User 2 has it off. Both ask the same question about Company A.

- For user 1, search returns a draft passage. A candidate can build on it.
- For user 2, the filter builder never returns the draft. The generator does not see it. No candidate can build on it.

The paired-users pack tests this case. The gate is zero leaks.

### Example 3. A report is withdrawn during the turn

The answer cites a report on Company A. Compliance withdraws the report while the answer streams.

- The withdrawal enters the policy snapshot first.
- Filter 3 runs at display time with the new snapshot.
- Every candidate that depends only on that report fails. It is not shown.

### Example 4. Fewer or none

- A glossary answer gives one candidate that passes. The assistant shows one suggestion.
- A small-talk reply is path H. It shows the starter questions of its screen.
- The suggestion call takes more than 3 seconds after the answer's end. The assistant shows none.

### Example 5. Starters

An analyst covers Company A and Company D. In the last 7 days a new report on Company A was published, and the rating on Company D changed.

Starters, filled from templates:

- "Summarise the new report on Company A."
- "What changed in the rating on Company D?"

A sales user sees starters filled from the list that user keeps.

### Example 6. Type-ahead

A user types "Comp". Type-ahead offers Company A, Company B, Company C and Company D. Company C is restricted, and it still appears, because the list is the same for everyone. A question about Company C is then declined with the restricted reason.

## 12. Open questions

| # | Question | Why it is open |
|---|---|---|
| 1 | Does the wording policy also block leading questions? | The research for this design recommends it. The architecture's filter 1 lists advice wording, restricted names, questions about people and projections only |
| 2 | Who owns the templates? | The architecture gives them to research management. The intent's question Q60 defaults to the product team, with review by research |
| 3 | Is the decline target for clicked suggestions under 2% or under 5%? | The architecture sets under 2%. The intent tracks under 5% |
| 4 | How does the system count clicked suggestions that end in a decline? | The turn must be marked as coming from a suggestion. The design stores only counts per role, kind and template |
| 5 | Which identity writes the counts? | The counts table sits in a schema that only the admin application writes. Clicks happen in the application |
| 6 | How are template candidates and starters checked for answerability? | A starter has no passages retrieved in this turn |
| 7 | Does ordering run before or after the diversity filter? | The order decides which candidate of a kind survives, and which of four kinds is not shown |
| 8 | Are shown suggestions part of the write-once record? | The record holds the question and the answer as shown. Suggestions are not named |
| 9 | Does the 80% gate use the observed rate or the one-sided 95% lower bound? | The release gate uses the lower bound for sampled measures. The suggestion gate does not say |
| 10 | Do suggestions show in degraded modes, such as a passage-only reply? | The degraded modes do not name suggestions |
| 11 | What minimum group size does compliance accept for the counts? | 20 is a Starting value |
| 12 | Where does the list that non-analyst users keep live, and who may read it? | The data model names no table for it |
