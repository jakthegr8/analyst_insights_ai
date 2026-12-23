"""The helper that lists the scenarios with no test."""

from pathlib import Path

from tests.contract import scenarios


def test_a_scenario_is_found_by_the_name_of_a_test_or_by_its_text(tmp_path: Path) -> None:
    specs = tmp_path / "docs"
    specs.mkdir()
    (specs / "77-sample.md").write_text(
        "### Requirement: A rule\n\n"
        "#### Scenario: A module imports an adapter\n\n- **WHEN** x\n\n"
        "#### Scenario: The readings differ\n\n- **WHEN** y\n\n"
        "#### Scenario: Nobody tests this, yet\n\n- **WHEN** z\n"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_sample.py").write_text(
        "def test_a_module_imports_an_adapter():\n    pass\n"
    )
    (tmp_path / "web" / "e2e").mkdir(parents=True)
    (tmp_path / "web" / "e2e" / "sample.spec.ts").write_text(
        "test('The readings differ', async () => {});\n"
    )
    # A file that is not a test does not count.
    (tmp_path / "tests" / "notes.py").write_text("# Nobody tests this, yet\n")

    found = scenarios.missing(["77"], root=tmp_path, specs=specs)

    assert found == {"77-sample.md": ["Nobody tests this, yet"]}


def test_the_helper_never_fails_the_build_without_strict(capsys: object) -> None:
    assert scenarios.main(["02"]) == 0
