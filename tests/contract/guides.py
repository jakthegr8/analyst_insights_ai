"""Write web/public/guides: docs/mcp.md and docs/api.md as pages that the application serves.

    uv run python -m tests.contract.guides

A test fails when a page is not the one that this tool writes, so run it after a change to a guide.
"""

import html
import re

from tests.contract.scenarios import ROOT
from tests.contract.specs_review import Spec, fill

PAGES = ROOT / "web" / "public" / "guides"
GUIDES = {"mcp": "AI agents (MCP)", "api": "HTTP API"}

# `specs_review` writes the address of a file as seen from docs/specs.
_GUIDE_LINK = re.compile(r'<a href="specs/(mcp|api)\.md" class="x">(.*?)</a>')
_FILE_LINK = re.compile(r'<a href="(?!https?:)[^"]*" class="x">(.*?)</a>')


def page(name: str) -> str:
    lines = (ROOT / "docs" / f"{name}.md").read_text(encoding="utf-8").splitlines()
    title = lines[0].removeprefix("# Guide: ")
    title = html.escape(title[0].upper() + title[1:])
    spec = Spec(f"{name}.md", title)
    fill(spec, lines)
    body = _GUIDE_LINK.sub(r'<a href="\1.html">\2</a>', "\n".join(spec.blocks))
    # The application does not serve the other files of the repository: their names stay as text.
    body = _FILE_LINK.sub(r"\1", body)
    # The keyboard must reach what scrolls sideways.
    body = body.replace("<pre>", '<pre tabindex="0">')
    body = body.replace('<div class="tw">', '<div class="tw" tabindex="0">')
    current = ' aria-current="page"'
    links = "".join(
        f'<a href="{key}.html"{current if key == name else ""}>{text}</a>'
        for key, text in GUIDES.items()
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Analyst Insights AI</title>
<link rel="icon" href="../favicon.svg">
<link rel="stylesheet" href="guides.css">
<script src="guides.js" defer></script>
</head>
<body>
<header><a class="name" href="../">Analyst Insights <span>AI</span></a>
<nav aria-label="Guides">{links}</nav></header>
<main>
<h1>{title}</h1>
{body}
</main>
</body>
</html>
"""


def main() -> None:
    for name in GUIDES:
        (PAGES / f"{name}.html").write_text(page(name), encoding="utf-8")


if __name__ == "__main__":
    main()
