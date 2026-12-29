"""The guides that the application serves, web/public/guides, and the tool that writes them."""

import re

import pytest

from tests.contract.guides import GUIDES, PAGES, page


@pytest.mark.parametrize("name", GUIDES)
def test_the_guide_is_the_one_that_the_tool_writes(name: str) -> None:
    assert (PAGES / f"{name}.html").read_text(encoding="utf-8") == page(name), (
        "web/public/guides is old. Write it again: uv run python -m tests.contract.guides"
    )


@pytest.mark.parametrize("name", GUIDES)
def test_a_guide_links_only_to_what_the_application_serves(name: str) -> None:
    links = set(re.findall(r'href="([^"]*)"', page(name)))
    assert links == {"../", "../favicon.svg", "guides.css", "mcp.html", "api.html"}
