# Specification 15: the Azure adapters

One adapter for each of the five interfaces of [ports.py](../../contracts/ports.py), for
version C of [azure-stack.md](../azure-stack.md). Rules that hold for every adapter:
[02-interfaces-and-fakes.md](02-interfaces-and-fakes.md). Decision: [contracts.md](../contracts.md),
D-03.

No file of the common core changes for an adapter. `app/main.py` chooses it, and the settings name
it.

| Interface | Adapter name | Module | Class | Azure service |
|---|---|---|---|---|
| `FileStore` | `azure` | `app/adapters/azure_files.py` | `AzureBlobFileStore` | Blob Storage |
| `Parser` | `azure` | `app/adapters/azure_parser.py` | `ContentUnderstandingParser` | Azure AI Content Understanding of the same Foundry resource as the models, or of one of its own |
| `Search` | `azure` | `app/adapters/azure_search.py` | `AzureSearch` | Azure AI Search |
| `Models` | `azure` | `app/adapters/azure_models.py` | `AzureModels` | Models, Prompt Shields and the personal-data check of one Foundry resource |
| `Speech` | `azure` | `app/adapters/azure_speech.py` | `AzureSpeech` | Azure Speech of a Foundry resource in a region that has the voices and fast transcription |

Settings (environment variables with the prefix `AIA_`): `azure_blob_url`, `azure_search_url`,
`azure_search_index`, `azure_ai_url`, `azure_parser_url`, `azure_speech_url`,
`azure_speech_voice` and `azure_deployments`. They are read
only when `adapters` names `azure`. `azure_parser_url` is the Foundry resource of the parser when
the models are on another one, in another region. When it is empty, the parser uses `azure_ai_url`.

The Terraform files of [16-azure-deployment.md](16-azure-deployment.md) create the services
and give the values of these settings.

## Requirements

### Requirement: Speech is read and written by Azure Speech

`say` SHALL send the text as SSML in `en-CA` with the voice of the settings, with every mark of the
text escaped, and return the MP3. `hear` SHALL send the recording to fast transcription in `en-CA`
with the phrases, and return the text and the length. The service keeps neither.

After hours with no call, fast transcription holds each call for 10 seconds and refuses it with
429, for about a minute. So when it gives no words in 3 seconds, or refuses, `hear` SHALL send the
same recording to real-time recognition, which expects no names. That route takes WAV, and gives an
empty text and no error for WebM and MP4, so `hear` SHALL send it nothing but WAV.

#### Scenario: A text is read

- **WHEN** the text holds a mark of SSML
- **THEN** the voice reads it as text

#### Scenario: A recording is written down

- **WHEN** a browser sends WAV, WebM, MP4 or Ogg
- **THEN** `hear` returns its words, or an empty text when nobody spoke

#### Scenario: Fast transcription does not answer in time

- **WHEN** the recording is WAV, and fast transcription gives no words in 3 seconds or refuses
- **THEN** real-time recognition writes the same recording down, and the user says nothing again
- **AND** the log has a `service_fault` line of the first route

### Requirement: An adapter signs in with Microsoft Entra ID and holds no key

Every adapter SHALL get its token from the one credential of `app/adapters/_azure.py`: the Azure
sign-in of an engineer on a laptop, the managed identity of the web application in Azure. No
setting, file or log line holds a key, a connection string or a token. The services refuse key
sign-in where they can be set to. The credential reads no client secret from the environment. An
address of the settings that does not start with `https://` stops the start, because the token
goes to that address. A fault carries the class of the error and the status of the service, and
not the text or the chain of the error of a library: such a text can name a tenant or an address.

The client of the model calls, the client of the other routes of a Foundry resource (Prompt
Shields, the personal-data check, the parser) and the client of the passages of the index keep an
idle connection open for 60 seconds, not for the 5 to 15 seconds of the libraries: a user reads an
answer for longer than that, and a new connection costs two round trips. A service can end an
idle connection in the moment of a request. The model client sends such a request again. The
two other clients send it once more when it is a POST that only reads (a query, a count, a
Prompt Shields call, a personal-data check), and not when such a POST got no reply in time.
Such a POST is also tried once more when its connection is not made, so it can wait twice for a
connection (10 seconds each), and it is sent up to 3 more times after a reply of 408, 429 or
502, as a GET is. The file store and the client of the index definition keep the idle time of
their library, 15 seconds: the check of the list files uses the file store every 5 seconds, so
its connections stay open, and the index definition is read only at a load.

#### Scenario: A laptop with no Azure sign-in

- **WHEN** an adapter makes its first call and no sign-in exists
- **THEN** the call raises `Unavailable`, and the message says that the sign-in is missing
- **AND** the message holds no token and no address of a tenant

#### Scenario: A service fault

- **WHEN** a service answers with a status of 500 or more, with 408 or with 429 after the tries of
  the adapter, or does not answer in time
- **THEN** the adapter raises `Unavailable` and no other error

#### Scenario: A deployment has had its tokens of the minute

- **WHEN** the deployment of the router, the planner, the writer or the suggester answers with 429
  and asks for a wait that ends more than 10 seconds after the call began
- **THEN** the adapter raises `Unavailable` at once, so that the user gets the passages and does not
  wait for minutes
- **AND** the calls that a load makes too (`describer`, `summariser`, `support` and the embedding)
  wait as long as the service asks

#### Scenario: An idle connection

- **WHEN** one of these three clients has made a call and makes no other
- **THEN** the client keeps its connection open for 60 seconds
- **AND** the adapter closes the connection when the adapter is closed

#### Scenario: A connection that the service ended

- **WHEN** the service ends an idle connection in the moment of a query, a count, a Prompt
  Shields call or a personal-data check
- **THEN** the adapter sends the request once more, and the call returns the reply
- **AND** a request that got no reply in time is not sent again

#### Scenario: A check that hangs

- **WHEN** a Prompt Shields call or a personal-data check has no reply after 1 second
- **THEN** the adapter sends it a second time, takes the first good reply and ends the other call
- **AND** it raises `Unavailable` only when both calls fail, so no question passes unchecked

### Requirement: The Azure adapters pass the conformance test set on the live services

`tests/ports/` SHALL run on the Azure adapters when the environment variable `AIA_LIVE_AZURE` is
`1` and the Azure settings are set. Without it the set runs on the fakes only, so `./check.sh`
needs no Azure service. The tests take their adapters from the code and not from the
environment: with the `AIA_ADAPTERS` of a shell that runs a load, a test would write to the live
services. A live test uses its own blob prefix and its own index with its synonym map and removes them
when it ends, and removes nothing outside them. Code that needs no service (the filter text, the mapping of a parser reply, the
places of a finding, the reading of a stream) has tests that always run.

#### Scenario: The gate on a laptop with no Azure settings

- **WHEN** `./check.sh` runs and `AIA_LIVE_AZURE` is not set
- **THEN** no test calls an Azure service, and no test is reported as failed for that reason

### Requirement: The file store is one container for each area

`AzureBlobFileStore(blob_url, prefix="")` SHALL keep the area `raw` in the container `raw`, and
`passages`, `facts` and `records` in the containers of the same names. A path is the blob name,
after the prefix. The containers exist before the application starts: the adapter creates none.

A read (`get`, `stat`, `list`) SHALL wait at most 10 seconds for a reply, and 5 for a connection,
before it is sent again. The library waits 60 seconds, as long as `snapshot_stale_after_s`: one
lost reply would stop every answer. An upload keeps the wait of the library.

#### Scenario: The file store does not reply

- **WHEN** the service gives no reply to one read of a list file
- **THEN** the read is sent again after 10 seconds, and the policy snapshot does not become stale

#### Scenario: A record is written twice

- **WHEN** two calls write the same path with `overwrite=False` at the same time
- **THEN** the service takes exactly one of them, and the other raises `FileExists`

#### Scenario: The entity tag

- **WHEN** `stat` or `list` returns a file
- **THEN** `etag` is the entity tag of the blob, and `modified_at` is its time of last change in UTC

#### Scenario: A path that leaves its area

- **WHEN** a path holds `..`, a leading slash or a backslash
- **THEN** the store raises `ValueError` before any call to the service

### Requirement: The parser returns the elements of Content Understanding in reading order

`ContentUnderstandingParser(ai_url)` SHALL send the PDF to the layout analyser of the service,
wait for the result and return one `ParsedElement` for each paragraph, heading, table, figure,
footnote, page header and page footer, in the reading order of the service, with `order` from 0
and no gap. `parser_name` is `content_understanding`; `parser_version` holds the version of the
service interface and the name of the analyser.

- A table is one element with `rows`, and `header_rows` counts its leading header rows. Text that
  lies inside a table or a figure is not also returned as a paragraph.
- A table that the service gives in two parts over a page break, with the same number of columns
  and with nothing but page headers, page footers and footnotes between the parts, is returned as
  one table. A repeated header row is dropped.
- A figure has its caption as `text`. Its `image` is the picture that the service gives for the
  figure, a JPEG or a PNG. It is `None` for a figure with no caption and at most 3 paragraphs in
  it (a logo or a photo: its picture is not fetched), and for a chart after the first 100 of a report. It is
  also `None` when the service gives no picture or one of another type: the parser then writes one
  `service_fault` line with the status `no_picture`.
- The parser does not split, tag, describe or drop a page header: that is the work of the loader.

#### Scenario: A report of 12 pages

- **WHEN** the service returns its result for a PDF of 12 pages
- **THEN** `page_count` is 12, and the first element is on page 1

#### Scenario: The service does not finish

- **WHEN** the result is not ready after 10 minutes
- **THEN** the parser raises `Unavailable`

### Requirement: The index of Azure AI Search follows the field table

`AzureSearch(search_url, index_name)` SHALL create the index with the fields of
[05-index.md](05-index.md): the key `passage_id`, the filter fields, the searched fields `text`
(with language analysis), `text_exact` (with no stemming), `title` and `tickers`, the vector
field of 1,024 numbers and one semantic configuration. `text_exact` and `tickers` use the
standard analyser: lower case, no stemming, and a token ends at punctuation, so a ticker in
brackets is found. The index holds one field more than the table: `write_id`, a filter field
that no query returns (see "A write is seen by the next read"). `ensure_index` creates a missing
index and raises an error that names the field when an index with another field set exists.

#### Scenario: A filter value with a quote

- **WHEN** a clause holds the value `O'Neil (A\B)`
- **THEN** the filter that reaches the service matches exactly that value, and no other row

#### Scenario: Every operator

- **WHEN** a filter holds `eq`, `in`, `not_in`, `any_in`, `none_in`, `gte` and `lte`
- **THEN** each becomes one condition of the filter language of the service, joined with "and"
- **AND** a clause on a field that is not a filter field raises `ValueError` before any call

### Requirement: The index has one synonym map of research abbreviations

`ensure_index` SHALL write the rules of `app/adapters/synonyms.txt` to one synonym map of the
service, with the name `<index name>-synonyms`, and SHALL name that map on the fields `title`
and `text`. `text_exact` and `tickers` name no map: an exact field stays exact. When the service
runs the keyword part of a query, it widens a word of the question that a rule holds to every
term of that rule. The vector part and the filter do not change. A change of the rules needs no
new index and no new load: the next `ensure_index` (a load, or a rebuild of the index) writes
the rules, and the next query uses them. An index from before the map gets the map in place.

A rule is one line: an abbreviation and its long forms, with commas between them. A term holds
letters, digits and spaces only, and stands in one rule only. The file holds no abbreviation
with two meanings, and no name of a company, a ticker or a person.

#### Scenario: An abbreviation in the question

- **WHEN** a passage holds "free cash flow" and not "FCF", and a keyword query asks for "FCF"
- **THEN** the passage is a hit

#### Scenario: An index from before the synonym map

- **WHEN** `ensure_index` runs on an index whose fields name no synonym map
- **THEN** it names the map on `title` and `text` in place, and writes no passage

#### Scenario: The rules of the synonym map changed

- **WHEN** `ensure_index` runs on an index that names the map
- **THEN** it writes the rules of the file to the map, and does not write the index

### Requirement: A query is one hybrid request with the semantic ranker

`query` SHALL send the text and the vector in one request. The service fuses the two results by
reciprocal rank fusion and ranks the best 50 with its semantic ranker: the service takes no
other number, so the `rank_top` of a query is not sent. `fused_score` is
the fused score of the service. `ranker_score` is the ranker score of the service, which is on
the scale of 0 to 4 of the contract, so the gate values of the settings hold. A hit holds the
passage without `vector` and `text_exact`.

#### Scenario: The ranker fails

- **WHEN** the service returns the hits with no ranker score
- **THEN** `query` returns them in fused order with `ranker_score=None`

#### Scenario: Keyword alone and vector alone

- **WHEN** `text` is empty, or `vector` is `None`
- **THEN** the request holds only the other part, and `ranker_score` is `None` when no text was
  sent

### Requirement: The search service is kept awake while people use the application

After a pause the first search is slow: on 2026-12-28 the first one after 12 hours and a restart
took 4.2 seconds, and a usual one takes about 0.3. So the application SHALL run one small search of
its own at the start, and one every 3 minutes while a session is open. The start SHALL not wait for
it. The search SHALL use the words, the vector and no ranker, which costs money for each search. It
writes no record, and a fault of it changes nothing for a user. On the fakes it does not run.

#### Scenario: Nobody is signed in

- **WHEN** no session is open 3 minutes after the last search
- **THEN** no search runs until a person signs in, and then one runs within about a second

#### Scenario: The search service does not answer

- **WHEN** a search of this kind fails
- **THEN** no error shows, and the next one runs at its time

### Requirement: A write is seen by the next read

`upsert` and `delete` SHALL return only when a `count` or a `query` that follows sees the change.
The loader counts the passages right after it pushed them. The service gives no such promise by
itself, so `upsert` marks the documents of one call with a new `write_id` and reads the count of
that mark until it is the number of documents, and `delete` reads the count of its identifiers
until it is 0. One call for a report costs about one read more; one call for each passage would
cost one read for each.

#### Scenario: Count after upsert

- **WHEN** `upsert` returned for 40 passages of one report
- **THEN** `count` with a clause on that report returns 40

#### Scenario: The service does not show the change

- **WHEN** the change is not visible after 30 seconds
- **THEN** the call raises `Unavailable`

### Requirement: Each role uses the deployment that the settings name

`AzureModels(ai_url, deployments)` SHALL take the deployment of a call from `azure_deployments`:
the six roles of the contract, `support` for the support check and `embedding` for `embed`. A
role with no entry is an error at start, not at the first question. `Usage.model` is the
deployment name: the price table of the settings uses the same name. `Usage.model_version` is the
model name and version that the service reports for the call, so a record holds the exact model.
The adapter calls the version 1 interface of the resource (`/openai/v1/`), which has no dated
interface version in its address, with a token of the sign-in in place of a key. A chat call
asks for at most 8,000 tokens of reply: no reply of the core comes near it, and a reply that is
cut there is a fault. A chat call asks for the temperature 0, the most stable reply that the
service gives: with the default of the service, one question is routed and answered in different
ways from run to run. `shortcut: a reasoning model refuses a temperature, so a deployment of one
fails at its first call. Make the temperature a setting of the deployment when such a model is
used.`

The cached input tokens of `Usage` SHALL be `prompt_tokens_details.cached_tokens` of the usage
that the service reports, for a call of `structured` and for a stream, and 0 when the service
reports no such number. The service caches the start of a prompt by itself: the adapter sends no
parameter for it.

#### Scenario: An embedding

- **WHEN** `embed` is called with two texts
- **THEN** it returns two vectors of 1,024 numbers in the order of the texts
- **AND** `count_tokens` counts with the encoding of the embedding model, with no call to a service

#### Scenario: A structured reply

- **WHEN** `structured` is called with a schema
- **THEN** the service is asked for a reply that follows the schema, and the adapter validates
  what it gets
- **AND** a reply that is not valid, or that the content filter of the service stopped, raises
  `Unavailable`

#### Scenario: A stream of claims

- **WHEN** `stream_items` is called
- **THEN** the adapter gives each item when its whole object arrived and is valid against the
  item schema
- **AND** the last item holds `data=None` and the usage of the call

#### Scenario: The service reports cached tokens

- **WHEN** the usage of a call holds `prompt_tokens_details.cached_tokens`, for `structured` or
  at the end of a stream
- **THEN** the usage that the adapter returns holds that number as its cached input tokens
- **AND** it holds 0 when the service gives no details, or no number in them

### Requirement: The support check returns a score from one call

`support` SHALL ask the `support` deployment how far the passages support the claim and SHALL
return a number from 0.0 to 1.0. The prompt of this call is a file in `app/prompts/`, with a
version, as every prompt is. The passages stand before the claim in the request, so calls that
share their passages share the start of the request, which the service bills at a lower price.

#### Scenario: A quote and other words

- **WHEN** the claim is a sentence of a passage
- **THEN** the score is 0.8 or more
- **AND** a claim on another subject scores under 0.8

### Requirement: The shield and the personal-data check call the services of the resource

`shield` SHALL call Prompt Shields with the question and the documents and SHALL return one flag
for each document, in order. `personal_data` SHALL ask the personal-data service for three kinds
only: payment card numbers (`card_number`), government identifiers (`government_id`) and bank
account numbers (`bank_account`). It asks for no name of a person, organisation or place: a
finding ends the turn, and a question names companies and analysts. `start` and `end` of a span
count characters of the text as Python counts them.

#### Scenario: A question with a company name

- **WHEN** the question names a company and holds no number of the three kinds
- **THEN** the check returns no span

#### Scenario: A text with characters outside the basic plane

- **WHEN** an emoji stands before a card number in the text
- **THEN** `text[span.start:span.end]` is the card number

### Requirement: A model with no price stops the start

When `adapters` names a models adapter that is not a fake, `app/main.py` SHALL refuse to start
when a deployment of `azure_deployments` has no entry in `model_prices_usd_per_token`, or an
entry with no `input` or no `output` price. The daily cost cap counts a missing price as 0. An
entry MAY also hold a `cached_input` price
([08-turns-and-records.md](08-turns-and-records.md)): the start accepts an entry with it and an
entry without it.

#### Scenario: A deployment with no price

- **WHEN** the settings name the deployment `chat-small` for the writer and hold no price for it
- **THEN** the start fails, and the error names the deployment

#### Scenario: A price with a cached value

- **WHEN** the price of `chat-small` holds `input`, `output` and `cached_input`
- **THEN** the application starts, as it does with a price of `input` and `output` only

## Known limits

- The daily cost limit counts the usage that a call returns. The support check and `embed`
  return none, and a reply that is cut or refused returns none, so the limit counts less than
  the bill. The budget alert of the subscription is the backstop.
- Prompt Shields reads the question. The text of a report reaches the summariser, the describer,
  the support check and the writer with no shield call: the defence there is the wording of the
  prompts. Shield the passages of a report at load when reports of other publishers are loaded
  from a source that is not trusted.
- `count_tokens` fetches the file of its encoding from a public address at its first use and
  keeps it in the temporary folder. An image for Azure must hold that file.
- A wait that a service asks for with `Retry-After` is followed in full, once, before a call
  gives up after 60 seconds, so a question can wait longer than its timeout when a service
  throttles. A model call follows up to two such waits.
- `AzureBlobFileStore` takes a prefix that ends with `/`, or none.
- `upsert` waits until the service shows its own write. Two calls that write the same passage
  at the same time take the mark from each other: one loader runs at a time.
- The parser fetches at most 100 pictures of one report.
- The start of a parse and a write to the index are not sent again when the service ends the
  connection in the moment of the request: the first one may have arrived. The call raises
  `Unavailable`, and the report fails in that run. A run with `--rebuild-index` stops at that
  write: start it again.
- The synonym map widens an abbreviation in a question to its long form. It widens a long form
  to its abbreviation only when the question holds the long form in quotation marks: that is a
  rule of the service. The vector part of the query covers the other direction.
- The basic tier of the search service holds 3 synonym maps. Each index has one, and a live test
  makes one for its own index and removes it. An index that is removed leaves its map: remove
  the map by hand.

## Not in this change

- The Azure resources, the web application and the script that deploys it:
  [16-azure-deployment.md](16-azure-deployment.md).
- The SharePoint fetch tool of [12-sharepoint-intake.md](12-sharepoint-intake.md).
- A private network, a web firewall, monitoring and a standby region: the parts that version C
  leaves out.
- Local adapters of parser, search and models.
- Tickers and company aliases in the synonym map, which [retrieval.md](../retrieval.md) names.
  The company dictionary finds a company in a question, and the query filters on it.
