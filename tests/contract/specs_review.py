"""Write docs/specs-review.html: every specification of docs/specs on one page, one tab each.

    uv run python -m tests.contract.specs_review            # writes the page
    uv run python -m tests.contract.specs_review --check    # exits with 1 when the page is old

The style and the script of the page are in docs/specs-review.template.html. A test fails when
the page is not the one that this tool writes, so write the page again after a change to a
specification.

shortcut: this reads the Markdown forms that the specifications use (headings, paragraphs, lists
of one level, tables, code blocks, code spans, links, bold), not all of Markdown. The page shows
another form as plain text: add it here when a specification first needs it.
"""

import html
import posixpath
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from tests.contract.scenarios import ROOT, SPECS

PAGE = ROOT / "docs" / "specs-review.html"
TEMPLATE = ROOT / "docs" / "specs-review.template.html"

_TITLE = re.compile(r"# Specification \d\d: (.+)")
_HEADING = re.compile(r"(#{2,4}) (.+)")
_ITEM = re.compile(r"(?:- |\d+\. )(.*)")
_STEP = re.compile(r"\*\*(WHEN|THEN|AND)\*\* (.*)", re.S)
_NOTE = re.compile(r"`shortcut: ([^`]+)`")
# A code span, or a link. A code span that starts first hides a link inside it.
_INLINE = re.compile(r"`([^`]*)`|\[([^\]]+)\]\(([^)\s]+)\)|\*\*(.+?)\*\*")
_BLOCK_START = re.compile(r"#{2,4} |\||- |\d+\. |```")


@dataclass
class Spec:
    file: str
    title: str
    blocks: list[str] = field(default_factory=list)
    # The title of each requirement, as HTML, with the number of its scenarios.
    requirements: list[tuple[str, int]] = field(default_factory=list)

    @property
    def number(self) -> str:
        return self.file[:2]

    @property
    def scenarios(self) -> int:
        return sum(count for _, count in self.requirements)


def letters(number: int) -> str:
    """1 gives `a`, 26 gives `z`, 27 gives `aa`."""
    text = ""
    while number:
        number, rest = divmod(number - 1, 26)
        text = chr(97 + rest) + text
    return text


def address(target: str, number: str) -> tuple[str, str]:
    """Where a link of a specification leads on the page, and the class of the link."""
    if target.startswith("#"):
        return f"#s{number}-{target[1:]}", ""
    if re.match(r"[a-z][a-z0-9+.-]*:", target):
        return target, ' class="x"'
    file, mark, part = target.partition("#")
    if found := re.fullmatch(r"(\d\d)-[^/]*\.md", file):
        return f"#spec-{found[1]}", ""
    # A specification is in docs/specs, and the page is in docs.
    return posixpath.normpath(posixpath.join("specs", file)) + mark + part, ' class="x"'


def inline(text: str, number: str) -> str:
    """One text as HTML, with its code spans, links and bold."""

    def one(found: re.Match[str]) -> str:
        code, words, target, bold = found.groups()
        if code is not None:
            return f"<code>{html.escape(code)}</code>"
        if bold is not None:
            return f"<b>{inline(bold, number)}</b>"
        href, kind = address(target, number)
        return f'<a href="{html.escape(href)}"{kind}>{inline(words, number)}</a>'

    out, at = [], 0
    for found in _INLINE.finditer(text):
        out += [html.escape(text[at : found.start()]), one(found)]
        at = found.end()
    return "".join(out) + html.escape(text[at:])


def cells(row: str) -> list[str]:
    """The cells of a table row. A `|` inside a code span does not end a cell."""
    parts = re.split(r"(`[^`]*`)", row.strip().strip("|"))
    marked = "".join(part if part.startswith("`") else part.replace("|", "\0") for part in parts)
    return [cell.strip() for cell in marked.split("\0")]


def table(rows: list[str], number: str) -> str:
    def line(row: str, cell: str) -> str:
        return (
            "<tr>" + "".join(f"<{cell}>{inline(c, number)}</{cell}>" for c in cells(row)) + "</tr>"
        )

    ruled = len(rows) > 1 and re.fullmatch(r"[|:\- ]+", rows[1])
    body = "".join(line(row, "td") for row in rows[2 if ruled else 1 :])
    return (
        f'<div class="tw"><table><thead>{line(rows[0], "th")}</thead>'
        f"<tbody>{body}</tbody></table></div>"
    )


def items(entries: list[str], numbered: bool, number: str) -> str:
    steps = [_STEP.fullmatch(entry) for entry in entries]
    if all(steps):
        rows = "".join(
            f'<li class="{step[1].lower()}"><b class="kw">{step[1]}</b>'
            f"<span>{inline(step[2], number)}</span></li>"
            for step in steps
            if step
        )
        return f'<ul class="steps">{rows}</ul>'
    rows = "".join(f"<li>{inline(entry, number)}</li>" for entry in entries)
    return f"<ol>{rows}</ol>" if numbered else f"<ul>{rows}</ul>"


def read(path: Path) -> Spec:
    """One specification as the blocks of its tab."""
    lines = path.read_text(encoding="utf-8").splitlines()
    title = _TITLE.fullmatch(lines[0])
    if not title:
        raise SystemExit(f"{path.name}: the first line is not `# Specification NN: title`")
    spec = Spec(path.name, title[1][0].upper() + title[1][1:])
    fill(spec, lines)
    return spec


def fill(spec: Spec, lines: list[str]) -> None:
    """The blocks of a file, from its second line."""
    number, scenario, at = spec.number, 0, 1
    while at < len(lines):
        line = lines[at]
        at += 1
        if not line.strip():
            continue
        if line.startswith("```"):
            end = next((n for n in range(at, len(lines)) if lines[n].startswith("```")), len(lines))
            code = html.escape("\n".join(lines[at:end]))
            spec.blocks.append(f"<pre><code>{code}</code></pre>")
            at = end + 1
        elif heading := _HEADING.fullmatch(line):
            level, text = len(heading[1]), heading[2]
            if level == 3 and text.startswith("Requirement: "):
                spec.requirements.append((inline(text[13:], number), 0))
                scenario = 0
                mark = f"s{number}-r{len(spec.requirements)}"
                tag = f"{number}.{len(spec.requirements)}"
                spec.blocks.append(
                    f'<h3 class="req" id="{mark}"><a class="tag" href="#{mark}">{tag}</a>'
                    f"<span>{spec.requirements[-1][0]}</span></h3>"
                )
            elif level == 4 and text.startswith("Scenario: ") and spec.requirements:
                scenario += 1
                spec.requirements[-1] = (spec.requirements[-1][0], scenario)
                mark = f"s{number}-r{len(spec.requirements)}-{letters(scenario)}"
                tag = f"{number}.{len(spec.requirements)}{letters(scenario)}"
                spec.blocks.append(
                    f'<h4 class="sc" id="{mark}"><a class="tag" href="#{mark}">{tag}</a>'
                    f"<span>{inline(text[10:], number)}</span></h4>"
                )
            else:
                # The mark of a heading is its words in small letters, as a link in a
                # specification writes it (`#the-two-views`).
                mark = "-".join(re.findall(r"[a-z0-9]+", text.lower()))
                spec.blocks.append(
                    f'<h{level} id="s{number}-{mark}">{inline(text, number)}</h{level}>'
                )
        elif line.startswith("|"):
            end = next(
                (n for n in range(at, len(lines)) if not lines[n].startswith("|")), len(lines)
            )
            spec.blocks.append(table([line, *lines[at:end]], number))
            at = end
        elif entry := _ITEM.fullmatch(line):
            numbered = line[0].isdigit()
            entries = [entry[1]]
            while at < len(lines) and lines[at].strip():
                if more := _ITEM.fullmatch(lines[at]):
                    entries.append(more[1])
                elif lines[at].startswith(" "):
                    entries[-1] += " " + lines[at].strip()
                else:
                    break
                at += 1
            spec.blocks.append(items(entries, numbered, number))
        else:
            words = [line.strip()]
            while at < len(lines) and lines[at].strip() and not _BLOCK_START.match(lines[at]):
                words.append(lines[at].strip())
                at += 1
            text = " ".join(words)
            if note := _NOTE.fullmatch(text):
                spec.blocks.append(f'<p class="note"><b>Shortcut</b>{html.escape(note[1])}</p>')
            else:
                spec.blocks.append(f"<p>{inline(text, number)}</p>")


def contents(spec: Spec) -> str:
    rows = "".join(
        f'<li><a href="#s{spec.number}-r{at}"><span class="tag">{spec.number}.{at}</span>'
        f"{title}</a><small>{count}</small></li>"
        for at, (title, count) in enumerate(spec.requirements, 1)
    )
    return (
        f'<details class="toc"><summary>Requirements <span>{len(spec.requirements)}</span>'
        f"</summary><ol>{rows}</ol></details>"
    )


def panel(spec: Spec) -> str:
    """The tab of one specification. The list of its requirements stands above the first part."""
    blocks = list(spec.blocks)
    first = next((at for at, block in enumerate(blocks) if block.startswith("<h2")), len(blocks))
    if spec.requirements:
        blocks.insert(first, contents(spec))
    number = spec.number
    return (
        f'<div role="tabpanel" id="spec-{number}" aria-labelledby="tab-{number}">'
        f'<article class="sheet"><p class="src">docs/specs/{html.escape(spec.file)}</p>\n'
        f'<p class="eyebrow">Specification {number}</p><h1>{inline(spec.title, number)}</h1>\n'
        + "\n".join(blocks)
        + "\n</article></div>"
    )


def tab(spec: Spec) -> str:
    number = spec.number
    return (
        f'<button type="button" role="tab" id="tab-{number}" aria-controls="spec-{number}" '
        f'aria-selected="false"><span class="n">{number}</span>'
        f'<span class="t">{inline(spec.title, number)}</span><span class="c">'
        f"{len(spec.requirements)} requirements · {spec.scenarios} scenarios</span></button>"
    )


def page(specs: Path = SPECS) -> str:
    found = [read(path) for path in sorted(specs.glob("[0-9][0-9]-*.md"))]
    counts = (
        f"<span><b>{len(found)}</b> specifications</span>"
        f"<span><b>{sum(len(spec.requirements) for spec in found)}</b> requirements</span>"
        f"<span><b>{sum(spec.scenarios for spec in found)}</b> scenarios</span>"
        "<span>Made from docs/specs</span>"
    )
    text = TEMPLATE.read_text(encoding="utf-8")
    parts = {
        "<!--meta-->": counts,
        "<!--tabs-->": "\n".join(tab(spec) for spec in found),
        "<!--panels-->": "\n".join(panel(spec) for spec in found),
    }
    for mark, part in parts.items():
        if text.count(mark) != 1:
            raise SystemExit(f"{TEMPLATE.name}: the mark {mark} must stand in it once")
        text = text.replace(mark, part)
    return text


def main(arguments: list[str]) -> int:
    text = page()
    if "--check" not in arguments:
        PAGE.write_text(text, encoding="utf-8")
        return 0
    if PAGE.read_text(encoding="utf-8") == text:
        return 0
    print("docs/specs-review.html is old. Write it again:")
    print("    uv run python -m tests.contract.specs_review")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
