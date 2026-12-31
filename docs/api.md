# Guide: the HTTP API

The API that the web application uses. A script can use it as well, signed in as a person
([openapi.yaml](../contracts/openapi.yaml) has the full contract, with every field). The live
application serves no description of the API. To connect an AI agent, use
[the tools for AI agents (MCP)](mcp.md): they need no session, and they give no text of a report
beyond its summary.

The contract can still change with the web application: there is no version in the paths.

## 1. Sign in

Sign-in is a session cookie. There is no API key, and the token of an agent does not open the API.
Each request that is not a `GET` also needs the header `X-XSRF-TOKEN` with the value of the cookie
`XSRF-TOKEN`. The first `GET /api/session` replies 401 and sets that cookie; the sign-in changes it.

```bash
APP="https://<your application>"
JAR="$(mktemp)"
xsrf() { awk '$6 == "XSRF-TOKEN" { print $7 }' "$JAR"; }

curl -s -o /dev/null -c "$JAR" "$APP/api/session"
read -r NAME; read -rs PASSWORD
jq -n --arg n "$NAME" --arg p "$PASSWORD" '{sign_in_name: $n, password: $p}' |
  curl -s -b "$JAR" -c "$JAR" -H "X-XSRF-TOKEN: $(xsrf)" -H "Content-Type: application/json" \
    -d @- "$APP/api/session"
```

The cookie file is as secret as the password. A session ends after 30 minutes without a request,
after 8 hours, and when the application restarts: a request then replies 401, and the script signs
in again. With a temporary password every path but the session paths replies 403
`password_change_required`. Change it first, in the web application.

Sign out at the end:

```bash
curl -s -X DELETE -b "$JAR" -H "X-XSRF-TOKEN: $(xsrf)" "$APP/api/session"; rm "$JAR"
```

## 2. Find reports

```bash
curl -s -b "$JAR" "$APP/api/companies?q=rail"
curl -s -b "$JAR" "$APP/api/reports?company=ZZRL:XZZA&published_from=2025-09-01&page_size=10"
curl -s -b "$JAR" "$APP/api/reports/RPT000123"
curl -s -b "$JAR" -o report.pdf "$APP/api/reports/RPT000123/file"
```

`listReports` also takes `research_area`, `doc_kind`, `report_reason`, `sector`, `industry`,
`subject`, `frequency`, `series`, `region`, `analyst`, `name`, `published_to` and `page`.
`GET /api/reports/facets` gives the values of the filters. These calls run no model.

## 3. Ask a question

A question takes two calls. The first starts the turn and replies 202 at once:

```bash
TURN="$(curl -s -b "$JAR" -H "X-XSRF-TOKEN: $(xsrf)" -H "Content-Type: application/json" \
  -d '{"origin": "ask", "question": "What is our target on ZZRL?", "suggestions": false}' \
  "$APP/api/turns" | jq -r .turn_id)"
```

The second follows the answer as server-sent events, until `done` or `failed`:

```bash
curl -sN -b "$JAR" "$APP/api/turns/$TURN/events"
```

| Event | Data |
|---|---|
| `status` | `step`: what runs now |
| `source_line` | One line on what was searched |
| `source` | A source, before the first block that cites it |
| `block` | One checked sentence, table row or notice, with `citations` |
| `decline` | Why there is no answer |
| `suggestions` | Up to 3 follow-up questions |
| `done` | The whole turn. A script that shows no progress needs only this one |
| `failed` | The turn has no record. Ask again |

After a lost connection, send the header `Last-Event-ID` with the last `id` to go on from there.
`GET /api/turns/<turn_id>` gives a turn that has ended.

Fields of the request:

- `conversation_id`: from the reply of an earlier question, for a follow-up. Left out, a new
  conversation starts.
- `scope`: `{"document_id": "RPT000123"}` limits the question to one report.
- `action`: `summary_short` or `summary_long`, with a `scope` and no `question`, gives a summary.
  `topic_search`, with a `question`, finds reports on a topic.

Show the `label` of the turn, the sources and the dates with each answer.

## 4. All operations

| Path | Methods | For |
|---|---|---|
| `/healthz` | `GET` | Does the application run? No sign-in |
| `/api/session` | `GET`, `POST`, `DELETE` | Who is signed in, sign in, sign out |
| `/api/session/password` | `POST` | Change the own password |
| `/api/turns` | `POST` | Ask a question, ask for a summary, search by topic |
| `/api/turns/{turn_id}` | `GET` | One own turn |
| `/api/turns/{turn_id}/events` | `GET` | The answer as a stream |
| `/api/turns/{turn_id}/feedback` | `POST` | Rate the answer |
| `/api/turns/{turn_id}/copy` | `POST` | Record that the answer was copied |
| `/api/turns/{turn_id}/suggestions` | `POST` | Follow-up suggestions for a turn asked without them |
| `/api/conversations` | `GET` | The own conversations |
| `/api/conversations/{conversation_id}` | `GET`, `DELETE` | One own conversation |
| `/api/starters` | `GET` | First questions for a screen |
| `/api/companies` | `GET` | Find a company |
| `/api/reports` | `GET` | Find reports |
| `/api/reports/facets` | `GET` | The values of the filters |
| `/api/reports/{document_id}` | `GET` | One report with its summary and key facts |
| `/api/reports/{document_id}/file` | `GET` | The PDF |
| `/api/coverage` | `GET` | The coverage list with ratings and targets. No row when no list is loaded: ratings then come from the reports, by a question |
| `/api/results` | `GET` | The quarterly results of each company with a report on the quarter. `quarter`: such as `2025-Q3`; left out, the quarter that most of the newest reports are on. `mine=true`: only the companies that the person follows, also those with no report |
| `/api/results/{document_id}` | `GET` | The results that one report states, each with its place in the report |
| `/api/brief` | `GET` | What is new on the companies of the person |
| `/api/my-list` | `GET`, `PUT` | The companies that the person follows |
| `/api/notes` | `GET`, `POST` | The own notes, and a new one: a text, a PDF or a recording, as a form |
| `/api/notes/{note_id}` | `GET`, `PUT`, `DELETE` | One own note. A deleted note is erased after 30 days |
| `/api/notes/{note_id}/restore` | `POST` | Bring a deleted note back |
| `/api/notes/{note_id}/file` | `GET` | The PDF or the sound of a note |
| `/api/models` | `GET`, `POST` | The own NAV models of a mine, and a new one |
| `/api/models/{model_id}` | `GET`, `PUT`, `DELETE` | One own model with its result, and the inputs that wait |
| `/api/models/{model_id}/proposals` | `POST` | Look for the inputs in the own notes. Nothing is approved by it |
| `/api/models/{model_id}/workbook` | `GET` | The model as an Excel file with its formulas |
| `/api/drafts` | `GET`, `POST` | The own report drafts, and a new one from a model |
| `/api/drafts/{draft_id}` | `GET`, `DELETE` | One own draft |
| `/api/drafts/{draft_id}/file` | `GET` | The draft as a Word file |
| `/api/speech` | `POST` | Read a text aloud |
| `/api/speech/transcription` | `POST` | The words of a recording |

## 5. Errors and limits

Every error has one form. `code` is for the program, `message` for the person:

```json
{ "error": { "code": "rate_limited", "message": "Too many requests. Try again later." } }
```

| Status | Codes | What to do |
|---|---|---|
| 401 | `not_signed_in`, `sign_in_failed` | Sign in. Five wrong passwords in a row lock the account for 15 minutes |
| 403 | `xsrf_failed`, `password_change_required`, `list_not_editable`, `restricted` | Send the header, or change the password. The last two are final |
| 404 | `not_found` | It does not exist, or it belongs to another person |
| 413, 422 | `invalid_request` | Correct the request. The largest body is 64 KiB, for a recording 1 MiB |
| 429 | `rate_limited` | Wait for the seconds of `Retry-After`. The limits: 10 questions a minute, 500 a day |
| 500, 503 | `service_problem` | Try again in a few minutes |

Each reply has the header `X-Request-Id`. Give it with a report of a fault: the log has the same
identifier ([specs](specs/) has the rules behind the paths).
