# Adapted from dreck's src/dreck/discover.py, adapted from doppel's src/doppel/discover.py, adapted from dryer, https://github.com/unclebob/dryer/blob/66ff6d21a42c04afcad89c78a80066176d1294b0/src/dryer/discover.py (0BSD).
"""Find the language specs and choose the files to mutate.

Specs are the modules in `kleks.languages`, each exposing `SPEC`; no list names them.
"""

from __future__ import annotations

import importlib
import os
import pkgutil
from dataclasses import dataclass
from functools import cache
from pathlib import Path, PurePosixPath

from kleks import languages
from kleks.paths import anchor, held, holds
from kleks.spec import LanguageSpec


@cache
def specs() -> tuple[LanguageSpec, ...]:
    found = []
    for module in pkgutil.iter_modules(languages.__path__):
        found.append(importlib.import_module(f"{languages.__name__}.{module.name}").SPEC)
    return tuple(sorted(found, key=lambda spec: spec.name))


def spec_of(path: Path) -> LanguageSpec | None:
    for spec in specs():
        if path.suffix in spec.extensions:
            return spec
    return None


class PathError(Exception):
    pass


def named(root: Path, args: list[str]) -> list[Path]:
    """The paths `args` name. Each must exist and resolve inside `root`, which is what kleks copies."""

    if not args:
        raise PathError("name the files or folders to mutate, inside the current directory")
    inside = root.resolve()
    paths: list[Path] = []
    for arg in args:
        resolved = (root / arg).resolve()
        if not resolved.exists():
            raise PathError(f"{arg} does not exist")
        if not resolved.is_relative_to(inside):
            raise PathError(f"{arg} lies outside the current directory; start kleks in a folder that holds it")
        # Links kept, so a linked file is also judged by its own path.
        given = Path(os.path.abspath(inside / arg))
        paths.append(given if given.is_relative_to(inside) else resolved)
    return paths


# Version-control and editor folders: no language's code lives there.
TOOLS = frozenset({".git", ".hg", ".svn", ".idea", ".vscode"})

TEST_CODE = "is test code"
BUILD_OUTPUT = "lies in build output"
TOOL = "lies in a tool's folder"
CONFIGURATION = "is build configuration"
NO_LANGUAGE = "is in no language kleks reads"
OUTSIDE = "lies outside the current directory"


def output(relative: PurePosixPath, outputs: frozenset[str] = frozenset()) -> bool:
    """Whether a folder is build output, for any language or as one of `outputs`, which a copy of the project leaves out."""

    return relative.name in outputs or any(relative.name in spec.prunes or spec.skips(relative) for spec in specs())


@dataclass(frozen=True)
class _Rules:
    """What leaves a folder out whatever its language: build output, as the copy reads it, and tools' folders.

    `cached` is the parts of the cache's path under the project (see `paths.held`).
    """

    outputs: frozenset[str]
    cached: tuple[str, ...]

    def pruned(self, relative: PurePosixPath) -> str | None:
        """Why the folder `relative`, or a folder above it, is left out: so a file the copy leaves out is never selected."""

        parts = relative.parts
        for end in range(2, len(parts) + 1):
            folder = PurePosixPath(*parts[:end])
            if folder.name in TOOLS or holds(parts[1:end], self.cached):
                return TOOL
            if output(folder, self.outputs):
                return BUILD_OUTPUT
        return None


def _folder_reason(relative: PurePosixPath, rules: _Rules) -> str | None:
    if reason := rules.pruned(relative):
        return reason
    if all(spec.tests(relative) for spec in specs()):
        return TEST_CODE
    return None


def _file_reason(relative: PurePosixPath, rules: _Rules) -> str | None:
    spec = spec_of(Path(relative.name))
    if spec is None:
        return NO_LANGUAGE
    if reason := rules.pruned(relative.parent):
        return reason
    if spec.tests(relative):
        return TEST_CODE
    if spec.configuration(relative):
        return CONFIGURATION
    return None


def _target_reason(root: Path, context: str, path: Path, rules: _Rules) -> str | None:
    """None for a file that is no link. A linked folder above the file makes it a link too."""

    target = path.resolve()
    if target == path:
        return None
    if not target.is_relative_to(root):
        return OUTSIDE
    return _file_reason(PurePosixPath(context, target.relative_to(root).as_posix()), rules)


def _walk(
    root: Path, folder: Path, context: str, rules: _Rules
) -> tuple[list[Path], list[tuple[str, str]], set[str | None]]:
    """The files kept, those outside `root`, and the reasons the files were judged by. Linked folders are not followed."""

    found: list[Path] = []
    outside: list[tuple[str, str]] = []
    seen: set[str | None] = set()
    for dirpath, dirnames, filenames in os.walk(folder):
        here = PurePosixPath(context, Path(dirpath).relative_to(root).as_posix())
        dirnames[:] = [name for name in dirnames if _folder_reason(here / name, rules) is None]
        for name in filenames:
            path = Path(dirpath) / name
            # A link is judged by its own path and by its target's: it may lead out
            # of the folder kleks copies, or into test code or build output.
            reason = _file_reason(here / name, rules) or _target_reason(root, context, path, rules)
            seen.add(reason)
            if reason == OUTSIDE:
                outside.append((path.relative_to(root).as_posix(), OUTSIDE))
            elif reason is None:
                found.append(path)
    return found, outside, seen


def select(
    root: Path, paths: list[Path], outputs: frozenset[str] = frozenset()
) -> tuple[list[Path], list[tuple[str, str]]]:
    """The files to mutate, and each named path left out with why. `outputs` names further build-output folders.

    Paths are judged from `root`, led by its name (see `LanguageSpec.tests`),
    and a named folder is walked as from its parent, so a file is selected or
    not however it is reached. A file under a folder the copy leaves out,
    build output of any language or one holding the cache, is never selected.
    The walk drops test code and build output silently and names files a
    link takes outside `root`. A named folder with nothing kept under it is
    test code when some file under it was test code, otherwise build output
    when some file under it was build output, and otherwise build
    configuration when some file under it was.
    """

    inside, context = anchor(root)
    rules = _Rules(outputs, held(inside))
    files: list[Path] = []
    left_out: list[tuple[str, str]] = []
    for path in paths:
        relative = PurePosixPath(context, path.relative_to(inside).as_posix())
        if path.is_dir():
            reason = _folder_reason(relative, rules)
            if reason is None:
                found, outside, seen = _walk(inside, path, context, rules)
                files.extend(found)
                left_out.extend(outside)
                reason = None if found else next((r for r in (TEST_CODE, BUILD_OUTPUT, TOOL, CONFIGURATION) if r in seen), None)
                if reason is None:
                    continue
        else:
            reason = _file_reason(relative, rules) or _target_reason(inside, context, path, rules)
            if reason is None:
                files.append(path)
                continue
        # As named, not its target.
        left_out.append((path.relative_to(inside).as_posix(), reason))
    return sorted({path.resolve() for path in files}, key=lambda path: path.as_posix()), left_out


def changed_out(
    root: Path, paths: list[Path], changed: set[Path], kept: list[Path], left_out: list[tuple[str, str]],
    outputs: frozenset[str] = frozenset(),
) -> list[tuple[str, str]]:
    """Each test file or build configuration in `changed` under `paths` that the walk dropped silently, with why.

    Build output is not named: a build changes it. A path `select` already
    named as left out is not named again.
    """

    inside, context = anchor(root)
    rules = _Rules(outputs, held(inside))
    named_out = {path for path, _ in left_out}
    walked = [path.resolve() for path in paths if path.relative_to(inside).as_posix() not in named_out]
    found: list[tuple[str, str]] = []
    for file in sorted(changed - set(kept), key=lambda path: path.as_posix()):
        if not file.is_relative_to(inside) or not any(file.is_relative_to(path) for path in walked):
            continue
        relative = file.relative_to(inside).as_posix()
        reason = _file_reason(PurePosixPath(context, relative), rules)
        if reason in {TEST_CODE, CONFIGURATION} and relative not in named_out:
            found.append((relative, reason))
    return found
