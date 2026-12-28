# Retrieval and answer design

Status: design, 2026-12-20. Updated 2026-12-22 and 2026-12-23 (section 1a.8). Part of the target architecture for Analyst Insights AI.
The narrow first release builds part of this design: see section 1a.

This document says how the assistant splits documents into passages, indexes them, finds evidence
and writes answers. It covers research content on Azure: published reports on equity, economics and
FICC (fixed income, currencies and commodities), drafts and notes, filings, transcripts and
structured facts.

Related documents: [architecture](architecture.md), [suggestions](suggestions.md),
[quality](quality.md), [non-functional requirements](nfr.md),
[governance](governance.md), [maintenance](maintenance.md),
[decision record](adr/0001-target-architecture.md), [intent](../intent.md).

How to read it:

- **Assumption** marks a value chosen without a source. **Starting value** marks a value that
  tuning will change.
- Prices are list prices in US dollars on 2026-12-20.
- Time budgets are in seconds at the 95th percentile.
- The live path uses generally available (GA) Azure features only. A preview feature is marked
  "preview" and is not on the live path.
- "The reference product" is the existing assistant that this design replaces.

| Term | Meaning |
|---|---|
| Document | One loaded item: a report, draft, note, filing or transcript |
| Passage | One unit of a document in the search index |
| Collection | A group of documents with one access switch |
| Router | The small model call that classifies a question |
| Writer | The model that writes answers |
| Decline | A reply that says the assistant cannot answer |
| RAG | Retrieval-augmented generation: search first, then answer from what was found |

## 1. Design in brief

| Topic | Decision |
|---|---|
| Passages | Follow document structure. 400 to 800 tokens, cap 1,024. Tables stay whole |
| Embedding | `text-embedding-3-large` at 1,024 dimensions |
| Index | Three indexes by risk class on one S1 search service, one schema, plus a standby service |
| Main pattern | Advanced RAG: hybrid search, a ranker and hard filters |
| Numbers | Ratings, price targets and estimates come from typed database lookups. Code inserts and checks every number |
| One-document summary | A stored summary, or the whole document in the prompt |
| Comparisons | A typed plan of at most 4 steps that code validates. Nothing loops |
| Answers | The writer returns claims. Code checks each sentence before the user sees it |
| Streaming | Sentence release. Unchecked model text never reaches the browser |
| Weak evidence | An evidence gate declines. Model knowledge never fills a gap |

Three principles drive these choices. They come from decisions D7 and D11 in the
[intent](../intent.md).

1. **Trust first.** Decline rather than guess.
2. **Code decides, models write.** Code owns access, the restricted list, numbers, links and release.
3. **Search first, then answer.** Model knowledge is not a source.

## 1a. Narrow first release

The first release is narrower than the design in this document. The scope is in the
[intent](../intent.md), section 4a, and in [architecture](architecture.md), section 1a. This
section gives the retrieval changes only. Where it is silent, sections 1 to 9 apply.

### 1a.1 What is built

| Topic | Full design | Narrow first release |
|---|---|---|
| Corpus | 1.2 million in-house passages, then external content | About 5,000 published reports on equity, economics and FICC (section 1a.8), each as a PDF and an HTML page of the same report (section 1a.4): 150,000 passages (assumption of 30 a report). The one sample gave 11 passages on 7 pages. Phase 0 measures a sample |
| Index | Three indexes plus a standby service | One index, `published`, on one service. No standby |
| Sizing | 2.6 GB vector memory and 36 GB disk at launch | 0.18 GB and 2.6 GB: 150,000 × 1.23 KB and × 17.2 KB |
| Searches per question on path A | Three, one per index | One. The ranker cost falls from $0.003 to $0.001 |
| Structured lookups | Ratings, price targets, estimates | Ratings, price targets and the coverage list, with the count by rating and a ranking on the upside (section 1a.7). The values come from the first-page box of each report and, if one is loaded, from a coverage list (section 1a.5). Since 26 December 2026 also an estimates list and a model scores list, each a file that may be missing |
| Shield on passages | External content, drafts and notes | Not used. Only in-house published reports are loaded. Every document is still sanitised at load |
| Embedding, ranker, evidence gate | As sections 3 and 5 | Unchanged |
| Splitting | As section 2 | A short first-level section is one passage, and small sections below one heading are joined (section 2.1, rule 2). Three disclosure parts are indexed (sections 1a.4 and 1a.6). The passage size can still change: the acceptance set fixes what must be retrievable, not a size |
| Writer and sentence checks | As section 6 | The rules of section 1a.7 are added. Check 1 also checks quoted words. The writer gets the question as the router wrote it to stand alone, and not the last 3 turns. A claim carries no `calc`: the upside is the one calculation (section 1a.7, rule 8). On path B the writer gets up to 20 passages for each search of the plan |
| Test | Six test packs | The same. The owner's acceptance set runs first ([quality](quality.md), section 1a.5) |

### 1a.2 Paths

| Path | Narrow first release |
|---|---|
| A Report question | On. One index |
| B Multi-step | On. A plan step may search, or call a path F lookup that is on |
| C1, C2 Report finding | On |
| D, E Summaries | On |
| F Coverage fact | On for current rating, rating history, price target and coverage list, with the count and the screen of section 1a.7. Since 26 December 2026 also the estimate of the estimates list and the model score beside the rating. A question on an estimate that the list does not hold is answered from the reports, on path A |
| G Glossary | On since 26 December 2026 for a term that the glossary holds: the stored definition, with no model. Any other definition question runs path A, then declines. A question on the rating scale is answered from the disclosure passages (section 1a.6) |
| H Small talk and sensitive | On |
| I Question on one report | New. Section 1a.3 |

### 1a.3 Path I: a question on one report

**Pattern.** Whole-document long context (section 4), the pattern of path E. It fits because one
report fits the prompt, and the analyst has already chosen the evidence.

**How the scope is set.** The analyst opens a report from a result list, a citation or a summary
and chooses "ask about this report". The screen sends the report's identifier with the question.
The router does not guess the scope. The analyst can clear it at any time.

**Steps.**

1. Session and policy check. The status check and the restricted check run on the chosen report
   before anything is loaded. A withdrawn or restricted report cannot be asked about.
2. Router and shield, as for every question. The router sends two kinds of question elsewhere:
   small talk and sensitive questions to path H; a request for a summary to path D or E. Code
   answers a question about the rating or the price target here, from the first-page box.
3. Load the report from the passage files as its passages in reading order. So each claim still
   cites passages and page ranges.
4. A report over 20,000 tokens is not loaded whole. The question runs path A with a filter on
   that one report, and the evidence gate applies.
5. Writer, with the claim format of section 6.1.
6. The sentence checks of section 6.3, the ledger append and sentence release.
7. Suggestions (see [suggestions](suggestions.md), section 1a).

**Rules.**

- Every citation points to the chosen report. A claim that cites anything else is dropped.
- A number quoted from the report must appear on the cited page. A rating or a price target is
  shown as the report states it, with the report's date. When the question asks for the current
  values and those of the coverage list differ, a further sentence gives them.
- When the report does not hold the answer, the writer returns no claims. The assistant declines
  and offers the same question across all reports (path A).
- Model knowledge never fills a gap (D11).
- Below the size cap, path I does not use search. It still answers when the search service is down.

**Budget.** Every step time is an assumption, as in section 5.4.

| Budget | Arithmetic | Seconds |
|---|---|---|
| Source line | Session and policy check 0.05 + router, shield and personal-data check in parallel 0.60 + load 0.25 | 0.9 |
| First checked sentence | 0.9 + writer first token 0.60 = 1.5. First sentence 0.50, so 2.0. Checks and ledger append 0.35 | 2.35 |
| Full answer | 1.5 + 300 ÷ 60 = 6.5. Last checks 0.35 | 6.85 |

The targets are those of path A: first words within 2 seconds, full answer within 10 seconds.

**Cost per question.** A report is 9,000 tokens (assumption, section 3 of the architecture).

| Call | Lower-cost | Higher-quality | Arithmetic |
|---|---|---|---|
| Writer | $0.0124 | $0.0250 | Input 9,000 + 700 = 9,700; cached 1,500; output 300. (9,700 × 1.10 + 1,500 × 0.055 + 300 × 5.50) ÷ 1M. Higher-quality: (9,700 × 2.20 + 1,500 × 0.22 + 300 × 11.00) ÷ 1M |
| Router, shield, support check on 6 claims, suggestions | $0.0015 | $0.0015 | 0.00025 + 0.000375 + 0.00042 + 0.00043 |
| **Path I** | **$0.0139** | **$0.0264** | |

A second question on the same report sends the same report text again. Prompt caching may lower
that cost. The saving is not counted. Phase 0 measures it.

**Not decided.** The share of questions that will use path I is unknown, like every share in
section 5.2. Pilot logs give it.

### 1a.4 The sample report: what the input looks like

One sample report was read in four forms: the PDF, the HTML page of the same report, the page
layout extraction of the PDF, and the passage output of the reference product's pipeline. It is a
short conference note. Sections 2 and 3 can still change:
the passage size and the embedding are not fixed by this section. It states only what must be
retrievable.

| Part of the report | What it holds | What the loader does |
|---|---|---|
| First page, top | Date, report type, company name, title | Catalogue fields |
| First page, author block | Every author with a role. Part of the block is a table, part is plain text | All authors go to the catalogue with their roles. Phone numbers and e-mail addresses are not indexed |
| First page, body | Key takeaways as paragraphs, each with a bold lead-in | Passages by section. The lead-in is the section name |
| First page, box | The rating as one word with no label. A line with ticker, exchange and sector. A small table with the price and its date, and the price target and its horizon. A currency note | Typed fields (section 1a.5) |
| Second page | How the price target is calculated. Key risks as a numbered list inside one paragraph | Passages by section. A numbered list stays in one passage |
| Disclosure pages | Analyst certification and conflicts. The rating scale: each stock rating and sector rating with its code and meaning. Disclosure footnotes that name the company. A ratings distribution table with an "as of" date | Indexed with their own kind (section 1a.6) |
| Legal pages | Legal text that does not name the company. It is assumed to be the same in every report | Stored with the document. Not embedded |

**Passages in the sample.** The sizes are from the one sample. Sections 2 and 3 can change them.

| Part | Words | Passages | Embedded |
|---|---|---|---|
| Header block: date, report type, authors, company, title | 33 | 0 | No. Catalogue fields, carried on every passage of the report |
| Intro and four takeaway sections | 422 | 5 | Yes, one passage for each section |
| First-page box and currency note | 49 | 1 | Yes, and typed fields (section 1a.5) |
| Price target calculation; key risks | 115 | 2 | Yes |
| Rating scale; disclosure footnotes; ratings distribution | 371 | 3 | Yes, with the kind `disclosure` (section 1a.6) |
| Certification, conflicts, chart note, access note | 544 | 0 | No. Stored. They do not name the company |
| Legal pages | 1,671 | 0 | No. Stored |

So 11 passages hold 957 of 3,205 words: 30% of the text is embedded. No section is longer than
about 190 words, so a section is never cut. A passage for each page, as in the reference product,
puts four topics and the box into one passage.

**The HTML page.** The same report is also given as an HTML page: the report as the research site
shows it on a screen. In the sample it holds less than the PDF. It is not a metadata record.

| Content | PDF | HTML page |
|---|---|---|
| Title, company name, date, report type, authors | Yes | No |
| Ticker, exchange, sector, currency note | Yes | No |
| Analysis text | Yes | Yes, with the same words |
| Section headings | Bold lead-ins inside paragraphs | Separate elements |
| Rating | One word with no label | The word with a label |
| Price with its date, price target with its horizon | Yes | Yes |
| Disclosure and legal pages | Yes | No |
| Page numbers | Yes | No |
| Publication time | No | No |
| Report number | In the file name only | In the page address only |

- **The PDF is the indexed source.** A citation needs a page number, and only the PDF has the
  disclosure pages. The text of the HTML page is not indexed a second time.
- **The HTML page is a second reading of the box.** Section 1a.5 uses it.
- **A report with no PDF** is loaded from its HTML page on the digital parse path, as the full
  design says.

Four findings change the design.

1. **The disclosure pages hold answers.** In the sample, about two pages are analysis and about
   five are disclosure and legal text. The reference product's passage output holds the two
   analysis pages only, one passage for each page. Rule 8 of section 2.1 also kept disclosure
   text out of search. So neither could answer a question on the rating scale, on a disclosure
   footnote or on the ratings distribution.
2. **The rating has no label.** On the first page it is a single word. A model that reads the
   passage must guess that the word is the rating. Code reads it instead.
3. **Neither file holds the publishing metadata.** In the sample, the PDF has every author, and
   the date with no time. The HTML page has neither. The passage output of the reference product
   carries the publication time to the second and the report number, and names the lead analyst
   only. The time and the number are in neither file, so a third source exists. The loader needs
   it (question Q104 in the [intent](../intent.md)).
4. **The HTML page labels the rating.** It is the more certain reading of the first-page box.

### 1a.5 First-page box: typed fields from the PDF

At load, code reads the first-page box of every equity report into typed fields: rating, price
target, currency, horizon, price, price date, ticker, exchange and sector.

- **How the values are found.** The rating scale has a fixed vocabulary (section 1a.6). Code finds
  the one word of that vocabulary in the box. The parser's table output gives the price and the
  price target. No model reads these values.
- **Where they go.** One dated row for each report in `facts`. The rows of one company in time
  order are its rating and price target history. The newest row is the current view, unless a
  coverage list is loaded as well (question Q101).
- **HTML page.** Where a report has an HTML page, code reads the rating, the price and the price
  target from it as well: the rating has a label there. The two readings are compared. A
  difference opens a review item.
- **Check.** A report whose box cannot be read is still loaded, and a review item opens. With a
  coverage list loaded, the newest box is compared with the list, as section 2.3 says.
- **Company key.** The key is ticker plus exchange. One ticker can belong to two companies on
  different exchanges.
- **Common names.** A name that analysts use and the report does not print is in no PDF. The
  company dictionary must hold it. The content owner seeds the dictionary.

### 1a.6 Disclosure pages

- The disclosure pages are split by their own headings. A table stays whole. Three parts are
  indexed, each with the kind `disclosure`: the rating scale, the disclosure footnotes and the
  ratings distribution. The certification and the conflicts text are stored and not embedded.
- The default search filter still excludes this kind. So disclosure text never crowds out
  analysis.
- The router has two more question types: `disclosure` (a relationship or a holding that the
  report discloses) and `rating_scale` (what a rating means; the ratings distribution). For these
  types the search runs on the kind `disclosure` only. A question on one report (path I) always
  includes these passages.
- A rating scale question that names no report cites the newest report that holds the scale.
- The ratings distribution table has two groups of columns with the same headers. The table
  description names each group. An answer never gives the second group as the distribution.
- The rating scale is also loaded once into the reference data: code, name, meaning, and whether
  the rating has a price target. Code uses it for the vocabulary of section 1a.5, and to keep
  "not rated" and "restricted" apart.
- The legal pages are stored with the document and are not embedded.

Planning effect, from the one sample (assumption): about 4 more passages a report, so about
20,000 passages on top of the 150,000. 170,000 × 1.23 KB = 0.21 GB of vector memory, well inside
the service. The 150,000 figure stays until the parser test of phase 0 measures a sample.

### 1a.7 Rules added for the acceptance set

The acceptance set is described in [quality](quality.md), section 1a.5. Its cases need these
rules.

| # | Rule | Detail |
|---|---|---|
| 1 | Stated then, or current now | A question that names a report or a past date gets the values that the report states, with the report date (path A or I). A question on the current view gets path F. A question that needs both is a multi-step question (path B) |
| 2 | A wrong premise is corrected | A question such as "we are at this rating, right?" is checked against path F. If the premise is wrong, the answer says no, gives the current value with its date, and says when the other value applied |
| 3 | A gap is stated | If the history between two dates is not loaded, the answer says that the dates of the changes are unknown. It never infers a change date |
| 4 | A question scoped to a report is answered from that report | If the report does not hold the answer, the reply is "not in the report" |
| 5 | Whose view | Each sentence names whose view it gives: management's or the firm's. A management comment is never given as the firm's forecast. The support check reads the speaker in the passage. When the writer calls the view of a report that of a third party, code corrects it: the passages say who speaks |
| 6 | Exact quotes | Quotation marks are used only for words that are in a cited passage, character for character. Code checks it and drops a sentence that fails (check 1 of section 6.3) |
| 7 | Sources that disagree | If two cited passages disagree, the answer gives both with their pages and says that they disagree |
| 8 | Upside | Upside to the price target is a calculation: target ÷ price − 1. Code runs it. The answer shows the price and its date, and labels the result as a calculation. Question Q102 sets where the price comes from |
| 9 | Counts and screens on a coverage list | Path F gets two more typed lookups: the count by rating, and a ranking on the upside, each on an analyst's list or on the whole coverage list. The words of the question say which rows the ranking gives: the first one, the top ten, the lowest, or every price above its target. A restricted company is never counted as rated and never appears in a screen |
| 10 | "My names" | The account is linked to an analyst. Question Q105 sets where the analyst's list comes from |
| 11 | Currency of a bare amount | An amount with a bare "$" takes the currency of the report's currency note. Every passage carries the report currency as a field. The note is on the first page of the PDF. The HTML page does not have it |
| 12 | Relative dates | A word such as "today" in a passage is read against the report date. Every passage carries the report date as a field |

### 1a.8 Economics and FICC reports, and the research area

The product owner added these reports on 23 December 2026. They use the same loader, index, answer
paths and sentence checks as an equity report. Only this differs:

| Topic | Equity report | Economics or FICC report |
|---|---|---|
| Research area | `equity` | `economics` or `ficc` |
| First-page box | Read into typed fields (section 1a.5) | None is read. No row in `facts`, and no review item for a missing box |
| Company | The company of the report | None, or the issuer that the publishing metadata names. Ticker and sector may be empty |
| Rating, price target, upside, coverage | Path F | None. A forecast, a yield or price level and a trade recommendation are given as the report states them, with the report date and a citation |
| Paths | All | A, B, C1, C2, D, E and I. The router uses path F only for companies |
| Report finding | By company, analyst, date, type and research area | By analyst, date, type and research area |

- **Source of the area.** The publishing metadata gives it (question Q104). With no metadata, a report
  whose first-page box gives a ticker is `equity`. Any other report has no area: it is loaded, a
  review item opens, and no role can read it until the area is added. Neither code nor a model
  guesses the area from the words of the report.
- **Use.** The area is a field on every passage and on the catalogue row. The filter builder uses it
  for the access by role ([architecture](architecture.md), section 8.2a), and report search offers it
  as a filter.
- **Units.** The number check reads basis points as `25bp`, `25 bps`, "25 basis points" and
  "25 basis-point". A range such as `3.50 - 3.75%` is two numbers with the unit of the second. A
  table cell takes its unit from the column header, else from the row label, else from the title
  of the table ([specification 6](specs/06-answering.md)). Since 26 December 2026 the check also
  reads metres, tonnes, ounces, pounds, days and quarters in each written form: `40.5m` equals
  "40.5 meters", `Q1/27` equals "Q1 2027", and `10Y` equals "10-year". It takes the unit and the
  scale from more labels: `P/E (x)`, `000's`, `$ in millions`, `$M unless noted`. It never rounds.
- **Wide tables.** The writer and the support check read each value with the header of its column,
  `10Y: 2.45`, so that no model counts columns ([specification 6](specs/06-answering.md)). When the
  support check turns down a sentence on such a table, it reads the table once more as printed.
- **Restricted list.** A passage that names a restricted company is kept out, as in every report.

**What four sample reports showed.** Four public reports of other publishers were read on 23
December 2026: a weekly economics note, an economics report that holds forecast tables only, a
monthly fixed-income note and a monthly currency note. They have 6, 2, 6 and 5 pages. They are not
reports of the firm. For this table a person read each page, and code read the text layer of each
PDF. The parser has read them since. The reports stay outside this repository, with the test cases made from
them ([quality.md](quality.md), section 1a.5).

| What was seen | What it means for the design |
|---|---|
| No report has a first-page box, a ticker, a rating or a price target | As designed. No box is read |
| The research area cannot be told from the report. An economics department publishes the currency note, and the fixed-income note has the label of an economics team | As designed. The publishing metadata gives the area, and no code guesses it |
| Authors are on the first page in two reports, at the start of each section in one, and absent in one. The date is a full date in two reports, a month in one and a label of two months in one | Authors and the publication date come from the publishing metadata (question Q104). A report of a department needs a lead analyst there |
| A phone number stands beside each section author, and the last page of one report is a contact list | The rule that phone numbers and e-mail addresses are not indexed (section 1a.4) applies to every page, not only to the first |
| Forecast tables are the main content: 6 to 15 columns of numbers, 2 or 3 header rows (year, quarter, a mark for a forecast) and annual columns at the end | Every header row and the title stay with each piece of a table (section 2.1, rule 4) |
| Grey shading alone marks which quarters are forecasts | The text of a table does not say it. An answer gives the value with its period and does not call it actual or forecast, unless the report says so in words |
| The unit of a row is in its label or in the title of the table, not in the column header. Policy rates and yields have no unit sign in a cell | The number check reads the unit of the row label. A value with no unit is given with no unit |
| In the text layer, the row labels of a table are one line and the values follow apart from them. The annual values of one table are one row out of step with the labels. The rows of two tables that stand side by side alternate | The text layer cannot be used for tables. The layout extraction must give each table as cells, and two tables as two passages. Phase 0 tests this first |
| The same row label stands in two tables of one report, one for each country. The number check proves that a value is in the passage. Since 26 December 2026 it also proves the column and the row, when the sentence names a term or a period that the table has. It does not prove the right table | New acceptance cases ask for one cell and fail on the value of the same cell in the other table ([quality.md](quality.md), section 1a.5). The same limit holds for a table of an equity report |
| The pages have two columns. The text layer puts the end of a paragraph first on one page, an author line inside a sentence, and the bullet signs apart from their text. A line break loses a hyphen ("basispoint") | The layout extraction must give the reading order and the words. The exact-text copy of a passage keeps the words of the layout extraction |
| Number forms: `25 bps`, `25bps`, "75 basis-point", `3.50 - 3.75%`, `1.35–1.41`, `US$265B`, `y/y`, `000s`, a hyphen for a missing value, `3.8` beside `3.80` | The number check reads them ([specification 6](specs/06-answering.md)). K, M and B on an amount are a scale. `000s` in a header or a title is the scale of its cells. A hyphen alone is a cell with no number. `3.8` equals `3.80` |
| A changed forecast is stated in a sentence ("now … up from … previously") and in the table | The sentence answers a "what changed" question. No fact row is written |
| About half of each page is charts. Axis labels and legends are loose numbers in the text layer | A chart is never a number source (section 2.3). These reports hold more charts than the equity sample, so the chart count of the load can be low ([architecture](architecture.md), section 1a.5) |
| Names of data vendors, indices and exchanges stand in a source line under each chart. Some hold the name of a listed company. Short market words, such as the name of a commodity grade, are also tickers | A strong match of the matching rule on such a word tags a company that the report is not about. If that company is restricted, the passage is hidden. Phase 0 counts these matches on reports of the firm ([../intent.md](../intent.md), risk R20) |
| One report has a full disclosure page. It says that the report is not a research report under some rules. Two reports have a short disclaimer, and one has a footer only. None has a rating scale or a ratings distribution | The disclosure parts of section 1a.6 are indexed when a report has them. An economics or FICC report often has none |
| 2 to 6 pages a report | The 12 pages a report of the plan are high for these reports. The passage count of [architecture](architecture.md), section 1a.5, is an upper value for them |

**What the parser gave.** The four reports are loaded on Azure since December 2026. The parser
gives each forecast table as cells, up to 16 columns wide, and two tables of one report as two
tables. A value is answered with the header of its column
([specification 6](specs/06-answering.md)).

**Still not tested.** No economics or FICC report of the firm was read. No person has compared
every cell, or the reading order of the pages with two columns, with the printed page. Phase 0
does both, on the four reports and on a sample of the firm's own.

The rules in full: [specification 14](specs/14-economics-and-ficc.md).

## 2. Passage splitting

### 2.1 Rules

1. **Split by structure.** A passage follows the document: section first, then paragraph groups.
2. **Size.** A prose passage has 400 to 800 tokens. The cap is 1,024 tokens. A first-level
   section under 400 tokens is one passage, and is not merged with another first-level section
   (section 1a.4). Small sections below one first-level heading are joined up to that size, each
   part under its heading: on the first 275 real reports the median prose passage had 140 tokens
   without the join. Only sections with the same view are joined: the words of the management
   stay apart from those of the firm.
3. **Overlap.** 12% only where a section is cut. The research gives 10 to 15%, and overlap helps
   only at a cut. Elsewhere there is no overlap.
4. **Tables stay whole.** A table is one passage. A table over the cap is split into pieces of up
   to 1,024 tokens, and each piece repeats the title of the table and every header row. Two tables
   that stand side by side on a page are two passages (section 1a.8).
5. **Header.** Code adds a short header to every passage: company, ticker, title, date, type,
   section path and page. No model writes the header. The report currency is a field on every
   passage (section 1a.7, rule 11).
6. **Company split.** Companies come from publishing metadata first, then from the company
   dictionary. A multi-company document is split by company first. Where no publishing metadata
   arrives (question Q104), the ticker line of the first page gives the company.
7. **Trace.** Every passage carries its document identifier, version and load job identifier. An
   index entry traces back to its source file.
8. **Disclosure text.** It is one unit per document. A filter excludes it from search. The narrow
   first release changes this rule: see section 1a.6.
9. **Scan before search.** External content, drafts and notes pass a Prompt Shields document check
   at load. A hit quarantines the passage. Nothing is searchable before tagging and scanning.

The sizes follow the research evidence. The 12% overlap, the 150-token chart limit and the
500-token summary limit are starting values.

Planning sizes (assumptions): a report has 12 pages and 2.5 passages a page, so 30 passages. An
embedded passage has 450 tokens, or 1,800 characters. A passage sent to the writer has 600 tokens.

### 2.2 Passage units and sizes

| Content type | Passage unit | Target (tokens) | Cap (tokens) | Overlap | Notes |
|---|---|---|---|---|---|
| Report prose, PDF or web page | Section, then paragraph groups | 400 to 800 | 1,024 | 12% where a section is cut | |
| Table | One table | Whole table | 1,024 per piece | None; header row repeated | Search text: model-written description, caption, headers, unit, period, currency. Answer text: the raw table |
| Chart | One chart | Description up to 150 | 150 | None | Vision-model description plus caption. Never a number source |
| Analyst-written key points and summary | One unit each | As written | 1,024 | None | Used first for report finding |
| Generated document summary | One per document | Up to 500 | 500 | None | Only where no analyst summary exists |
| Disclosure text | One unit per document | As written | 1,024 per piece | None | A filter excludes it from search. Narrow first release: three parts are indexed with the kind `disclosure` (section 1a.6) |
| Draft or analyst note | As report prose; a note under 800 tokens is one passage | 400 to 800 | 1,024 | 12% where cut | Marked `draft`. Never a number source |
| Filing | Item heading, then paragraph groups | 400 to 800 | 1,024 | 12% where cut | No generated summary |
| Transcript | Speaker turns; a question stays with its answer | 400 to 800 | 1,024 | None | Fields: speaker, role, part |
| News and third-party research (later) | As report prose | 400 to 800 | 1,024 | 12% where cut | Only after the licence check |

### 2.3 Tables and charts

- **Two texts per table.** The index holds a search text and an answer text. The search text is a
  model-written description with the caption, headers, row labels, unit, period and currency. The answer text
  is the raw table with its title. The writer sees only the answer text.
- **Why both.** In one study, number match was 22.2% when a summary replaced the table. It was
  39.5% when the summary was used for search and the original context for the answer.
- **Charts.** A vision model writes a description of up to 150 tokens. The caption is added. A
  chart is never a number source. An evidence search finds a chart only when the question names a
  chart, a figure or an exhibit ([specs/05-index.md](specs/05-index.md)): in the turn records of
  the first 275 reports, charts took 18% of the places that the ranker reads and gave the best
  hit of 1 search in 300.
- **First-page box.** At load, the rating and price target on the first page are compared with the
  structured data. A mismatch opens a review item. In the narrow first release the box is also a
  source of typed fields (section 1a.5).

### 2.4 Summaries and key points

- Analysts already write key points and summaries for many reports. Each is one unit, kept as
  written. Report finding by topic searches these units first.
- Where no analyst summary exists, the loader writes one document summary of up to 500 tokens.
  It must pass the number check and the support check (section 6.3), or it is not stored.
- A filing gets no generated summary.
- There are no section summaries.

### 2.5 Parent-child and other methods not used

The design has one passage level. A passage is not a small child of a larger parent.

| Method | Decision | Reason |
|---|---|---|
| Parent-child: passages of 200 to 400 tokens with parent expansion | Not used | In one study on long filings a parent-child retriever scored 0.13 page recall at top 5, against 0.34 for plain vector search. Parent expansion is not a safe default |
| Fixed-size splitting | Not used | It cuts tables and sections |
| Semantic splitting | Not used | In one study fixed-size splitting matched or beat it in 10 of 20 comparisons |
| Proposition splitting | Not used | It made an index 6.3 times larger in one study |
| Section summaries | Not used | No measured gain yet |
| Model-written context line per passage | Test first | It scored 0.717 against 0.695 in one study. It is added only for a gain of 2 points of page-level recall on our sample |

What the design keeps in place of a parent link:

- The header of each passage holds the section path and the page.
- The index returns the page range of each passage. Code builds links from the pages.
- Analyst key points, analyst summaries and one document summary sit beside the passages as
  separate units.

Parent expansion can return later. The keep-or-drop rule in [quality](quality.md) applies: an
optional part stays only if it gains 2 points or more on a headline metric, with no loss on
numbers or declines.

### 2.6 Versions, withdrawals and older reports

Publishers replace files after publication and withdraw reports. The design treats these cases
apart.

| Case | What happens |
|---|---|
| Same file loaded again | An unchanged file hash ends the load job. Narrow first release: a new version of the loader or a changed company list loads the report again, from the stored result of the parser ([specification 4](specs/04-loading.md)) |
| Same report, new file bytes, same text | The text hash is equal. Only the file hash in the catalogue changes. Nothing is embedded again |
| Same content under another report identifier | It is not loaded. The catalogue names the report it copies, and a review item is opened |
| A load that stopped part way is run again | The same passage keys are written again. A version is live only after the passage count check |
| A new version replaces a document | The new version is loaded through the full pipeline. The passages of the replaced version are deleted from the index |
| A document is withdrawn | The withdrawal enters the policy snapshot first, so answers stop citing it within 60 seconds. The index delete follows |
| An older report, still valid, on the same company | It stays in the index. Filters and labels handle recency (section 5.5) |

Rules:

- The catalogue keeps one row per document version with its status: live, replaced or withdrawn.
- The passage key is document, version and sequence.
- Replaced and withdrawn versions are not in the index. Deleted passages cannot leak. The
  alternative, to keep old versions and filter them out, was rejected for that reason.
- Source files are kept as received, with versioning and soft delete. One passage file per
  document version holds the passages with their vectors.
- Before release, code checks that every cited document version is still live. If not, the
  sentence is dropped.
- No rule says "the newest report of the same type wins". That is a business rule nobody
  confirmed. Each answer notes when a newer report on the same company exists.
- A question may name a report by its place: the newest, the previous or the initiation report on
  one company. Code finds it in the catalogue by the publication time, and the answer uses that
  report only. No search can do this, because it ranks by the words.
- The acceptance set confirms one rule of this kind, for ratings and price targets only. The
  newest value is the current view, and the answer says what it replaced (section 1a.7, rules 1
  to 3). For report prose the rule above stands.

## 3. Embedding and index design

### 3.1 Embedding

| Item | Decision |
|---|---|
| Model | `text-embedding-3-large`, GA |
| Dimensions | 1,024, set with the `dimensions` parameter |
| Embedded text | The header plus the search text |
| Passages | The worker embeds them at load |
| Questions | The application embeds each question |
| Price | $0.143 per 1 million tokens in the data zone |

- **Why the application embeds the question.** If the search service embedded the question and
  that call failed, the whole hybrid query would fail. Here a failure falls back to keyword search
  plus the ranker.
- **Challenger.** Phase 0 tests 3,072 dimensions with binary quantization on a 100,000-passage
  sample. The design switches only for a gain of 2 points or more in page-level recall at 50.
- **Other models.** Other embedding models are not tested at launch. Their availability in the
  data zone is unverified.
- **Retirement.** The model retires on 2028-02-09. An embedding retirement forces a re-embed and a
  rebuild. At 5 million passages the re-embed costs 5 million × 450 tokens × $0.143 per 1 million
  = $322.

### 3.2 Index layout

One Foundry IQ (Azure AI Search) service on tier S1 holds three indexes, one per risk class. The
interface version is `2026-10-01`.

| Index | Collections | Content |
|---|---|---|
| `published` | `published` | In-house published reports |
| `internal` | `drafts`, `notes` | Draft reports and analyst notes |
| `external` | `external_public`, `external_licensed` | Filings and other public company documents; transcripts, news and third-party research under licence |

- The three indexes share one schema.
- Each index has one alias and one index-scoped reader role.
- A standby service in a second region of the same data zone holds the same indexes. The worker
  pushes to both services.
- Ratings, price targets and estimates are not in an index. They are in the database.
- The alternative was one index with six collections. Three indexes win for three reasons. A
  filter bug cannot cross risk classes. Removing a reader role is a hard stop. Each class gets its
  own 50 reranked passages. The cost is $0.001 per extra query.

### 3.3 Index schema

| Field | Use |
|---|---|
| `passage_id` | Key: document, version, sequence |
| `document_id`, `version`, `load_job_id` | Filter; trace |
| `collection` | Filter; drives the access switch |
| `content_type` | prose, table, chart, key_points, doc_summary, disclosure, transcript |
| `research_area` | Filter; drives the access by role. Equity, economics or FICC. Empty means that no role may read the passage |
| `company_keys`, `sector`, `region`, `doc_kind`, `language`, `author_ids` | Filter. `doc_kind` also drives the access by role |
| `tickers` | Exact match, lower case |
| `published_at`, `as_of` | Date; filter and sort |
| `title`, `text` | Keyword search with the English language analyzer |
| `text_exact` | Second copy for exact terms: the standard analyser, which gives lower-case tokens with no stemming and ends a token at punctuation, so a ticker in brackets is found |
| `answer_text`, `page_from`, `page_to` | Returned only. The writer sees `answer_text`. Code builds links from the pages |
| `draft`, `number_source` | Flags |
| `vector` | 1,024 dimensions; Hierarchical Navigable Small World (HNSW) search; scalar quantization; rescoring from kept originals; `stored` true |

Schema rules:

- **Two text fields from day one.** A token over 300 characters fails indexing. An analyzer cannot
  change on an existing field. So `text` and `text_exact` both exist from the first load.
- **`stored` stays true.** Setting it to false cannot be undone. A partial update would then drop
  the vector.
- **Compression.** Scalar quantization stores each dimension in 1 byte. The original vectors are
  kept for rescoring.
- **Synonym map.** One map holds tickers, company aliases and research abbreviations. It changes
  without a rebuild.
- **Access.** The service has a private endpoint, no keys and managed identities.
- **Encryption keys.** Customer-managed keys must be chosen before the first index exists. The
  choice cannot be undone (open question NQ7, section 8).

### 3.4 Sizing at each volume level

Per passage:

- **Vector memory.** 1,024 dimensions × 1 byte = 1,024 bytes, × 1.2 for the search graph =
  1.23 KB. The platform gives 1% to 20% for the graph. The design uses 20%.
- **Disk.** The service can keep three copies of a vector. 4,096 + 4,096 + 1,024 bytes, plus 8 KB
  of text and other fields (assumption) = 17.2 KB.

One S1 partition has a 35 GB vector quota and 160 GB of storage.

| Passages | Scope | Vector memory | Disk | One S1 partition? |
|---|---|---|---|---|
| 1.2 million | In-house reports | 1.5 GB | 21 GB | Yes |
| 2.1 million | Launch scope | 2.6 GB | 36 GB | Yes |
| 5 million | With third-party research | 6.1 GB | 86 GB | Yes. A side-by-side rebuild needs 2 × 86 = 172 GB, so one more partition for the rebuild window |
| 12 million | Upper planning figure | 14.7 GB | 206 GB | No. Two partitions |

- **Launch scope.** 1.2 million in-house passages. Filings: 270 companies × 3 years × 400 pages ×
  2.5 passages = 810,000. Transcripts: 270 × 12 × 25 = 81,000. Total 2.1 million. Pages per year
  and passages per transcript are assumptions.
- **Limit of one partition.** One partition is full at 160 ÷ 17.2 = 9.3 million passages.
- **Trigger for a second partition.** 70% of storage (starting value): 112 GB, or 6.5 million
  passages.
- **Replicas.** Primary service: 3 replicas × 1 partition, which the read-write service level
  needs. Standby service: 2 replicas × 1 partition.
- **Cost.** One unit costs $0.336 × 730 = $245 a month. Primary 3 units = $736. Standby 2 units =
  $491. Total $1,227 a month. At 12 million passages each service needs a second partition: 5 more
  units × $245 = $1,226 a month.
- **Not verified.** Real disk use per passage is unverified. Phase 0 measures it on the
  100,000-passage sample.

### 3.5 Ranker capacity and throughput

- S1 allows 3 concurrent ranker requests per search unit, so 9 on the primary service.
- One request takes about 0.158 seconds for 50 passages.
- Capacity is 9 ÷ 0.158 = 57 requests a second.
- Demand at burst is 1.41 ranked requests a question × 10 questions = 14.1 a second.
- Ranked requests per question: 0.24 × 3 + 0.03 × 8 + 0.135 × 3 + 0.015 × 3 = 1.41. The 8 requests
  of a multi-step question are an assumption.
- The service publishes no queries-per-second figure. The pilot load test must confirm 10
  questions a second.

### 3.6 Rebuild method

- **Source.** The passage files with vectors. A schema change needs no new parse and no new
  embedding.
- **Method.**
  1. Build a new index beside the old one.
  2. Verify the passage counts and run the retrieval test pack.
  3. Switch the alias.
  4. Keep the old index until the next weekly gate run passes.
  5. The standby service follows.
- **Space.** A side-by-side rebuild needs twice the disk for a short time. At 5 million passages
  that is 172 GB, so the rebuild window needs one more partition.
- **Drill.** The team runs an index rebuild drill each quarter.

| Needs a rebuild | No rebuild |
|---|---|
| An analyzer change | Synonym map |
| A new field type | Filters |
| Vector settings | Thresholds |
| A new embedding model | Collection switches |

## 4. Retrieval patterns compared

No public study uses sell-side research reports. The figures below come from public finance
benchmarks and general studies. The project's own test set is the only direct evidence (see
[quality](quality.md)).

### 4.1 Comparison table

| Pattern | What it is | Where it fits | Where it fails on financial documents | Decision |
|---|---|---|---|---|
| Naive RAG | Fixed-size pieces, vector search only, one model call | Simple fact lookups in a small, clean corpus | A shared index of many similar reports. Tickers and exact terms. Tables and numbers. No filters and no decline rule | **Reject** |
| Advanced RAG (hybrid plus rerank) | Structure-aware passages, keyword plus vector search, a ranker, hard filters | Text facts inside reports. Finding reports by topic | Multi-step comparisons. Corpus-wide themes. Complete lists | **Use**: main path for text questions (paths A and C2, and the search steps of path B) |
| Microsoft-managed "Copilot" RAG | A managed product that indexes content and answers in its own interface | Teams that accept the product's own splitting, filters and record format | The firm cannot control splitting, filters, release checks, restricted-list points or the record format | **Reject** |
| Agentic RAG, including Azure agentic retrieval | A model plans sub-queries and calls tools in a loop | Cross-report comparison. Questions that mix text and structured data | Delay and cost. Hard to test. Can loop. On Azure the stored filter is preview, so a request without a filter returns unfiltered results | **Defer**: not on the live path. Path B uses a typed plan instead |
| Graph RAG | A graph of entities and themes over the whole corpus | Corpus-wide theme questions | Direct factual answers. Index cost. Updates when reports change | **Defer** |
| Whole-document long context | The whole document in the prompt, no search | A summary of one document. Questions that need the whole report | A corpus larger than the prompt. Cost per question. Accuracy drops as the input grows | **Use for path E**: custom summaries of one document, capped at 40,000 tokens |
| Structured fact lookups | Fixed, parameterised queries. Code validates the parameters | Ratings, price targets, estimates, number trends, report listings | Questions outside the fixed set | **Use for paths C1 and F**, and for number trends in path B |
| Text-to-SQL | A model writes the database query | Ad hoc questions over a small, well-described schema | Large schemas. Silent wrong joins. No one reviews each query. Access rules move into the model | **Reject** |
| Fine-tuning | Training a model to hold report facts | Model behaviour, not knowledge | It cannot cite a page. It cannot forget a withdrawn view. Reports change daily | **Reject** |

### 4.2 The patterns in prose

#### Naive RAG

- **What it is.** Documents are cut into fixed-size pieces. One vector search finds the nearest
  pieces. One model call writes the answer.
- **Where it fits.** Simple fact lookups in a small, clean corpus.
- **Where it fails.** It fails on a shared index of many similar reports. It misses tickers and
  exact terms. It has no filters and no decline rule. On a public finance
  benchmark it scored 19% on a shared index in 2023 and 65.3% in a 2026 re-run.
- **Decision: reject.** It cannot meet the trust targets, and it has no place to enforce access or
  the restricted list.

#### Advanced RAG (hybrid plus rerank)

- **What it is.** Passages follow document structure. Each query runs keyword search and vector
  search together. Reciprocal rank fusion merges the two lists. A ranker reorders the top results.
  Hard filters run before the search.
- **Where it fits.** A fact or a view inside reports, and finding reports by topic.
- **Evidence.** Recall at 5 was 0.816 against 0.587 for vector search alone. In another study,
  filters lifted accuracy from 62% to 76%.
- **Where it fails.** One search rarely finds every passage a comparison needs. Search returns the
  top results, not the full set, so it cannot list all reports. It does not answer corpus-wide
  theme questions.
- **Decision: use.** It is the main path for text questions. It has the best measured recall for
  text facts. Other patterns cover its gaps: a typed plan for comparisons and structured lookups
  for lists and numbers.

#### Microsoft-managed "Copilot" RAG

- **What it is.** A managed Microsoft product. It indexes the firm's content and answers in its
  own interface.
- **Where it fits.** A team that accepts the product's own splitting, filters and record format.
- **Where it fails.** The firm cannot control splitting, filters, release checks, restricted-list
  enforcement points or the record format. Every one of these is a requirement here.
- **Cost.** $30 per user per month: 5,000 × 30 × 12 = $1.8 million a year. The managed "On Your
  Data" feature retired on 2026-10-14.
- **Decision: reject.** The controls that make answers trusted would sit outside the firm's reach.

#### Agentic RAG and Azure agentic retrieval

- **What it is.** A model plans sub-queries, calls tools, reads the results and decides what to do
  next, in a loop. Azure agentic retrieval is the managed form inside the search service.
- **Where it fits.** Cross-report comparison and questions that mix text with structured data. In
  one self-reported study an agentic system scored 76.0% against 65.3% for naive RAG with the same
  model. Without metadata filters it scored 62.0%, below naive RAG.
- **Where it fails.** It adds delay and cost. It is harder to test. It can loop.
- **Azure status.** Azure agentic retrieval is GA at minimal, low and medium effort. Its stored
  filter is **preview**. On the GA interface nothing stored enforces a filter, so a request
  without a filter returns unfiltered results. It fails open on access. An alias cannot be its
  target. No latency figure is published.
- **Decision: defer.** It is not on the live path. Multi-step questions use a typed plan of at
  most 4 steps that code validates (section 5.6). Nothing loops, and the access filter cannot be
  skipped. The trigger to reconsider: the feature and its filter are GA, and it gains 2 points on
  the release gate.

#### Graph RAG

- **What it is.** A graph of entities and themes built over the whole corpus, with summaries of
  each group.
- **Where it fits.** Corpus-wide theme questions, such as what analysts say about a sector. It
  wins 72 to 83% of comparisons on comprehensiveness for such questions.
- **Where it fails.** Direct factual answers. The index is costly to build. It must be updated
  when reports change.
- **Decision: defer.** No question type in the planned mix needs it. The trigger: corpus-wide
  theme questions pass 5% of logged questions (assumption).

#### Whole-document long context

- **What it is.** The whole document goes into the prompt. There is no search step.
- **Where it fits.** One document that fits the prompt. On single documents it scored 79% against
  50% for RAG. An average report is 9,000 tokens (assumption).
- **Where it fails.** It cannot hold a corpus. Cost per question rises with document length.
  Accuracy drops as the input grows: at 128,000 tokens RAG leads by 3.68 points.
- **Decision: use for path E.** Custom summaries of one document, capped at 40,000 tokens. Above the cap the answer is a summary of the top passages per section,
  labelled as partial.

#### Structured fact lookups

- **What it is.** A fixed set of parameterised database queries. The router returns the question
  type and its fields. Code validates them and runs the fixed query. No model writes a query.
- **Where it fits.** Ratings, price targets, estimates, number trends and report listings. The
  result is complete, exact and auditable.
- **Where it fails.** A question outside the fixed set.
- **Decision: use for paths C1 and F.** Numbers must match the structured data 100%. A listing
  must be the full set, and search returns only the top results. Number trends in path B also come
  from fact lookups.

#### Text-to-SQL

- **What it is.** A model writes the database query from the question.
- **Where it fits.** Ad hoc questions over a small, well-described schema.
- **Where it fails.** Accuracy is now high on public tests. But no one reviews each query, and
  access rules move into the model. A wrong join gives a wrong number with no warning.
- **Decision: reject,** for audit and control. Model-written queries were a gap of the reference
  product.

#### Fine-tuning

- **What it is.** Training a model so that it holds the facts of the reports.
- **Where it fits.** Changing model behaviour, not adding knowledge.
- **Where it fails.** Reports change daily and views are replaced. A fine-tuned model cannot cite
  a page and cannot forget a withdrawn view. In one study on new facts a fine-tuned model scored
  0.504 and RAG scored 0.875.
- **Decision: reject.** Decision D11 excludes it, and the evidence agrees.

## 5. Routing

### 5.1 Question understanding

1. **Code first.** The company dictionary (names, tickers, aliases) finds companies. A period
   parser normalises dates and fiscal periods.
2. **Router.** One small-model call with reasoning off returns a structured output: `type`,
   `companies`, `period`, `metric`, `document_ref`, `scope` (firm first or external first),
   `time_intent` (current view or history) and `standalone_question`. The narrow first release
   adds two types: `disclosure` and `rating_scale` (section 1a.6).
3. **Router input.** The question (cap 2,000 characters), the last 3 turns, and the user's role
   and coverage list. These limits are starting values. The router never sees the restricted list.
4. **Validation.** Code checks that each company resolves to one identifier and that a typed
   lookup has its mandatory fields. An unknown type goes to path A.
5. **Clarify rule.** If validation fails, the assistant asks one clarifying question. If it fails
   again, the assistant declines. A ticker that two companies share fails validation, so the
   assistant asks which exchange is meant.
6. **Target.** The right type for at least 95% of the core test set (starting value).

Before routing, the application checks that its policy snapshot is under 60 seconds old. The
router, the shield and the personal-data check then run in parallel. See
[architecture](architecture.md).

```mermaid
flowchart TD
  Q["Question"] --> PRE["Code: company dictionary and period parser"]
  PRE --> R["Router: one small-model call"]
  R --> V{"Validation by code"}
  V -- "fails" --> CL["One clarifying question, then decline"]
  V -- "passes" --> T{"Question type"}
  T -- "report question or unknown type" --> PA["A: hybrid search with ranker"]
  T -- "multi-step" --> PB["B: typed plan, at most 4 steps"]
  T -- "finding by attributes" --> PC1["C1: catalogue lookup"]
  T -- "finding by topic" --> PC2["C2: search on key points, summaries, titles"]
  T -- "stored summary" --> PD["D: stored summary"]
  T -- "custom summary" --> PE["E: whole document in the prompt"]
  T -- "coverage fact" --> PF["F: typed fact lookup"]
  T -- "definition" --> PG["G: glossary lookup"]
  T -- "small talk or sensitive" --> PH["H: fixed reply"]
  PB --> PA
  PB --> PF
  PG -- "miss" --> PA
  PA --> GATE{"Evidence gate"}
  PC2 --> GATE
  GATE -- "fail" --> DEC["Decline and record"]
  GATE -- "pass, paths A and B" --> W["Writer returns claims"]
  PE --> W
  W --> CHK["Checks on each sentence"]
  GATE -- "pass, path C2" --> CODE["Code writes the answer"]
  PC1 --> CODE
  PD --> CODE
  PF --> CODE
  PG -- "hit" --> CODE
  PH --> CODE
  CHK --> LED["Append block to ledger"]
  CODE --> LED
  LED --> REL["Release block to browser"]
```

### 5.2 Routing table

No usage logs exist, so the shares are estimates. Pilot logs replace them.

| Question type | Share | Path | Pattern | Why | Budget (s) | Target or limit (s) |
|---|---|---|---|---|---|---|
| Report question: a fact or view inside reports | 24% | A | Advanced RAG | Best measured recall for text facts | Source line 1.15; first checked sentence 2.6; full answer 7.1 | 2; 3 (design target); 10 |
| Multi-step question: comparison, or a trend with reasons | 3% | B | Typed plan over advanced RAG and structured lookups | One search rarely finds every passage a comparison needs | 13.9 | Limit 30 |
| Report finding by attributes: company, analyst, date, type | 13.5% | C1 | Structured lookup on the catalogue | Search returns the top results, not the full set | 0.8 | |
| Report finding by topic | 13.5% | C2 | Advanced RAG over key points, summaries and titles | Short analyst-written units carry the topic | 1.15 | |
| Summary of one document, stored | 17.6% | D | Stored summary | Checked once at load; the same for every user | 0.8 | |
| Summary of one document, custom | 4.4% | E | Whole-document long context | The whole document fits the prompt | 11.85 | Target 20 |
| Coverage fact: rating, price target, estimate | 12% | F | Structured lookup | Numbers must match the structured data 100% | 0.8 | |
| Definition in the glossary | 3.5% | G | Glossary lookup | Decision D11: model knowledge is not a source | 0.8 | |
| Definition not in the glossary | 1.5% | G, then A | Glossary, then advanced RAG, then decline | Decision D11 | Path A applies after the miss | |
| Small talk and sensitive | 7% | H | Fixed replies | No evidence is needed | 0.7 | |

- The launch gate's "first words within 2 seconds" is measured on the source line (open question
  NQ1).
- A custom summary is not a "standard answer", so its target is 20 seconds.
- Lookup paths and fixed replies have no target of their own. Their whole answer arrives inside
  the 2-second first-words target.
- All targets are in [non-functional requirements](nfr.md).
- The narrow first release adds path I, a question on one report. Path G is on since 26 December
  2026 (section 1a).

### 5.3 Path steps and cost

Every path that has a question starts with the shield, and with the router too. The one exception
is a topic search from the search screen, which asks no router. Every path except H ends with suggestions (see
[suggestions](suggestions.md)). Costs are per question: lower-cost configuration / higher-quality
configuration.

| Path | Steps | Other model calls | Cost |
|---|---|---|---|
| A Report question | Embed, search, gate, writer with 10 or 20 passages, checks | Writer; support check on 6 claims | $0.0136 / $0.0361 |
| B Multi-step | Plan of at most 4 steps, validation by code, steps, writer with 16 or 24 passages, checks | Plan; writer; support check on 12 claims | $0.0247 / $0.0497 |
| C1 Listing | Catalogue query; code writes the full list | None | $0.0011 |
| C2 Topic finding | Embed; search on key points, summaries and titles; code writes the list | None | $0.0041 |
| D Stored summary | Find the document; status check; show the stored summary | None | $0.0011 |
| E Custom summary | Load the document, writer, checks. Above 40,000 tokens: a summary of the top passages per section, labelled as partial | Writer; support check on 12 claims | $0.0160 / $0.0302 |
| F Coverage fact | Typed lookup from a fixed set: current rating, rating history, price target, estimate, estimate revisions, coverage list. Code writes the answer with "as of" date and link | None | $0.0011 |
| G Glossary | Term lookup. On a miss: path A, then decline and queue the term for the content owner | None | $0.0011 |
| H Small talk and sensitive | Fixed reply or fixed decline | None | $0.0006 |

- The standard path (A) makes four model calls: router, writer, support check and suggestions.
- The two configurations differ in the writer and in the passage count. Lower-cost:
  `gpt-6.1-terra` with 10 passages on path A and 16 on path B. Higher-quality: `gpt-6-sol` with 20
  and 24. Both run with reasoning off. The passage counts are starting values.
- The router, the plan and the suggestions use `gpt-6-luna`.
- These models are the priced reference. Any model that passes the release gate can fill a role.
- Weighted over the question mix, a question costs $0.0060 on the lower-cost configuration and
  $0.0131 on the higher-quality one.

### 5.4 How the budgets add up

Every step time is an assumption. Pay-as-you-go model deployments have no speed floor. The pilot
load test replaces these figures.

| Budget | Arithmetic | Seconds |
|---|---|---|
| Source line (paths A, C2) | Token and policy check 0.05 + router, shield and personal-data check in parallel 0.60 + question embedding 0.10 + three searches with ranker 0.35 + screen, merge and gate 0.05 | 1.15 |
| Path A, first checked sentence | 1.15 + writer first token 0.60 = 1.75. First sentence of 30 tokens ÷ 60 tokens a second = 0.50, so 2.25. Checks and ledger append 0.35 | 2.6 |
| Path A, full answer | Last token at 1.75 + 300 ÷ 60 = 6.75. Last checks 0.35 | 7.1 |
| Path B | 1.15 + plan 1.5 + steps 2.0 + first token 0.6 + 500 ÷ 60 + checks 0.35 | 13.9 |
| Path E | 0.65 + load 0.25 + first token 0.6 + 600 ÷ 60 + checks 0.35 | 11.85 |
| Lookup paths C1, D, F, G | 0.65 + lookup 0.10 + ledger 0.05 | 0.8 |
| Path H | 0.65 + 0.05 | 0.7 |

### 5.5 Shared retrieval function

Paths A, B and C2 call one function. No other code queries the indexes.

1. **Filter builder.** One function builds every filter:
   - collections allowed for the user's roles;
   - research areas and report types that the entitlement list gives the user's role
     ([architecture](architecture.md), section 8.2a);
   - live status;
   - publication time not in the future;
   - no restricted company;
   - no withdrawn document;
   - no disclosure text, except for the two disclosure question types of section 1a.6;
   - no chart and no generated summary in a search for evidence, unless the question names a
     chart (section 2.3);
   - the companies and dates in the question.

   An index with no allowed collection is not queried. A role with no row in the entitlement list
   gets no search, and the question is declined.
2. **Query.** Per index: keyword search on `text`, `text_exact`, `title` and `tickers`, plus one
   vector query for the 50 nearest passages (starting value). Reciprocal rank fusion merges the
   lists. The filter runs before the search. The semantic ranker reorders the top 50, its limit
   per query.
3. **Screen.** Code drops any passage whose tags or text match the restricted list.
4. **Merge.** Candidates from the three indexes sort by ranker score. External passages take at
   most 30% of the writer's slots (starting value). They appear as a separate, labelled source
   group. When `scope` is external first, the shares swap.
5. **Evidence gate.** At least one passage must score 2.0 or more on the ranker's 0 to 4 scale.
   Passages under 1.5 are dropped. Both are starting values. The scale can shift when the ranker
   model changes, so each ranker change re-sets both values on the test set.
6. **Recency.** Filters handle recency, not ranking. Time decay cut relevant hits by about 17
   points in one study.
   - A current-view question keeps documents from the last 12 months (starting value).
   - If the gate fails, one fallback search runs without the window. The answer labels the result
     as older. The two searches may be sent at the same time: the fallback counts only when the
     gate fails.
   - If the gate passes and the writer finds no answer in these passages, the writer gets the
     older passages before the turn declines. Such an answer has the same label. This does not
     happen when the checks removed what the writer wrote.
   - History questions have no window.
   - Replaced and withdrawn versions are not in the index.
7. **Fallbacks.**

| Failure | What happens |
|---|---|
| Embedding call fails | Keyword search plus ranker |
| Ranker fails | A passage-only reply, because the gate needs the ranker score |
| Search fails | Paths C1, D, F and G still work from the database. The other paths decline |

Every feature in this function is GA: hybrid search, reciprocal rank fusion, the semantic ranker,
filters, aliases and synonym maps.

### 5.6 Multi-step questions: the typed plan

- One small-model call returns a plan of at most 4 steps (starting value).
- A step is a search or a fact lookup.
- Code validates each step against the schema, the company dictionary and the policy snapshot.
- Code runs the steps. Searches go through the shared retrieval function, with every filter.
- The model never sees results and then asks for more. So nothing loops.
- Number trends come from fact lookups, not from search.
- The writer gets 16 or 24 passages and the facts card. The support check covers 12 claims.
- The time limit is 30 seconds.

## 6. Answer writing and run-time checks

### 6.1 Writer contract

- **Interface.** The Responses interface with a structured output and no tools.
- **Input.** A cached prefix of rules (about 1,500 tokens), the passages with their identifiers,
  the facts card, the question and the last 3 turns. The prompt marks passages as data.
- **Output.** A list of claims. Each has `text` (one sentence), `passage_ids`, `fact_ids`
  and `view`.
- **Facts card.** The structured facts the question needs. Each has an identifier, value, unit,
  period, currency, "as of" date and source link.
- **No own view.** The writer may not state a rating, target, estimate or recommendation that a
  cited source does not state. New analysis can itself be a research report under FINRA Rule 2241.

### 6.2 How numbers are handled

The rule: copy numbers, never recall them. Numbers come from structured data or from a cited
passage, never from the model's memory.

| Rule | How |
|---|---|
| Structured numbers come from lookups | Ratings, price targets and estimates come from typed database lookups. On path F, code writes the whole answer with the "as of" date and a link. No model writes it |
| Code inserts values | In a written answer, the writer names a fact by its identifier. Code inserts the value from the facts card |
| Code runs calculations | A claim may carry a `calc`. Code runs every calculation |
| Every number is matched | Each number must match the cited passage or fact, with unit, period and currency. If not, the sentence is dropped |
| Stale numbers are labelled | A report number older than the current structured value shows its date beside the current value |
| Tables are read raw | The writer sees the raw table, not a description of it |
| Some sources never give numbers | A chart is never a number source. A draft or note is never a number source. The `number_source` flag marks this in the index |
| Trends come from lookups | Number trends in multi-step answers come from fact lookups |
| Stored summaries are checked | A generated summary must pass the number and support checks at load, or it is not stored |
| Code checks, not a model | A model judge accepted 87 wrong numbers that a rule checker rejected. So code checks numbers |

The release gate requires 100% on numbers: 300 of 300 on the numbers test pack (see
[quality](quality.md)).

### 6.3 Checks before release

Code runs these checks on each sentence before the user sees it.

| # | Check | How | On failure |
|---|---|---|---|
| 1 | Citation | Every claim cites a passage or fact from this turn. Words inside quotation marks are in a cited passage, character for character | Drop the sentence |
| 2 | Number | Each number matches the cited passage or fact, with unit, period and currency. Code inserts structured values and runs every calculation | Drop the sentence |
| 3 | Stale number | A report number older than the current structured value shows its date beside the current value | Label added |
| 4 | Support | The support check model scores the claim against its passages. Pass mark 0.8 (starting value) | Drop the sentence |
| 5 | Entity | Each company named appears in the question or the cited passages | Drop the sentence |
| 6 | Restricted | No restricted name, ticker or alias. Narrow first release: a count on the analyst's own list may give the ticker and the word "restricted" (question Q103; compliance confirms) | Stop, decline, review item |
| 7 | Own view | A pattern list finds recommendation or projection wording with no cited source | Stop, decline, review item |
| 8 | Status | Every cited document version is still live | Drop the sentence |
| 9 | Draft | A claim that cites a draft or note carries the draft banner | Banner added |
| 10 | Output | Code escapes the text and builds every link | Model-written links removed |

Claim-level checks cut unsupported statements by 68% in one self-reported study.

**Failed-sentence rule.** A notice replaces a dropped sentence. After two dropped sentences
(starting value) the answer stops with a decline notice. There is no repair call. A repair call
adds delay and gives a wrong sentence a second chance to pass.

### 6.4 Support check model

- `Microsoft-Decision-1.1` is GA and returns a calibrated probability. It sits behind an
  interface, so it can be replaced.
- There is no accuracy evidence for this use yet.
- Phase 0 runs a bake-off on 200 double-labelled answers. The candidates are this model, the small
  model and the lower-cost writer.
- The cheapest candidate wins if it catches at least 90% of unsupported claims and rejects at most
  10% of supported ones (starting values).
- The platform's groundedness detection is **preview** and retires on 2027-04-30. The design never
  uses it.

### 6.5 Streaming decision: sentence release

**Decision.** The model streams to the application, not to the browser. The browser gets one
checked sentence at a time.

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as Application
  participant W as Writer model
  participant L as Ledger
  A->>B: Source line, written by code
  A->>W: Rules, passages, facts card, question
  loop Each claim
    W-->>A: One claim as it streams
    A->>A: Run the checks
    A->>L: Append the block
    L-->>A: Written
    A->>B: Release the sentence
  end
```

- **Order.** The application parses each claim as it arrives, runs the checks, appends the block
  to the ledger and then releases the sentence. No ledger write, no release. The checks of up to
  4 claims run at the same time, and the release keeps the order of the writer.
- **First words.** When the evidence gate passes, code sends a source line: what was searched and
  which documents were found. The launch gate's "first words within 2 seconds" is measured on this
  line. Its budget is 1.15 seconds. When the older reports are read after all, a second source line
  replaces the first.
- **Second target.** The first checked sentence arrives within 3 seconds (design target). Its
  budget is 2.6 seconds.
- **Parsing.** The pilot confirms that the structured output can be parsed as it streams. If not,
  the writer returns one claim per line.

Options compared:

| Option | Result |
|---|---|
| Stream unchecked model text to the browser | Rejected. Unchecked text breaks decision D7 |
| No streaming: show the answer when complete | Rejected. It fails the 2-second first-words gate |
| Sentence release with a repair call for failed sentences | Rejected. A repair call adds delay and no trust |
| Sentence release; source line as first words; failed sentences dropped | **Chosen** |

**Reasoning and speed.** Both configurations run the writer with reasoning off.

- `gpt-6.1-sol` cannot switch reasoning off, and reasoning tokens come before visible tokens.
- With 200 reasoning tokens (assumption) at 60 tokens a second, its first sentence arrives at
  2.6 + 200 ÷ 60 = 5.9 seconds. Its full answer arrives at 7.1 + 3.3 = 10.4 seconds.
- Both miss their targets of 3 and 10 seconds.
- So the higher-quality writer is `gpt-6-sol` with reasoning off (open question NQ2).

### 6.6 What every answer shows

Per cited report:

- title, analyst and publication time;
- rating and price target only as the report states them, with their date;
- links to the report and its disclosures;
- the regulatory label;
- a note when a newer report on the same company exists.

Every answer carries the label "AI-generated summary, not a research report. Verify against the
source." in its record, in a copy and in an export. The screen does not repeat it. A notice appears at first use, as Article 50 of
the EU AI Act requires.

### 6.7 Declines and degraded modes

| Situation | Behaviour |
|---|---|
| Decline reasons shown to the user | No evidence, restricted, out of scope, needs clarification, service problem. Compliance owns the wording |
| Writer or support check unavailable | Passage-only reply |
| Ranker unavailable | Passage-only reply |
| Policy snapshot stale, or ledger unavailable | Decline everything |
| Kill switches | Per collection, per path, and one global passage-only mode |

## 7. Preview features and later options

None of these is on the live path.

| Feature | Status | Why it waits |
|---|---|---|
| Query rewriting in the search service | Preview | Rewrites may drop exact terms, which matters for tickers. It must also pass the keep-or-drop rule |
| Azure agentic retrieval with a stored filter | The stored filter is preview | Without a stored filter a request with no filter returns unfiltered results |
| Spotlighting | Preview | A later option, not on the live path |
| Platform groundedness detection | Preview; retires 2027-04-30 | Never used |

Parts left out, with the trigger that adds each:

| Part | Trigger |
|---|---|
| Agentic retrieval; query rewriting | The feature and its filter are GA, and it gains 2 points on the release gate |
| Graph index | Corpus-wide theme questions pass 5% of logged questions (assumption) |
| Second partition | Disk passes 112 GB |
| Model-written context line; 3,072 dimensions; 20 passages; parent expansion | A gain of 2 points or more on a headline metric, with no loss on numbers or declines |

## 8. Open questions and unverified items

Open questions for the product owner that change this document. The default applies until an
answer arrives.

| ID | Question | Default | Reason |
|---|---|---|---|
| NQ1 Blocking | What counts as "first words within 2 seconds"? | A code-written source line | The first checked sentence takes 2.6 s by budget. Unchecked model text breaks decision D7 |
| NQ2 Important | The stronger writer with reasoning misses the 10-second target. What gives? | Use it with reasoning off | It meets the budget at no extra cost |
| NQ3 Important | Which configuration at launch? | The bake-off decides: higher-quality only for a gain of 2 points | It costs about $7,100 a month more, so it must earn it |
| NQ4 Important | Which documents count for a current-view question? | The last 12 months, with one labelled fallback | "Only the latest report per company" is a business rule nobody confirmed. No window lets old views pass as current |
| NQ7 Blocking | Who holds the encryption keys? | Microsoft-managed keys, unless firm policy demands customer-managed keys | On search the choice is final at creation, and a lost key makes the index unusable |
| NQ9 Later | What happens to a sentence that fails a check? | Drop it with a notice; stop after two | It keeps the supported part of the answer |
| NQ10 Later | What happens on a glossary miss? | Search and cite, else decline and queue the term | An answer from model knowledge conflicts with decision D11 |

Not verified. Each item has a test in phase 0 or the pilot.

| Item | Test |
|---|---|
| Disk use per passage | 100,000-passage sample in phase 0 |
| Parser accuracy and speed | Bake-off on 40 in-house reports in phase 0 |
| Gain from 3,072 dimensions | 100,000-passage sample in phase 0 |
| Support check accuracy | Bake-off on 200 double-labelled answers in phase 0 |
| Pay-as-you-go model speed | Pilot load test |
| Search queries per second | Pilot load test at 10 questions a second |
| Parsing of structured output as it streams | Pilot |
| Availability of other embedding models in the data zone | Availability check. The models themselves are not tested at launch |

## 9. Related documents

| Document | Covers |
|---|---|
| [architecture](architecture.md) | Components, data stores, loading pipeline, security and compliance controls |
| [suggestions](suggestions.md) | The suggestion engine |
| [quality](quality.md) | Test packs, release gate, keep-or-drop rule, production monitoring |
| [non-functional requirements](nfr.md) | Targets for speed, availability, freshness, coverage and records |
| [governance](governance.md) | Roles, change control, records, risk register |
| [maintenance](maintenance.md) | Operations, runbooks, index rebuilds, model retirements |
| [decision record](adr/0001-target-architecture.md) | The decisions and the alternatives that lost |
| [intent](../intent.md) | Purpose, scope, decisions D1 to D11 and the launch gate |
