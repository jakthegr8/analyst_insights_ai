"""The path rule that every file store applies before it reads or writes."""


def check_path(path: str) -> None:
    """Raise `ValueError` for a path that could leave its area or name a file in two ways."""
    if "\\" in path or "\0" in path or any(part in ("", ".", "..") for part in path.split("/")):
        raise ValueError(f"Not a path inside an area: {path!r}")


def check_prefix(prefix: str) -> None:
    """The same rule for the start of a path. It may be empty or end in the middle of a path."""
    if prefix:
        check_path(prefix.removesuffix("/"))


def check_erasable(area: str) -> None:
    """Raise `ValueError` for every area but `notes`: nothing else is ever deleted."""
    if area != "notes":
        raise ValueError(f"No file of the area {area!r} is ever deleted")
