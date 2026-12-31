"""A sentence from a note names a speaker only when the note does."""

import pytest

from app.answer.speakers import guessed_holder, named_by_the_note
from app.notes.samples import _CALL, _MARKET, _PERMIT

PARTS = """Speaker 1: How much contingency is in the capital plan?
Speaker 2: The contingency is 12%. We do not see a need for new shares."""


@pytest.mark.parametrize(
    ("note", "written", "shown"),
    [
        # What the real model wrote on 2026-12-31. The note names the CFO for the new shares only.
        (_CALL, "The CFO stated that the water permit is expected in the spring of 2027.",
         "The note says that the water permit is expected in the spring of 2027."),
        (_CALL, "The CFO stated that the capital plan includes a contingency of 12%.",
         "The note says that the capital plan includes a contingency of 12%."),
        (_CALL, "The CFO mentioned that the pit starts in harder rock.",
         "The note says that the pit starts in harder rock."),
        (_CALL, "The CFO expressed that there is no need for new shares.", None),
        (_CALL, "The CFO of Sample Copper Co. mentioned that there is no need for new shares.",
         None),
        (_CALL, "The note mentions that the CFO stated that the capital plan has a contingency "
         "of 12%.", "The note mentions that the capital plan has a contingency of 12%."),
        (_CALL, "The note of 3 November says that net debt is $150 million.", None),
        (_CALL, "The plan has a contingency of 12%, and the CFO stated that the water permit is "
         "expected in the spring of 2027.",
         "The plan has a contingency of 12%, and the note says that the water permit is expected "
         "in the spring of 2027."),
        (_CALL, "According to the CFO, net debt was $150 million.",
         "According to the note, net debt was $150 million."),
        (_CALL, "The CFO mentioned a contingency of 12%.",
         "The note mentioned a contingency of 12%."),
        (_PERMIT, "The head of permits of Sample Copper Co. stated that a public hearing is "
         "planned for March 2027.",
         "The note says that a public hearing is planned for March 2027."),
        (PARTS, "Speaker 2 mentioned that there is no need for new shares.", None),
        (PARTS, "Speaker 1 stated that the contingency is 12%.",
         "The note says that the contingency is 12%."),
        # Live on 2026-12-31: "Net debt" was taken for a speaker, and the subject was lost.
        (_CALL, "Net debt reported to be $150 million at the end of September.", None),
        (_CALL, "The capital plan indicates a contingency of 12%.", None),
        ("CFO: The permit is expected in spring.", "The CFO said that the permit is expected in "
         "spring.", None),
    ],
)  # fmt: skip
def test_a_reported_sentence(note: str, written: str, shown: str | None) -> None:
    assert named_by_the_note(written, [note]) == (shown or written)


def test_a_view_of_a_person() -> None:
    assert guessed_holder("The CFO expects the water permit in the spring of 2027.", [_CALL])
    assert not guessed_holder("The CFO sees no need for new shares.", [_CALL])
    label = "CFO: The permit is expected in spring."
    assert not guessed_holder("The CFO said that the permit is expected in spring.", [label])
    assert not guessed_holder("The company expects the water permit in spring.", [_CALL])
    trader = "The trader attributes the higher price to demand from grid projects."
    assert not guessed_holder(trader, [_MARKET])
