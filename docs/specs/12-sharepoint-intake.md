# Specification 12: report files from SharePoint

A command-line tool that copies report files from one SharePoint folder to `raw/reports/` of the
file store, and the publishing record to `raw/metadata/`. Format: [loading.schema.json](../../contracts/schemas/loading.schema.json),
`fetch_job`. Decision: [contracts.md](../contracts.md), D-18.

The tool is `python -m app.adapters.sharepoint.fetch`. It is not part of the common core and not
part of the web application: it is built with the Azure adapters. It runs before the loader of
[04-loading.md](04-loading.md), which stays as it is. The tool writes through `FileStore`, so it
fills the local folder on a laptop and Blob Storage in Azure in the same way.

No user uploads a report, and no screen takes a link. An engineer sets the folder once. The private
notes of [19-notes-and-drafts.md](19-notes-and-drafts.md) are no reports and do not pass this tool.

## The steps

| Step | What it does |
|---|---|
| 1 List | Reads the folder and every folder below it from Microsoft Graph, page by page |
| 2 Choose | Decides for each file: copy, unchanged or skipped |
| 3 Copy | Downloads the file, checks its size, writes it to `raw/reports/` |
| 4 Record | Writes the state file, one fetch job and one log line |

## Requirements

### Requirement: The tool reads one SharePoint folder and never changes it

The tool SHALL read the folder that two values of the environment name, and nothing else.

| Value | Is |
|---|---|
| `SHAREPOINT_DRIVE_ID` | The identifier of the document library, as Microsoft Graph gives it |
| `SHAREPOINT_FOLDER` | The path of the folder in that library. `/` is the whole library |

The identity of the tool SHALL have the application permission `Sites.Selected` and the role
`read` on the one site of that library, and no other permission of Microsoft Graph. A tenant
administrator gives both once. The tool SHALL send only `GET` requests. Its credential comes from
the environment and is never in the repository, in a job file or in the log.

The tool SHALL get its token with `DefaultAzureCredential` of the package `azure-identity`. In
Azure the identity is the managed identity of the job that runs the tool. On an engineer's
machine it is an app registration with a certificate, which the values `AZURE_TENANT_ID`,
`AZURE_CLIENT_ID` and `AZURE_CLIENT_CERTIFICATE_PATH` name. The tool uses no client secret: it
SHALL stop with the exit code 2 when the environment holds `AZURE_CLIENT_SECRET`.

The tool lists with the list-children call of a drive item and follows `@odata.nextLink` until no
page is left. It downloads with the content call of Microsoft Graph,
`/drives/{drive-id}/items/{item-id}/content`.

#### Scenario: Every request is a read

- **WHEN** the tool runs against the stubbed transport of the tests
- **THEN** every recorded request has the method `GET`
- **AND** no test calls Microsoft Graph

#### Scenario: A folder with more than one page

- **WHEN** the folder holds 450 files
- **THEN** the tool reads three pages and lists 450 files

#### Scenario: The folder cannot be read

- **WHEN** Microsoft Graph refuses the list call, or a value of the environment is missing
- **THEN** the tool writes nothing to `raw`, and the fetch job has the error `source_unavailable`
- **AND** the exit code is 2

#### Scenario: A client secret in the environment

- **WHEN** the environment holds `AZURE_CLIENT_SECRET`
- **THEN** the tool sends no request, and the exit code is 2

### Requirement: Only a report file with a valid name is copied

The tool SHALL copy a file as `raw/reports/<document_id><ending>`, with the ending in lower case.
The `document_id` is the file name without its ending, as in [01-input.md](01-input.md). A file
that fits a row of the table is not copied: its outcome is `skipped` with the reason. The tool
takes the first row that fits.

| Reason | Test |
|---|---|
| `not_a_report_file` | The ending is not `.pdf`, `.html` or `.mhtml`, with letter case ignored |
| `invalid_name` | The name without its ending does not match the `document_id` pattern |
| `malware_flagged` | The item has the `malware` property |
| `too_large` | The `size` of the item is over 50 MB |
| `duplicate_name` | A file earlier in the order of the folder paths, from A to Z, gives the same stored name, with letter case ignored |

The name of a file comes from outside. The pattern allows letters, digits, `_` and `-` only, so
a name cannot hold a path.

#### Scenario: A PDF and its web page

- **WHEN** the folder holds `RPT000123.pdf` and `RPT000123.MHTML`
- **THEN** the store gets `raw/reports/RPT000123.pdf` and `raw/reports/RPT000123.mhtml`

#### Scenario: A name with a space

- **WHEN** a file has the name `RPT 000123.pdf`
- **THEN** it is not copied, and the fetch job lists it as `skipped` with `invalid_name`

#### Scenario: A spreadsheet in the folder

- **WHEN** the folder holds a file with the ending `.xlsx`
- **THEN** it is not downloaded, and its outcome is `skipped` with `not_a_report_file`

#### Scenario: The same name in two folders

- **WHEN** two folders below the set folder each hold `RPT000123.pdf`
- **THEN** the file of the first folder path is copied, and the other is `skipped` with
  `duplicate_name`

### Requirement: The publishing record is copied when it is valid

A file with the name `publishing.jsonl` in the set folder itself, not in a folder below it, is
the publishing record. It is not tested against the table above. When its `cTag` changed, the
tool SHALL download it and validate every row against `publishing_record` of
[input.schema.json](../../contracts/schemas/input.schema.json), with the code that
`python -m app.cli.check_lists` uses. A valid file is written over
`raw/metadata/publishing.jsonl`, with the outcome `copied`. A file with one invalid row is not
written: the stored file stays, the outcome is `failed` with the reason
`invalid_publishing_record`, and the tool prints the line number and the rule, and no content of
the row. A folder with no such file changes nothing: an engineer puts the record in place by
hand, as before.

#### Scenario: A new publishing record

- **WHEN** the folder holds a valid `publishing.jsonl` whose `cTag` changed
- **THEN** the store gets it as `raw/metadata/publishing.jsonl`, and the fetch job lists it as
  `copied`

#### Scenario: A publishing record with an invalid row

- **WHEN** row 7 of `publishing.jsonl` has no `research_area`
- **THEN** `raw/metadata/publishing.jsonl` is unchanged, and the fetch job lists the file as
  `failed` with `invalid_publishing_record`
- **AND** the report files of the run are copied, and the exit code is 1

#### Scenario: The same name in a folder below

- **WHEN** a folder below the set folder holds a file `publishing.jsonl`
- **THEN** it is `skipped` with `not_a_report_file`

### Requirement: A file that did not change is not downloaded again

The tool SHALL keep `raw/metadata/source_state.json`: for each stored name, the item identifier,
the `cTag` and the size of the last copy. The `cTag` of an item changes when its content changes.
A file whose `cTag` equals the stored one gets the outcome `unchanged` and no download.

#### Scenario: A second run

- **WHEN** the tool runs twice on a folder that did not change
- **THEN** the second fetch job lists every report file as `unchanged`
- **AND** the transport records no download in the second run

#### Scenario: A file is replaced in SharePoint

- **WHEN** the content of `RPT000123.pdf` changes in the folder
- **THEN** the next run copies it over `raw/reports/RPT000123.pdf`
- **AND** the loader then decides `unchanged_text` or `new_version`, as
  [04-loading.md](04-loading.md) gives it

#### Scenario: The state file is lost

- **WHEN** `raw/metadata/source_state.json` does not exist
- **THEN** the tool copies every report file again
- **AND** the next load run gives `unchanged` for each file whose bytes are the same

### Requirement: A copy is complete or absent

The tool SHALL write a file to the store only when the number of bytes that it downloaded equals
the `size` of the item. It SHALL read no more than that size and one byte. It SHALL add a file to
the state file only after the write to the store. A file that fails gets the outcome `failed`
with a reason, and the run goes on.

| Reason | When |
|---|---|
| `download_failed` | The download gave an error after the last try |
| `size_mismatch` | The number of bytes differs from the `size` of the item |
| `store_failed` | `FileStore.put` raised an error |

On a reply with the status 429 or 503 the tool SHALL wait for the time of the `Retry-After`
header, or 5 seconds without one, and try again. It makes 3 tries for one request.

#### Scenario: A download that stops early

- **WHEN** a download ends after half of the bytes
- **THEN** the store is not written, the outcome is `failed` with `size_mismatch`, and the next
  file is copied
- **AND** the exit code is 1

#### Scenario: The service asks the tool to wait

- **WHEN** a request gets the status 429 with `Retry-After: 2`, and the second try succeeds
- **THEN** the file is copied, and the stubbed wait of the test records 2 seconds

#### Scenario: A run that stopped

- **WHEN** a run stops after 100 of 300 files, and the tool runs again
- **THEN** the 100 files are `unchanged`, and the other 200 are copied

### Requirement: The tool never deletes

The tool SHALL delete nothing in the store and nothing in SharePoint. A file that is removed
from the folder stays in `raw` and stays live. A report is withdrawn only by its row of the
publishing record, as [04-loading.md](04-loading.md) gives it.

#### Scenario: A file is removed from the folder

- **WHEN** `RPT000123.pdf` is deleted in SharePoint and the tool runs
- **THEN** `raw/reports/RPT000123.pdf` is still in the store, and the report is still live

#### Scenario: A file is renamed in the folder

- **WHEN** `RPT000123.pdf` gets the name `RPT000999.pdf` in SharePoint
- **THEN** the tool copies it as a new file
- **AND** the loader gives it `duplicate_content`, with `duplicate_of` set to `RPT000123`

### Requirement: Each run writes one fetch job

Each run SHALL write `records/fetches/<fetch_job_id>.json` once, with `overwrite=False`, at the
end of the run: one entry per file that step 1 listed, and the counts per outcome. The tool SHALL
print the counts and write one `fetch` line to the application log
([08-turns-and-records.md](08-turns-and-records.md)), with the job identifier and the counts. No
file name and no part of the credential is printed or logged.

The exit code is 0 when no file failed, 1 when a file failed, 2 when the folder could not be
read, and 3 when another run was open. The tool does not start the loader.

#### Scenario: The job file

- **WHEN** a run ends
- **THEN** the job file is valid against `fetch_job`
- **AND** the number of its entries equals the number of files that step 1 listed

#### Scenario: Fetch, then load

- **WHEN** the tool copies 3 new PDFs and the loader runs after it
- **THEN** the load job lists the 3 reports with the outcome `loaded`

### Requirement: One run works at a time, and a schedule starts it

The tool SHALL take the identifier `fetch_<yyyymmdd>_<nn>` and claim it with
`facts/runs/<fetch_job_id>.json`, as the loader does ([04-loading.md](04-loading.md), "One run
works at a time"), with the same code. When a run of the tool or of the loader is open, the tool
SHALL send no request, write its fetch job with the error `already_running` and no file entry,
and exit with the code 3.

In the Azure build a timer SHALL start the tool once a day, at 01:00 UTC (a setting). It SHALL
start `python -m app.cli.load` after the tool when the exit code of the tool is 0 or 1, and not
when it is 2 or 3. `python -m app.adapters.sharepoint.scheduled` does both in this order: it is
the command of the timer. Version C has no timer. There, and on an engineer's machine, the
engineer starts both.

#### Scenario: The loader is at work

- **WHEN** a run of the loader is open and the tool starts
- **THEN** the transport records no request, the fetch job has the error `already_running`, and
  the exit code is 3

#### Scenario: The folder could not be read

- **WHEN** the tool ends with the exit code 2 under the schedule
- **THEN** the schedule does not start the loader
