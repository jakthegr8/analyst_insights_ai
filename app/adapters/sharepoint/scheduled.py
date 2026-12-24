"""What a daily timer starts: the fetch tool, and then the loader.

    uv run python -m app.adapters.sharepoint.scheduled

The loader starts when the fetch tool ends with the exit code 0 or 1. It does not start when
the folder could not be read (2) or another run was open (3). The exit code is the higher one
of the two tools. Rules: docs/specs/12-sharepoint-intake.md, "One run works at a time, and a
schedule starts it". The timer itself belongs to the Azure build.
"""

import sys

from app.adapters.sharepoint import fetch
from app.cli import load


def main() -> int:
    code = fetch.main([])
    return max(code, load.main([])) if code in (0, 1) else code


if __name__ == "__main__":
    sys.exit(main())
