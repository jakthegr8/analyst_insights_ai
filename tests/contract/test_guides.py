"""The guides that the application serves, web/public/guides, and the tool that writes them."""

import re

import pytest

from tests.contract.guides import GUIDES, PAGES, page
from tests.contract.scenarios import ROOT
from tests.contract.schemas import api_description


@pytest.mark.parametrize("name", GUIDES)
def test_the_guide_is_the_one_that_the_tool_writes(name: str) -> None:
    assert (PAGES / f"{name}.html").read_text(encoding="utf-8") == page(name), (
        "web/public/guides is old. Write it again: uv run python -m tests.contract.guides"
    )


@pytest.mark.parametrize("name", GUIDES)
def test_a_guide_links_only_to_what_the_application_serves(name: str) -> None:
    text = page(name)
    links = set(re.findall(r'href="([^#"][^"]*)"', text))
    assert links == {"../", "../favicon.svg", "guides.css", "mcp.html", "api.html"}
    assert not re.search(r"\.md|\.yaml|specs|app/", text), "The reader cannot open this file."


@pytest.mark.parametrize("name", GUIDES)
def test_the_contents_name_every_section(name: str) -> None:
    text = page(name)
    entries = re.findall(r'<li><a href="#([^"]*)">(.*?)</a></li>', text)
    assert entries and entries == re.findall(r'<h2 id="([^"]*)">(.*?)</h2>', text)


def test_the_guide_to_the_api_names_every_operation() -> None:
    guide = (ROOT / "docs" / "api.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| `(/[^`]*)` \| ([^|]*) \|", guide, re.M))
    assert {path: set(re.findall(r"[A-Z]+", methods)) for path, methods in rows.items()} == {
        path: {key.upper() for key in item if key in {"get", "post", "put", "delete", "patch"}}
        for path, item in api_description()["paths"].items()
        if path != "/dev/login"  # A deployed application does not have it.
    }
