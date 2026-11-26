# Adapted from dreck's src/dreck/spec.py, adapted from doppel's src/doppel/spec.py.
"""What a language spec answers. The engine reads these fields and names no language."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePosixPath

from kleks.model import Reading


@dataclass(frozen=True)
class LanguageSpec:
    """One language.

    `tests` says whether a path is test code, `skips` whether a folder is
    build output that a folder name alone does not tell. Both get the path
    from the current directory, led
    by its name (`Android/core/src/test` for `core/src/test` run in
    `Android`); that first part is context only, never a reason to leave a
    path out.
    `read` returns a file's sites, each with its function. A site's byte range
    is the file's own: a spec that rewrites its source keeps every byte in place.
    `prunes` names build-output folders, which neither the walk nor the copy
    enters, whichever language names them.
    `configuration` says whether a file is build configuration, such as a
    package manifest, which is left out of the mutants but copied as any file.
    """

    name: str
    extensions: frozenset[str]
    tests: Callable[[PurePosixPath], bool]
    read: Callable[[bytes], Reading]
    prunes: frozenset[str] = frozenset()
    skips: Callable[[PurePosixPath], bool] = lambda path: False
    configuration: Callable[[PurePosixPath], bool] = lambda path: False
