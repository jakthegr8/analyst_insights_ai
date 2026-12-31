"""Questions on notes (docs/specs/19-notes-and-drafts.md)."""

import json
from typing import Any

import pytest

from app import texts
from app.answer import checks, pipeline
from app.notes import samples
from app.notes.places import nearest
from app.ports import Ports
from app.records import store as records_store
from app.settings import settings
from app.turns import runner
from tests.contract.schemas import check
from tests.notes.conftest import NotesWeb, writes
from tests.turns.support import records

CALL = """Met the CFO after the third quarter.
The unit cost will be near $2.25 a pound.
The building plan has a contingency of 12%."""


def sentences(turn: Any) -> list[str]:
    return [block.text for block in turn.blocks if block.kind == "sentence"]


def test_an_answer_from_notes(web: NotesWeb, note_ports: Ports) -> None:
    note = web.add(CALL, title="Call")
    writes(note_ports, [("The unit cost will be near $2.25 a pound.", 0)])
    turn = web.ask_and_wait("What is the unit cost?", sources="notes")
    check("answer", "turn", turn.as_json())
    assert (turn.status, turn.path, turn.evidence_from) == ("answered", "J", "notes")
    assert sentences(turn) == [
        "The note of 20 Sep 2025: The unit cost will be near $2.25 a pound."
    ]
    (source,) = turn.sources
    assert (source.kind, source.note_id, source.place) == ("note", note["note_id"], "Paragraph 2")
    assert source.quote == "The unit cost will be near $2.25 a pound."
    assert not turn.suggestions
    assert "private notes" in note_ports.models.systems[0]  # type: ignore[attr-defined]


def test_one_sentence_from_two_notes_with_two_views(web: NotesWeb, note_ports: Ports) -> None:
    """The words of the management in one note, and those of nobody named in the other."""
    web.add("The building plan has a contingency of 12%.", title="Visit")
    web.add("Management said that the building plan has a contingency of 12%.", title="Call")
    writes(note_ports, [("The building plan has a contingency of 12%.", (0, 1))])
    turn = web.ask_and_wait("What is the contingency of the building plan?", sources="notes")
    assert len(sentences(turn)) == 1 and len(turn.sources) == 2


def test_what_the_router_takes_for_small_talk(
    web: NotesWeb, note_ports: Ports, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The real router did so with "Summarise the call with management."."""
    ask_router = pipeline._ask_router

    async def small_talk(*args: Any) -> Any:
        router = await ask_router(*args)
        assert router
        return router.model_copy(update={"type": "small_talk"})

    monkeypatch.setattr(pipeline, "_ask_router", small_talk)
    web.add(CALL)
    writes(note_ports, [("The unit cost will be near $2.25 a pound.", 0)])
    assert web.ask_and_wait("What is the unit cost?", sources="notes").path == "J"
    assert web.ask_and_wait("What is the unit cost?").path == "H"


@pytest.mark.parametrize(
    ("number", "sentence", "line"),
    [
        (2, "The capital plan of the call with management has a contingency of 12%.", 3),
        (3, "The note of the call with the head of permits of Sample Copper Co. states that a "
            "delay could move the first copper.", 3),
    ],
)  # fmt: skip
def test_the_line_that_a_sentence_rests_on(number: int, sentence: str, line: int) -> None:
    note = samples.notes(b"")[number - 1]
    found = nearest(note, 1, 5, sentence)
    assert found and found[0] == line


def test_nothing_in_the_notes(web: NotesWeb) -> None:
    turn = web.ask_and_wait("What is said on the wage talks?", sources="notes")
    assert turn.decline and turn.decline.text == texts.text("decline.no_evidence_notes")
    assert turn.decline.offer and turn.decline.offer.kind == "ask_reports"


def test_both_with_no_report(web: NotesWeb, note_ports: Ports) -> None:
    web.add(CALL)
    writes(note_ports, [("The building plan has a contingency of 12%.", 0)])
    turn = web.ask_and_wait("What is the contingency of the building plan?", sources="both")
    assert len(sentences(turn)) == 1
    assert turn.blocks[-1].kind == "notice"
    assert turn.blocks[-1].text == texts.text("notice.no_reports")


def test_both_with_nothing(web: NotesWeb) -> None:
    turn = web.ask_and_wait("What is said on the wage talks?", sources="both")
    assert turn.decline and turn.decline.text == texts.text("decline.no_evidence_both")
    assert not turn.blocks


@pytest.mark.parametrize(
    "text",
    [
        "Our price target is near $2.25.",
        "The firm's rating is near $2.25 a pound.",
        "We estimate the unit cost near $2.25 a pound; our estimate will be 12%.",
    ],
)
def test_a_value_of_the_firm_does_not_come_from_a_note(
    web: NotesWeb, note_ports: Ports, text: str
) -> None:
    web.add(CALL + "\nOur price target is near $2.25. The firm's rating is a buy.")
    writes(note_ports, [(text, 0), ("The building plan has a contingency of 12%.", 0)])
    turn = web.ask_and_wait("What is the unit cost?", sources="notes")
    assert text not in " ".join(sentences(turn))


def test_a_sentence_never_mixes_a_note_and_a_report() -> None:
    note: Any = {"collection": "internal", "answer_text": "Volumes grew."}
    report: Any = {"collection": "published"}
    verdict = checks.Verdict.__new__(checks.Verdict)
    verdict.facts = []
    mixed = "note and report"
    for passages, expected in (([note], None), ([report], None), ([note, report], mixed)):
        verdict.passages = passages
        assert checks._note_fault("Volumes grew.", verdict) == expected


def test_the_record_holds_no_word_of_the_note(web: NotesWeb, note_ports: Ports) -> None:
    web.add(CALL)
    turn = web.ask_and_wait("What is the contingency of the building plan?", sources="notes")
    kept = {k: v for k, v in records(note_ports.files, "turns").items() if turn.turn_id in k}
    (record,) = kept.values()
    check("records", "turn_record", record)
    assert "contingency" not in json.dumps(record)
    assert record["shown"]["question"] is None and record["notes_hash"]
    # The answer itself lies with the notes, and the history shows it.
    runner._turns.clear()
    again = web.get(f"/api/turns/{turn.turn_id}").json()
    assert again["question"] == turn.question and len(again["sources"]) == len(turn.sources)
    (row,) = web.get("/api/conversations").json()["items"]
    assert "contingency" in row["title"]


def test_a_question_on_reports_reads_no_note(web: NotesWeb, note_ports: Ports) -> None:
    web.add(CALL)
    first = web.ask_and_wait("What is the unit cost?", sources="notes")
    models: Any = note_ports.models
    models.calls.clear()
    turn = web.ask_and_wait("And its trend?", conversation_id=first.conversation_id)
    assert turn.evidence_from == "reports"
    assert "$2.25" not in str(models.calls)
    assert records_store.conversation(first.conversation_id)[0].notes_file


def test_a_comment_on_an_answer_from_notes_is_not_stored(web: NotesWeb, note_ports: Ports) -> None:
    web.add(CALL)
    turn = web.ask_and_wait("What is the unit cost?", sources="notes")
    body = {"rating": "down", "reason": "wrong", "comment": "The CFO said $2.25"}
    reply = web.post(f"/api/turns/{turn.turn_id}/feedback", json=body)
    assert reply.status_code in (200, 201, 204, 422)
    assert "CFO said" not in str(records(note_ports.files, "events"))


@pytest.mark.parametrize(
    "body",
    [
        {"scope": {"document_id": "RPT000123"}},
        {"question": None, "action": "summary_short", "scope": {"document_id": "RPT000123"}},
        {"action": "topic_search"},
    ],
)
def test_notes_take_no_report_and_no_action(web: NotesWeb, body: dict[str, Any]) -> None:
    assert web.ask(sources="notes", **body).status_code == 422


def test_a_restricted_company(web: NotesWeb) -> None:
    web.add("They plan to open 12 branches.", company_key="ZZBK:XZZA")
    assert web.get("/api/notes").json()["items"][0]["restricted"] is True
    turn = web.ask_and_wait("How many branches does ZZBK plan?", sources="notes")
    assert turn.decline and turn.decline.reason == "restricted"
    turn = web.ask_and_wait("How many branches do they plan to open?", sources="notes")
    assert turn.status == "declined" and not turn.sources


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        # What the real model wrote on 2026-12-31.
        ("The pit starts in harder rock, which could be considered a financial risk.",
         "The pit starts in harder rock."),
        ("No date is set for the second track, potentially posing a logistical risk.",
         "No date is set for the second track."),
        ("No date is set for the second track, which could put the risk at $2.25 a pound.",
         "No date is set for the second track."),
        # A number that the note does not hold: the whole sentence goes, as before.
        ("No date is set for the second track, indicating a margin of 1.5 points.", None),
        # Nothing of a verdict in it: it stays out.
        ("The permit will be refused.", None),
    ],
)  # fmt: skip
def test_a_verdict_at_the_end_of_a_sentence(
    web: NotesWeb, note_ports: Ports, monkeypatch: pytest.MonkeyPatch, written: str,
    shown: str | None,
) -> None:  # fmt: skip
    async def support(claim: str, _: Any) -> float:
        return 0.3 if any(w in claim for w in ("risk", "margin", "refused")) else 1.0

    monkeypatch.setattr(note_ports.models, "support", support)
    text = "The pit starts in harder rock. No date is set for the second track. $2.25 a pound."
    web.add(text, event_date="2026-11-03")
    writes(note_ports, [(written, 0)])
    turn = web.ask_and_wait("Is a date set for the second track?", sources="notes")
    assert sentences(turn) == ([shown] if shown else [])


def test_the_gate_of_the_notes(
    web: NotesWeb, note_ports: Ports, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ranker gives a note less than a report, so a note needs less to pass."""
    web.add(CALL)
    monkeypatch.setattr(settings, "gate_pass", 99.0)
    monkeypatch.setattr(settings, "gate_drop", 99.0)
    writes(note_ports, [("The unit cost will be near $2.25 a pound.", 0)])
    assert len(sentences(web.ask_and_wait("What is the unit cost?", sources="notes"))) == 1
    monkeypatch.setattr(settings, "gate_notes", 99.0)
    turn = web.ask_and_wait("What is the unit cost?", sources="notes")
    assert turn.decline and turn.decline.reason == "no_evidence"
