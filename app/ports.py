"""The adapters in use.

`app/main.py` chooses one adapter for each of the five interfaces of
`contracts/ports.py` and puts them here with `set_ports`. Every other module
gets them with `ports()` and never imports an adapter (decision D-03).
"""

from collections.abc import Mapping
from dataclasses import dataclass

from contracts.ports import FileStore, Models, Parser, Search, Speech


@dataclass(frozen=True)
class Ports:
    files: FileStore
    parser: Parser
    search: Search
    models: Models
    # Interface name to adapter name: files, parser, search, models, speech. For the
    # `versions.adapters` of a record and the `start` line of the log.
    adapters: Mapping[str, str]
    speech: Speech | None = None  # None: the browser reads and listens
    internal: Search | None = None  # the index of the private notes. None: the notes are off


_ports: Ports | None = None


def set_ports(ports: Ports | None) -> None:
    """Called by `app/main.py` at start, and by tests."""
    global _ports
    _ports = ports


def ports() -> Ports:
    if _ports is None:
        raise RuntimeError("No adapters are set: build the application with app.main.create_app()")
    return _ports
