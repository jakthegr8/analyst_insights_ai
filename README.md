# Analyst Insights AI

A research assistant: a Python server (FastAPI) and an Angular front end. This is a proof of
concept that runs on invented sample data. The specifications are in `docs/specs/`, and the
contracts that every part keeps to are in `docs/contracts.md` and `contracts/`.

## Demo videos

Three narrated videos, with subtitles. The figures on the loaded reports are those of 27 December
2026. The figures on the quarterly results and on the code in the technical view are those of 29
December. Its answer times are from 26 to 28 December. The results of the golden questions are
older: 24 to 26 December. The questions on ratings ran with a coverage list; they did not run with
ratings from the reports only.

- Business view, 17 minutes: the problem, the app in use, eight workflows, how your own AI
  connects through MCP, why an answer can be trusted, and the status. The app demo in it was
  recorded on 29 December and runs on public research reports. The repository holds invented sample
  data only.
- Technical view, 23 minutes: the architecture, the Azure resources, how a report is loaded, how
  quarterly results are read, search, the answer checks, the web app, the tools for AI agents,
  measured performance, code quality, cost, security and tests.
- Code walkthrough, 13 minutes: the code file by file, from a question to a checked answer, how
  your own AI connects through MCP, how a report is loaded, and the tests. The code is that of
  commit `368bbbf`.

[![The first picture of the technical view: Analyst Insights AI](docs/demo-video.jpg)](https://github.com/jakthegr8/analyst_insights_ai/releases/tag/demo-video-1)

The video files are on the
[release page](https://github.com/jakthegr8/analyst_insights_ai/releases/tag/demo-video-1).

## Install

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.12), Node 20 or 22 with npm
(`web/.nvmrc`), and Google Chrome for the browser tests.

    uv sync
    (cd web && npm ci)

## Check

One command runs every check: Python lint (ruff), type check (mypy) and tests (pytest), then
for the front end the lint, the unit tests, the production build, and the end-to-end tests in
Chrome on the fakes.

    ./check.sh

It installs what is missing and stops at the first step that fails.

To list the scenarios of a specification that no test carries the name of yet:

    uv run python -m tests.contract.scenarios 02 09

To write `docs/specs-review.html` again after a change to a specification (the gate fails when
the page is old):

    uv run python -m tests.contract.specs_review

The application serves `docs/mcp.md` and `docs/api.md` at `/guides/mcp.html` and
`/guides/api.html`. To write the two pages again after a change to a guide:

    uv run python -m tests.contract.guides

## Run on the fakes

    (cd web && npm run build)
    ./run_fakes.sh

Then open http://127.0.0.1:8000. The application works on a copy of `fixtures/store/` in
`data/store` and calls no outside service. `FRESH=1 ./run_fakes.sh` starts from a new copy;
`PORT=9000 ./run_fakes.sh` takes another port.

For work on the front end, `(cd web && npm start)` serves it on http://localhost:4200 with
reload, and passes API calls to the application on port 8000.

Two pages for people, to open in a browser: `docs/user-guide.html` explains each screen, and
`docs/manual-test-cases.html` holds the test cases to do by hand. It keeps the results of the tester.

## Use it from another program

- An AI agent: four read-only tools over MCP at `/mcp`, with a token for each person. Guide, with
  the set-up of each client: `docs/mcp.md`. On the sample data:
  `claude mcp add --transport http analyst-insights "http://127.0.0.1:8000/mcp?as=p01"`.
- A script: the HTTP API of the web application. Guide: `docs/api.md`.

## Deploy to Azure

    infra/azure/deploy.sh --plan
    infra/azure/deploy.sh

The first shows what would change in Azure and changes nothing. The second creates the Azure
services of the proof of concept and the web application, then deploys the code. The guide, with
the regions, the quotas, the settings and the move to another region: `docs/deployment.md`. What
runs today, with its measured cost and speed: `docs/azure-stack.md`, section 8.7.

## Copy reports from SharePoint

    uv run python -m app.adapters.sharepoint.fetch
    uv run python -m app.adapters.sharepoint.scheduled

The first copies the report files of one SharePoint folder to `raw/reports/` of the file store,
and a valid publishing record to `raw/metadata/`. It only reads from SharePoint. The second runs
the first and then the loader: it is what a daily timer starts. The timer is not built yet.

The environment names the folder (`SHAREPOINT_DRIVE_ID`, `SHAREPOINT_FOLDER`) and the sign-in: an
app registration with a certificate (`AZURE_TENANT_ID`, `AZURE_CLIENT_ID`,
`AZURE_CLIENT_CERTIFICATE_PATH`) or, in Azure, the managed identity of the job. The tool uses no
client secret and no sign-in of a person. A tenant administrator first gives the identity
`Sites.Selected` with the role `read` on the one site. The rules:
`docs/specs/12-sharepoint-intake.md`.

## Read the results releases of companies

    uv run python -m app.adapters.sec.fetch --match companies.jsonl
    uv run python -m app.adapters.sec.fetch --companies companies.jsonl --dry-run
    uv run python -m app.adapters.sec.fetch --companies companies.jsonl

The first writes a list of our companies, each with the company of the SEC that it seems to be. Check
each line and delete the wrong ones. The second counts the new releases. The third reads them for the
results screens, with one call of the model for each. `SEC_CONTACT` holds a contact, such as an
e-mail address, which the SEC asks for in each request. The rules: `docs/specs/18-releases.md`.

## Layout

| Path | What it holds |
| --- | --- |
| `app/` | The server. `app/main.py` builds it and is, with `app/adapters/`, the only place that names an adapter. |
| `contracts/` | The schemas, the API description and the ports. Read-only for a build session. |
| `eval/` | The question set and its grader, and the guide to the acceptance run and the recall test (`eval/README.md`). |
| `fixtures/` | The invented sample data, and the program that builds it (`fixtures/README.md`). |
| `infra/azure/` | The Terraform files of the Azure resources, and the script that deploys (`docs/deployment.md`). |
| `tests/` | The Python tests. `tests/contract/` holds the contract tests. |
| `web/` | The Angular workspace. `web/e2e/` holds the end-to-end tests. |

Who owns which file is in `docs/contracts.md`, section 9. In `web/e2e/`, the folder `smoke/`
belongs to the skeleton, `ask/` to session S7 and `reports/` to session S8.

After a change of `contracts/openapi.yaml`, run `(cd web && npm run api:types)` to write the
TypeScript types of the API again. After a change of `fixtures/reports.py`, run
`uv run python -m fixtures.build`.
