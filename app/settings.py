"""Tunable values and pattern lists (decision D-15).

The starting values are those of docs/contracts.md, section 6. No other module
holds a threshold. A value is set again without a code change through an
environment variable with the prefix `AIA_`: `AIA_GATE_PASS=2.5`. A list or a
mapping is written as JSON: `AIA_PATHS_OFF='["B"]'`.

Read a value as `settings.<name>`, at the moment of use: `from app.settings
import settings`. Tests change a value with `monkeypatch.setattr(settings, ...)`.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Path_ = Literal["A", "B", "C1", "C2", "D", "E", "F", "G", "H", "I", "J"]

# Pattern lists (docs/contracts.md, section 7). They are data: matched as whole
# words with letter case ignored. The per-rating forms of `OWN_VIEW_PATTERNS`
# are built from the rating scale file with `OWN_VIEW_RATING_FORMS`.
OWN_VIEW_PATTERNS: tuple[str, ...] = (
    "we recommend",
    "I recommend",
    "I suggest",
    "I would",
    "you should",
    "investors should",
    "in my view",
    "in my opinion",
    "I think",
    "I believe",
    "I expect",
    "we think",
    "we believe",
    "we expect",
    "will rise",
    "will fall",
    "will outperform",
    "will underperform",
    "is likely to",
    "is set to",
    "is poised to",
    "good investment",
    "bad investment",
)
# One pattern for each name and alias of a rating in the rating scale file.
OWN_VIEW_RATING_FORMS: tuple[str, ...] = ("should {name}", "is a {name}", "rate it {name}")
# A change of the two term lists needs a higher `loader_version`.
MANAGEMENT_TERMS: tuple[str, ...] = (
    "management",
    "the company said",
    "the company expects",
    "the company guided",
    "guidance",
    "CEO",
    "CFO",
    "chief executive",
    "chief financial officer",
    "on the call",
    "conference call",
)
THIRD_PARTY_TERMS: tuple[str, ...] = (
    "consensus",
    "the Street",
    "according to",
    "reported by",
    "industry data",
    "third-party",
)

# Starting value of docs/specs/03-accounts-and-sessions.md. S7 and S8 tighten it.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; "
    "connect-src 'self'; worker-src 'self' blob:; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AIA_", validate_assignment=True)

    # --- Where the application runs -------------------------------------
    # Only `app/main.py` reads `adapters` (docs/specs/02-interfaces-and-fakes.md).
    # files: `local` (a folder), `fake` (in memory) or `azure`. parser, search, models: `fake`
    # or `azure`. speech: `none` (also when it is not named: the browser reads and listens),
    # `fake` or `azure`.
    adapters: dict[str, str] = {
        "files": "local",
        "parser": "fake",
        "search": "fake",
        "models": "fake",
    }
    store_root: Path = Path("data/store")  # the local folder store: one folder per area
    fixtures_dir: Path = Path("fixtures")  # the fakes read `parsed/` and `models/` here
    web_dist: Path = Path("web/dist/web/browser")  # the Angular build that is served
    content_security_policy: str = CONTENT_SECURITY_POLICY

    # --- The Azure adapters (docs/specs/15-azure-adapters.md) -------------
    # Read only when `adapters` names `azure`. The sign-in is Microsoft Entra ID: no setting
    # holds a key.
    azure_blob_url: str = ""  # https://<account>.blob.core.windows.net
    azure_search_url: str = ""  # https://<service>.search.windows.net
    azure_search_index: str = "passages-v1"  # a change of a field is a new index
    # The private notes: a storage account of their own, with no versions and no soft delete, and
    # an index of their own. The notes are off until both are set.
    azure_notes_blob_url: str = ""
    azure_notes_index: str = ""
    azure_ai_url: str = ""  # the Foundry resource: https://<name>.cognitiveservices.azure.com
    # The Foundry resource of the parser, when it is not the one of the models: not every
    # region has both. Empty: the parser uses `azure_ai_url`.
    azure_parser_url: str = ""
    # The Foundry resource of the voice: not every region has the voices and the transcription.
    azure_speech_url: str = ""
    # The name of any voice of Azure Speech, such as `en-US-NovaTurboMultilingualNeural`.
    azure_speech_voice: str = "en-CA-ClaraNeural"
    # A role of `contracts/ports.py`, `support` or `embedding` to the name of its deployment.
    azure_deployments: dict[str, str] = {}

    # --- Questions and answers ------------------------------------------
    question_max_chars: int = 2000
    router_history_turns: int = 3
    vector_k: int = 50
    rank_top: int = 50
    writer_passages_report_question: int = 10
    writer_passages_plan_step: int = 20
    gate_pass: float = 2.0  # the gate passes with one passage at this score or more
    gate_drop: float = 1.5  # a passage under this score is dropped
    # The ranker gives the short lines of a note less: right ones got 1.5 to 1.9 on Azure, and
    # questions on other subjects 0.8 to 1.1. The writer and the checks decide on the rest.
    gate_notes: float = 1.2
    current_view_months: int = 12
    support_pass: float = 0.8
    dropped_sentences_stop: int = 2
    plan_max_steps: int = 4
    # The size of a report as the writer gets it, with the column names in its tables. Both stay
    # under what the deployment of the writer takes in a minute (50,000 tokens): it refuses a
    # larger prompt every time. A question needs a few passages, and the search in the report found
    # the right page in 92 of 93 cases, so a longer report is searched. A summary needs all of it.
    whole_report_max_tokens: int = 40_000
    report_question_max_tokens: int = 20_000
    passage_only: bool = False
    paths_off: list[Path_] = []

    # --- Loading ---------------------------------------------------------
    # A change of the split, or of what a passage holds, needs a higher number: the next run then
    # loads every report again. 2: small sections are joined, and a table is found by its rows.
    loader_version: str = "2"
    passage_min_tokens: int = 400
    passage_max_tokens: int = 800
    passage_cap_tokens: int = 1024
    passage_overlap: float = 0.12
    chart_description_max_tokens: int = 150
    generated_summary_max_tokens: int = 500
    embedding_dimensions: int = 1024
    upload_max_bytes: int = 50 * 1024 * 1024
    upload_max_pages: int = 300
    no_text_chars_per_page: int = 100
    run_seen_every_s: int = 60
    run_stopped_after_s: int = 300
    # The reports that one run loads at the same time. The limit of the model deployment in
    # tokens a minute is the ceiling: above it, calls are refused and reports fail.
    load_concurrency: int = Field(default=1, ge=1, le=16)
    fetch_schedule_utc: str = "01:00"  # Azure build

    # --- Suggestions and type-ahead ---------------------------------------
    # A reply of 3 to 4 candidates comes inside the wait. One of 4 to 6 did not: see
    # docs/suggestions.md, section 1a.
    suggestion_candidates_min: int = 3
    suggestion_candidates_max: int = 4
    suggestion_duplicate_similarity: float = 0.85
    # What the suggester reads: the passages that the answer cites, or the first ones when it
    # cites none, and the start of each. A small prompt gets its reply inside the wait.
    suggestion_passages_uncited: int = 3
    suggestion_passage_chars: int = 600
    suggestion_score_floor: float = 0.05  # a candidate under it is weak and is not shown
    suggestion_wait_s: float = 3.0
    suggestions_shown: int = 3
    suggestions_least: int = 2  # with fewer, the newest reports fill the places
    typeahead_min_chars: int = 2
    typeahead_max_results: int = 10

    # --- Policy snapshot ---------------------------------------------------
    snapshot_check_every_s: int = 10
    snapshot_stale_after_s: int = 60

    # --- Accounts and sessions ---------------------------------------------
    session_max_s: int = 8 * 60 * 60
    session_idle_s: int = 30 * 60
    sign_in_failures_before_lock: int = 5
    sign_in_lock_s: int = 15 * 60
    sign_in_tries_per_minute_per_address: int = 10
    password_checks_at_once: int = 2
    password_min_chars: int = 12
    agent_token_days: int = 90

    # --- Limits, cost and records ------------------------------------------
    turns_per_minute: int = 10
    turns_per_day: int = 500
    cost_cap_usd_per_day: float = 20.0
    # Model name to US dollars for one token. A model with no price costs 0.
    # `cached_input` is optional: without it, a cached input token costs the price of `input`.
    model_prices_usd_per_token: dict[
        str, dict[Literal["input", "output", "cached_input"], float]
    ] = {}
    # Azure Speech in Canada Central, 2026-12-26. A voice of the kind HD costs 22.
    speech_usd_per_million_chars: float = 15.0
    transcription_usd_per_hour: float = 0.36
    parser_usd_per_page: float = 0.005  # Content Understanding, measured on 2026-12-27
    records_retention_years: int = 7
    turn_events_kept_s: int = 10 * 60
    stream_quiet_comment_s: int = 15

    # --- Private notes, for each account (docs/specs/19-notes-and-drafts.md) ---
    notes_typed_max_chars: int = 100_000  # a transcript of a long meeting
    notes_typed_per_day: int = 50
    notes_excerpt_chars: int = 220  # of each note in the list
    notes_pdf_max_pages: int = 50
    notes_pdf_max_bytes: int = 20 * 1024 * 1024
    notes_pdf_per_day: int = 5
    notes_proposals_per_day: int = 20
    notes_drafts_per_day: int = 10
    # Off until the product owner has read the test of the speakers on sample recordings.
    notes_recording: bool = False
    notes_recording_max_s: int = 60 * 60
    notes_recording_max_bytes: int = 60 * 1024 * 1024  # one hour at 128 kbit/s
    notes_recordings_per_day: int = 3
    notes_erased_after_days: int = 30
    notes_retry_every_s: int = 60  # a note that waits for a service or for the next UTC day
    notes_passages_for_inputs: int = 12

    # --- Lookups -----------------------------------------------------------
    reports_page_size: int = 25
    reports_page_size_max: int = 100


settings = Settings()
