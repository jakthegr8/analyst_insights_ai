"""Prompts and their versions. Stub: S5 builds this package.

One file per prompt: `app/prompts/<name>.md`. Its first line is `version: <version>`.
The text of the system prompt follows a blank line. S5 writes the files of the router,
the planner and the writer, S3 those of the describer and the summariser, S6 that of
the suggester. The functions read every file of the folder, whoever wrote it.
"""


def versions() -> dict[str, str]:
    """Prompt name to prompt version, for the `start` line of the log and for the records."""
    return {}


def system_prompt(name: str) -> tuple[str, str]:
    """The version and the text of the prompt `name`."""
    raise NotImplementedError("S5 builds system_prompt")
