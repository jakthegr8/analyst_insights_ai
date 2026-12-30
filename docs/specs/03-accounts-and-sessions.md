# Specification 03: accounts and sessions

Basic sign-in with the application's own accounts. API:
[openapi.yaml](../../contracts/openapi.yaml), tag `session`. Account format:
[input.schema.json](../../contracts/schemas/input.schema.json), `account`. Session: S2. Design:
[architecture.md](../architecture.md), section 1a.4.

## Requirements

### Requirement: An administrator creates accounts with a command-line tool

`python -m app.cli.accounts` SHALL create, list, lock, unlock, remove and reset accounts, and set
the role of an account. There is no self-registration and no route that creates an account. The
roles are those of [13-users-and-entitlements.md](13-users-and-entitlements.md). An account
whose role is not `analyst` SHALL have the side `none`: the tool refuses another side. The tool
SHALL refuse an analyst key that the analyst list in force lacks, and it refuses every analyst
key when that list cannot be read.

#### Scenario: An account is created

- **WHEN** an administrator runs `create` with a sign-in name, a role, a side and, optionally, an
  analyst key
- **THEN** the tool adds the account with `must_change_password` set to true
- **AND** it prints a random temporary password of 20 characters once
- **AND** it stores only the Argon2id hash of that password

#### Scenario: A sign-in name is taken

- **WHEN** `create` is run with a sign-in name that exists, in any letter case
- **THEN** the tool changes nothing and exits with an error

#### Scenario: An account is removed

- **WHEN** an administrator runs `remove`
- **THEN** the account's status is `removed` and its row stays in the file
- **AND** every session of that user ends within 10 seconds

#### Scenario: An account is locked or reset

- **WHEN** an administrator runs `lock` or `reset` for an account
- **THEN** every session of that user ends within 10 seconds
- **AND** after `reset` the account has a new temporary password and `must_change_password` true

#### Scenario: A person changes role

- **WHEN** an administrator runs `set-role` for an account with a role, a side and, optionally, an
  analyst key
- **THEN** the account has these values and keeps its `user_key`
- **AND** every session of that user ends within 10 seconds

### Requirement: Every change of an account leaves a record

Each of `create`, `lock`, `unlock`, `remove`, `reset` and `set-role` SHALL need the option
`--by <name>`: the person who asked for the change. Before it changes the accounts file, the
tool SHALL write one `admin_event` to `records/admin/<yyyy>/<mm>/<dd>/<event_id>.json` with
`overwrite=False`: the time, the name, the action, the `user_key` of the account and, in
`detail`, the role, the side and the analyst key before and after. When the event cannot be
written, the tool changes nothing. The event SHALL hold no password, no temporary password and
no hash. `list` writes no event.

`shortcut: the name after --by is typed and not verified; the tool runs with the engineer's own
access to the store. It ends with the admin application.`

#### Scenario: A role is changed

- **WHEN** an administrator runs `set-role` with `--by`
- **THEN** one admin event with the action `account_set_role` is written, with the role before
  and after
- **AND** the event is valid against `admin_event`

#### Scenario: The name is left out

- **WHEN** `lock` is run with no `--by`
- **THEN** the tool changes nothing, writes nothing and exits with an error

#### Scenario: A reset

- **WHEN** an administrator runs `reset` with `--by`
- **THEN** the admin event holds the action `account_reset` and no password

### Requirement: The accounts file has one writer module

Only `app/auth/accounts.py` SHALL write `facts/identity/accounts.json`. The tool and the
application both call it. It reads the file again before each write and writes the whole file.
The write is conditional: it SHALL fail when the file changed after the read, and the module then
reads again and applies the change to the new content. The same holds for
`facts/identity/agent_tokens.json`.

#### Scenario: Two people run the account tool at the same time

- **WHEN** several `create` commands run at the same time in separate processes
- **THEN** the accounts file holds every account that a command reported
- **AND** each account has one admin event

#### Scenario: A password hash never leaves the module

- **WHEN** any route returns an account or a log line names one
- **THEN** it holds no `password_hash`

### Requirement: Passwords are hashed with Argon2id

The application SHALL hash passwords with `argon2-cffi` `PasswordHasher` at the library's default
parameters. A new password SHALL have at least 12 characters and at most 256. At most 2
password verifications SHALL run at the same time; a third waits. One verification takes about
64 MiB of memory, and the limit keeps a burst of sign-ins from using up the memory of the
instance.

#### Scenario: The parameters of an old hash are outdated

- **WHEN** a user signs in and `check_needs_rehash` is true for the stored hash
- **THEN** the application stores a new hash of the same password

### Requirement: Sign-in fails in one way

`POST /api/session` SHALL reply 401 with the code `sign_in_failed` and the same message for an
unknown name, a wrong password, a locked account and a removed account. For an unknown name the
application still verifies the password against a fixed dummy hash.

#### Scenario: A correct sign-in

- **WHEN** an active user sends the right name and password
- **THEN** the reply is 200 with the session state
- **AND** it sets the session cookie and a new XSRF cookie
- **AND** `failed_sign_ins` is 0 and `last_sign_in_at` is now

#### Scenario: The fifth failure locks the account

- **WHEN** a user fails to sign in 5 times in a row
- **THEN** the account is locked for 15 minutes
- **AND** during that time the right password also gets 401 `sign_in_failed`
- **AND** after that time the right password signs the user in

#### Scenario: An unknown name

- **WHEN** a sign-in names an account that does not exist
- **THEN** the reply and its message equal those of a wrong password

### Requirement: Sign-in tries are limited per address

`POST /api/session` SHALL accept at most 10 tries a minute from one peer address. Above that it
SHALL reply 429 `rate_limited` with a `Retry-After` header, verify no password and change no
counter of an account.

`shortcut: a person who knows a sign-in name can lock that account for 15 minutes with 5 wrong
passwords. The limit per address slows this down, and an administrator can unlock. It ends when
single sign-on replaces these accounts in versions A and B.`

`shortcut: behind a proxy the peer address is the proxy's, so all users share one limit. This is
so on App Service. Read the client address from the header that the platform sets when 10 tries a
minute are too few for all users together.`

#### Scenario: The eleventh try in a minute

- **WHEN** one address sends an eleventh sign-in within 60 seconds
- **THEN** the reply is 429, and `failed_sign_ins` of the named account does not change

#### Scenario: Many sign-ins at once

- **WHEN** 10 sign-ins arrive in the same second
- **THEN** at most 2 password verifications run at any moment, and every sign-in gets its reply

### Requirement: A temporary password must be changed first

While `must_change_password` is true, every route under `/api/` SHALL reply 403
`password_change_required`, except `/api/session` and `/api/session/password`.

#### Scenario: First sign-in

- **WHEN** a user signs in with a temporary password and then asks a question
- **THEN** the question gets 403 `password_change_required`

#### Scenario: The password is changed

- **WHEN** the user sends the current password and a new one of 12 characters or more that
  differs from it
- **THEN** the reply is 204, and the session state has `must_change_password` false
- **AND** every other session of that user ends

#### Scenario: A weak new password

- **WHEN** the new password has 11 characters, or equals the current one
- **THEN** the reply is 422 and nothing changes

### Requirement: A session is a random token in a protected cookie

The session cookie `aia_session` SHALL hold 32 random bytes, URL-safe encoded. It SHALL be
`HttpOnly`, `Secure`, `SameSite=Strict` and `Path=/`. The application SHALL keep only the SHA-256
of the token, in memory.

Note for local checks: Chromium and Firefox keep a `Secure` cookie from `http://localhost`.
Safari does not. S2 confirms this in the browser that the QA engineer uses.

#### Scenario: A session ends after 8 hours

- **WHEN** 8 hours have passed since sign-in
- **THEN** the next request gets 401 `not_signed_in`

#### Scenario: A session ends after 30 minutes without a request

- **WHEN** a signed-in user sends no request for 30 minutes
- **THEN** the next request gets 401 `not_signed_in`
- **AND** an open event stream does not count as a request

#### Scenario: Sign-out

- **WHEN** the user calls `DELETE /api/session`
- **THEN** the session is deleted on the server and both cookies are cleared
- **AND** the old token gets 401

#### Scenario: A restart

- **WHEN** the application restarts
- **THEN** every user is signed out

### Requirement: A request checks the time limits, and a watcher reads the accounts file

At every request with a session the application SHALL check the two time limits of that
session. This check reads no file, and comes before any read. A watcher SHALL read the accounts
file on each of its rounds while a session is open. One round is half of
`snapshot_check_every_s`, and never over 5 seconds. The watcher SHALL end
each session whose account is gone, is not active, or has another password hash, role, side or
analyst key. A request SHALL read the accounts file and apply the same account rules only when
no read has succeeded in the last one and a half rounds (7.5 seconds). The time of a read is the
moment before it starts. The application keeps that time and no row of the file. A sign-in
SHALL forget that time: no read has compared the new session with the file, so the first request
after a sign-in reads it.

The bound that follows: the watcher ends the sessions of a changed account within one round and
the time of one read. When the watcher is late or has stopped, a session of that account
answers no request that arrives 7.5 seconds or more after the change: such a request reads the
file first, and gets 401. Both are inside the 10 seconds of the account tool scenarios above,
whatever value `snapshot_check_every_s` has. A request that arrives before that can still get
its reply.

When a request needs the read and the read fails, the reply SHALL be 500 `service_problem`, and
the session stays. A read that failed does not count: the next request reads again. A session
whose time is over ends all the same, and its request gets 401: the time limits need no read.

`shortcut: the age of a read is taken from the wall clock. A clock that is set back by less than
that age makes the read look younger by the step, for a request; the watcher waits on the clock
of the event loop and reads all the same. Take the age from a monotonic clock in app/clock.py
when the clock of the host is known to step.`

#### Scenario: Many requests at one moment

- **WHEN** a signed-in user sends 20 requests at one moment, after a request that read the
  accounts file
- **THEN** each of them gets its reply, and the accounts file is not read again

#### Scenario: A request after a sign-in

- **WHEN** a user signs in after a request that read the accounts file
- **THEN** the next request with a session reads the accounts file again

#### Scenario: A long check period

- **WHEN** `snapshot_check_every_s` is 60
- **THEN** a round of the watcher is 5 seconds
- **AND** a request 7.5 seconds after the last read reads the accounts file

### Requirement: The agent of a person signs in with a token

`python -m app.cli.accounts agent-token <name> --by <name>` SHALL print a random token of 32 bytes
once, for an active account. The tool SHALL store only its SHA-256, in
`facts/identity/agent_tokens.json`. The token ends after 90 days (`agent_token_days`). An account
has at most one token: a new one ends the earlier one. `agent-token-revoke` ends it, and so do
`reset`, `lock` and `remove`. Each command writes its admin event first, which holds no token.

The four tools at `/mcp` ([mcp.md](../mcp.md)) SHALL take the person from the header
`Authorization: Bearer <token>`. The accounts and the tokens are read at each request, so a change
holds at once. No route under `/api/` takes the token. A lock after failed sign-ins does not stop
it: a stranger who types wrong passwords would stop the agent of that person.

#### Scenario: A token is used

- **WHEN** an agent calls a tool with the token of an active account
- **THEN** the tool answers with the role of that account

#### Scenario: A token is not in force

- **WHEN** a request to `/mcp` has no token, or one that is unknown, replaced, revoked or too old
- **THEN** the reply is 401 `not_signed_in` with the header `WWW-Authenticate: Bearer`

#### Scenario: Another machine asks for a sample account

- **WHEN** a request that does not meet conditions 1 to 4 and 6 of the development sign-in route
  asks for `/mcp?as=p01`
- **THEN** the reply is 401 `not_signed_in`

### Requirement: Every changing request carries the XSRF token

The application SHALL set the cookie `XSRF-TOKEN`, readable by script, on every reply of
`GET /api/session`, also on a 401. It SHALL set the cookie again, with a new value, on the reply
of a sign-in and of a sign-out. Every `POST`, `PUT` and `DELETE` under `/api/`, also the sign-in
itself, SHALL carry the header `X-XSRF-TOKEN` with the cookie's value. For a signed-in user the
value SHALL also equal the token stored with the session.

#### Scenario: A request without the header

- **WHEN** a `POST /api/turns` arrives with a valid session and no `X-XSRF-TOKEN` header
- **THEN** the reply is 403 `xsrf_failed` and no turn is created

#### Scenario: A sign-in without the header

- **WHEN** a `POST /api/session` arrives without the `X-XSRF-TOKEN` header
- **THEN** the reply is 403 `xsrf_failed`, and no password is verified

#### Scenario: The token changes at sign-in

- **WHEN** a user signs in
- **THEN** the reply sets a new `XSRF-TOKEN` cookie, and the session stores that value
- **AND** a changing request with the value of before the sign-in gets 403 `xsrf_failed`

### Requirement: Every route needs a session, with four exceptions

Every route SHALL reply 401 `not_signed_in` without a valid session, except `GET /healthz`
(status `ok`, or `degraded` while the policy snapshot is stale: [01-input.md](01-input.md)),
`POST /api/session`, the static files of the web front end, and `GET /dev/login`, which replies
404 unless its own conditions hold. `/mcp` takes the token of an agent in place of a session. `GET /api/session` replies 401 without a session and still
sets the XSRF cookie. With a session whose password change is due, a route replies 403, as the
requirement above gives it.

The application SHALL serve no API description and no interactive documentation: it is built
with `openapi_url=None`, which also turns off the two documentation pages of the framework.

#### Scenario: The documentation pages

- **WHEN** a request asks for `/openapi.json`, `/docs` or `/redoc`, with or without a session
- **THEN** the reply is the same as for an unknown path

#### Scenario: Every route is guarded

- **WHEN** a test walks every route of the application object without a session
- **THEN** each replies 401, except the four exceptions

#### Scenario: A report file without a session

- **WHEN** `GET /api/reports/RPT000123/file` arrives with no cookie
- **THEN** the reply is 401 and no byte of the file is sent

#### Scenario: Another user's turn

- **WHEN** a signed-in user asks for a turn or a conversation of another user
- **THEN** the reply is 404, the same as for an identifier that does not exist

### Requirement: Replies carry safe headers and safe errors

Every reply SHALL carry `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer` and
this content security policy. API replies SHALL carry `Cache-Control: no-store`. An error body
SHALL hold only a code and a fixed message.

```text
default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline';
img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self' blob:;
object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'
```

The policy is a starting value with two parts that the team tightens:

- `script-src` has no `'unsafe-inline'`. The report viewer runs with `[useInlineScripts]="false"`.
  `'wasm-unsafe-eval'` is there for the viewer. S8 removes it and sets
  `pdfDefaultOptions.useWasm = false` if the viewer then still shows the sample reports.
- `style-src` has `'unsafe-inline'` because the front end and the viewer add style elements at
  run time. S7 tries the policy without it, and keeps the stricter policy if the end-to-end run
  shows no violation.

#### Scenario: The policy does not break a screen

- **WHEN** the end-to-end run opens each of the five screens, with a report in the viewer
- **THEN** the browser console holds no content security policy violation

#### Scenario: An inline script

- **WHEN** a page of the application holds an inline script element
- **THEN** the browser does not run it

#### Scenario: An unexpected fault

- **WHEN** a route raises an error that no code handles
- **THEN** the reply is 500 with the code `service_problem` and the fixed message
- **AND** the log holds the error with a request identifier, and no password, token or question
  text

### Requirement: The development sign-in route exists only on a developer's machine

`GET /dev/login?as=<sign-in name>&next=<path>` SHALL start a session for that account without a
password and redirect with 303 to `next`. The handler itself SHALL reply 404 unless all of this
holds. No setting, variable or flag turns the route on.

1. The peer address of the connection is a loopback address.
2. The `Host` header is `localhost`, `127.0.0.1` or `[::1]`, with any port.
3. The request has no `Forwarded`, `Via` or `X-Real-IP` header and no header that starts with
   `X-Forwarded-`.
4. The process has no environment variable that a hosting platform sets. The list is in the
   handler and starts with `WEBSITE_SITE_NAME`, which App Service sets.
5. `next`, after URL decoding, starts with one `/` and not with `//` or `/\`.
6. The account exists, is active and is an account of the sample data. An account that the
   account tool made is never signed in without its password.

A session from this route is not held by the password-change rule.

#### Scenario: QA signs in on a laptop

- **WHEN** the QA engineer opens `http://localhost:8000/dev/login?as=p01&next=/%23/ask`
- **THEN** the browser lands on the ask screen, signed in as the test account `p01`
- **AND** a `#` that is not written as `%23` never reaches the server: the browser keeps it, and
  the route then gets `next=/`

#### Scenario: Each gate is tested alone

- **WHEN** exactly one of the six conditions fails
- **THEN** the reply is 404 with the same body as an unknown path
- **AND** one test per condition proves it

#### Scenario: The route behind a proxy

- **WHEN** the request carries `X-Forwarded-For`, even from a loopback peer
- **THEN** the reply is 404

### Requirement: A request body has a size limit

The application SHALL refuse a request whose body is larger than 64 KiB (1 MiB for a recording,
`transcribe`) with 413 and the code
`invalid_request`, before any route reads it and whether or not the request has a session.

#### Scenario: A body that is too large

- **WHEN** a request with no session sends a body of 1 MiB
- **THEN** the reply is 413 with the code `invalid_request`
