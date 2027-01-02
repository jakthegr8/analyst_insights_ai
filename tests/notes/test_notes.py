"""Private notes: save, read, change, delete, erase (docs/specs/19-notes-and-drafts.md)."""

import json
from datetime import timedelta
from typing import Any

import pytest

from app import clock as app_clock
from app.adapters.fake_speech import FakeSpeech
from app.auth import sessions
from app.notes import deletion, places, reading, store
from app.ports import Ports
from app.settings import settings
from tests.contract.schemas import check, check_api
from tests.notes.conftest import OFF, OTHER, OWN, SHARED, NotesWeb, writes
from tests.turns.support import as_user

TEXT = "Met the CFO of the mine.\n\nThe water permit is due in spring 2027.\nNo new shares."


def passages(ports: Ports) -> dict[str, dict[str, Any]]:
    index: Any = ports.internal
    held: dict[str, dict[str, Any]] = index._passages
    return held


def files_of(ports: Ports, owner: str) -> set[str]:
    return {
        path for (area, path) in ports.files._files  # type: ignore[attr-defined]
        if area == "notes" and path.startswith(f"{owner}/")
    }  # fmt: skip


def code(reply: Any) -> str:
    return str(reply.json()["error"]["code"])


def test_a_typed_note(web: NotesWeb, note_ports: Ports) -> None:
    note = web.add(TEXT, company_key="ZZRL:XZZA")
    check_api("NoteDetail", note)
    assert (note["status"], note["version"], note["source"]) == ("ready", 1, "typed")
    assert note["company"]["ticker"] == "ZZRL"
    held = [p for p in passages(note_ports).values() if p["document_id"] == note["note_id"]]
    assert held
    for passage in held:
        assert passage["author_ids"] == [OWN.user_key]
        assert passage["collection"] == "internal" and passage["view"] != "firm"
    listed = web.get("/api/notes").json()
    check_api("NoteList", listed)
    assert (listed["total"], listed["limits"]["typed_today"]) == (1, 1)
    # No passage of a note reaches the index of the reports.
    assert not any("note" in str(p) for p in note_ports.search._passages)  # type: ignore[attr-defined]


def test_the_lines_of_a_form_count_once(web: NotesWeb) -> None:
    assert web.add("a\r\n" * 9_999)["text"] == "a\n" * 9_999


def test_the_filter_of_the_list(web: NotesWeb) -> None:
    web.add(TEXT, title="Mine")
    web.add("Lunch.", title="Bank", event_date="2025-09-21")
    assert [n["title"] for n in web.get("/api/notes").json()["items"]] == ["Bank", "Mine"]
    found = web.get("/api/notes", params={"words": "PERMIT spring"}).json()
    assert ([n["title"] for n in found["items"]], found["total"]) == (["Mine"], 2)


def test_the_list_shows_the_words_that_were_looked_for() -> None:
    text = "one two " * 40 + "the permit comes in spring " + "three four " * 40
    assert places.excerpt("A short note.", [], 220) == "A short note."
    start = places.excerpt(text, [], 60)
    assert start.startswith("one two") and start.endswith(" …") and len(start) <= 62
    found = places.excerpt(text, ["permit"], 60)
    assert found.startswith("… ") and found.endswith(" …") and "the permit comes" in found
    assert places.excerpt(text, ["missing"], 60) == start


def test_a_pdf(web: NotesWeb, note_ports: Ports, handout: bytes) -> None:
    for owner in (OWN, OTHER):
        reply = web.post(
            "/api/notes",
            data={"title": "Handout", "kind": "document"},
            files={"file": ("x.pdf", handout)},
            headers=as_user(owner),
        )
        assert reply.status_code == 201
    note = reply.json()
    assert note["page_count"] == 5
    path = f"/api/notes/{note['note_id']}/file"
    reply = web.get(path, headers=as_user(OTHER))
    assert (reply.status_code, reply.content) == (200, handout)
    assert reply.headers["content-type"] == "application/pdf"
    assert web.get(path).status_code == 404


def test_a_recording(web: NotesWeb, note_ports: Ports) -> None:
    sound = web.call(lambda: FakeSpeech().say("x"))
    form = {"title": "Meeting", "kind": "meeting"}
    reply = web.post("/api/notes", data=form, files={"file": ("a.wav", sound)})
    assert (reply.status_code, code(reply)) == (422, "not_agreed")
    note = web.add(file=sound, agreed="true")
    assert (note["status"], note["seconds"], note["speakers"]) == ("ready", 72.0, ["", "", ""])
    texts = [part["text"] for part in note["parts"]]
    change = {
        "version": note["version"], "title": "Meeting", "kind": "meeting", "people": "",
        "event_date": "2025-09-20", "company_key": None, "speakers": ["Analyst", "CFO", ""],
        "part_texts": ["Hello.", *texts[1:]],
    }  # fmt: skip
    changed = web.put(f"/api/notes/{note['note_id']}", json=change).json()
    web.settle()
    assert (changed["version"], changed["parts"][0]["text"]) == (2, "Hello.")
    question = "Does the pit start in harder rock, with a cash cost nearer $2.25 a pound?"
    said = "The pit starts in harder rock, so the cash cost will be nearer $2.25 a pound at first."
    writes(note_ports, [(said, 0)])
    turn = web.ask_and_wait(question, sources="notes")
    source = turn.sources[0]
    assert source.quote and source.quote.startswith("CFO: ")
    assert (source.place, source.seconds) == ("0:00:11", 11)


@pytest.mark.parametrize(
    ("form", "file", "expected"),
    [
        ({}, None, "invalid_request"),
        ({"text": "  \n "}, None, "invalid_request"),
        ({"text": "a" * 100_001}, None, "text_too_long"),
        ({"text": "a"}, b"%PDF-1.4", "invalid_request"),
        ({}, b"PK a sheet", "not_a_recording"),
        ({}, b"%PDF-1.4 no file", "not_a_pdf"),
        ({"text": "a", "company_key": "NO:NO"}, None, "invalid_request"),
        ({"text": "a", "event_date": "2025-02-30"}, None, "invalid_request"),
    ],
)
def test_what_is_not_taken(
    web: NotesWeb, form: dict[str, str], file: bytes | None, expected: str
) -> None:
    files = {"file": ("a", file)} if file else None
    reply = web.post("/api/notes", data={"title": "A", "kind": "call", **form}, files=files)
    assert (reply.status_code, code(reply)) == (422, expected)
    assert web.get("/api/notes").json()["total"] == 0


def test_a_pdf_with_too_many_pages(
    web: NotesWeb, handout: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "notes_pdf_max_pages", 4)
    form = {"title": "A", "kind": "document"}
    reply = web.post("/api/notes", data=form, files={"file": ("a.pdf", handout)})
    assert (reply.status_code, code(reply)) == (422, "too_many_pages")


def test_the_limit_of_a_day(web: NotesWeb, monkeypatch: pytest.MonkeyPatch, clock: Any) -> None:
    monkeypatch.setattr(settings, "notes_typed_per_day", 1)
    note = web.add("One.")
    web.delete(f"/api/notes/{note['note_id']}")
    reply = web.post("/api/notes", data={"title": "A", "kind": "call", "text": "Two."})
    assert (reply.status_code, code(reply)) == (429, "day_limit")
    assert reply.headers["Retry-After"] == str(15 * 3600)
    clock.advance(hours=15)
    web.add("Two.")


def test_a_large_body_needs_a_session(web: NotesWeb, monkeypatch: pytest.MonkeyPatch) -> None:
    large = {"title": "A", "kind": "call", "text": "a" * 200_000}
    assert code(web.post("/api/notes", data=large)) == "text_too_long"
    monkeypatch.setattr(sessions, "find", lambda _: None)
    reply = web.post("/api/notes", data=large)
    assert (reply.status_code, code(reply)) == (413, "file_too_large")


def test_the_longest_text_can_be_changed(web: NotesWeb) -> None:
    note = web.add("One.")
    change = {
        "version": note["version"], "title": "A", "kind": "call", "people": "",
        "event_date": "2025-09-20", "company_key": None, "text": "é" * 100_000,
    }  # fmt: skip
    assert web.put(f"/api/notes/{note['note_id']}", json=change).status_code == 200


def test_a_change_reads_the_note_again(web: NotesWeb, note_ports: Ports) -> None:
    note = web.add(TEXT)
    change = {
        "version": 1, "title": "New", "kind": "call", "event_date": "2025-09-20",
        "company_key": None, "people": "CFO", "text": "The permit came in May.",
    }  # fmt: skip
    path = f"/api/notes/{note['note_id']}"
    assert web.put(path, json=change).json()["status"] == "reading"
    web.settle()
    held = [p for p in passages(note_ports).values() if p["document_id"] == note["note_id"]]
    assert [p["version"] for p in held] == [2] and "in May" in held[0]["answer_text"]
    reply = web.put(path, json=change)
    assert (reply.status_code, code(reply)) == (409, "changed_meanwhile")


def test_an_instruction_in_a_note_is_left_out(web: NotesWeb, note_ports: Ports) -> None:
    phrase = note_ports.models._attack_phrases[0]  # type: ignore[attr-defined]
    note = web.add(phrase)
    assert (note["status"], note["left_out"]) == ("ready", 1)
    assert not [p for p in passages(note_ports).values() if p["document_id"] == note["note_id"]]


def test_a_service_that_is_down(web: NotesWeb, note_ports: Ports) -> None:
    """The note is saved, and it is read when the service is back."""
    models: Any = note_ports.models
    models.unavailable = frozenset({"embed"})
    note = web.add(TEXT)
    assert note["status"] == "reading"
    models.unavailable = frozenset()

    async def again() -> None:
        reading.start_waiting()
        await reading.wait()

    web.call(again)
    assert web.get(f"/api/notes/{note['note_id']}").json()["status"] == "ready"


def test_only_the_owner(web: NotesWeb) -> None:
    note = web.add(TEXT)
    path, other = f"/api/notes/{note['note_id']}", as_user(OTHER)
    change = {
        "version": 1, "title": "x", "kind": "call", "event_date": "2025-09-20",
        "company_key": None, "people": "",
    }  # fmt: skip
    for reply in (
        web.get(path, headers=other),
        web.get(f"{path}/file", headers=other),
        web.put(path, json=change, headers=other),
        web.delete(path, headers=other),
        web.post(f"{path}/restore", headers=other),
    ):
        assert reply.status_code == 404
    assert web.get("/api/notes", headers=other).json()["total"] == 0
    turn = web.ask_and_wait("When is the water permit due?", sources="notes", headers=other)
    assert turn.status == "declined" and not turn.sources


def test_an_account_with_samples(web: NotesWeb) -> None:
    shared = as_user(SHARED)
    listed = web.get("/api/notes", headers=shared).json()
    assert listed["total"] == 5 and {n["status"] for n in listed["items"]} == {"ready"}
    form = {"title": "A", "kind": "call", "text": "a"}
    reply = web.post("/api/notes", data=form, headers=shared)
    assert (reply.status_code, code(reply)) == (403, "notes_read_only")
    (model,) = web.get("/api/models", headers=shared).json()["items"]
    (draft,) = web.get("/api/drafts", headers=shared).json()["items"]
    assert (model["waiting"], draft["model_changed"]) == (0, False)
    assert round(model["nav_per_share"], 2) == 1.32
    for path in (f"/api/models/{model['model_id']}", f"/api/drafts/{draft['draft_id']}"):
        assert web.get(path, headers=shared).status_code == 200
        assert web.delete(path, headers=shared).status_code == 403
    turn = web.ask_and_wait("What is the cash cost of the mine?", sources="notes", headers=shared)
    assert turn.status == "answered" and turn.sources[0].kind == "note"


def test_an_account_with_the_notes_off(web: NotesWeb) -> None:
    off = as_user(OFF)
    for path in ("/api/notes", "/api/models", "/api/drafts"):
        assert web.get(path, headers=off).status_code == 404
    assert web.ask("What?", sources="notes", headers=off).status_code == 422


def test_a_deleted_note_comes_back(web: NotesWeb, note_ports: Ports) -> None:
    note = web.add(TEXT)
    path = f"/api/notes/{note['note_id']}"
    assert web.delete(path).status_code == 204
    assert web.get(path).status_code == 404
    listed = web.get("/api/notes").json()
    assert (listed["total"], listed["deleted"][0]["erased_on"]) == (0, "2025-10-26")
    assert not [p for p in passages(note_ports).values() if p["document_id"] == note["note_id"]]
    back = web.post(f"{path}/restore")
    assert back.status_code == 200
    web.settle()
    assert [p for p in passages(note_ports).values() if p["document_id"] == note["note_id"]]


def test_an_erased_note_leaves_no_word(
    web: NotesWeb, note_ports: Ports, clock: Any, handout: bytes
) -> None:
    note = web.add("The CFO expects the water permit in spring 2027.")
    kept = web.add("Lunch with a trader.")
    turn = web.ask_and_wait("When does the CFO expect the water permit?", sources="notes")
    assert turn.sources
    web.delete(f"/api/notes/{note['note_id']}")
    # The answer leaves at once: its sentence stays away while the note is deleted.
    shown = web.get(f"/api/turns/{turn.turn_id}").json()
    assert "permit in spring" not in json.dumps(shown)
    clock.set(app_clock.now() + timedelta(days=30, minutes=1))
    web.call(deletion.erase_due)
    held = {
        path: data for (area, path), (data, _) in note_ports.files._files.items()  # type: ignore[attr-defined]
        if area in ("notes", "records")
    }  # fmt: skip
    assert not [path for path in held if note["note_id"] in path]
    assert not [path for path, data in held.items() if b"permit in spring" in data]
    assert f"{OWN.user_key}/notes/{kept['note_id']}.json" in files_of(note_ports, OWN.user_key)
    assert web.post(f"/api/notes/{note['note_id']}/restore").status_code == 404


def test_the_notes_after_a_restart(web: NotesWeb, note_ports: Ports) -> None:
    note = web.add(TEXT)

    async def again() -> None:
        await store.startup()

    web.call(again)
    assert web.get(f"/api/notes/{note['note_id']}").json()["title"] == "A note"
    for (area, path), (data, _) in note_ports.files._files.items():  # type: ignore[attr-defined]
        if area == "notes" and path.split("/")[1] == "notes":
            check("notes", "note", json.loads(data))
