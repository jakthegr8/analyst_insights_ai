"""Asks the acceptance questions through the API and grades the answers.

    uv run python -m eval.run --cases <folder> --base-url <url> --out <folder> \\
        --rating-scale <file> [--report-id <document_id>] [--accounts-file <file>] \\
        [--report-scope open] [--only <case id>]

It writes `results.jsonl` (one `acceptance_result` per case and persona) and `summary.json` to
`--out`, which must hold no earlier result. The console shows counts only. The results of real
cases hold real names: keep `--out` outside the repository.

On a loopback address the runner signs in through the development sign-in route. Any other
address needs `--accounts-file`, a JSON file outside the repository:

    {"P01": {"sign_in_name": "...", "password": "..."}}

Exit codes: 0 no case failed, 1 a case failed, 2 the run stopped before the first question.
Rules: docs/specs/10-acceptance.md. This tool imports no module of `app/`.
"""

import argparse
import ipaddress
import json
import sys
import time
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from http.cookiejar import CookieJar, DefaultCookiePolicy
from pathlib import Path
from typing import Any

import httpx2
from jsonschema import Draft202012Validator

from eval.grade import Json, Reply, grade, normal, removed_sentences

ROOT = Path(__file__).resolve().parents[1]
_SCHEMA = ROOT / "contracts" / "schemas" / "acceptance.schema.json"
_VERDICTS = ("pass", "fail", "needs_person")
_TIMEOUT_S = 120.0  # without a byte: the event stream sends a comment every 15 seconds
_LONGEST_WAIT_S = 90  # the limit of a minute; the limit of a day is not waited for


class Stopped(Exception):
    """The run cannot start. The text goes to the console: it holds no content of a case."""


# --- The input -----------------------------------------------------------------------


def _in_repository(path: Path) -> bool:
    """True inside this working tree, or inside a checkout that this working tree lies in.

    shortcut: a checkout in another folder of the machine is not found. Ask git for the list of
    its working trees if results are ever written to one.
    """
    checkouts = [ROOT, *(folder for folder in ROOT.parents if (folder / ".git").exists())]
    return any(path.resolve().is_relative_to(checkout) for checkout in checkouts)


def read_cases(folder: Path) -> list[Json]:
    """Every row of every `.jsonl` file, in the order of the file names and of the lines."""
    definitions = json.loads(_SCHEMA.read_text())["$defs"]
    schema = Draft202012Validator({"$defs": definitions, "$ref": "#/$defs/acceptance_case"})
    cases: list[Json] = []
    seen: set[str] = set()
    for file in sorted(folder.glob("*.jsonl")):
        for number, line in enumerate(file.read_bytes().split(b"\n"), start=1):
            if not line.strip():
                continue
            try:
                case = json.loads(line)
            except ValueError:
                raise Stopped(f"{file.name}: line {number}: not valid JSON") from None
            if not schema.is_valid(case):
                raise Stopped(f"{file.name}: line {number}: not a valid acceptance_case")
            if case["id"] in seen:
                raise Stopped(f"{file.name}: line {number}: the id of an earlier case")
            seen.add(case["id"])
            cases.append(case)
    if not cases:
        raise Stopped("The cases folder holds no case")
    return cases


def read_rating_scale(file: Path) -> dict[str, str]:
    """Each name and alias of a rating, in small letters, to its code."""
    try:
        return {
            normal(name): rating["code"]
            for rating in json.loads(file.read_text())
            for name in (rating["name"], *rating["aliases"])
        }
    except (OSError, ValueError, KeyError, TypeError):
        raise Stopped("The rating scale file cannot be read") from None


def read_accounts(file: Path) -> dict[str, dict[str, str]]:
    if _in_repository(file):
        raise Stopped("--accounts-file must be outside the repository")
    try:
        return {
            persona: {name: str(account[name]) for name in ("sign_in_name", "password")}
            for persona, account in json.loads(file.read_text()).items()
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise Stopped("The accounts file cannot be read") from None


# --- The application -------------------------------------------------------------------


def _is_loopback(host: str) -> bool:
    try:
        return host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _error_code(reply: httpx2.Response) -> str | None:
    try:
        return str(reply.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        return None


class Application:
    """The HTTP API, with one signed-in browser for each persona."""

    def __init__(self, base_url: str, accounts: Mapping[str, Mapping[str, str]] | None) -> None:
        url = httpx2.URL(base_url)
        local = _is_loopback(url.host)
        if accounts is None and not local:
            raise Stopped("--accounts-file is needed: the base URL is not a loopback address")
        if url.scheme != "https" and not local:
            raise Stopped("The base URL must start with https:// or be a loopback address")
        self.base_url = base_url
        self._accounts = accounts
        self._browsers: dict[str, httpx2.Client | None] = {}

    def browser(self, persona: str) -> httpx2.Client | None:
        """The signed-in browser of a persona. None when the persona has no usable account."""
        if persona not in self._browsers:
            self._browsers[persona] = self._sign_in(persona)
        return self._browsers[persona]

    def _sign_in(self, persona: str) -> httpx2.Client | None:
        # The cookies are `Secure`. A browser sends them to a loopback address without TLS too.
        jar = CookieJar(DefaultCookiePolicy(secure_protocols=("https", "http")))
        browser = httpx2.Client(base_url=self.base_url, cookies=jar, timeout=_TIMEOUT_S)
        if self._accounts is None:
            reply = browser.get("/dev/login", params={"as": persona.lower(), "next": "/"})
            return browser if reply.status_code == 303 else None
        if persona not in self._accounts:
            return None
        browser.get("/api/session")  # sets the cookie XSRF-TOKEN
        reply = self._post(browser, "/api/session", self._accounts[persona])
        if reply.status_code == 200 and not reply.json()["must_change_password"]:
            return browser
        return None

    @staticmethod
    def _post(browser: httpx2.Client, path: str, body: Json) -> httpx2.Response:
        """Waits and asks again while the limit of a minute is reached."""
        while True:
            token = browser.cookies.get("XSRF-TOKEN") or ""
            reply = browser.post(path, json=body, headers={"X-XSRF-TOKEN": token})
            wait_s = int(reply.headers.get("Retry-After", "1"))
            if reply.status_code != 429 or wait_s > _LONGEST_WAIT_S:
                return reply
            time.sleep(wait_s)

    def ask(self, persona: str, question: str, scope: str | None) -> Reply:
        """Ask in a new conversation, and read the turn of the event `done`."""
        body = {
            "origin": "report" if scope else "ask",
            "question": question,
            "scope": {"document_id": scope} if scope else None,
        }
        try:
            browser = self.browser(persona)
            if browser is None:
                return Reply(problem="no_account")
            reply = self._post(browser, "/api/turns", body)
            if reply.status_code == 401:  # the session ended during a long run
                del self._browsers[persona]
                browser = self.browser(persona)
                if browser is None:
                    return Reply(problem="no_account")
                reply = self._post(browser, "/api/turns", body)
            if reply.status_code != 202:
                code = _error_code(reply)
                return Reply(problem=code if code in ("not_found", "rate_limited") else "no_reply")
            # The stream ends after its last event, so the whole of it is one text.
            stream = browser.get(f"/api/turns/{reply.json()['turn_id']}/events").text
        except (httpx2.HTTPError, ValueError):
            return Reply(problem="no_reply")
        return _last_event(stream)


def _last_event(stream: str) -> Reply:
    for part in stream.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in part.split("\n") if ": " in line)
        if lines.get("event") == "done":
            return Reply(turn=json.loads(lines["data"]))
        if lines.get("event") == "failed":
            return Reply(problem="turn_failed")
    return Reply(problem="no_reply")


# --- The run ---------------------------------------------------------------------------


def _report_of(case: Json, report_id: str | None) -> str | None:
    return case.get("document_id") or report_id


def check_load(
    application: Application, cases: Sequence[Json], asked: Sequence[Json], report_id: str | None
) -> None:
    """What the asked cases need is loaded.

    A report is loaded when one persona of any case can open it: a persona that may not read it
    gets the same 404 as for a report that is not there.
    """
    needed = [_report_of(case, report_id) for case in asked if "report" in case["needs"]]
    if None in needed:
        raise Stopped("--report-id is needed: a case that needs a report names none")
    personas = dict.fromkeys(persona for case in cases for persona in case["personas"])
    browsers = [browser for persona in personas if (browser := application.browser(persona))]
    if not browsers:
        raise Stopped("No persona could sign in")

    def is_live(document_id: str) -> bool:
        replies = (browser.get(f"/api/reports/{document_id}") for browser in browsers)
        return any(r.status_code == 200 or _error_code(r) == "restricted" for r in replies)

    for document_id in dict.fromkeys(filter(None, needed)):
        if not is_live(document_id):
            raise Stopped(f"The report {document_id} is not loaded")
    if any("coverage" in case["needs"] for case in asked):
        replies = (browser.get("/api/coverage") for browser in browsers)
        if not any(reply.status_code == 200 and reply.json()["rows"] for reply in replies):
            raise Stopped("The coverage list is not loaded: it has no row")


def _bar(verdicts: Iterable[str]) -> str:
    found = set(verdicts)
    if "fail" in found:
        return "not_met"
    return "waits_for_person" if "needs_person" in found else "met"


def _counts(rows: Iterable[tuple[str, str]]) -> dict[str, dict[str, int]]:
    """For each name, in the order of the cases, how many results have each verdict."""
    found: dict[str, Counter[str]] = {}
    for name, verdict in rows:
        found.setdefault(name, Counter())[verdict] += 1
    return {name: {v: count[v] for v in _VERDICTS} for name, count in found.items()}


def run(options: argparse.Namespace) -> int:
    cases = read_cases(options.cases)
    if _in_repository(options.out) and not _in_repository(options.cases):
        raise Stopped("--out must be outside the repository: the cases are not of the repository")
    scale = read_rating_scale(options.rating_scale)
    accounts = read_accounts(options.accounts_file) if options.accounts_file else None
    asked = [case for case in cases if options.only in (None, case["id"])]
    if not asked:
        raise Stopped("No case has the id of --only")
    results_file, summary_file = options.out / "results.jsonl", options.out / "summary.json"
    if results_file.exists() or summary_file.exists():
        raise Stopped("--out holds the results of an earlier run: choose another folder")

    application = Application(options.base_url, accounts)
    try:
        check_load(application, cases, asked, options.report_id)
    except httpx2.HTTPError:
        raise Stopped("The application does not reply at the base URL") from None

    started = datetime.now(UTC)
    run_id = f"run_{started:%Y%m%d_%H%M%S}"
    results: list[tuple[Json, dict[str, Any]]] = []
    removed = []
    options.out.mkdir(parents=True, exist_ok=True)
    with results_file.open("x", encoding="utf-8") as file:
        for case in asked:
            scope = None
            if case["needs"] == ["report"] and options.report_scope == "report":
                scope = _report_of(case, options.report_id)
            for persona in case["personas"]:
                reply = application.ask(persona, case["question"], scope)
                key = {"case_id": case["id"], "persona": persona}
                result = {
                    "run_id": run_id,
                    **key,
                    "turn_id": reply.turn["turn_id"] if reply.turn else None,
                    "grading": case["grading"],
                    **grade(case, reply, scope, scale),
                }
                file.write(json.dumps(result, ensure_ascii=False) + "\n")
                file.flush()  # a run that is cut keeps the results that it has
                results.append((case, result))
                if count := removed_sentences(reply.turn):
                    removed.append({**key, "removed": count})

    bar = _bar(result["verdict"] for _, result in results)
    summary = {
        "run_id": run_id,
        "started_at": f"{started:%Y-%m-%dT%H:%M:%SZ}",
        "base_url": options.base_url,
        "bar": bar,
        "counts": _counts(("all", result["verdict"]) for _, result in results)["all"],
        "categories": _counts((case["category"], r["verdict"]) for case, r in results),
        "failed": [
            {"case_id": result["case_id"], "persona": result["persona"]}
            for _, result in results
            if result["verdict"] == "fail"
        ],
        "sentences_removed": removed,
    }
    summary_file.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", "utf-8")

    table = _counts((f"{case['category']} / {r['grading']}", r["verdict"]) for case, r in results)
    for name, counts in table.items():
        print(
            f"{name}: {counts['pass']} passed, {counts['fail']} failed, "
            f"{counts['needs_person']} need a person"
        )
    print(f"Results with a sentence that the checks removed: {len(removed)}")
    print(f"bar: {bar}")
    return 1 if bar == "not_met" else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m eval.run", description="Asks the acceptance questions and grades them."
    )
    parser.add_argument("--cases", type=Path, required=True, help="the folder of the case files")
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--out", type=Path, required=True, help="the folder of the results")
    parser.add_argument("--rating-scale", type=Path, required=True)
    parser.add_argument("--report-id", help="the sample report, for a case that names none")
    parser.add_argument("--accounts-file", type=Path, help="needed for a hosted application")
    parser.add_argument("--report-scope", choices=("report", "open"), default="report")
    parser.add_argument("--only", metavar="CASE_ID")
    try:
        return run(parser.parse_args(argv))
    except Stopped as stop:
        print(f"Stopped before the first question. {stop}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
