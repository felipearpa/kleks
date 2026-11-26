# Copied from dreck's src/dreck/paths.py, adapted from doppel's src/doppel/scan.py, adapted from dryer, https://github.com/unclebob/dryer/blob/66ff6d21a42c04afcad89c78a80066176d1294b0/src/dryer/scan.py (0BSD).
"""How a path prints, how it is judged from the current directory, and where the cache lies. Imports nothing else from kleks, so any module can use it."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def display_path(path: Path, root: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        return resolved.as_posix()


def anchor(root: Path) -> tuple[Path, str]:
    """`root` resolved, and the name that leads every path judged from it.

    The resolved name, so `.` and the absolute path read the same; "/" for the filesystem root.
    """

    inside = root.resolve()
    return inside, inside.name or "/"


def cache() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "kleks"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "kleks"


def held(inside: Path) -> tuple[str, ...]:
    """The parts of the cache's path under the project, or none when the project does not hold it."""

    found = cache().resolve()
    return found.relative_to(inside).parts if found.is_relative_to(inside) else ()


def holds(parts: tuple[str, ...], cached: tuple[str, ...]) -> bool:
    """Whether the folder at `parts` from the project is or holds the cache, whose parts are `cached`."""

    return bool(cached) and parts == cached[: len(parts)]
