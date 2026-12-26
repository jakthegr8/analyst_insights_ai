"""From the elements of a report to its passages, by the structure of the report.

Rules: docs/specs/04-loading.md, "Passages follow the structure of the report" and "Each passage
is tagged with its companies and its view".
"""

import math
import re
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field, replace
from os.path import commonprefix
from typing import Literal

from app.answer.numbers import rows_over_values
from app.models.loading import StoredPart
from app.ports import ports
from app.settings import MANAGEMENT_TERMS, THIRD_PARTY_TERMS, settings
from contracts.ports import ParsedDocument, ParsedElement

ContentType = Literal["prose", "table", "chart", "key_points", "doc_summary", "disclosure"]
View = Literal["firm", "management", "third_party", "mixed"]

# Headings with a meaning of their own, in lower case (fixtures/README.md).
_ANALYST_UNITS: dict[str, ContentType] = {"summary": "doc_summary", "key points": "key_points"}
_DISCLOSURES = "disclosures"
_DISCLOSURE_PARTS = {"rating scale", "company disclosures", "distribution of ratings"}
_LEGAL = "legal notice"  # from this heading to the end of the report

# The title of a table is the paragraph right before it, in the form "Table 3: ...".
_TABLE_TITLE = re.compile(r"Table \w+:\s", re.I)

# A sentence ends at a line end, or at a full stop before a capital, a digit or a quotation
# mark. "Sample Rail Co. (ZZRL)" and "Sample Rail Co. Volumes" are not cut.
_SENTENCE_END = re.compile(
    r"\s*\n\s*|(?<=[.!?])(?<!\bCo\.)(?<!\bInc\.)(?<!\bLtd\.)(?<!\bCorp\.)\s+(?=[A-Z0-9$\"“])"
)


@dataclass(frozen=True)
class Draft:
    """A passage before its tags, its description and its key."""

    content_type: ContentType
    section_path: list[str]
    page_from: int
    page_to: int
    answer_text: str  # empty for a chart
    search_text: str  # for a chart the caption; for a table also the header cells and row labels
    view: View
    source: ParsedElement | None = None  # the table or the chart, for its description
    caption: str = ""


@dataclass(frozen=True)
class _Unit:
    """A paragraph, or a sentence of one."""

    order: int
    page: int
    text: str
    starts_line: bool = True
    tokens: int = 0


@dataclass
class _Section:
    path: list[str]
    elements: list[ParsedElement] = field(default_factory=list)


def sentences(text: str) -> list[str]:
    return [sentence for sentence in _SENTENCE_END.split(text.strip()) if sentence]


def _holds(terms: Sequence[str]) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, terms))})(?!\w)", re.I)


_MANAGEMENT, _THIRD_PARTY = _holds(MANAGEMENT_TERMS), _holds(THIRD_PARTY_TERMS)


def view_of(units: Iterable[str]) -> View:
    """Whose words these are. A unit is a sentence, a caption or a header cell."""
    held = [(bool(_MANAGEMENT.search(u)), bool(_THIRD_PARTY.search(u))) for u in units]
    if not any(management or third for management, third in held):
        return "firm"
    if all(management and not third for management, third in held):
        return "management"
    if all(third and not management for management, third in held):
        return "third_party"
    return "mixed"


def body(parsed: ParsedDocument) -> list[ParsedElement]:
    """The elements without the page headers and footers."""
    return [e for e in parsed.elements if e.kind not in ("page_header", "page_footer")]


def texts_of(element: ParsedElement) -> list[str]:
    """Each text of an element on its own: its words or its caption, and every cell."""
    return [element.text, *(cell for row in element.rows or () for cell in row)]


def _words(element: ParsedElement) -> str:
    cells = (" ".join(row) for row in element.rows or ())
    return "\n".join(filter(None, (element.text, *cells)))


def normalised_text(parsed: ParsedDocument) -> str:
    """The words of the report, cells included, in lower case with single spaces."""
    return " ".join(" ".join(_words(element) for element in body(parsed)).split()).lower()


def _sections(parsed: ParsedDocument) -> list[_Section]:
    sections = [_Section([])]
    path: list[tuple[int, str]] = []
    titled = False
    for element in body(parsed):
        if element.kind == "title" and not titled:
            titled = True  # the title is a field of every passage
        elif element.kind in ("heading", "title"):
            level = element.level or 1
            path = [step for step in path if step[0] < level] + [(level, element.text.strip())]
            sections.append(_Section([text for _, text in path]))
        else:
            sections[-1].elements.append(element)
    return sections


async def split(
    parsed: ParsedDocument, analyst_names: Collection[str]
) -> tuple[list[Draft], list[StoredPart]]:
    """The passages in reading order, and the text that is kept and not indexed."""
    drafts: list[Draft] = []
    stored: list[StoredPart] = []
    legal: list[_Section] = []
    for section in _sections(parsed):
        names = [name.lower() for name in section.path]
        if legal or _LEGAL in names:
            legal.append(section)
            continue
        content_type: ContentType = "prose"
        if any(name in _DISCLOSURE_PARTS for name in names):
            content_type = "disclosure"
        elif _DISCLOSURES in names:
            stored += _stored([section])
            continue
        elif len(names) == 1:
            content_type = _ANALYST_UNITS.get(names[0], "prose")
        elif not names:
            # The author line above the first heading is a field of every passage.
            section.elements = [e for e in section.elements if e.text.strip() not in analyst_names]
        drafts += await _passages(section, content_type)
    return await _join_small(drafts), stored + _stored(legal)


async def _join_small(drafts: list[Draft]) -> list[Draft]:
    """Small prose sections below one first-level heading, joined to passages of the usual size.

    A report with a heading over every paragraph gave prose passages of 140 tokens at the median,
    and 4 in 10 under 100 tokens (live store, 2026-12-26). A section at the first level stays one
    unit, as the analyst wrote it. A table or a chart between two sections ends no run. A change
    of speaker does: a join of them would mark the words of the firm as `mixed`.
    """
    count = ports().models.count_tokens
    least, most = settings.passage_min_tokens, settings.passage_max_tokens
    groups: list[list[tuple[int, int]]] = []  # of the open run: the place and the tokens of a part
    now: dict[int, Draft | None] = {}  # the place of a part to what stands there after the join

    def close() -> None:
        # A rest under the size goes on the group before it, when the two fit.
        if len(groups) > 1 and sum(tokens for _, tokens in groups[-1]) < least:
            if sum(tokens for group in groups[-2:] for _, tokens in group) <= most:
                groups[-2:] = [groups[-2] + groups[-1]]
        for group in groups:
            first, *others = (place for place, _ in group)
            if others:
                now[first] = _joined([drafts[place] for place, _ in group])
                now.update(dict.fromkeys(others))
        groups.clear()

    top = view = None
    for place, draft in enumerate(drafts):
        if draft.content_type != "prose":
            continue
        path = draft.section_path
        tokens = await count("\n".join((*path[-1:], draft.answer_text)))
        small = len(path) > 1 and tokens < least
        if not small or path[0] != top or draft.view != view:
            close()
        top, view = (path[0] if path else None), draft.view
        if small:
            if not groups or sum(size for _, size in groups[-1]) >= least:
                groups.append([])
            groups[-1].append((place, tokens))
    close()
    kept = (now.get(place, draft) for place, draft in enumerate(drafts))
    return [draft for draft in kept if draft]


def _joined(parts: list[Draft]) -> Draft:
    """One passage of several sections. Each part stands under its heading, and under each wider
    heading that starts there: over "Risks", the company that these risks are of. The path ends
    with the headings of all parts, so that a reader of the path still finds each one."""
    paths = [part.section_path for part in parts]
    shared = 0
    while all(len(path) > shared and path[shared] == paths[0][shared] for path in paths):
        shared += 1
    names = dict.fromkeys(path[-1] for path in paths if len(path) > shared)
    lines: list[str] = []
    before = paths[0][:shared]
    for path, part in zip(paths, parts, strict=True):
        kept = len(commonprefix([before, path[:-1]]))
        lines += [*path[max(kept, shared) :], part.answer_text]
        before = path
    text = "\n".join(lines)
    return Draft(
        content_type="prose",
        section_path=paths[0][:shared] + [" / ".join(names)] * bool(names),
        page_from=min(part.page_from for part in parts),
        page_to=max(part.page_to for part in parts),
        answer_text=text,
        search_text=text,
        view=view_of(sentences(text)),
    )


def _stored(sections: list[_Section]) -> list[StoredPart]:
    elements = [element for section in sections for element in section.elements]
    if not elements:
        return []
    text = "\n".join(
        part
        for section in sections
        for part in (*section.path[-1:], *(_words(element) for element in section.elements))
    )
    pages = [element.page for element in elements]
    return [StoredPart(kind="legal", page_from=min(pages), page_to=max(pages), text=text)]


async def _passages(section: _Section, content_type: ContentType) -> list[Draft]:
    found: list[tuple[int, Draft]] = []  # with the place of its first element
    prose: list[_Unit] = []
    for element in section.elements:
        text = element.text.strip()
        if element.kind == "table":
            title = ""
            if prose and prose[-1].order == _before(section, element):
                if _TABLE_TITLE.match(prose[-1].text):
                    title = prose.pop().text
            for draft in await _table(element, title, section.path, content_type):
                found.append((element.order, draft))
        elif element.kind == "figure":
            if text or element.image:
                draft = Draft(
                    content_type="chart",
                    section_path=section.path,
                    page_from=element.page,
                    page_to=element.page,
                    answer_text="",
                    search_text=text,
                    view=view_of([text]),
                    source=element,
                    caption=text,
                )
                found.append((element.order, draft))
        elif text:
            prose.append(_Unit(element.order, element.page, text))
    # What the analyst wrote as one unit, and a disclosure part, stay whole up to the cap.
    prose_only = content_type == "prose"
    whole = settings.passage_max_tokens if prose_only else settings.passage_cap_tokens
    for piece in await _cut(prose, whole):
        text = "".join(("\n" if u.starts_line else " ") + u.text for u in piece).strip()
        draft = Draft(
            content_type=content_type,
            section_path=section.path,
            page_from=min(unit.page for unit in piece),
            page_to=max(unit.page for unit in piece),
            answer_text=text,
            search_text=text,
            view=view_of(sentences(text)),
        )
        found.append((piece[0].order, draft))
    return [draft for _, draft in sorted(found, key=lambda pair: pair[0])]


def _before(section: _Section, element: ParsedElement) -> int:
    """The `order` of the element before this one in the section, or -1."""
    place = section.elements.index(element)
    return section.elements[place - 1].order if place else -1


async def _cut(paragraphs: list[_Unit], whole: int) -> list[list[_Unit]]:
    """One piece up to `whole` tokens. A longer section is cut at sentence ends, evenly.

    The size is chosen so that a piece with its overlap stays between 400 and 800 tokens, give or
    take half a sentence.
    """
    if not paragraphs:
        return []
    count, cap = ports().models.count_tokens, settings.passage_cap_tokens
    if await count("\n".join(unit.text for unit in paragraphs)) <= whole:
        return [paragraphs]

    units: list[_Unit] = []
    longest = cap - settings.passage_max_tokens
    for paragraph in paragraphs:
        for number, sentence in enumerate(sentences(paragraph.text)):
            unit = replace(paragraph, text=sentence, starts_line=number == 0)
            units += await _parts(unit, await count(sentence), longest)

    total = sum(unit.tokens for unit in units)
    pieces = math.ceil(total * (1 + settings.passage_overlap) / settings.passage_max_tokens)
    target = total / pieces
    groups: list[list[_Unit]] = [[] for _ in range(pieces)]
    done = 0
    for unit in units:
        groups[min(pieces - 1, int((done + unit.tokens / 2) / target))].append(unit)
        done += unit.tokens
    groups = [group for group in groups if group]

    result = groups[:1]
    for before, group in zip(groups, groups[1:], strict=False):
        room = cap - sum(unit.tokens for unit in group)
        overlap: list[_Unit] = []
        size = 0
        for unit in reversed(before):
            size += unit.tokens
            # Whole sentences only, and one at least when the cap allows it.
            if size > (settings.passage_overlap * target if overlap else room):
                break
            overlap.insert(0, unit)
        result.append(overlap + group)
    return result


async def _parts(unit: _Unit, tokens: int, longest: int) -> list[_Unit]:
    """The sentence, or groups of its words when it is too long to place whole."""
    if tokens <= longest:
        return [replace(unit, tokens=tokens)]
    words = unit.text.split()
    size = max(1, len(words) * longest // tokens)
    texts = [" ".join(words[start : start + size]) for start in range(0, len(words), size)]
    return [
        replace(
            unit,
            text=text,
            starts_line=unit.starts_line and number == 0,
            tokens=await ports().models.count_tokens(text),
        )
        for number, text in enumerate(texts)
    ]


async def _table(
    element: ParsedElement, title: str, path: list[str], content_type: ContentType
) -> list[Draft]:
    """One passage, or pieces up to the cap that each repeat the title and the header rows."""
    rows = [[cell.replace("\n", " ").strip() for cell in row] for row in element.rows or ()]
    if not any(cell for row in rows for cell in row):
        return []
    lines = [" | ".join(row) for row in rows]
    # The parser marks no header row in some tables with a header. Without it a later piece holds
    # values with no year and no unit.
    head = element.header_rows or rows_over_values(rows)
    top = [title] * bool(title) + lines[:head]
    rest = lines[head:]
    count, cap = ports().models.count_tokens, settings.passage_cap_tokens
    bodies = [rest]  # the rows of each piece
    if await count("\n".join(top + rest)) > cap:
        bodies = []
        held: list[str] = []
        start = size = await count("\n".join(top))
        for line in rest:
            tokens = await count(line) + 1  # the line end
            if size + tokens > cap and held:
                bodies.append(held)
                held, size = [], start
            held.append(line)
            size += tokens
        bodies.append(held)
    header_cells = [cell for row in rows[: element.header_rows] for cell in row if cell]
    return [
        Draft(
            content_type="table" if content_type != "disclosure" else "disclosure",
            section_path=path,
            page_from=element.page,
            page_to=element.page,
            answer_text="\n".join(top + body),
            search_text="\n".join(
                filter(None, (title, " | ".join(header_cells), " | ".join(_row_labels(body))))
            ),
            view=view_of(filter(None, (title, *header_cells))),
            source=element,
            caption=title,
        )
        for body in bodies
    ]


def _row_labels(body: list[str]) -> list[str]:
    """The first cell of each row, when it holds a letter, each label once.

    Without them a question that names a row found a table only when the description of the
    table named that row: no search field held the rows. A year or an amount is no label.
    """
    cells = (line.partition(" | ")[0] for line in body)
    return list(dict.fromkeys(cell for cell in cells if any(map(str.isalpha, cell))))
