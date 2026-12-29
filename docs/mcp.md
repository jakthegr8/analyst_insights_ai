# Guide: the tools for AI agents (MCP)

An AI agent can find the published reports and ask questions on them through four read-only tools.
The tools speak MCP (Model Context Protocol) over Streamable HTTP, at one address:

```text
https://<your application>/mcp
```

An application of a person, or a script, can also use the HTTP API: [api.md](api.md). For an agent,
take these tools: they are smaller, and they give less out (section 4).

## 1. Get a token

Each agent works for one person and reads what that person may read. An administrator makes the
token with the account tool, with the settings of the live environment
([deployment.md](deployment.md), section 4):

```bash
uv run python -m app.cli.accounts agent-token --by "Engineer A" p05
```

It prints the token once and stores only its hash. The token:

- ends after 90 days (`AIA_AGENT_TOKEN_DAYS`);
- ends when a new one is made, and when the account is reset, locked or removed;
- ends at once with `agent-token-revoke --by "Engineer A" p05`.

Treat the token as a password: whoever holds it reads the research as that person. Keep it in the
secret store of the agent, never in a file of a repository. The tools take it from the header
`Authorization: Bearer <token>` only, never from the address.

## 2. Connect a client

Put the token in the variable `AIA_TOKEN` first. This reads it without showing it:

```bash
read -rs AIA_TOKEN && export AIA_TOKEN
```

**Claude Code**

```bash
claude mcp add --transport http analyst-insights "https://<your application>/mcp" --header "Authorization: Bearer $AIA_TOKEN"
```

**Claude API** (the MCP connector, in beta)

```python
import os

import anthropic

reply = anthropic.Anthropic().beta.messages.create(
    model="claude-opus-5-6",
    max_tokens=2000,
    messages=[{"role": "user", "content": "What is our target on ZZRL, and what drives it?"}],
    mcp_servers=[
        {
            "type": "url",
            "url": "https://<your application>/mcp",
            "name": "analyst-insights",
            "authorization_token": os.environ["AIA_TOKEN"],
        }
    ],
    tools=[{"type": "mcp_toolset", "mcp_server_name": "analyst-insights"}],
    betas=["mcp-client-2025-11-20"],
)
```

**OpenAI API** (Responses)

```python
import os

import openai

reply = openai.OpenAI().responses.create(
    model="<a model that takes MCP tools>",
    input="What is our target on ZZRL, and what drives it?",
    tools=[
        {
            "type": "mcp",
            "server_label": "analyst-insights",
            "server_url": "https://<your application>/mcp",
            "headers": {"Authorization": f"Bearer {os.environ['AIA_TOKEN']}"},
            "require_approval": "never",  # every tool only reads
        }
    ],
)
```

**Any other client** needs Streamable HTTP and a fixed `Authorization` header. A client that signs
in only with OAuth cannot connect yet: the application has no OAuth sign-in. Check this first for
the chat applications of a provider and for the agent platform of a firm.

**With curl**, to test a token:

```bash
curl -s "https://<your application>/mcp" \
  -H "Authorization: Bearer $AIA_TOKEN" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_reports","arguments":{}}}'
```

The reply is one server-sent event. Its `data` line holds the JSON. The server keeps no MCP
session, so a call needs no `initialize` before it.

## 3. The tools

| Tool | Arguments | Gives |
|---|---|---|
| `find_company` | `text`: a name or a ticker, 2 to 60 characters | Up to 10 companies that have a report: `company_key`, `name`, `ticker` |
| `list_reports` | All optional: `company_key`, `title` (words of it), `published_from`, `published_to` (`2025-09-01`), `page` | `total` and 25 reports a page, newest first |
| `get_report_summary` | `document_id`, from `list_reports` | The stored summary, the rating and the target that the report states with their pages, the analysts, a newer report if there is one, and `link` |
| `ask_research` | `question`: one complete question in English, up to 2,000 characters | An answer from the reports, or a decline |

The first three are lookups and run no model. `ask_research` runs the same steps and checks as a
question in the web application and takes some seconds: give the client a time limit of a minute or
more. Each call is a new conversation, so a follow-up must name its subject again.

An answer of `ask_research`:

```json
{
  "status": "answered",
  "label": "AI-generated summary, not a research report. Verify against the source.",
  "parts": [
    { "text": "We raise our target to $38.00 from $36.00.", "citations": [1], "labels": [] }
  ],
  "sources": [
    {
      "no": 1,
      "document_id": "RPT000124",
      "title": "ZZRL: Target raised after the September traffic data",
      "published_at": "2025-09-26T06:00:00Z",
      "page_from": 2,
      "page_to": 2,
      "label": null,
      "newer_report_id": null,
      "link": "https://<your application>/#/reports/RPT000124"
    }
  ]
}
```

- `status` is `answered` or `declined`. A decline has one part, which says why, and no source.
- `citations` are the numbers `no` of the sources.
- `labels` warn about a part. `stale_number`: the rating or the target differs from the current one
  of the coverage list. `older_evidence`, `calculated`, `partial` and `mixed_attribution` are the
  others.
- `newer_report_id` names a newer report on the subject, if there is one.
- `link` opens the report in the web application, after the person signs in there.

An agent that uses an answer keeps the `label`, the citations and the dates. It does not fill a
decline from its own knowledge. The server gives these rules to the client as its instructions.

## 4. What the tools never give

- They change nothing: no tool writes, and none reads the conversations of a person.
- No reply says that a company is restricted. It reads as if nothing was found.
- No reply holds a passage, a quote or the file of a report. It gives the stored summary, checked
  sentences and links.
- No report outside the role of the person is listed, opened or used for an answer.

A cited report can be one that the tools or the web application will not open for the person. An
answer can then hint that such a report exists.

What the tools give goes to the provider of the agent. Before a person connects an agent to real
reports, compliance approves that provider and its rules on keeping data.

## 5. Limits and errors

| What happens | Reply |
|---|---|
| No token, or one that is unknown, replaced, revoked or too old | HTTP 401, `not_signed_in` |
| A body over 64 KiB | HTTP 413, `invalid_request` |
| More than 10 questions a minute or 500 a day for one person, with those in the web application | A tool error: "Too many questions. Try again in N seconds." |
| A report that does not exist or cannot be shown | A tool error: "No report with this identifier can be shown." |
| An argument that is not valid | A tool error that names the argument |
| A model or search service that is down | `declined`, with the text of a service problem |

A tool error has HTTP status 200 and `isError: true` in the result.

Each question leaves the same record as one of the web application, under the account of the
person. The record does not say that an agent asked. The `request` line of the log has the route
`/mcp` and the `user_key`.

## 6. Try it on the sample data

```bash
./run_fakes.sh
```

On the machine itself, `http://127.0.0.1:8000/mcp?as=p01` takes a sample account in place of a
token. This works for the invented sample data only, and never on a deployed application:

```bash
claude mcp add --transport http analyst-insights-sample "http://127.0.0.1:8000/mcp?as=p01"
```

The code is `app/mcp_server.py`. The rules of the token:
[specs/03-accounts-and-sessions.md](specs/03-accounts-and-sessions.md).
