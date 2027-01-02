"""Fixed texts of the server (decision D-14).

`TEXTS` holds the texts of docs/contracts.md, section 7, word for word. Every
text that a user sees and that is not model output, report content or a
sentence of `app/answer/templates.py` comes from this file. A contract test
compares `TEXTS` with the contract.

`ERROR_MESSAGES` holds one fixed message for each error code of the API
description. An error reply holds the code and this message and nothing else.
"""

from collections.abc import Sequence
from typing import Final

from contracts.ports import PersonalDataSpan

TEXTS: Final[dict[str, str]] = {
    "label": "AI-generated summary, not a research report. Verify against the source.",
    "decline.restricted": (
        "Restricted: {tickers}. No rating, target or opinion is shown for a company on the restricted list."
    ),
    "decline.restricted_content": (
        "The answer would cover a company on the restricted list. No answer is shown."
    ),
    "decline.restricted_report": (
        "This report is not available at the moment. No answer is shown from it."
    ),
    "decline.withdrawn_content": (
        "This answer is no longer shown: a report that it used was withdrawn."
    ),
    "decline.nothing_passed": ("No part of the answer passed the checks. No answer is shown."),
    "decline.no_cause_passed": "No stated cause for this passed the checks. No answer is shown.",
    "decline.no_evidence": (
        "The published research that you can read does not hold an answer to this question."
    ),
    "decline.no_evidence_report": (
        "This report does not cover that. No answer is shown from outside the report."
    ),
    "decline.no_evidence_named": (
        "No report that the question names covers that. No answer is shown from other reports."
    ),
    "decline.out_of_scope": (
        "The assistant reports what was published. It gives no advice beyond the research."
    ),
    "decline.no_evidence_notes": (
        "Your notes do not hold an answer to this question."
    ),
    "decline.no_evidence_both": (
        "Your notes and the published research that you can read do not hold an answer to this question."
    ),
    "notice.no_notes": "Your notes say nothing on this question.",
    "notice.no_reports": "The published reports that you can read say nothing on this question.",
    "notes.deleted": "This note was deleted.",
    "decline.personal_data": (
        "The question holds an identity, bank or card number. Remove it and ask again."
    ),
    "decline.needs_clarification": (
        "The question is not clear enough to answer. Name the company or the report."
    ),
    "decline.which_company": "More than one company matches. Which one do you mean?",
    "decline.service_problem": (
        "The assistant cannot answer at the moment. Try again in a few minutes."
    ),
    "reply.small_talk": (
        "I answer questions about the firm's published research. Ask about a company, a report or a topic."
    ),
    "reply.greeting": "{greeting}, {name}.",
    "reply.how_are_you": "I am doing well, thank you for asking. What would you like to know from the research today?",
    "reply.who_are_you": (
        "I am an AI assistant for the firm's published research. I find reports, summarise them and answer questions from them, with the source of each answer."
    ),
    "reply.help": (
        "I can find reports, summarise a report, give a rating or a price target, and answer questions on a company or a topic. Each answer shows its sources. I give no personal advice."
    ),
    "reply.questions": "Here are some questions to start with. Select one, or type your own.",
    "reply.thanks": "You are welcome. Ask another question at any time.",
    "reply.goodbye": "Goodbye. Your conversations stay in the list for your next visit.",
    "notice.sentence_removed": ("One sentence was removed because it did not pass the checks."),
    "notice.answer_stopped": (
        "The answer stops here because a part of it did not pass the checks."
    ),
    "notice.older_evidence": (
        "No report of the last 12 months that you can read covers this. The sources below are older."
    ),
    "reply.no_reason": (
        "No report that you can read gives the reason for the current rating of {company}."
    ),
    "reply.no_report_by": (
        "No report by {publisher} on {company} is in the research that you can read. The values "
        "below are our own."
    ),
    "reply.no_cause": "No stated cause for this was found in the reports that were read.",
    "reply.no_cause_in_report": "No stated cause for this was found in this report.",
    "reply.cause_removed": (
        "A sentence on the cause did not pass the checks. The reports may state a cause: open them "
        "to check."
    ),
    "reply.cause_removed_in_report": (
        "A sentence on the cause did not pass the checks. The report may state a cause: open it to "
        "check."
    ),
    "reply.nothing_in_report": (
        "The report of {day} gave no sentence that can be shown for this question."
    ),
    "reply.report_stopped": (
        "The answer on the report of {day} stops here because a part of it did not pass the checks."
    ),
    "notice.passage_only": (
        "The assistant cannot write an answer at the moment. These passages match the question."
    ),
    "notice.partial_summary": (
        "This report is too long to read whole. The summary covers the main passages of each section."
    ),
    # The follow-up questions that code makes with no model (docs/specs/07-suggestions.md).
    "follow_up.report_points": 'What are the key points of the report "{report}"?',
    "follow_up.latest_reports": "What do the latest reports say about {company}?",
    "follow_up.target_basis": "What is the price target on {company} based on?",
    "follow_up.two_companies": "How does the view on {company} compare with the view on {other}?",
    "follow_up.rating_history": "How did the rating on {company} change over time?",
    "follow_up.price_target": "What is the price target on {company}?",
    "follow_up.rating": "What is the rating on {company}?",
    "follow_up.risks": "Which risks do the reports name for {company}?",
}

ERROR_MESSAGES: Final[dict[str, str]] = {
    "sign_in_failed": "The user name or the password is not correct.",
    "not_signed_in": "Sign in to continue.",
    "password_change_required": "Change your password to continue.",
    "xsrf_failed": "The request could not be checked. Reload the page and try again.",
    "list_not_editable": "This list follows your coverage and cannot be changed here.",
    "not_found": "Not found.",
    "restricted": "This report is not available.",
    "rate_limited": "Too many requests. Try again later.",
    "invalid_request": "The request is not valid.",
    "service_problem": "The service cannot reply at the moment. Try again in a few minutes.",
    "notes_read_only": "Saving needs a personal account. This account reads the samples only.",
    "company_restricted": "This company is on the restricted list. Models and drafts are closed.",
    "changed_meanwhile": "This was changed in another window. Reload the page and try again.",
    "inputs_wait": "Approve or type every input first.",
    "day_limit": "The limit of today is reached. Try again after 00:00 UTC.",
    "text_too_long": "The text is over the limit of 100,000 characters.",
    "file_too_large": "The file is over the limit: 20 MB for a PDF, 60 MB for a recording.",
    "too_many_pages": "The PDF has more than 50 pages. That is the limit.",
    "encrypted": "The PDF is protected by a password. Save it without one and add it again.",
    "not_a_pdf": "This file is no PDF that can be read.",
    "not_a_recording": "This file is no sound file that can be read.",
    "not_agreed": "Confirm first that the people in the recording agreed to it.",
}


def text(key: str, **slots: str) -> str:
    """The text of `key`, with its slots filled: `text("decline.restricted", tickers="ZZBK")`."""
    return TEXTS[key].format(**slots)


def without_spans(value: str, spans: Sequence[PersonalDataSpan]) -> str:
    """The value with `[removed]` in place of each finding of the personal-data check."""
    for span in reversed(spans):
        value = f"{value[: span.start]}[removed]{value[span.end :]}"
    return value
