"""The NAV model, its Excel file, the inputs from notes and the Word draft
(docs/specs/19-notes-and-drafts.md)."""

import json
import re
import zipfile
from io import BytesIO
from typing import Any
from xml.etree import ElementTree

import pytest

from app.models.notes import NavModel
from app.notes import excel, nav, proposals, samples, word
from app.notes.proposals import _Amount, _Found, printed, read_statement
from app.ports import Ports
from app.settings import settings
from tests.contract.schemas import check, check_api
from tests.notes.conftest import EXAMPLE, OTHER, NotesWeb
from tests.turns.support import as_user


def code(reply: Any) -> str:
    return str(reply.json()["error"]["code"])


# --- The calculation -----------------------------------------------------------------------


def test_the_calculated_example(web: NotesWeb) -> None:
    detail = web.type_in(web.model(), **EXAMPLE)
    check_api("ModelDetail", detail)
    result = detail["result"]
    assert detail["waiting"] == []
    assert result["cash_flow"] == [-1000, 2500]
    assert [round(result[k], 2) for k in ("nav_mine", "nav_company", "nav_per_share")] == [
        1157.02, 1057.02, 105.7,
    ]  # fmt: skip
    assert result["sensitivity"][2][2] == pytest.approx(result["nav_per_share"])


def test_a_loss_lowers_the_tax_of_later_years() -> None:
    assert nav.taxes([-100, 60, 60, 10], 0.5) == [0, 0, 10, 5]


def test_no_result_while_an_input_waits(web: NotesWeb) -> None:
    detail = web.type_in(web.model(), **{**EXAMPLE, "tax_rate": [None]})
    assert (detail["waiting"], detail["result"]) == (["tax_rate"], None)
    model_id = detail["model"]["model_id"]
    for reply in (
        web.get(f"/api/models/{model_id}/workbook"),
        web.post("/api/drafts", json={"model_id": model_id}),
    ):
        assert (reply.status_code, code(reply)) == (409, "inputs_wait")
        assert reply.json()["error"]["inputs"] == ["tax_rate"]


@pytest.mark.parametrize(
    ("name", "values"),
    [
        ("output", [1, 2, 3]),
        ("tax_rate", [1, 2]),
        ("tax_rate", [101]),
        ("shares", [0]),
        ("discount_rate", [0]),
        ("price", [-1]),
    ],
)
def test_values_that_cannot_stand(web: NotesWeb, name: str, values: list[float]) -> None:
    model = web.model()
    body = {"version": 1, "inputs": [{"name": name, "values": values}]}
    assert web.put(f"/api/models/{model['model_id']}", json=body).status_code == 422


def test_a_model_of_another_user_or_a_restricted_company(web: NotesWeb) -> None:
    model = web.model()
    path = f"/api/models/{model['model_id']}"
    for reply in (web.get(path, headers=as_user(OTHER)), web.delete(path, headers=as_user(OTHER))):
        assert reply.status_code == 404
    body = {**{k: model[k] for k in ("name", "currency", "metal", "unit", "first_year", "years")}}
    reply = web.post("/api/models", json={**body, "company_key": "ZZBK:XZZA"})
    assert (reply.status_code, code(reply)) == (403, "company_restricted")


# --- The Excel file ---------------------------------------------------------------------------


class Workbook:
    """Calculates the formulas of the file again, from the inputs only."""

    def __init__(self, content: bytes) -> None:
        file = zipfile.ZipFile(BytesIO(content))
        spaces = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        names = re.findall(r'<sheet name="([^"]+)"', file.read("xl/workbook.xml").decode())
        for part in file.namelist():
            ElementTree.fromstring(file.read(part))
        self.cells: dict[tuple[str, str], tuple[str | None, str | None]] = {}
        for number, name in enumerate(names, start=1):
            root = ElementTree.fromstring(file.read(f"xl/worksheets/sheet{number}.xml"))
            for cell in root.iterfind(".//m:c", spaces):
                formula, value = cell.find("m:f", spaces), cell.find("m:v", spaces)
                self.cells[name, cell.attrib["r"]] = (
                    formula.text if formula is not None else None,
                    value.text if value is not None else None,
                )
        self.known: dict[tuple[str, str], Any] = {}

    def set(self, place: str, value: float) -> None:
        self.cells["Inputs", place] = (None, str(value))

    def value(self, sheet: str, place: str) -> Any:
        key = (sheet, place.replace("$", ""))
        if key not in self.known:
            formula, value = self.cells.get(key, (None, None))
            self.known[key] = self._run(sheet, formula) if formula else float(value or 0)
        return self.known[key]

    def _run(self, sheet: str, formula: str) -> Any:
        def area(match: re.Match[str]) -> str:
            other, row = (match[1] or sheet).strip("'"), match[2]
            return ",".join(
                f"v({other!r},{excel.column(n) + row!r})"
                for n in range(2, 60)
                if (other, excel.column(n) + row) in self.cells
            )

        text = re.sub(r"(?:('Cash flows')!)?B(\d+):[A-Z]+\d+", area, formula)
        text = re.sub(
            r"(?<![\w'\"])(?:(Inputs|'Cash flows')!)?(\$?[A-Z]{1,2}\$?\d+)(?!['\w])",
            lambda m: f"v({(m[1] or sheet).strip(chr(39))!r},{m[2]!r})",
            text,
        )
        text = text.replace("^", "**").replace("IF(", "if_(")
        scope = {
            "v": self.value, "SUM": lambda *a: sum(a), "MAX": max,
            "if_": lambda test, yes, no: yes if test else no,
        }  # fmt: skip
        return eval(text, {"__builtins__": {}}, scope)


def check_workbook(book: Workbook, model: NavModel) -> None:
    result = nav.result(model)
    assert result
    assert book.value("Result", "B2") == pytest.approx(result.nav_mine)
    assert book.value("Result", "B6") == pytest.approx(result.nav_per_share)
    for row, line in enumerate(result.sensitivity, start=3):
        for place, value in enumerate(line, start=2):
            assert book.value("Sensitivity", f"{excel.column(place)}{row}") == pytest.approx(value)


def test_the_excel_file_gives_the_same_result(web: NotesWeb) -> None:
    detail = web.type_in(web.model(), **EXAMPLE)
    model = NavModel.model_validate(detail["model"])
    reply = web.get(f"/api/models/{model.model_id}/workbook")
    assert reply.headers["content-type"] == excel.MEDIA_TYPE
    book = Workbook(reply.content)
    check_workbook(book, model)
    # The stored value of each cell is the one that its formula gives.
    for (sheet, place), (formula, value) in book.cells.items():
        if formula and value:
            assert book.value(sheet, place) == pytest.approx(float(value)), (sheet, place)


def test_a_changed_input_changes_the_excel_file() -> None:
    """The sample has a loss at the start, so the tax of later years depends on it."""
    model = samples.model()
    result = nav.result(model)
    assert result and round(result.nav_per_share, 2) == 1.32
    book = Workbook(excel.workbook(model, result))
    check_workbook(book, model)
    book.known.clear()
    costs = next(i for i, one in enumerate(model.inputs) if one.name == "unit_cost")
    model.inputs[costs].values = [2.25]
    for year in range(model.years):
        book.set(f"{excel.column(year + 2)}{16 + costs}", 2.25)
    check_workbook(book, model)


def test_a_text_is_no_formula() -> None:
    model = samples.model()
    model.name = "=1+1 <b>&\x07"
    result = nav.result(model)
    assert result
    book = Workbook(excel.workbook(model, result))
    assert book.cells["Inputs", "A1"][0] is None


# --- The inputs from the notes ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "text", "amounts", "expected"),
    [
        ("unit_cost", "A cash cost of $2.10 a pound.", [("2.10", None)], [2.1]),
        ("unit_cost", "A cash cost of $2.10 a pound.", [("2.20", None)], None),
        ("unit_cost", "A cash cost of $2,100 per tonne.", [("2,100", None)], "unit"),
        ("unit_cost", "A cash cost of C$2.10 a pound.", [("2.10", None)], "currency"),
        ("unit_cost", "A total cost of $210 million.", [("210", None)], None),
        ("price", "A copper price of $4.50/lb.", [("4.50", None)], [4.5]),
        ("price", "A share price of $4.50.", [("4.50", None)], None),
        ("net_debt", "Net debt of $1.5 billion.", [("1.5", None)], [1500]),
        ("net_debt", "Net cash of $150 million.", [("150", None)], [-150]),
        ("shares", "It has 210 million shares.", [("210", None)], [210]),
        ("tax_rate", "The tax rate is 27%.", [("27", None)], [27]),
        ("tax_rate", "The tax is $27 million.", [("27", None)], None),
        ("output", "Output of 40 million pounds in 2028.", [("40", 2028)], [None, 40]),
        ("output", "Output of 40 thousand tonnes in 2028.", [("40", 2028)], "unit"),
        ("output", "Output of 40 million pounds.", [("40", 2028)], None),
        (
            "capital_spending",
            "Capital of $420 million in 2027. After that $45 million a year.",
            [("420", 2027), ("45", None)],
            [420, 45],
        ),
    ],
)
def test_a_value_is_what_the_note_prints(
    name: Any, text: str, amounts: list[tuple[str, int | None]], expected: Any
) -> None:
    model = samples.model().model_copy(update={"years": 2})
    found = _Found(
        input=name, passage_id="p1", quote=text,
        amounts=[_Amount(number=n, year=y) for n, y in amounts],
    )  # fmt: skip
    assert read_statement(found, text, model) == expected


def test_a_row_with_the_header_of_its_table() -> None:
    """The real model quotes the two lines together."""
    model = samples.model().model_copy(update={"years": 2})
    text = "Year | 2027 | 2028\nPayable copper, million pounds | 5 | 40"
    given = [_Amount(number="5", year=2027), _Amount(number="40", year=2028)]
    found = _Found(input="output", passage_id="p1", quote=text, amounts=given)
    assert read_statement(found, text, model) == [5, 40]


def test_a_value_for_each_year_that_is_written_out() -> None:
    """On Azure the model gave "$45 million a year" once for each year, and code dropped it all."""
    model = samples.model().model_copy(update={"years": 5})
    text = (
        "The mine takes $420 million in 2027. After that, $45 million a year, and $15 million "
        "in 2031."
    )

    def read(quote: str, *amounts: tuple[str, int]) -> Any:
        given = [_Amount(number=n, year=y) for n, y in amounts]
        found = _Found(input="capital_spending", passage_id="p1", quote=quote, amounts=given)
        return read_statement(found, f"Capital spending\n{quote}", model)

    every = [("420", 2027), ("45", 2028), ("45", 2029), ("45", 2030), ("15", 2031)]
    assert read(text, *every) == [420, 45, 45, 45, 15]
    # Two values for years that the note does not name, and no word on each year: a guess.
    assert read(text, ("420", 2027), ("45", 2028), ("15", 2029)) is None
    assert read("The mine takes $420 million in 2027 and $45 million.", *every[:2]) is None


def test_a_row_of_a_table() -> None:
    model = samples.model().model_copy(update={"years": 2})
    text = "Year | 2027 | 2028\nPayable copper, million pounds | 5 | 40"

    def read(*amounts: tuple[str, int]) -> Any:
        given = [_Amount(number=n, year=y) for n, y in amounts]
        row = text.splitlines()[1]
        found = _Found(input="output", passage_id="p1", quote=row, amounts=given)
        return read_statement(found, text, model)

    assert read(("5", 2027), ("40", 2028)) == [5, 40]
    assert read(("40", 2027), ("5", 2028)) is None  # each number under the wrong year


def test_a_number_inside_another_one() -> None:
    assert printed("A cost of $12.10 a pound", "2.10") is None


def test_inputs_from_the_notes(web: NotesWeb, note_ports: Ports, handout: bytes) -> None:
    on = {"company_key": "ZZRL:XZZA"}
    web.add(file=handout, title="Visit", kind="document", event_date="2025-09-12", **on)
    web.add(samples._CALL, title="Call", event_date="2025-08-03", **on)
    model = web.model(years=10)
    web.type_in(model, price=[4.5])
    reply = web.post(f"/api/models/{model['model_id']}/proposals")
    assert reply.status_code == 200
    check_api("ModelDetail", reply.json())
    now = reply.json()["model"]
    by_name = {one["name"]: one for one in now["inputs"]}
    assert by_name["price"]["state"] == "typed"
    assert reply.json()["result"] is None  # nothing is approved by the search
    costs = by_name["unit_cost"]["proposals"]
    assert [(p["values"], p["source"]["title"], p["source"]["place"]) for p in costs] == [
        ([2.1], "Visit", "Page 4"),
        ([2.25], "Call", "Paragraph 2"),
    ]
    output = by_name["output"]["proposals"][0]
    assert output["values"] == [0, 40, 110, 120, 120, 120, 115, 110, 95, 60]
    assert by_name["capital_spending"]["proposals"][0]["values"] == [420, 180, *[45] * 7, 15]
    assert by_name["tax_rate"]["state"] == "blank"

    path = f"/api/models/{model['model_id']}"
    body = {"version": now["version"], "inputs": [{"name": "unit_cost", "proposal": 1}]}
    chosen = web.put(path, json=body).json()["model"]
    cost = next(one for one in chosen["inputs"] if one["name"] == "unit_cost")
    assert (cost["state"], cost["values"], cost["source"]["title"]) == ("approved", [2.25], "Call")
    assert cost["proposals"] == []  # the page asks for a choice while it holds one
    assert web.put(path, json=body).status_code == 409

    # A deleted note takes its approval away.
    web.delete(f"/api/notes/{cost['source']['note_id']}")
    after = web.get(path).json()
    cost = next(one for one in after["model"]["inputs"] if one["name"] == "unit_cost")
    assert cost["state"] == "proposed" and "unit_cost" in after["waiting"]
    assert "2.25 a pound" not in json.dumps(after)


def test_a_proposal_run_when_the_service_is_down(web: NotesWeb, note_ports: Ports) -> None:
    web.add(samples._CALL, company_key="ZZRL:XZZA")
    model = web.model()
    note_ports.models.unavailable = frozenset({"summariser"})  # type: ignore[attr-defined]
    reply = web.post(f"/api/models/{model['model_id']}/proposals")
    assert reply.status_code == 503, reply.text
    assert code(reply) == "service_problem"


def test_the_runs_of_a_day(web: NotesWeb, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "notes_proposals_per_day", 1)
    path = f"/api/models/{web.model()['model_id']}/proposals"
    assert [web.post(path).status_code for _ in range(2)] == [200, 429]
    assert proposals


@pytest.fixture
def open_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fake ranker counts shared words, and the question of a section has many others."""
    monkeypatch.setattr(settings, "gate_notes", 0.3)


# --- The draft ---------------------------------------------------------------------------------


@pytest.mark.usefixtures("open_gate")
def test_a_draft(web: NotesWeb, note_ports: Ports, handout: bytes) -> None:
    visit = web.add(file=handout, title="Visit", kind="document", company_key="ZZRL:XZZA")
    model = web.type_in(web.model(), **EXAMPLE)["model"]
    reply = web.post("/api/drafts", json={"model_id": model["model_id"]})
    assert (reply.status_code, reply.json()["status"]) == (202, "writing")
    check_api("DraftSummary", reply.json())
    web.settle()
    path = f"/api/drafts/{reply.json()['draft_id']}"
    detail = web.get(path).json()
    check_api("DraftDetail", detail)
    draft = detail["draft"]
    check("notes", "draft", draft)
    assert (draft["status"], detail["model_changed"]) == ("ready", False)
    by_key = {section["key"]: section for section in draft["sections"]}
    assert list(by_key)[:3] == ["summary", "rating_and_target", "company"]
    summary = [sentence["text"] for sentence in by_key["summary"]["sentences"]]
    assert len(set(summary)) == len(summary)
    assert by_key["rating_and_target"]["state"] == "blank"
    assert "$105.70 a share" in by_key["valuation"]["sentences"][0]["text"]
    assert by_key["mine"]["sentences"][0]["citations"] == [1]
    assert draft["sources"][0]["note_id"] == visit["note_id"]

    file = web.get(f"{path}/file")
    assert file.headers["content-type"] == word.MEDIA_TYPE
    held = zipfile.ZipFile(BytesIO(file.content))
    for part in held.namelist():
        ElementTree.fromstring(held.read(part))
    text = re.sub(r"<[^>]+>", " ", held.read("word/document.xml").decode())
    assert "1,157.02" in text and "To be set by the analyst" in text and "[1]" in text
    assert "DRAFT" in held.read("word/header1.xml").decode()
    assert word.LABEL in held.read("word/footer1.xml").decode()

    # The draft is a picture of its time: a change of the model only marks it.
    web.type_in(model, price=[60])
    assert web.get(path).json()["model_changed"] is True
    assert web.get(path).json()["draft"] == draft
    assert web.get(path, headers=as_user(OTHER)).status_code == 404
    web.delete(f"/api/models/{model['model_id']}")
    assert web.get(path).json()["model_changed"] is True
    assert web.delete(path).status_code == 204
    assert web.get("/api/drafts").json() == {"items": []}


def test_a_draft_with_no_notes(web: NotesWeb) -> None:
    model = web.type_in(web.model(), **EXAMPLE)["model"]
    draft_id = web.post("/api/drafts", json={"model_id": model["model_id"]}).json()["draft_id"]
    web.settle()
    draft = web.get(f"/api/drafts/{draft_id}").json()["draft"]
    states = {section["key"]: section["state"] for section in draft["sections"]}
    assert draft["status"] == "ready"
    assert (states["industry"], states["risks"], states["sources"]) == ("no_source",) * 3
    missing = next(s for s in draft["sections"] if s["key"] == "missing")["sentences"]
    assert any(one["text"].startswith("Risks: no source") for one in missing)


@pytest.mark.usefixtures("open_gate")
def test_a_draft_when_the_writer_is_down(
    web: NotesWeb, note_ports: Ports, handout: bytes
) -> None:
    web.add(file=handout, title="Visit", kind="document")
    model = web.type_in(web.model(), **EXAMPLE)["model"]
    note_ports.models.unavailable = frozenset({"writer"})  # type: ignore[attr-defined]
    draft_id = web.post("/api/drafts", json={"model_id": model["model_id"]}).json()["draft_id"]
    web.settle()
    assert web.get(f"/api/drafts/{draft_id}").json()["draft"]["status"] == "failed"
    assert web.get(f"/api/drafts/{draft_id}/file").status_code == 404


def test_the_sample_draft_agrees_with_its_model() -> None:
    draft = samples.draft()
    check("notes", "draft", draft.as_json())
    check("notes", "nav_model", draft.model.as_json())
    assert word.document(draft)
