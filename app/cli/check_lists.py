"""Checks the list files of a folder before an engineer puts them in place.

    uv run python -m app.cli.check_lists <folder>

The folder has the layout of the area `facts`: `companies.jsonl`, `restricted.jsonl`,
`ref/rating_scale.json` and so on. `publishing.jsonl` is checked too when the folder holds it.
The tool uses the code of the application, changes nothing, and prints no content of a row.
It exits with 1 when a file fails. Rules: docs/specs/01-input.md.
"""

import argparse
import sys
from pathlib import Path

from app import __version__, prompts
from app.log import configure, log
from app.models.input import Company
from app.policy.lists import LIST_FILES, Failure, Row, read_list, unknown_companies
from app.settings import settings

_COMPANIES = "companies"
# A row of these lists names a company of the company list.
_NAME_A_COMPANY = ("coverage", "restricted", "estimates", "model_scores")


def _without_a_name(rows: list[Row], companies: list[Company]) -> list[Failure]:
    """The restricted rows on a company that the screen cannot find by a name in a text."""
    unnamed = {
        one.company_key
        for one in companies
        if not one.aliases and one.name in (one.ticker, f"{one.ticker} ({one.exchange})")
    }
    return [
        Failure(row.line, "company_key: the company list has only the ticker, no name")
        for row in rows
        if row.value.company_key in unnamed
    ]


def check(folder: Path) -> bool:
    """Print one line for each file or failure. True when no file fails."""
    rows: dict[str, list[Row]] = {}
    failures: dict[str, list[Failure]] = {}
    paths = {
        name: file.path if file.area == "facts" else Path(file.path).name
        for name, file in LIST_FILES.items()
    }
    for name, file in LIST_FILES.items():
        if (folder / paths[name]).is_file():
            rows[name], failures[name] = read_list(file, (folder / paths[name]).read_bytes())
    if not rows:
        print(f"No list file is in the folder {folder}")
        return False

    # Without a valid company list no key can be checked, and that is a failure as well.
    companies = [row.value for row in rows.get(_COMPANIES, ())]
    for name in _NAME_A_COMPANY:
        if name in rows and _COMPANIES not in rows:
            failures[name].append(Failure(1, f"company_key: no {paths[_COMPANIES]} to compare"))
        elif name in rows and not failures[_COMPANIES]:
            failures[name] += unknown_companies(rows[name], companies)
            if name == "restricted":
                failures[name] += _without_a_name(rows[name], companies)

    for name, path in paths.items():
        if name not in rows:
            print(f"{path}: not in the folder, not checked")
        elif not failures[name]:
            print(f"{path}: valid, {len(rows[name])} rows")
        for failure in sorted(failures.get(name, ()), key=lambda one: one.line):
            print(f"{path}: line {failure.line}: {failure.rule}")
    return not any(failures.values())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.check_lists", description="Checks the list files of a folder."
    )
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args(argv).folder
    configure()
    # The tool reads a folder of the machine: it uses no adapter.
    log(
        "start",
        app=__version__,
        loader=settings.loader_version,
        prompts=prompts.versions(),
        adapters={},
    )
    return 0 if check(folder) else 1


if __name__ == "__main__":
    sys.exit(main())
