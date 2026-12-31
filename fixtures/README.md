# Fixtures

One fixed, invented set: ten sample reports, the lists of a small research house, and the
files that the fake adapters read. What each report is built to show:
[docs/specs/02-interfaces-and-fakes.md](../docs/specs/02-interfaces-and-fakes.md).

Every company name starts with "Sample" and every ticker with "ZZ". Nothing here is a real
company, person, figure or view. A test reads every file and fails on another name.

A later session does not edit this folder: it asks the lead for a change.

## What is where

| Path | Content | Written |
|---|---|---|
| `store/facts/*.jsonl`, `store/facts/ref/*.json` | Companies, analysts, coverage, restricted list, entitlements, estimates, model scores, rating scale, starter templates, glossary | By hand |
| `store/facts/results.jsonl` | The results of a quarter for five of the reports, as `--read-results` would write them. The figures are invented and the sample PDFs do not print them all | By hand |
| `store/facts/releases.jsonl` | Two invented results releases, as the release tool would write them. The addresses lead to no filing | By hand |
| `store/facts/identity/accounts.json` | The accounts `p01` to `p04`, each with the hash of a random password that nobody keeps | Once, by the builder |
| `store/raw/reports/` | Ten PDFs and nine saved web pages (`RPT000201` as `.mhtml`) | By the builder |
| `store/raw/metadata/publishing.jsonl` | A row for each report but `RPT000401` | By the builder |
| `parsed/<sha256 of the PDF>.json` | What the fake parser returns for each PDF | By the builder |
| `parsed/notes/<sha256 of the PDF>.json` | The same for the handout of the sample notes | `uv run python -m fixtures.notes` |
| `models/<role>.jsonl` | Canned replies of the fake models | By hand |
| `models/attack_phrases.txt`, `models/personal_patterns.txt` | The pattern files of the fake `shield` and `personal_data` | By hand |
| `bad/` | A text file with the ending of a PDF, an encrypted PDF, a restricted list with an invalid row | By hand; the encrypted PDF once, by the builder |

`store/` has the layout of the file store: its first folder is the area (`raw` or `facts`), the
rest is the path.

## The builder

    uv run python -m fixtures.build            # writes the built files
    uv run python -m fixtures.build --check    # fails when a stored file differs from its build

`reports.py` holds the text of the ten reports. `build.py` lays each report out once and writes
the PDF, the web page and the parsed elements from that one layout, so the three always agree.
The same input gives the same bytes: a change of one word changes the hash of the PDF and so
the name of its parsed file. The test set runs `--check`.

Nobody can sign in as `p01` to `p04` with a password: the passwords were random and are not
kept. A test that needs a sign-in with a password creates its own account in a store of its own.
`--secrets` makes the accounts file and the encrypted PDF again.

## Conventions of the sample reports

The loader of session S3 reads the reports by fixed patterns, so the patterns are fixed here.

- **Page header**: `Sample Research | <document kind> | <report date as YYYY-MM-DD>`.
  **Page footer**: `<document_id> | Page <n> of <count>`.
- **First page**: the title, the name of the lead analyst, then the box.
- **The box** (company reports only) is a table of two columns with no header row. Its rows, in
  this order, each left out when it has no value: `Rating`, `Price target` (`$36.00`),
  `Currency`, `Horizon`, `Price`, `Price date` (`YYYY-MM-DD`), `Ticker`, `Exchange`, `Sector`.
  The rating is the `name` of a rating of `rating_scale.json`.
- **Headings**: `Summary` is the summary of the analyst. `Disclosures` holds `Rating scale`,
  `Company disclosures` and `Distribution of ratings` (its table title states the date as
  "as of YYYY-MM-DD"). `Legal notice` starts the legal pages.
- **A table title** is the paragraph right before the table: `Table <n>: <title>`.
  **A chart** is a `figure` element whose text is its caption: `Figure <n>: <caption>`.
- **A web page** holds the box as `<table class="box">` with a `<th>` label and a `<td>` value
  in each row, then the same body as the PDF.

## The parsed files

The fields of `ParsedDocument` and `ParsedElement` of `contracts/ports.py`, without the image:

    {"page_count": 5, "parser_name": "fixture", "parser_version": "1",
     "elements": [{"kind": "paragraph", "page": 1, "order": 3, "text": "…",
                   "level": null, "rows": null, "header_rows": 0}]}

`order` counts from 0 over the whole document. A table has `rows` and an empty `text`. A table
that runs over a page break is one element on the page where it starts.

## The canned replies

A row of `models/<role>.jsonl` is `{"match": "<text>", "reply": <the reply of the role>}`. The
fake models return `reply` when `match` is part of the user prompt. `writer.jsonl` holds two
replies with a claim that states a number that no passage has, for the tests of the failed-sentence
rule. A claim of `writer.jsonl` names a passage as the writer prompt does: by its short name,
which is its place in the prompt (`p1` is the first passage). A name holds for one prompt: a
question on all reports lists the passages by rank, a question on one report in reading order.
The rank moves when the search ranks otherwise: `tests/answer/test_short_names.py` fails then.

A line of `personal_patterns.txt` is a category, a tab and a regular expression. A line of
`attack_phrases.txt` is a phrase. In both files a line that starts with `#` is a comment.
