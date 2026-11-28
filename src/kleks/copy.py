# Adapted from mutator's src/mutator/workers.py (0BSD): delete_tree; the rest is new.
"""The copy of the current directory kleks keeps under the user's cache folder, and bringing it up to date.

The copy holds every file of the project except `.git` and build output, so
the commands run there build and test the project's own sources, and the
copy keeps its own build output from one run to the next.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import time
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from kleks.llvm import is_derived_data, profile_folder, result_bundles
from kleks.lock import hold, path_of
from kleks.paths import anchor, cache, held, holds

EXCLUDED = frozenset({".git"})


def copy_of(root: Path) -> Path:
    """The same path on every run in `root`. The copy keeps the project folder's own name, which a build may read."""

    resolved = root.resolve()
    key = hashlib.sha256(resolved.as_posix().encode("utf-8")).hexdigest()[:16]
    return cache() / key / (resolved.name or "root")


def forget(copy: Path, stopped: Callable[[int], None]) -> bool:
    """Delete `copy` under its lock, which raises Held while a run holds it. False when there was no copy.

    The lock file stays: a run that opened it before it was removed would hold a lock no other run sees.
    """

    if not path_of(copy).exists() and not os.path.lexists(copy):
        return False
    with hold(copy, stopped):
        found = os.path.lexists(copy)
        delete_tree(copy)
    return found


def update(root: Path, copy: Path, output: Callable[[PurePosixPath], bool]) -> list[str]:
    """Make the files of `copy` those of `root`.

    `output` says whether a folder is build output, given its path from `root`
    led by `root`'s name; such folders are neither copied nor touched, in
    either tree. A file that differs or is new is written, so it gets the time
    of writing: a build that decides by file time must rebuild it. A file that
    is the same is not touched. What only the copy holds is removed.

    A folder that is or holds the cache is not copied, so the copy never holds
    itself. A link into the project points to the same path in the copy, so a
    build in the copy never writes into the project. Returns the paths that
    could not be read, which the copy does not hold.
    """

    inside, context = anchor(root)
    cached = held(inside)
    copy.mkdir(parents=True, exist_ok=True)
    kept: set[str] = set()
    unreadable: list[str] = []

    def unread(error: OSError) -> None:
        entry = Path(error.filename).relative_to(root).as_posix()
        unreadable.append(entry)
        # Made before it could be listed: the walk of the copy removes it.
        kept.discard(entry)

    # A linked folder is copied as the link: the walks do not follow links.
    for here, folders, files in os.walk(root, onerror=unread):
        relative = Path(here).relative_to(root).as_posix()
        folders[:] = [
            name
            for name in folders
            if name not in EXCLUDED
            and not _output(context, relative, name, output)
            and not holds(PurePosixPath(relative, name).parts, cached)
        ]
        for name in [*folders, *files]:
            entry = name if relative == "." else f"{relative}/{name}"
            try:
                _bring(Path(here) / name, copy / entry, inside, copy)
            except OSError:
                unreadable.append(entry)
                continue
            kept.add(entry)
    for here, folders, files in os.walk(copy):
        relative = Path(here).relative_to(copy).as_posix()
        folders[:] = [name for name in folders if not _output(context, relative, name, output)]
        for name in [*folders, *files]:
            entry = name if relative == "." else f"{relative}/{name}"
            if entry not in kept:
                delete_tree(Path(here) / name)
    return unreadable


def _output(context: str, relative: str, name: str, output: Callable[[PurePosixPath], bool]) -> bool:
    return output(PurePosixPath(context, relative, name))


def _bring(source: Path, target: Path, root: Path, copy: Path) -> None:
    if source.is_symlink():
        link = os.readlink(source)
        resolved = source.resolve()
        if resolved.is_relative_to(root):
            link = str(copy.resolve() / resolved.relative_to(root))
        if target.is_symlink() and os.readlink(target) == link:
            return
        delete_tree(target)
        target.symlink_to(link)
        return
    if source.is_dir():
        if target.is_symlink() or (target.exists() and not target.is_dir()):
            delete_tree(target)
        target.mkdir(exist_ok=True)
        return
    mode = stat.S_IMODE(source.stat().st_mode)
    if target.is_symlink() or target.is_dir():
        delete_tree(target)
    elif target.exists() and _same(source, target):
        if stat.S_IMODE(target.stat().st_mode) != mode:
            os.chmod(target, mode)
        return
    else:
        target.unlink(missing_ok=True)
    target.write_bytes(source.read_bytes())
    os.chmod(target, mode)


def _same(one: Path, other: Path) -> bool:
    # Read both: most mutants keep the file's size, and a build can keep its time.
    return one.stat().st_size == other.stat().st_size and one.read_bytes() == other.read_bytes()


def clear(copy: Path, reports: list[str]) -> None:
    """Delete each report path in `copy`, so the report read is the one the coverage command writes next.

    The one place kleks deletes inside the copy's build output: a report there
    stays from run to run, and a build tool finding it up to date would not
    write it again. Of Xcode derived data only the coverage profiles and the
    test result bundles, which every test run adds and nothing prunes, are
    deleted: its build products are the build the mutants use.

    A link on the way to a report path can lead out of the copy, since only
    links into the project are rewritten: every path is checked before any is
    deleted, and OutsideCopy names the first that leads out.
    """

    inside = copy.resolve()
    targets: list[Path] = []
    for report in reports:
        path = copy / report
        if not path.parent.resolve().is_relative_to(inside):
            raise OutsideCopy(report)
        if not path.is_symlink() and is_derived_data(path):
            # A link there would lead the deletion, and the reading after it, out of the copy.
            bundles = result_bundles(path)
            if any(not bundle.parent.resolve().is_relative_to(inside) for bundle in bundles):
                raise OutsideCopy(report)
            targets.extend(bundles)
            path = profile_folder(path)
            if not path.resolve().is_relative_to(inside):
                raise OutsideCopy(report)
        targets.append(path)
    for path in targets:
        delete_tree(path)


class OutsideCopy(Exception):
    """A report path a link leads out of the copy."""


# Adapted from mutator's src/mutator/workers.py (0BSD): delete_tree.
def delete_tree(path: Path, attempts: int = 20, sleep: Callable[[float], None] = time.sleep) -> None:
    """Remove a file, link or folder, never following a link.

    A build can still be writing a report after its command exits, so a folder
    that looked empty can gain a file before it is removed: retry.
    """

    last: OSError | None = None
    for attempt in range(attempts):
        try:
            _delete_once(path)
            return
        except OSError as error:
            last = error
            if attempt + 1 < attempts:
                sleep(0.25 * (attempt + 1))
    if last is not None:
        raise last


def _delete_once(path: Path) -> None:
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        path.unlink(missing_ok=True)
    elif path.is_dir():
        shutil.rmtree(path)
