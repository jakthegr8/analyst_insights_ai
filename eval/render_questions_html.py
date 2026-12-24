"""Prints the question templates of the golden set as one HTML page.

    uv run python -m eval.render_questions_html > questions.html

Open the page in a browser and print it to PDF.
"""

import html
import json
import re
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
CSS = (
    "@page{size:Letter;margin:18mm}body{font:10.5pt/1.4 Helvetica,Arial,sans-serif;color:#111}"
    "h1{font-size:18pt;margin:0 0 4pt}h2{font-size:12pt;margin:14pt 0 4pt;"
    "border-bottom:1px solid #999;padding-bottom:2pt;break-after:avoid}"
    ".q{break-inside:avoid;margin:0 0 9pt}.q b{font-size:11pt}.m{color:#444;margin-left:12pt}"
    ".id{color:#777;font-size:8.5pt}table{border-collapse:collapse;width:100%;font-size:9.5pt}"
    "td{border-bottom:1px solid #ddd;padding:2pt 6pt 2pt 0;vertical-align:top}p{margin:4pt 0}"
)


def page() -> str:
    lines = (HERE / "golden_questions.jsonl").read_text(encoding="utf-8").splitlines()
    rows: list[dict[str, Any]] = [json.loads(line) for line in lines if line]
    used = {role for row in rows for role in row["roles"]}
    # The roles are read from the table of the README: they are written in one place only.
    table = re.findall(r"^\| `(\w+)` \| (.+?) \|", (HERE / "README.md").read_text("utf-8"), re.M)
    roles = [(tag, covers) for tag, covers in table if tag in used]

    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(row["category"], []).append(row)

    e = html.escape
    out = [
        f'<meta charset="utf-8"><title>Golden questions</title><style>{CSS}</style>',
        f"<h1>Golden questions</h1><p>{len(rows)} question templates for tests of the research "
        f"assistant, in {len(groups)} groups by what each one tests. Text in braces, such as "
        "{ticker}, is a placeholder.</p>",
    ]
    number = 0
    for category, items in groups.items():
        out.append(f"<h2>{e(category.replace('_', ' ').capitalize())} ({len(items)})</h2>")
        for row in items:
            number += 1
            who = "Every analyst" if row["roles"] == ["all"] else ", ".join(row["roles"])
            out.append(
                f'<div class="q"><b>{number}. {e(row["question"])}</b> '
                f'<span class="id">{e(row["id"])}</span>'
                f'<div class="m"><b>Asked by:</b> {e(who)}</div>'
                f'<div class="m"><b>Expected answer:</b> {e(row["expected"])}</div>'
                f'<div class="m"><b>Fails if:</b> {e("; ".join(row["must_not"]))}</div>'
                f'<div class="m"><b>Grading:</b> {e(row["grading"])} &nbsp; '
                f"<b>Needs:</b> {e(', '.join(row['needs']))}</div></div>"
            )
    key = "".join(f"<tr><td>{e(tag)}</td><td>{e(covers)}</td></tr>" for tag, covers in roles)
    out.append(f"<h2>Role key</h2><table>{key}</table>")
    out.append(
        "<h2>Grading key</h2><p><b>exact</b>: string or code match. <b>numeric</b>: value "
        "within tolerance. <b>rubric</b>: judged against the expected answer.</p>"
    )
    return "\n".join(out)


if __name__ == "__main__":
    print(page())
