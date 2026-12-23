"""List the scenarios of a specification that no test carries the name of.

    uv run python -m tests.contract.scenarios 02 03        # lists, and always exits with 0
    uv run python -m tests.contract.scenarios --strict 02   # exits with 1 when one is missing

A test carries the name of a scenario when a test file holds the words of the
name in their order: as the name of a test (`def test_a_module_imports_an_adapter`),
or as text (a docstring `Scenario: A module imports an adapter`, or
`it('A module imports an adapter', ...)`). Letter case and punctuation do not count.

shortcut: two specifications that use one scenario name share its test.
Give the two scenarios different names if that ever hides a gap.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPECS = ROOT / "docs" / "specs"
# Where tests live, and the endings of a test file.
TEST_FOLDERS = ("tests", "eval", "web/src", "web/e2e")
TEST_FILES = re.compile(r"(^test_.*\.py|_test\.py|\.spec\.ts)$")


def words(text: str) -> str:
    """`A module imports an adapter` and `a_module_imports_an_adapter` give the same."""
    return "_" + "_".join(re.findall(r"[a-z0-9]+", text.lower())) + "_"


def scenarios(spec: Path) -> list[str]:
    return re.findall(r"^#### Scenario: (.+?)\s*$", spec.read_text(), re.M)


def test_text(root: Path = ROOT) -> str:
    """The words of every test file."""
    files = [
        file
        for folder in TEST_FOLDERS
        for file in sorted((root / folder).rglob("*"))
        if file.is_file() and TEST_FILES.search(file.name) and "node_modules" not in file.parts
    ]
    return "".join(words(file.read_text()) for file in files)


def missing(numbers: list[str], root: Path = ROOT, specs: Path = SPECS) -> dict[str, list[str]]:
    """Specification file name to its scenarios that no test carries the name of."""
    tests = test_text(root)
    found: dict[str, list[str]] = {}
    for number in numbers:
        matches = sorted(specs.glob(f"{number}-*.md"))
        if not matches:
            raise SystemExit(f"No specification {number} in {specs}")
        for spec in matches:
            found[spec.name] = [name for name in scenarios(spec) if words(name) not in tests]
    return found


def main(arguments: list[str]) -> int:
    strict = "--strict" in arguments
    numbers = [argument for argument in arguments if argument != "--strict"]
    if not numbers:
        print(__doc__)
        return 0
    total = 0
    for spec, names in missing(numbers).items():
        print(f"{spec}: {len(names)} of {len(scenarios(SPECS / spec))} scenarios have no test")
        for name in names:
            print(f"  - {name}")
        total += len(names)
    return 1 if strict and total else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
