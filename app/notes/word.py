"""The Word file of a draft. Each page carries the word "Draft" and the label of an AI text.

Rules: docs/specs/19-notes-and-drafts.md, "The draft is written from notes and one model only".
"""

from collections.abc import Sequence

from app.facts.values import day
from app.models.notes import Draft, DraftSection, NavModel, NavResult
from app.notes import names
from app.notes._office import HEAD, OFFICE, clean, package, relations
from app.notes.drafts import NO_SOURCE, TITLES

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
LABEL = "AI-generated text. Not a research report. Verify against the source."
_MAIN = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_KIND = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_BY_ANALYST = "To be set by the analyst"
_STYLES = f"""{HEAD}<w:styles xmlns:w="{_MAIN}"><w:docDefaults><w:rPrDefault><w:rPr>
<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/>
<w:lang w:val="en-CA"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>
<w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>
<w:rPr><w:b/><w:sz w:val="36"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/>
<w:spacing w:before="320" w:after="100"/><w:outlineLvl w:val="0"/></w:pPr>
<w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/>
<w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:pPr><w:keepNext/>
<w:spacing w:before="200" w:after="80"/><w:outlineLvl w:val="1"/></w:pPr>
<w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style></w:styles>"""


def _run(text: str, *, bold: bool = False, small: bool = False) -> str:
    look = "<w:b/>" * bold + '<w:sz w:val="18"/>' * small
    return f'<w:r><w:rPr>{look}</w:rPr><w:t xml:space="preserve">{clean(text)}</w:t></w:r>'


def _line(text: str, style: str = "Normal", *, bold: bool = False, small: bool = False) -> str:
    look = _run(text, bold=bold, small=small)
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{look}</w:p>'


def _table(rows: Sequence[Sequence[str]], widths: Sequence[int]) -> str:
    """The first row is the header, and it stands again on each page. Numbers go to the right."""
    lines = "".join(
        f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="BBBCBC"/>'
        for side in ("top", "bottom", "insideH")
    )
    grid = "".join(f'<w:gridCol w:w="{width}"/>' for width in widths)
    body = ""
    for number, row in enumerate(rows):
        head = "<w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>" if number == 0 else (
            "<w:trPr><w:cantSplit/></w:trPr>"
        )
        cells = ""
        for place, (text, width) in enumerate(zip(row, widths, strict=True)):
            is_number = place > 0 and all(
                not one[place].strip(" -0123456789.,%+") for one in rows[1:]
            )
            side = '<w:jc w:val="right"/>' if is_number else ""
            cells += (
                f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr><w:p><w:pPr>'
                f'<w:spacing w:before="30" w:after="30" w:line="240" w:lineRule="auto"/>{side}'
                f"</w:pPr>{_run(text, bold=number == 0, small=True)}</w:p></w:tc>"
            )
        body += f"<w:tr>{head}{cells}</w:tr>"
    total = sum(widths)
    return (
        f'<w:tbl><w:tblPr><w:tblW w:w="{total}" w:type="dxa"/><w:tblBorders>{lines}'
        f'</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid>{grid}</w:tblGrid>'
        f"{body}</w:tbl><w:p/>"
    )


def _valuation(draft: Draft) -> str:
    model, result = draft.model, draft.result
    number = {source.note_id: source.no for source in draft.sources}
    inputs = [("Input", "Value", "Unit", "Source")]
    for one in model.inputs:
        source = one.source
        told = "Typed by the analyst"
        if source:
            told = f"[{number.get(source.note_id, '')}] {source.title}, {source.place}"
        inputs.append(
            (names.LABELS[one.name], names.values(model, one.values),
             names.unit(model, one.name), told)
        )  # fmt: skip
    return (
        _line("Inputs", "Heading2")
        + _table(inputs, (2000, 3000, 1500, 2860))
        + _line(f"Cash flows, {names.SYMBOL[model.currency]} million", "Heading2")
        + _table(_flows(model, result), (900, 1410, 1410, 1410, 1410, 1410, 1410))
        + _line("Net asset value", "Heading2")
        + _table(_value(model, result), (5860, 3500))
        + _line(f"NAV per share, {names.SYMBOL[model.currency]}", "Heading2")
        + _line("Discount rate down, change of the metal price across.", small=True)
        + _table(_sensitivity(result), (1860, 1500, 1500, 1500, 1500, 1500))
        + _line(
            "Code calculated every figure. Capital spending lowers tax in the year it is spent, "
            "and a loss lowers the tax of later years. No royalty, depreciation or working "
            "capital. Cash flows are discounted from the end of each year.",
            small=True,
        )
    )


def _flows(model: NavModel, result: NavResult) -> list[Sequence[str]]:
    head = ("Year", "Revenue", "Operating cost", "Capital spending", "Before tax", "Tax",
            "After tax")  # fmt: skip
    columns = (result.revenue, result.operating_cost, result.capital_spending, result.before_tax,
               result.tax, result.cash_flow)  # fmt: skip
    rows: list[Sequence[str]] = [head]
    for place, amounts in enumerate(zip(*columns, strict=True)):
        rows.append((str(model.first_year + place), *(names.number(a, 1) for a in amounts)))
    return rows


def _value(model: NavModel, result: NavResult) -> list[Sequence[str]]:
    money = names.SYMBOL[model.currency]
    return [
        ("Measure", "Value"),
        (f"NAV of the mine, {money} million", names.number(result.nav_mine)),
        (f"Net debt, {money} million", names.number(result.net_debt)),
        (f"NAV of the company, {money} million", names.number(result.nav_company)),
        ("Diluted shares, million", names.number(result.shares)),
        (f"NAV per share, {money}", f"{result.nav_per_share:,.2f}"),
    ]


def _sensitivity(result: NavResult) -> list[Sequence[str]]:
    rows: list[Sequence[str]] = [
        ("Discount rate", *(f"{change:+g}%" if change else "0%" for change in result.price_changes))
    ]
    for rate, row in zip(result.rates, result.sensitivity, strict=True):
        cells = ("-" if value is None else f"{value:,.2f}" for value in row)
        rows.append((f"{names.number(rate)}%", *cells))
    return rows


def _section(draft: Draft, section: DraftSection) -> str:
    found = _line(TITLES[section.key], "Heading1")
    if section.key == "rating_and_target":
        fields = [("Field", "Value"), ("Rating", _BY_ANALYST), ("Price target", _BY_ANALYST)]
        return found + _table(fields, (3000, 6360))
    if section.state == "no_source":
        return found + _line(f"{NO_SOURCE}.")
    for sentence in section.sentences:
        marks = "".join(f" [{no}]" for no in sentence.citations)
        found += _line(sentence.text + marks)
    if section.key == "valuation":
        found += _valuation(draft)
    if section.key == "sources":
        for source in draft.sources:
            places = f", {', '.join(source.places)}" if source.places else ""
            found += _line(f"[{source.no}] {source.title}, {day(source.event_date)}{places}")
    return found


def document(draft: Draft) -> bytes:
    model = draft.model
    body = (
        _line(f"{model.company.name} ({model.company.ticker}): initiation", "Title")
        + _line("DRAFT", bold=True)
        + _line(
            f"Written on {day(draft.created_at)} from private notes and the model {model.name}. "
            "No published report was used."
        )
        + "".join(_section(draft, section) for section in draft.sections)
    )
    page = (
        '<w:sectPr><w:headerReference w:type="default" r:id="rId2"/>'
        '<w:footerReference w:type="default" r:id="rId3"/>'
        '<w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" '
        'w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr>'
    )
    spaces = f'xmlns:w="{_MAIN}" xmlns:r="{OFFICE}"'
    return package(
        {
            "_rels/.rels": relations({"rId1": ("officeDocument", "word/document.xml")}),
            "word/_rels/document.xml.rels": relations(
                {
                    "rId1": ("styles", "styles.xml"),
                    "rId2": ("header", "header1.xml"),
                    "rId3": ("footer", "footer1.xml"),
                }
            ),
            "word/document.xml": f"{HEAD}<w:document {spaces}><w:body>{body}{page}</w:body>"
            "</w:document>",
            "word/styles.xml": _STYLES,
            "word/header1.xml": f"{HEAD}<w:hdr {spaces}>{_line('DRAFT', bold=True)}</w:hdr>",
            "word/footer1.xml": f"{HEAD}<w:ftr {spaces}>{_line(LABEL, small=True)}</w:ftr>",
        },
        {
            "word/document.xml": f"{_KIND}.document.main+xml",
            "word/styles.xml": f"{_KIND}.styles+xml",
            "word/header1.xml": f"{_KIND}.header+xml",
            "word/footer1.xml": f"{_KIND}.footer+xml",
        },
    )
