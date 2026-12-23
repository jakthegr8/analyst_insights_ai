"""Prompts and their versions.

One file per prompt: `app/prompts/<name>.md`. Its first line is `version: <version>`.
The text of the system prompt follows a blank line. S5 writes the files of the router,
the planner and the writer, S3 those of the describer and the summariser, S6 that of
the suggester. The functions read every file of the folder, whoever wrote it.
"""

from pathlib import Path

_FOLDER = Path(__file__).parent


def versions() -> dict[str, str]:
    """Prompt name to prompt version, for the `start` line of the log and for the records."""
    return {file.stem: system_prompt(file.stem)[0] for file in sorted(_FOLDER.glob("*.md"))}


def system_prompt(name: str) -> tuple[str, str]:
    """The version and the text of the prompt `name`."""
    head, _, text = (_FOLDER / f"{name}.md").read_text(encoding="utf-8").partition("\n\n")
    version = head.removeprefix("version:").strip()
    if not head.startswith("version:") or not version or "\n" in version or not text.strip():
        raise ValueError(f"Not a prompt file: {name}.md")
    return version, text.strip()
