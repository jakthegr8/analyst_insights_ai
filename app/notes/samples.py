"""The sample notes, the sample model and the sample draft, for an account that cannot save.

All of it is invented. It is stored and read as the notes of an owner of its own, so a question on
a sample note takes the same way as one on a real note.
Rules: docs/specs/19-notes-and-drafts.md, "Saving needs a personal account".
"""

import hashlib
from pathlib import Path

from app.models.api import CompanyOption
from app.models.notes import (
    Draft,
    DraftSection,
    DraftSentence,
    DraftSource,
    InputName,
    ModelInput,
    NavModel,
    Note,
    NoteQuote,
    SectionKey,
)
from app.notes import nav, reading, store
from app.ports import ports

_FILES = Path(__file__).parent / "sample_files"  # both files: `uv run python -m fixtures.notes`
_COMPANY = CompanyOption(company_key="ZZCO:TSX", name="Sample Copper Co.", ticker="ZZCO")
_AT = "2026-12-30T09:00:00Z"

_CALL = """Met the CFO and investor relations after the third quarter.
Cost will be nearer $2.25 a pound in the first years, because the pit starts in harder rock.
The capital plan has a contingency of 12%. The CFO sees no need for new shares.
The water permit is expected in the spring of 2027.
Net debt of $150 million at the end of September."""
_PERMIT = """Call with the head of permits of Sample Copper Co.
The water permit is with the regulator since May 2026. A public hearing is planned for March 2027.
A later permit would move the first copper, but not the building of the plant."""
_MARKET = """Lunch with a trader in copper concentrate.
Two smelters cut their output for the winter, so the supply of refined copper stays tight in 2027.
The trader sees demand from grid projects as the main reason for the higher price."""
_RAIL = """Coffee with a rail planner on the line to the North Pit mine.
The siding for the mine takes two trains a day. More trains need a second track.
No date is set for the second track."""


def _id(letter: str, number: int) -> str:
    return f"{letter}{number:032x}"


_VISIT, _CALLED = _id("N", 1), _id("N", 2)


def _note(number: int, title: str, day: str, people: str, **values: object) -> Note:
    return Note.model_validate(
        {
            "note_id": _id("N", number),
            "version": 1,
            "source": "typed",
            "title": title,
            "kind": "meeting",
            "event_date": day,
            "company": _COMPANY,
            "people": people,
            "text": None,
            "parts": None,
            "speakers": [],
            "media_type": None,
            "file_hash": None,
            "page_count": None,
            "seconds": None,
            "status": "reading",
            "reason": None,
            "left_out": 0,
            "created_at": f"{day}T12:00:00Z",
            "changed_at": f"{day}T12:00:00Z",
            "deleted_at": None,
            **values,
        }
    )


def notes(handout: bytes) -> list[Note]:
    return [
        _note(
            1,
            "Site visit, North Pit mine",
            "2026-12-12",
            "Head of mine planning",
            source="pdf",
            kind="document",
            media_type="application/pdf",
            file_hash=hashlib.sha256(handout).hexdigest(),
            page_count=5,
        ),
        _note(
            2,
            "Call with management after the third quarter",
            "2026-11-03",
            "CFO, investor relations",
            kind="call",
            text=_CALL,
        ),
        _note(3, "Call on the water permit", "2026-12-18", "Head of permits", kind="call",
              text=_PERMIT),
        _note(4, "Lunch on the copper market", "2026-12-08", "A trader", company=None,
              text=_MARKET),
        _note(5, "Coffee on the rail line", "2026-11-24", "A rail planner", text=_RAIL),
    ]  # fmt: skip


def _quote(note_id: str, place: str, quote: str) -> NoteQuote:
    title, day = {
        _VISIT: ("Site visit, North Pit mine", "2026-12-12"),
        _CALLED: ("Call with management after the third quarter", "2026-11-03"),
    }[note_id]
    return NoteQuote(note_id=note_id, title=title, event_date=day, place=place, quote=quote)


def model() -> NavModel:
    def one(name: InputName, values: list[float | None], source: NoteQuote | None) -> ModelInput:
        state = "approved" if source else "typed"
        return ModelInput(name=name, values=values, state=state, source=source, proposals=[])

    output = "Payable copper, million pounds | 0 | 40 | 110 | 120 | 120 | 120 | 115 | 110 | 95 | 60"
    capital = (
        "Building the mine takes $420 million in 2027 and $180 million in 2028. After that, "
        "sustaining capital is $45 million a year, and $15 million in 2036."
    )
    return NavModel(
        model_id=_id("M", 1),
        version=1,
        name="North Pit mine",
        company=_COMPANY,
        currency="USD",
        metal="Copper",
        unit="lb",
        first_year=2027,
        years=10,
        inputs=[
            one(
                "output",
                [0, 40, 110, 120, 120, 120, 115, 110, 95, 60],
                _quote(_VISIT, "Page 3", output),
            ),
            one("price", [4.5], None),
            one(
                "unit_cost",
                [2.1],
                _quote(
                    _VISIT,
                    "Page 4",
                    "We plan for a cash cost of $2.10 a pound over the life of the mine.",
                ),
            ),
            one("capital_spending", [420, 180, *[45] * 7, 15], _quote(_VISIT, "Page 4", capital)),
            one("tax_rate", [27], None),
            one("discount_rate", [8], None),
            one(
                "net_debt",
                [150],
                _quote(
                    _CALLED, "Paragraph 5", "Net debt of $150 million at the end of September."
                ),
            ),
            one(
                "shares",
                [210],
                _quote(
                    _VISIT, "Page 2", "The company has 210 million shares, fully diluted."
                ),
            ),
        ],
        refused=[],
        created_at=_AT,
        changed_at=_AT,
    )


def draft() -> Draft:
    used = model()
    result = nav.result(used)
    assert result

    def section(key: SectionKey, *sentences: tuple[str, list[int]]) -> DraftSection:
        told = [DraftSentence(text=text, citations=cited) for text, cited in sentences]
        return DraftSection(key=key, state="written" if told else "no_source", sentences=told)

    value = (
        f"At a discount rate of 8%, the model gives a NAV of US${result.nav_company:,.0f} million "
        f"for the company, or US${result.nav_per_share:,.2f} a share."
    )
    plan = (
        "The note of 12 December 2026 says that building the mine takes $420 million in 2027 and "
        "$180 million in 2028."
    )
    return Draft(
        draft_id=_id("D", 1),
        created_at=_AT,
        status="ready",
        model=used,
        result=result,
        sections=[
            section(
                "summary",
                ("Sample Copper Co. is building the North Pit mine.", [1]),
                (plan, [1]),
                (value, []),
            ),
            DraftSection(key="rating_and_target", state="blank", sentences=[]),
            section(
                "company",
                ("Sample Copper Co. is building the North Pit mine.", [1]),
                ("The note of 12 December 2026 gives 210 million shares, fully diluted.", [1]),
            ),
            section("industry"),
            section("management"),
            section(
                "mine",
                (plan, [1]),
                ("Management said in the note of 3 November 2026 that cost will be nearer $2.25 "
                 "a pound in the first years, because the pit starts in harder rock.", [2]),
            ),
            section(
                "financial_position",
                ("The note of 3 November 2026 gives net debt of $150 million at the end of "
                 "September.", [2]),
                ("The CFO sees no need for new shares.", [2]),
            ),
            section(
                "valuation",
                (value, []),
                ("The approved inputs of the model come from the notes of the analyst.", [1, 2]),
            ),
            section("risks"),
            section(
                "missing",
                ("Rating and price target: to be set by the analyst.", []),
                ("Industry: no source found in your notes.", []),
                ("Management: no source found in your notes.", []),
                ("Risks: no source found in your notes.", []),
                ("Inputs that you typed, with no note as their source: metal price, tax rate, "
                 "discount rate.", []),
            ),
            section("sources"),
        ],
        sources=[
            DraftSource(
                no=1,
                note_id=_VISIT,
                title="Site visit, North Pit mine",
                event_date="2026-12-12",
                places=["Page 1", "Page 2", "Page 3", "Page 4"],
            ),
            DraftSource(
                no=2,
                note_id=_CALLED,
                title="Call with management after the third quarter",
                event_date="2026-11-03",
                places=["Paragraph 2", "Paragraph 3", "Paragraph 5"],
            ),
        ],
    )  # fmt: skip


async def install() -> None:
    """Store what is new or changed since the last start. An item that is gone is not taken out."""
    held = store.shelf(store.SAMPLES)
    handout = (_FILES / "handout.pdf").read_bytes()
    for note in notes(handout):
        before = held.notes.get(note.note_id)
        # What the reading has written into the stored note is no change.
        read = {"status": "reading", "reason": None, "left_out": 0}
        if before and before.model_copy(update=read) == note:
            continue
        if note.source == "pdf":
            files = ports().files
            where = store.path(held.owner, "files", note.note_id)
            await files.put("notes", where, handout, overwrite=True)
            # The elements come with the application, so that no parser is paid for them.
            where = store.path(held.owner, "parsed", f"{note.note_id}.json")
            elements = (_FILES / "handout.parsed.json").read_bytes()
            await files.put("notes", where, elements, overwrite=True)
        await store.save_note(held, note)
        reading.begin(held, note)
    if (one := model()) != held.models.get(one.model_id):
        await store.save_model(held, one)
    if (written := draft()) != held.drafts.get(written.draft_id):
        await store.save_draft(held, written)
