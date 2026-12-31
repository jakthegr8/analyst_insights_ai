"""The Excel file of a model. Each calculated cell holds a formula that leads to the inputs.

Rules: docs/specs/19-notes-and-drafts.md, "The Excel file recalculates by itself".
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.models.notes import NavModel, NavResult
from app.notes import names, nav
from app.notes._office import HEAD, OFFICE, clean, package, relations

MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_KIND = "application/vnd.openxmlformats-officedocument.spreadsheetml"

# The styles of `_STYLES`, by place.
_PLAIN, _BOLD, _NUMBER, _RESULT, _WRAPPED = range(5)
_STYLES = f"""{HEAD}<styleSheet xmlns="{_MAIN}"><numFmts count="1">
<numFmt numFmtId="164" formatCode="#,##0.00##"/></numFmts>
<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>
<fills count="2"><fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>
<xf numFmtId="164" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyNumberFormat="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1">
<alignment vertical="top" wrapText="1"/></xf></cellXfs></styleSheet>"""


@dataclass(frozen=True)
class F:
    """A formula, and the value that a reader sees before Excel calculates it again."""

    formula: str
    value: float | None
    style: int = _NUMBER


@dataclass(frozen=True)
class S:
    """A text or a number with a style."""

    value: str | float
    style: int


Cell = str | float | F | S | None


def column(number: int) -> str:
    """1 as `A`, 27 as `AA`."""
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _cell(place: str, cell: Cell) -> str:
    if cell is None:
        return ""
    if isinstance(cell, F):
        # A formula that gives a text says so, else Excel calls the file damaged.
        kind, known = ("", repr(float(cell.value))) if cell.value is not None else (' t="str"', "")
        formula = clean(cell.formula)
        return f'<c r="{place}" s="{cell.style}"{kind}><f>{formula}</f><v>{known}</v></c>'
    style = cell.style if isinstance(cell, S) else None
    value = cell.value if isinstance(cell, S) else cell
    if isinstance(value, str):
        # An inline text is never read as a formula, also when it starts with `=`.
        text = f'<is><t xml:space="preserve">{clean(value)}</t></is>'
        return f'<c r="{place}" s="{style or _PLAIN}" t="inlineStr">{text}</c>'
    return f'<c r="{place}" s="{_NUMBER if style is None else style}"><v>{float(value)!r}</v></c>'


def _sheet(rows: Sequence[Sequence[Cell]], widths: Sequence[int]) -> str:
    cols = "".join(
        f'<col min="{n}" max="{n}" width="{width}" customWidth="1"/>'
        for n, width in enumerate(widths, start=1)
    )
    lines = []
    for number, row in enumerate(rows, start=1):
        cells = "".join(_cell(f"{column(n)}{number}", c) for n, c in enumerate(row, start=1))
        lines.append(f'<row r="{number}">{cells}</row>')
    body = "".join(lines)
    data = f"<cols>{cols}</cols><sheetData>{body}</sheetData>"
    return f'{HEAD}<worksheet xmlns="{_MAIN}">{data}</worksheet>'


def sheets(model: NavModel, result: NavResult) -> dict[str, list[list[Cell]]]:
    """The four sheets as rows of cells."""
    years = range(model.years)
    year_names: list[Cell] = [S(str(model.first_year + n), _BOLD) for n in years]
    cols = [column(n + 2) for n in years]  # the years stand from column B
    money = f"{names.SYMBOL[model.currency]} million"

    def bold(*texts: str) -> list[Cell]:
        return [S(text, _BOLD) for text in texts]

    # Inputs: rows 5 to 12 the source, rows 16 to 19 the values by year, B21 to B24 the single ones.
    inputs: list[list[Cell]] = [
        bold(model.name),
        [f"{model.company.name} ({model.company.ticker}), {model.metal}, in {model.currency}"],
        [],
        bold("Input", "Unit", "State", "Note", "Date of the note", "Place", "Words of the note"),
    ]
    for one in model.inputs:
        source = one.source
        told: list[Cell] = [names.LABELS[one.name], names.unit(model, one.name), one.state]
        if source:
            told += [S(t, _WRAPPED) for t in
                     (source.title, source.event_date, source.place, source.quote)]
        inputs.append(told)
    inputs += [[], [], [S("By year", _BOLD), *year_names]]
    by_year = [name for name in nav.INPUTS if name in nav.BY_YEAR]
    rows: dict[str, int] = {}
    for name in by_year:
        inputs.append(
            [f"{names.LABELS[name]}, {names.unit(model, name)}", *nav.by_year(model, name)]
        )
        rows[name] = len(inputs)
    inputs.append([])
    for name in nav.INPUTS:
        if name not in nav.BY_YEAR:
            label = f"{names.LABELS[name]}, {names.unit(model, name)}"
            inputs.append([label, nav.single(model, name)])
            rows[name] = len(inputs)

    def cell(name: str, col: str = "$B") -> str:
        return f"Inputs!{col}{'$' if col == '$B' else ''}{rows[name]}"

    # Cash flows: row 2 the year count, then one row for each step.
    def steps(
        change: str | None, first_row: int, values: Sequence[Sequence[float]]
    ) -> list[list[Cell]]:
        """Before tax, loss that is left, tax and cash flow, from `first_row` on."""
        before, loss, tax = first_row, first_row + 1, first_row + 2
        price = "" if change is None else f"*(1+{change}/100)"
        found: list[list[Cell]] = [[], [], [], []]
        left = 0.0
        for n, col in enumerate(cols):
            earlier = f"{cols[n - 1]}{loss}" if n else "0"
            taxable = f"({col}{before}-{earlier})"
            amount = values[0][n]
            left = max(0.0, left - amount)
            found[0].append(
                F(
                    f"{cell('output', col)}*({cell('price', col)}{price}-{cell('unit_cost', col)})"
                    f"-{cell('capital_spending', col)}",
                    amount,
                )
            )
            found[1].append(F(f"MAX(0,-{taxable})", left))
            found[2].append(F(f"MAX(0,{taxable})*{cell('tax_rate')}/100", values[1][n]))
            found[3].append(F(f"{col}{before}-{col}{tax}", values[2][n]))
        return found

    rate = result.rates[nav.RATE_POINTS.index(0)]
    base = steps(None, 6, (result.before_tax, result.tax, result.cash_flow))
    factors = [1 / (1 + rate / 100) ** (n + 1) for n in years]
    flows: list[list[Cell]] = [
        [S(f"Cash flows, {money}", _BOLD), *year_names],
        ["Year", *(float(n + 1) for n in years)],
        [
            "Revenue",
            *(
                F(f"{cell('output', c)}*{cell('price', c)}", result.revenue[n])
                for n, c in enumerate(cols)
            ),
        ],
        [
            "Operating cost",
            *(
                F(f"{cell('output', c)}*{cell('unit_cost', c)}", result.operating_cost[n])
                for n, c in enumerate(cols)
            ),
        ],
        [
            "Capital spending",
            *(
                F(cell("capital_spending", c), result.capital_spending[n])
                for n, c in enumerate(cols)
            ),
        ],
        ["Cash flow before tax", *base[0]],
        ["Loss that is left for later years", *base[1]],
        ["Tax", *base[2]],
        ["Cash flow after tax", *base[3]],
        [
            "Discount factor",
            *(
                F(f"1/(1+{cell('discount_rate')}/100)^{c}2", factors[n])
                for n, c in enumerate(cols)
            ),
        ],
        [
            "Discounted cash flow",
            *(F(f"{c}9*{c}10", result.cash_flow[n] * factors[n]) for n, c in enumerate(cols)),
        ],
    ]
    last = cols[-1]
    summary: list[list[Cell]] = [
        bold("Result"),
        [f"NAV of the mine, {money}", F(f"SUM('Cash flows'!B11:{last}11)", result.nav_mine)],
        [f"Net debt, {money}", F(cell("net_debt"), result.net_debt)],
        [f"NAV of the company, {money}", F("B2-B3", result.nav_company)],
        ["Diluted shares, million", F(cell("shares"), result.shares)],
        [
            S(f"NAV per share, {names.SYMBOL[model.currency]}", _BOLD),
            F("B4/B5", result.nav_per_share, _RESULT),
        ],
        [],
        ["Capital spending lowers tax in the year it is spent."],
        ["No royalty, depreciation or working capital."],
        ["Cash flows are discounted from the end of each year."],
    ]

    # Sensitivity: the table in rows 3 to 7, and under it the cash flows at each metal price.
    table: list[list[Cell]] = [
        bold("NAV per share: discount rate (%) down, change of the metal price (%) across"),
        [None, *result.price_changes],
    ]
    first = 11
    for place, points in enumerate(nav.RATE_POINTS):
        row: list[Cell] = [F(f"{cell('discount_rate')}+({points:g})", result.rates[place])]
        for block in range(len(result.price_changes)):
            flow = first + block * 5 + 3
            total = "+".join(f"{c}{flow}/(1+$A{place + 3}/100)^{c}$9" for c in cols)
            formula = f"IF($A{place + 3}<=0,\"\",({total}-{cell('net_debt')})/{cell('shares')})"
            row.append(F(formula, result.sensitivity[place][block]))
        table.append(row)
    table += [[], ["Year", *(float(n + 1) for n in years)], bold("Cash flows at each metal price")]
    capital = result.capital_spending
    for block, change in enumerate(result.price_changes):
        before = [
            revenue * (1 + change / 100) - cost - spent
            for revenue, cost, spent in zip(
                result.revenue, result.operating_cost, capital, strict=True
            )
        ]
        tax = nav.taxes(before, nav.single(model, "tax_rate") / 100)
        after = [b - t for b, t in zip(before, tax, strict=True)]
        at = f"${column(block + 2)}$2"
        labels = ("Before tax", "Loss that is left", "Tax", "After tax")
        lines = steps(at, first + block * 5, (before, tax, after))
        table += [
            [f"{label}, metal price {change:+g}%", *line]
            for label, line in zip(labels, lines, strict=True)
        ]
        table.append([])
    return {
        "Inputs": inputs,
        "Cash flows": flows,
        "Result": summary,
        "Sensitivity": table,
    }


def workbook(model: NavModel, result: NavResult) -> bytes:
    built = sheets(model, result)
    wide = [38, 16, 12, 30, 16, 16, 60]
    parts, types, links, listed = {}, {}, {}, ""
    for number, (name, rows) in enumerate(built.items(), start=1):
        path = f"worksheets/sheet{number}.xml"
        parts[f"xl/{path}"] = _sheet(rows, wide if name == "Inputs" else [38, *[13] * model.years])
        types[f"xl/{path}"] = f"{_KIND}.worksheet+xml"
        links[f"rId{number}"] = ("worksheet", path)
        listed += f'<sheet name="{name}" sheetId="{number}" r:id="rId{number}"/>'
    links["rId9"] = ("styles", "styles.xml")
    parts |= {
        "_rels/.rels": relations({"rId1": ("officeDocument", "xl/workbook.xml")}),
        "xl/_rels/workbook.xml.rels": relations(links),
        "xl/styles.xml": _STYLES,
        # Excel calculates every formula when it opens the file.
        "xl/workbook.xml": f'{HEAD}<workbook xmlns="{_MAIN}" xmlns:r="{OFFICE}">'
        f'<sheets>{listed}</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>',
    }
    types |= {
        "xl/workbook.xml": f"{_KIND}.sheet.main+xml",
        "xl/styles.xml": f"{_KIND}.styles+xml",
    }
    return package(parts, types)
