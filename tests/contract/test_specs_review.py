"""The page of the specifications, docs/specs-review.html, and the tool that writes it."""

from pathlib import Path

import pytest

from tests.contract import specs_review
from tests.contract.scenarios import SPECS, scenarios
from tests.contract.specs_review import PAGE, letters, page, panel, read

SAMPLE = """# Specification 03: a sample

The format is in [input.schema.json](../../contracts/schemas/input.schema.json) and in
[contracts.md](../contracts.md#paths). See [04-loading.md](04-loading.md) and
[the parts](#the-parts).

## The parts

| Value | Is |
|---|---|
| `A \\| B` | A choice, **not** a path |
| `<document_id>` | |

### Requirement: A report is a file with a `document_id`

The loader SHALL read it.

`shortcut: the name is typed and not verified;
it ends with the next tool.`

1. The first rule,
   on two lines.
2. The second rule.

- A plain entry.

```text
default-src 'self'
```

#### Scenario: A first one

- **WHEN** the file is `a<b>.pdf`
- **THEN** the loader reads it,
  and the text goes on
- **AND** it writes a record

#### Scenario: A second one

- **WHEN** nothing is there
- **THEN** nothing is read

### Requirement: Another one
"""


def test_the_page_is_the_one_that_the_tool_writes() -> None:
    assert PAGE.read_text(encoding="utf-8") == page(), (
        "docs/specs-review.html is old. Write it again: "
        "uv run python -m tests.contract.specs_review"
    )
    assert specs_review.main(["--check"]) == 0


def test_the_page_holds_every_specification_and_every_scenario() -> None:
    text = page()
    files = sorted(SPECS.glob("[0-9][0-9]-*.md"))
    total = sum(len(scenarios(file)) for file in files)
    assert text.count('role="tabpanel"') == text.count('role="tab"') == len(files)
    assert text.count('<h4 class="sc"') == total
    assert f"<b>{total}</b> scenarios" in text
    assert all(f'<p class="src">docs/specs/{file.name}</p>' in text for file in files)


def test_a_page_that_is_old_fails_the_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    old = tmp_path / "specs-review.html"
    old.write_text(page() + "\n")
    monkeypatch.setattr(specs_review, "PAGE", old)
    assert specs_review.main(["--check"]) == 1
    assert "uv run python -m tests.contract.specs_review" in capsys.readouterr().out
    assert specs_review.main([]) == 0
    assert old.read_text() == page()


def test_a_specification_becomes_one_tab(tmp_path: Path) -> None:
    file = tmp_path / "03-sample.md"
    file.write_text(SAMPLE)
    spec = read(file)
    text = panel(spec)

    assert spec.title == "A sample"
    assert [count for _, count in spec.requirements] == [2, 0]
    assert '<p class="eyebrow">Specification 03</p><h1>A sample</h1>' in text
    # A link to a file is written from docs, a link to a specification opens its tab.
    assert (
        '<a href="../contracts/schemas/input.schema.json" class="x">input.schema.json</a>' in text
    )
    assert '<a href="contracts.md#paths" class="x">contracts.md</a>' in text
    assert '<a href="#spec-04">04-loading.md</a>' in text
    assert '<a href="#s03-the-parts">the parts</a>' in text
    assert '<h2 id="s03-the-parts">The parts</h2>' in text
    # The list of the requirements stands above the first part.
    assert text.index('<details class="toc">') < text.index("<h2")
    assert '<a href="#s03-r1"><span class="tag">03.1</span>A report is a file with a ' in text
    assert "<small>2</small>" in text
    assert (
        '<div class="tw"><table><thead><tr><th>Value</th><th>Is</th></tr></thead><tbody>'
        "<tr><td><code>A \\| B</code></td><td>A choice, <b>not</b> a path</td></tr>"
        "<tr><td><code>&lt;document_id&gt;</code></td><td></td></tr></tbody></table></div>"
    ) in text
    assert (
        '<h3 class="req" id="s03-r1"><a class="tag" href="#s03-r1">03.1</a>'
        "<span>A report is a file with a <code>document_id</code></span></h3>"
    ) in text
    assert (
        '<p class="note"><b>Shortcut</b>the name is typed and not verified; '
        "it ends with the next tool.</p>"
    ) in text
    assert "<ol><li>The first rule, on two lines.</li><li>The second rule.</li></ol>" in text
    assert "<ul><li>A plain entry.</li></ul>" in text
    assert "<pre><code>default-src &#x27;self&#x27;</code></pre>" in text
    assert (
        '<h4 class="sc" id="s03-r1-b"><a class="tag" href="#s03-r1-b">03.1b</a>'
        "<span>A second one</span></h4>"
    ) in text
    assert (
        '<ul class="steps"><li class="when"><b class="kw">WHEN</b>'
        "<span>the file is <code>a&lt;b&gt;.pdf</code></span></li>"
        '<li class="then"><b class="kw">THEN</b>'
        "<span>the loader reads it, and the text goes on</span></li>"
        '<li class="and"><b class="kw">AND</b><span>it writes a record</span></li></ul>'
    ) in text


def test_the_letter_of_a_scenario() -> None:
    assert [letters(number) for number in (1, 26, 27, 52, 53)] == ["a", "z", "aa", "az", "ba"]
