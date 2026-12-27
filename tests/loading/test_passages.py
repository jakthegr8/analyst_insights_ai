"""Passages, their tags and the texts that a model writes (docs/specs/04-loading.md)."""

import dataclasses
import json
from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.facts import companies
from app.facts.companies import CompanyMention
from app.loading import enrich, review
from app.loading.split import normalised_text, split, view_of
from contracts.ports import ParsedElement
from tests.contract.schemas import check
from tests.loading.conftest import World, document, element


def by_type(passages: list[dict[str, Any]], content_type: str) -> list[dict[str, Any]]:
    return [passage for passage in passages if passage["content_type"] == content_type]


async def test_every_file_is_valid_against_its_schema(world: World) -> None:
    outcomes = await world.run()
    for document_id in outcomes:
        file = await world.passage_file(document_id)
        check("loading", "passage_file", file)
        assert file["passage_count"] == len(file["passages"]) == outcomes[document_id].passage_count
        assert [entry["seq"] for entry in file["passages"]] == [
            int(entry["index_doc"]["passage_id"][-4:]) for entry in file["passages"]
        ]
        assert await world.count(document_id, 1) == file["passage_count"]


async def test_the_passages_of_a_report(world: World) -> None:
    await world.run()
    file = await world.passage_file("RPT000123")
    found = [(e["section_path"], e["index_doc"]["content_type"]) for e in file["passages"]]
    disclosures = ["Rating scale", "Company disclosures", "Distribution of ratings"]
    assert found == [
        ([], "table"),
        (["Summary"], "doc_summary"),
        (["Volumes"], "prose"),
        (["Volumes"], "table"),
        (["Pricing"], "prose"),
        (["Valuation"], "prose"),
        (["Risks"], "prose"),
        (["Industry background"], "prose"),
        *((["Disclosures", name], "disclosure") for name in disclosures),
    ]


async def test_a_table(world: World) -> None:
    await world.run()
    table = by_type(await world.passages("RPT000123"), "table")[1]
    assert table["answer_text"].splitlines()[:3] == [
        "Table 1: Results and estimates",
        "$ millions | 2024 | 2025E | 2026E",
        "Revenue | 3,410 | 3,620 | 3,845",
    ]
    assert table["text"].splitlines()[1:] == [
        "Table with 5 rows and 4 columns: $ millions, 2024, 2025E, 2026E",
        "Table 1: Results and estimates",
        "$ millions | 2024 | 2025E | 2026E",
        "Revenue | EBITDA | Net income | Capital spending",
    ]
    prose = [p for p in await world.passages("RPT000123") if p["content_type"] == "prose"]
    assert not any("Table 1" in p["answer_text"] for p in prose)


async def test_a_paragraph_before_a_table_that_is_no_title(world: World) -> None:
    rows = (("a", "b"), ("1", "2"))
    table = ParsedElement(kind="table", page=1, order=0, rows=rows, header_rows=1)
    parsed = document([element("paragraph", "Table 1 shows the volumes."), table])
    drafts, _ = await split(parsed, ())
    assert [d.answer_text for d in drafts] == ["Table 1 shows the volumes.", "a | b\n1 | 2"]


async def test_a_table_over_the_cap(world: World) -> None:
    await world.run()
    file = await world.passage_file("RPT000125")
    pieces = [e for e in file["passages"] if e["index_doc"]["content_type"] == "table"][1:]
    assert len(pieces) > 1 and all(e["tokens"] <= 1024 for e in pieces)
    rows = []
    for piece in pieces:
        title, header, *rest = piece["index_doc"]["answer_text"].splitlines()
        assert title.startswith("Table 1: Monthly carloads") and header.startswith("Month | Grain")
        rows += rest
    assert len(rows) == 120 and rows == sorted(rows)
    # One call for the box and one for the table, not one for each piece.
    calls = [json.loads(text) for role, text in world.models.calls if role == "describer"]
    assert sum(len(call.get("rows", ())) == 121 for call in calls) == 1


async def test_a_table_over_the_cap_whose_header_the_parser_did_not_mark(world: World) -> None:
    """Scenario: A long table with no marked header."""
    top = (("Model (in $M)", "", ""), ("Estimates:", "2025", "2026E"), ("Key drivers", "", ""))
    values = tuple(
        (f"Revenue of the sample segment {n}", f"1,{n}", f"2,{n}") for n in range(100, 400)
    )
    table = ParsedElement(kind="table", page=1, order=0, rows=(*top, *values), header_rows=0)
    drafts, _ = await split(document([table]), ())
    assert len(drafts) > 1
    for draft in drafts:
        assert draft.answer_text.startswith("Model (in $M) |  | \nEstimates: | 2025 | 2026E\n")
    body = [line for draft in drafts for line in draft.answer_text.splitlines()[2:]]
    assert body == [" | ".join(row) for row in (top[2], *values)]


async def test_two_tables_side_by_side(world: World) -> None:
    await world.run()
    tables = by_type(await world.passages("RPT000602"), "table")
    first, second = (table["answer_text"].splitlines() for table in tables)
    assert first[0] == "Table 1: Yield forecasts for Region A (%)"
    assert second[0] == "Table 2: Yield forecasts for Region B (%)"
    assert "10-year | 4.25 | 4.10" in first and "10-year | 4.80 | 4.60" in second
    assert all(line.count(" | ") == 2 for line in first[1:] + second[1:])


async def test_the_header_of_a_passage(world: World) -> None:
    await world.run()
    volumes = by_type(await world.passages("RPT000123"), "prose")[0]
    header, text = volumes["text"].split("\n", 1)
    assert header == (
        "Sample Rail Co. (ZZRL) | ZZRL: Volume recovery supports a higher multiple | 2025-09-25"
        " | Company report | Volumes | page 2"
    )
    assert text == volumes["answer_text"] and volumes["text_exact"] == volumes["text"]
    embedded = "\n".join(text for name, text in world.models.calls if name == "embed")
    assert volumes["text"] in embedded


async def test_legal_pages(world: World) -> None:
    await world.run()
    file = await world.passage_file("RPT000123")
    (part,) = file["stored_parts"]
    assert (part["kind"], part["page_from"], part["page_to"]) == ("legal", 5, 5)
    assert part["text"].startswith("Legal notice\nThis document is a sample.")
    passages = [entry["index_doc"] for entry in file["passages"]]
    assert not any("This document is a sample" in p["text"] for p in passages)
    scale, _, distribution = by_type(passages, "disclosure")
    assert scale["as_of"] == "2025-09-25" and distribution["as_of"] == "2025-06-30"


def tokens(text: str) -> int:
    return -(-len(text.split()) * 13 // 10)


async def test_a_long_section_is_cut_with_an_overlap(world: World) -> None:
    lines = [
        f"Sentence number {n} of the section is about carloads in Region A." for n in range(90)
    ]
    paragraphs = [
        element("paragraph", " ".join(lines[n : n + 9]), page=1 + n // 45) for n in range(0, 90, 9)
    ]
    parsed = document([element("heading", "Volumes", level=1), *paragraphs], 2)
    drafts, _ = await split(parsed, ())
    assert len(drafts) == 3
    assert all(400 <= tokens(draft.answer_text) <= 800 for draft in drafts)
    texts = [draft.answer_text.replace("\n", " ") for draft in drafts]
    for before, after in zip(texts, texts[1:], strict=False):
        shared = [line for line in lines if line in before and line in after]
        assert after.startswith(shared[0]) and before.endswith(shared[-1])
        assert 0 < tokens(" ".join(shared)) <= 0.13 * tokens(before)
    assert all(any(line in text for text in texts) for line in lines)
    assert (drafts[0].page_from, drafts[-1].page_to) == (1, 2)


async def test_a_section_of_a_report_over_800_tokens_is_cut(world: World) -> None:
    await world.run()
    file = await world.passage_file("RPT000501")
    sizes = [e["tokens"] for e in file["passages"] if e["section_path"] == ["Outlook for freight"]]
    assert len(sizes) == 2 and all(400 <= size <= 800 for size in sizes)


async def test_a_long_text_with_no_sentence_end_stays_under_the_cap(world: World) -> None:
    drafts, _ = await split(document([element("paragraph", "carloads " * 3000)]), ())
    assert all(tokens(draft.answer_text) <= 1024 for draft in drafts)
    assert sum(len(draft.answer_text.split()) for draft in drafts) >= 3000


def lower_sections(sizes: list[int], *, table_after: int | None = None) -> list[ParsedElement]:
    """A first-level heading "Outlook" and one section below it for each size, in words."""
    elements = [element("heading", "Outlook", level=1)]
    for number, words in enumerate(sizes):
        elements.append(element("heading", f"Part {number}", level=2))
        elements.append(element("paragraph", f"part{number} " * words, page=1 + number))
        if number == table_after:
            elements.append(element("table", rows=(("a", "b"), ("1", "2")), header_rows=1))
    return elements


async def test_small_sections_below_one_heading_are_joined(world: World) -> None:
    parsed = document(
        [
            element("heading", "Outlook", level=1),
            element("heading", "Grain", level=2),
            element("paragraph", "Grain rose."),
            element("heading", "Coal", level=2),
            element("paragraph", "Coal fell.", page=2),
            element("heading", "Risks", level=1),
            element("paragraph", "The harvest.", page=2),
            element("heading", "Valuation", level=1),
            element("paragraph", "A multiple of 12.", page=2),
        ],
        2,
    )
    drafts, _ = await split(parsed, ())
    # A section at the first level stays a unit of its own, however small.
    paths = [d.section_path for d in drafts]
    assert paths == [["Outlook", "Grain / Coal"], ["Risks"], ["Valuation"]]
    joined = drafts[0]
    assert joined.answer_text == joined.search_text == "Grain\nGrain rose.\nCoal\nCoal fell."
    assert (joined.page_from, joined.page_to, joined.content_type) == (1, 2, "prose")


async def test_joined_sections_keep_the_name_of_each_company(world: World) -> None:
    """Scenario: Small sections on several companies."""
    parsed = document(
        [
            element("heading", "Companies", level=1),
            element("heading", "Sample Rail", level=2),
            element("heading", "Risks", level=3),
            element("paragraph", "Volumes."),
            element("heading", "Sample Pipelines", level=2),
            element("heading", "Valuation", level=3),
            element("paragraph", "A multiple of 12."),
            element("heading", "Risks", level=3),
            element("paragraph", "Tolls."),
        ]
    )
    (joined,), _ = await split(parsed, ())
    assert joined.section_path == ["Companies", "Risks / Valuation"]
    assert joined.answer_text.split("\n") == [
        *("Sample Rail", "Risks", "Volumes."),
        *("Sample Pipelines", "Valuation", "A multiple of 12.", "Risks", "Tolls."),
    ]


async def test_joined_sections_have_the_size_of_a_passage(world: World) -> None:
    """Seven sections of 150 tokens: three and three, and the rest goes on the second group."""
    drafts, _ = await split(document(lower_sections([115] * 7), 7), ())
    assert len(drafts) == 2 and all(400 <= tokens(d.answer_text) <= 800 for d in drafts)
    words = " ".join(d.answer_text for d in drafts).split()
    kept = [word for word in words if word.startswith("part")]
    assert kept == [f"part{n}" for n in range(7) for _ in range(115)]
    assert [(d.page_from, d.page_to) for d in drafts] == [(1, 3), (4, 7)]


async def test_a_section_of_the_usual_size_is_not_joined(world: World) -> None:
    drafts, _ = await split(document(lower_sections([40, 320, 40])), ())
    assert [d.section_path[-1] for d in drafts] == ["Part 0", "Part 1", "Part 2"]


async def test_a_change_of_speaker_ends_a_run(world: World) -> None:
    elements = lower_sections([40, 40, 40])
    spoken = dataclasses.replace(elements[4], text="Management said that volumes rose.")
    drafts, _ = await split(document([*elements[:4], spoken, *elements[5:]]), ())
    assert [(d.section_path[-1], d.view) for d in drafts] == [
        ("Part 0", "firm"),
        ("Part 1", "management"),
        ("Part 2", "firm"),
    ]


async def test_a_table_between_two_small_sections_ends_no_run(world: World) -> None:
    drafts, _ = await split(document(lower_sections([40, 40], table_after=0)), ())
    assert [(d.content_type, d.section_path[-1]) for d in drafts] == [
        ("prose", "Part 0 / Part 1"),
        ("table", "Part 0"),
    ]


def test_the_text_of_a_report_is_normalised() -> None:
    table = ParsedElement(kind="table", page=1, order=0, rows=(("A", "B  c"),))
    parsed = document([element("page_header", "Out"), element("paragraph", " One\n TWO "), table])
    assert normalised_text(parsed) == "one two a b c"


# --- companies and view --------------------------------------------------------------


async def test_a_passage_names_a_second_company(world: World) -> None:
    await world.run()
    passages = await world.passages("RPT000123")
    (named,) = [p for p in passages if "Sample Pipelines Co." in p["answer_text"]]
    assert {"ZZRL:XZZA", "ZZPL:XZZA"} <= set(named["company_keys"])
    others = [p for p in passages if p is not named]
    assert not any("ZZPL:XZZA" in p["company_keys"] for p in others)
    (row,) = await world.catalogue("RPT000123")
    assert row["company_keys"] == ["ZZRL:XZZA"] and "ZZPL:XZZA" in row["named_company_keys"]


async def test_a_report_names_a_company_only_outside_its_prose(world: World) -> None:
    """A heading and a caption: the case of the security review."""
    await world.only("RPT000125")
    named = {"Traffic": "Traffic and Sample Bank Co.", "Figure 1": "Figure 1, Sample Zinc Co."}

    def change(parsed: Any) -> Any:
        elements = list(parsed.elements)
        for place, e in enumerate(elements):
            for old, new in named.items():
                if e.kind in ("heading", "figure") and e.text.startswith(old):
                    elements[place] = dataclasses.replace(e, text=e.text.replace(old, new))
        return document(elements, parsed.page_count)

    await world.edit("RPT000125", change)
    await world.run()
    (row,) = await world.catalogue("RPT000125")
    assert {"ZZBK:XZZA", "ZZ:XZZA"} <= set(row["named_company_keys"])
    assert row["company_keys"] == ["ZZRL:XZZA"]
    file = await world.passage_file("RPT000125")
    for entry in file["passages"]:
        keys, passage = entry["index_doc"]["company_keys"], entry["index_doc"]
        assert ("ZZBK:XZZA" in keys) == (entry["section_path"] == ["Traffic and Sample Bank Co."])
        assert ("ZZ:XZZA" in keys) == (passage["content_type"] == "chart")


@pytest.mark.parametrize(
    "named",
    [
        element("page_header", "Sample Bank Co. | Company report | 2025-09-25"),
        element("page_footer", "For Sample Bank Co."),
        element("heading", "Sample Bank Co.", level=1),  # a section with no text
        element("table", rows=(("a", "b"), ("1", "Sample Bank Co."))),
        element("heading", "Legal notice: Sample Bank Co.", level=2),
        element("footnote", "Sample Bank Co. is a client."),
    ],
    ids=lambda e: e.kind,
)
async def test_every_parsed_text_names_the_companies_of_a_report(
    world: World, named: ParsedElement
) -> None:
    """The element stands at the end, after "Legal notice": in a part that is not indexed."""
    await world.only("RPT000123")

    def change(parsed: Any) -> Any:
        last = dataclasses.replace(named, page=parsed.page_count)
        return document([*parsed.elements, last], parsed.page_count)

    await world.edit("RPT000123", change)
    await world.run()
    (row,) = await world.catalogue("RPT000123")
    assert "ZZBK:XZZA" in row["named_company_keys"]
    passages = await world.passages("RPT000123")
    assert not any("ZZBK:XZZA" in p["company_keys"] for p in passages)


async def test_a_table_cell_names_a_company_on_every_piece(world: World) -> None:
    await world.only("RPT000125")

    def change(parsed: Any) -> Any:
        elements = [
            dataclasses.replace(e, rows=(*e.rows[:-1], ("Sample Bank Co.", *e.rows[-1][1:])))
            if e.rows and len(e.rows) > 100
            else e
            for e in parsed.elements
        ]
        return document(elements, parsed.page_count)

    await world.edit("RPT000125", change)
    await world.run()
    tables = by_type(await world.passages("RPT000125"), "table")[1:]
    assert len(tables) > 1 and all("ZZBK:XZZA" in p["company_keys"] for p in tables)


async def test_the_words_of_management(world: World) -> None:
    await world.run()
    passages = await world.passages("RPT000125")
    views = {p["answer_text"][:22]: p["view"] for p in by_type(passages, "prose")}
    assert views["Management said that t"] == "management"
    assert views["The CFO said that the "] == "mixed"
    assert views["Weekly carloads have r"] == "firm"


def test_the_analyst_comments_on_guidance() -> None:
    assert view_of(["The guidance is a rise of 4%.", "We see 5%.", "Volumes rose."]) == "mixed"


def test_the_other_views() -> None:
    assert view_of(["According to industry data, wages rose.", "Consensus is 4%."]) == "third_party"
    assert view_of(["Management is above consensus."]) == "mixed"
    assert view_of(["The managements of both agree."]) == "firm"  # whole words only
    assert view_of([]) == "firm"


# --- texts of a model ---------------------------------------------------------------


async def test_a_chart_is_never_a_number_source(world: World) -> None:
    await world.run()
    (chart,) = by_type(await world.passages("RPT000125"), "chart")
    assert chart["answer_text"] == "" and chart["number_source"] is False
    assert chart["text"].count("Figure 1: Weekly carloads") == 1


async def test_a_summary_is_written_only_where_the_analyst_wrote_none(world: World) -> None:
    await world.run()
    (own,) = await world.catalogue("RPT000123")
    assert own["has_analyst_summary"] and own["summary_passage_id"] == "RPT000123_v1_0002"
    (row,) = await world.catalogue("RPT000124")
    assert not row["has_analyst_summary"]
    (summary,) = by_type(await world.passages("RPT000124"), "doc_summary")
    assert summary["passage_id"] == row["summary_passage_id"]
    assert summary["number_source"] is False and summary["answer_text"]
    titles = [
        json.loads(text)["title"] for role, text in world.models.calls if role == "summariser"
    ]
    assert own["title"] not in titles and row["title"] in titles


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        ("Weekly carloads of Sample Rail Co. (ZZRL) rose 8.9%.", "number"),
        ("Weekly carloads rose 7.9 points.", "number"),
        ("Dividends, buybacks and mergers dominate everything henceforth.", "support"),
    ],
)
async def test_a_summary_fails_a_check(world: World, reply: str, reason: str) -> None:
    await world.only("RPT000124")
    world.models.canned["summariser"] = [{"match": "", "reply": {"text": reply}}]
    assert (await world.run())["RPT000124"].outcome == "loaded"
    (row,) = await world.catalogue("RPT000124")
    assert row["summary_passage_id"] is None
    assert not by_type(await world.passages("RPT000124"), "doc_summary")
    (item,) = await world.reviews("summary_rejected")
    assert item["detail"] == {"check": reason}


REPORT = "Carloads rose 7.9% in 4Q25. Revenue was $1.6M. Volume fell. Costs rose."


@pytest.mark.parametrize(
    ("replies", "written", "not_in_text"),
    [
        # The words of a unit are not those of the report, and the amount is the same.
        (["Revenue was $1.6 million."], ("Revenue was $1.6 million.", ""), None),
        (
            ["Carloads rose in 3Q25.", "Carloads rose in 4Q25."],
            ("Carloads rose in 4Q25.", ""),
            "3Q25",
        ),
        # A sentence that is still wrong goes, and the others stay.
        (
            ["It was 9%.", "Volume fell. Revenue was $1.6 billion. Costs rose. Carloads rose."],
            ("Volume fell. Costs rose. Carloads rose.", ""),
            "9%",
        ),
        (["It was 9%.", "Volume fell. Carloads rose 9%."], (None, "number"), "9%"),
    ],
)
async def test_the_numbers_of_a_summary(
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    replies: list[str],
    written: tuple[str | None, str],
    not_in_text: str | None,
) -> None:
    asked: list[dict[str, Any]] = []

    async def write(role: str, data: dict[str, Any], limit: int) -> str:
        asked.append(data)
        return replies[len(asked) - 1]

    monkeypatch.setattr(enrich, "_write", write)
    monkeypatch.setattr(world.models, "support", AsyncMock(return_value=1.0))
    passage = {
        "answer_text": REPORT,
        "report_date": "2026-01-15",
        "report_currency": "USD",
        "number_source": True,
        "section": "",
    }
    assert await enrich.summarise("A title", {"p1": passage}) == written
    assert len(asked) == len(replies) and "not_in_text" not in asked[0]
    assert not_in_text is None or asked[1]["not_in_text"] == [not_in_text]


async def test_a_missing_summary_is_added_later(world: World) -> None:
    """The option `--add-summaries`: the version stays, and nothing else is written again."""
    world.models.canned["summariser"] = [{"match": "", "reply": {"text": "Volume rose 99.9%."}}]
    await world.run()
    (before,) = await world.catalogue("RPT000124")
    old = await world.passage_file("RPT000124")
    assert before["summary_passage_id"] is None and await world.reviews("summary_rejected")

    world.models.canned["summariser"] = []
    world.forget_calls()
    await world.run(add_summaries=True)
    assert world.job.counts["summarised"] and not world.job.counts["rejected"]
    assert not world.parser.calls and "describer" not in {role for role, _ in world.models.calls}
    (row,) = await world.catalogue("RPT000124")
    new = await world.passage_file("RPT000124")
    *others, summary = [entry["index_doc"] for entry in new["passages"]]
    assert others == [entry["index_doc"] for entry in old["passages"]]
    assert summary["passage_id"] == row["summary_passage_id"] and len(summary["vector"]) == 1024
    assert summary["content_type"] == "doc_summary" and not summary["number_source"]
    assert summary["company_keys"] and summary["text"].startswith(others[0]["text"].split(" | ")[0])
    assert new["passage_count"] == len(new["passages"]) == await world.count("RPT000124", 1)
    assert new["load_job_id"] == row["load_job_id"] == world.job.load_job_id
    changed = {name for name in row if row[name] != before[name]}
    assert changed <= {"summary_passage_id", "load_job_id", "named_company_keys"}
    assert "summary_rejected" not in {item.kind for item in await review.open_items()}

    # The next runs have nothing to do.
    world.forget_calls()
    await world.run(add_summaries=True)
    assert set(world.job.counts.values()) == {0} and not world.models.calls
    assert {outcome.outcome for outcome in (await world.run()).values()} == {"unchanged"}


async def test_a_text_of_a_model_is_cut_to_its_limit(world: World) -> None:
    await world.only("RPT000125")
    reply = {"text": "The chart shows carloads. " * 100}
    world.models.canned["describer"] = [{"match": '"caption": "Figure 1', "reply": reply}]
    await world.run()
    (chart,) = by_type(await world.passages("RPT000125"), "chart")
    assert 100 < tokens(chart["text"].splitlines()[1]) <= 150


async def test_the_models_are_unavailable(world: World) -> None:
    await world.only("RPT000124")
    world.models.unavailable = frozenset({"describer", "summariser"})
    outcome = (await world.run())["RPT000124"]
    assert outcome.outcome == "loaded"
    assert outcome.error == "first_pages_missing; descriptions_missing: 2; summary_missing"
    table = by_type(await world.passages("RPT000124"), "table")[1]
    assert table["text"].splitlines()[1:] == [
        "Table 1: Estimates after the September data",
        "$ millions | 2025E | 2026E old | 2026E new",
        "Revenue | EBITDA | Net income",
    ]
    assert not await world.reviews("summary_rejected")


async def test_no_report_is_loaded_without_its_vectors(world: World) -> None:
    await world.only("RPT000124")
    world.models.unavailable = frozenset({"embed"})
    outcome = (await world.run())["RPT000124"]
    assert (outcome.outcome, outcome.error) == ("failed", "embed: Unavailable")
    assert not world.indexed() and not await world.catalogue("RPT000124")


@pytest.mark.parametrize("named", [True, False])
async def test_an_abbreviation_counts_in_a_report_that_names_the_company(
    world: World, monkeypatch: pytest.MonkeyPatch, named: bool
) -> None:
    """A row of a table holds the ticker only: another place of the report names the company."""
    right, key = companies.find_companies, "ZZBK:XZZA"

    def find_companies(text: str) -> list[CompanyMention]:
        """The ticker as an abbreviation: weak, unless the same text has the name."""
        weak = "Sample Bank" not in text
        return [
            dataclasses.replace(m, strength="weak") if weak and key in m.company_keys else m
            for m in right(text)
        ]

    def change(parsed: Any) -> Any:
        table = element("table", rows=(("Ticker", "Target"), ("ZZBK", "12.00")))
        name = element("page_footer", "For Sample Bank Co." if named else "For clients.")
        return document([*parsed.elements[:3], table, name, *parsed.elements[3:]], 1)

    monkeypatch.setattr(companies, "find_companies", find_companies)
    await world.only("RPT000125")
    await world.edit("RPT000125", change)
    await world.run()
    found = [p for p in await world.passages("RPT000125") if "ZZBK" in p["text"]]
    assert found and all((key in p["company_keys"]) == named for p in found)
    (row,) = await world.catalogue("RPT000125")
    assert (key in row["named_company_keys"]) == named
