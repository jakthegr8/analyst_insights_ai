"""Two rules of the code: who may name an adapter, and who may read the system clock."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Only these may import from `app/adapters/` (decision D-03).
MAY_NAME_AN_ADAPTER = ("app/main.py", "app/adapters/")
# Only this module may read the system clock (decision D-16).
THE_CLOCK = "app/clock.py"

CLOCK_CALLS = {
    "datetime": {"now", "utcnow", "today"},
    "date": {"today"},
    "time": {
        "time",
        "time_ns",
        "monotonic",
        "monotonic_ns",
        "perf_counter",
        "perf_counter_ns",
        "localtime",
        "gmtime",
        "ctime",
    },
}


def _modules(*folders: str) -> list[Path]:
    return sorted(file for folder in folders for file in (ROOT / folder).rglob("*.py"))


def adapter_imports(source: str, module: str = "app.x") -> list[int]:
    """The lines of a module that import an adapter, or that name one as text."""
    package = module.rsplit(".", 1)[0].split(".")
    lines = []
    for node in ast.walk(ast.parse(source)):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[: len(package) - node.level + 1] if node.level else []
            start = ".".join([*base, *([node.module] if node.module else [])])
            names = [start, *(f"{start}.{alias.name}" for alias in node.names)]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            names = [node.value]  # importlib.import_module("app.adapters...")
        if any(name == "app.adapters" or name.startswith("app.adapters.") for name in names):
            lines.append(getattr(node, "lineno", 0))
    return lines


def clock_reads(source: str) -> list[int]:
    """The lines of a module that read the system clock.

    shortcut: only the direct forms are found (`datetime.now()`, `time.time()`,
    `from time import monotonic`). Widen it if a review finds another form in `app/`.
    """
    lines = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            owner = node.value
            name = owner.attr if isinstance(owner, ast.Attribute) else getattr(owner, "id", "")
            if node.attr in CLOCK_CALLS.get(name, ()):
                lines.append(node.lineno)
        elif isinstance(node, ast.ImportFrom) and node.module == "time":
            if any(alias.name in CLOCK_CALLS["time"] for alias in node.names):
                lines.append(node.lineno)
    return lines


def test_a_core_module_imports_an_adapter() -> None:
    """Scenario: A core module imports an adapter (docs/specs/02-interfaces-and-fakes.md)."""
    found = []
    for file in _modules("app", "eval"):
        path = file.relative_to(ROOT).as_posix()
        if path.startswith(MAY_NAME_AN_ADAPTER):
            continue
        module = path.removesuffix(".py").replace("/", ".")
        found += [f"{path}:{line}" for line in adapter_imports(file.read_text(), module)]
    assert not found, f"only app/main.py and app/adapters/ may import an adapter: {found}"


def test_a_module_reads_the_system_clock() -> None:
    """Scenario: A module reads the system clock (docs/specs/02-interfaces-and-fakes.md)."""
    found = []
    for file in _modules("app"):
        path = file.relative_to(ROOT).as_posix()
        if path != THE_CLOCK:
            found += [f"{path}:{line}" for line in clock_reads(file.read_text())]
    assert not found, f"only app/clock.py may read the system clock: {found}"


def test_the_adapter_rule_finds_each_form_of_import() -> None:
    assert adapter_imports("import app.adapters.fake_search\n")
    assert adapter_imports("from app.adapters.fake_models import FakeModels\n")
    assert adapter_imports("from app import adapters\n")
    assert adapter_imports("from .adapters import fake_files\n", "app.ports")
    assert adapter_imports("from ..adapters.fake_files import MemoryFileStore\n", "app.turns.run")
    assert adapter_imports(
        "import importlib\nimportlib.import_module('app.adapters.fake_search')\n"
    )
    assert not adapter_imports("from app.ports import ports\nfrom contracts.ports import Search\n")
    assert not adapter_imports("from . import release\n", "app.turns.run")


def test_the_clock_rule_finds_each_form_of_read() -> None:
    assert clock_reads("from datetime import datetime\nx = datetime.now()\n")
    assert clock_reads("import datetime\nx = datetime.datetime.utcnow()\n")
    assert clock_reads("import datetime\nx = datetime.date.today()\n")
    assert clock_reads("import time\nx = time.time()\n")
    assert clock_reads("import time\nx = time.monotonic()\n")
    assert clock_reads("from time import perf_counter\n")
    assert not clock_reads("from app import clock\nx = clock.now()\n")
    assert not clock_reads(
        "from datetime import datetime\nx = datetime.fromisoformat('2025-01-01')\n"
    )


def test_the_adapters_are_chosen_in_one_place() -> None:
    """Scenario: The adapters are chosen in one place: no other module reads that setting."""
    found = []
    for file in _modules("app", "eval"):
        path = file.relative_to(ROOT).as_posix()
        if path in ("app/main.py", "app/settings.py"):
            continue
        for node in ast.walk(ast.parse(file.read_text())):
            if (
                isinstance(node, ast.Attribute)
                and node.attr == "adapters"
                and getattr(node.value, "id", "") == "settings"
            ):
                found.append(f"{path}:{node.lineno}")
    assert not found, f"only app/main.py reads the setting `adapters`: {found}"
