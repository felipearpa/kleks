# Adapted from dreck's src/dreck/coverage.py: telling a report by its content, its Cobertura and LCOV readers without their branch counts, loading every report under a path, and matching a report's path to a source file; the reader of per-line records in JaCoCo's and Kover's XML, and joining a relative Cobertura path with the report's `<source>` folders, are new.
"""Read the reports the coverage command left in the copy, and tell whether a line ran.

A report is told by its content, not its name. Its paths are the copy's,
since the command ran there: each source file is looked up by its path in
the copy, never by the project's. Xcode derived data is not searched for
reports: its profiles are converted by `llvm`.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from urllib.parse import unquote

from kleks import llvm


class ReportError(Exception):
    """A report path the coverage command left empty, or a report that cannot be parsed."""


# Each file's lines, `line → ran`.
Lines = dict[int, bool]


@dataclass(frozen=True)
class Match:
    """The one report key of a source file, or None; `fits` when any key fits it, the key found or several."""

    key: str | None
    fits: bool


@dataclass
class Reports:
    """Each file's lines by the path its report names. `copy` is the folder the
    command ran in; `sources` are the selected files' paths, split into folders,
    so a short path cannot take a longer file's record.
    """

    files: dict[str, Lines]
    copy: Path
    sources: list[tuple[str, ...]] = field(default_factory=list)
    _matches: dict[str, Match] = field(default_factory=dict, repr=False, compare=False)

    def _match(self, path: str) -> Match:
        if path not in self._matches:
            found = _select_key(list(self.files), path, self.copy, self.sources) if self.files else Match(None, False)
            self._matches[path] = found
        return self._matches[path]

    def record(self, path: str) -> Lines | None:
        """The lines of the source file at `path`, relative to the copy, or None when no report holds it."""

        key = self._match(path).key
        return None if key is None else self.files[key]

    def names(self, path: str) -> bool:
        """Whether a report path fits the source file at `path`, also one that fits more files than one.

        `record` gives no lines for the second, and that file is not one the report lacks.
        """

        return self._match(path).fits


def normalize_path(path: str) -> str:
    text = unquote(path).replace("\\", "/")
    if text.startswith("file:"):
        text = text[5:]
    while text.startswith("./"):
        text = text[2:]
    while "//" in text:
        text = text.replace("//", "/")
    return text


def _segments(path: str) -> list[str]:
    return [part for part in normalize_path(path).split("/") if part]


def _candidates(path: str, copy: Path) -> list[str]:
    """The ways a report may spell a source file: as given, absolute in the copy, and each without `src/`."""

    relative = normalize_path(path)
    found: list[str] = []
    spellings = [relative]
    if path:
        # Both: the copy's path may lead through a link, such as macOS's /var to /private/var.
        spellings += [normalize_path(str(copy / path)), normalize_path(str(copy.resolve() / path))]
    for value in spellings:
        for each in (value, re.sub(r"^src/", "", value) if value == relative else re.sub(r"/src/", "/", value)):
            if each and each not in found:
                found.append(each)
    return found


def source_parts(paths: list[str], copy: Path) -> list[tuple[str, ...]]:
    """Each spelling of each selected file, split into folders, once."""

    found: dict[tuple[str, ...], None] = {}
    for path in paths:
        for candidate in _candidates(path, copy):
            parts = tuple(_segments(candidate))
            if parts:
                found.setdefault(parts)
    return list(found)


def _ends_with(parts: list[str], suffix: list[str] | tuple[str, ...]) -> bool:
    return len(suffix) <= len(parts) and parts[len(parts) - len(suffix) :] == list(suffix)


def _longer_source_owns(key: list[str], length: int, sources: list[tuple[str, ...]]) -> bool:
    return any(len(other) > length and _ends_with(key, other) for other in sources)


def _another_source_ends_with(key: list[str], sources: list[tuple[str, ...]], own: set[tuple[str, ...]]) -> bool:
    return any(other not in own and len(other) >= len(key) and _ends_with(list(other), key) for other in sources)


def _forward(keys: list[tuple[str, str]], spellings: list[list[str]], sources: list[tuple[str, ...]]) -> list[str]:
    """Keys that are a spelling plus a prefix, fewest extra folders first."""

    found: list[tuple[int, str]] = []
    for parts in spellings:
        for key, normal in keys:
            key_parts = _segments(normal)
            if _ends_with(key_parts, parts) and not _longer_source_owns(key_parts, len(parts), sources):
                found.append((len(key_parts) - len(parts), key))
    if not found:
        return []
    fewest = min(extra for extra, _key in found)
    return list(dict.fromkeys(key for extra, key in found if extra == fewest))


def _reverse(keys: list[tuple[str, str]], spellings: list[list[str]], sources: list[tuple[str, ...]]) -> Match:
    """The one key that is a shorter tail of a spelling, and of no other source; it fits also when other sources share it."""

    own = {tuple(parts) for parts in spellings}
    tails = False
    found: list[str] = []
    for parts in spellings:
        for key, normal in keys:
            key_parts = _segments(normal)
            if not key_parts or len(key_parts) >= len(parts) or not _ends_with(parts, key_parts):
                continue
            tails = True
            if not _another_source_ends_with(key_parts, sources, own):
                found.append(key)
    unique = list(dict.fromkeys(found))
    return Match(unique[0] if len(unique) == 1 else None, tails)


def _select_key(keys: list[str], path: str, copy: Path, sources: list[tuple[str, ...]]) -> Match:
    """The report key for one source file, and whether any key fits it.

    An exact path wins. A report path may be the source path plus a prefix
    (`proj/src/a` for `src/a`), the fewest extra folders winning and a tie
    matching nothing. It is not a match when another source file is a longer
    suffix of that key, so `b/main` does not take `a/b/main`. Failing both,
    a key that is a shorter tail of the path matches when no other source
    ends with it, so a report naming a file by its package and name finds
    it, and two files of one name in two packages are told apart. A tie, or
    a tail other sources end with too, fits the file without a key.
    """

    normals = [(key, normalize_path(key)) for key in keys]
    candidates = _candidates(path, copy)
    for candidate in candidates:
        for key, normal in normals:
            if normal == candidate:
                return Match(key, True)
    spellings = [parts for parts in (_segments(candidate) for candidate in candidates) if parts]
    forward = _forward(normals, spellings, sources)
    if forward:
        return Match(forward[0] if len(forward) == 1 else None, True)
    return _reverse(normals, spellings, sources)


def _mark(lines: Lines, number: int, ran: bool) -> None:
    """A line ran when any record of it, in one report or several, says it ran."""

    lines[number] = lines.get(number, False) or ran


_DOCTYPE = re.compile(r"<!DOCTYPE[^>]*>", re.IGNORECASE)


def read_jacoco(text: str) -> dict[str, Lines]:
    """The lines of each `<sourcefile>` in JaCoCo's or Kover's XML, keyed by its package folder and name.

    A line ran when its covered instructions (`ci`) are above 0.
    """

    found: dict[str, Lines] = {}
    for package in ET.fromstring(_DOCTYPE.sub("", text)).iter("package"):
        folder = package.get("name", "")
        for source in package.iter("sourcefile"):
            name = source.get("name", "")
            lines = found.setdefault(f"{folder}/{name}" if folder else name, {})
            for line in source.iter("line"):
                number = int(line.get("nr") or "0")
                _mark(lines, number, int(line.get("ci") or "0") > 0)
    return found


_DA = re.compile(r"DA:(\d+),(\d+)")


def read_lcov(text: str, copy: Path) -> dict[str, Lines]:
    """Each `SF:` record's lines, keyed as `_key_in` keys the path it names; a record lacking `end_of_record` is kept.

    A line ran when its `DA` hits are above 0; a record outside the copy is read and dropped.
    """

    found: dict[str, Lines] = {}
    current: Lines | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("SF:"):
            key = _key_in(line[3:], copy)
            current = None if key is None else found.setdefault(key, {})
        elif line == "end_of_record":
            current = None
        elif current is not None and (hit := _DA.match(line)):
            _mark(current, int(hit[1]), int(hit[2]) > 0)
    return found


def _key_in(filename: str, copy: Path) -> str | None:
    """A report path relative to `copy`, so every report, in any format, spells one file alike.

    An absolute path outside the copy, such as a framework library's build
    paths, is dropped, and so is a Windows path with a drive. A relative path
    is kept as written.
    """

    if PureWindowsPath(filename).drive:
        return None
    path = Path(normalize_path(filename))
    if not path.is_absolute():
        return path.as_posix()
    for candidate in (path, path.resolve()):
        for root in (copy, copy.resolve()):
            try:
                return candidate.relative_to(root).as_posix()
            except ValueError:
                continue
    return None


def _cobertura_key(filename: str, folders: list[str], copy: Path) -> str | None:
    """A Cobertura path keyed as `_key_in` keys it; a relative one under the one `<source>` folder where the copy holds that file.

    Coverlet names each file relative to one of the report's `<source>`
    folders, often by its name alone. When no folder holds it, or more than
    one does, the path is kept as written: the matching then fits it to
    every file it could be, and in doubt their mutants run.
    """

    if PureWindowsPath(filename).drive or Path(normalize_path(filename)).is_absolute():
        return _key_in(filename, copy)
    held = {key for folder in folders if (key := _key_in(f"{folder}/{filename}", copy)) and (copy / key).is_file()}
    return held.pop() if len(held) == 1 else _key_in(filename, copy)


def read_cobertura(text: str, copy: Path) -> dict[str, Lines]:
    """Each file's lines in a Cobertura report, keyed by its path relative to `copy`, the classes that name one file merged.

    A line ran when its hits are above 0 under any class.
    """

    found: dict[str, Lines] = {}
    report = ET.fromstring(text.lstrip("\ufeff"))
    folders = [source.text.strip() for source in report.iter("source") if source.text and source.text.strip()]
    for class_node in report.iter("class"):
        key = _cobertura_key(class_node.get("filename", ""), folders, copy)
        if key is None:
            continue
        lines = found.setdefault(key, {})
        for line in class_node.iter("line"):
            _mark(lines, int(line.get("number") or "0"), int(line.get("hits") or "0") > 0)
    return found


_XML_PROLOG = re.compile(r"\s*(?:<\?.*?\?>|<!--.*?-->|<!DOCTYPE[^>]*>|\s)*<([\w.:-]+)", re.DOTALL)
_LCOV_SOURCE = re.compile(r"^\s*SF:", re.MULTILINE)
_HEAD_BYTES = 4096
# Each reader takes a report's text and the copy it was made in.
Reader = Callable[[str, Path], dict[str, Lines]]
# Each format: its name in messages and its reader.
_FORMATS: dict[str, tuple[str, Reader]] = {
    "cobertura": ("Cobertura", read_cobertura),
    "jacoco": ("JaCoCo or Kover", lambda text, _copy: read_jacoco(text)),
    "lcov": ("LCOV", read_lcov),
}
_XML_ROOTS = {"coverage": "cobertura", "report": "jacoco"}


def _format(path: Path) -> tuple[str, Reader] | None:
    """The format of a file, told from its first bytes, not its name."""

    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            head = handle.read(_HEAD_BYTES).lstrip("﻿")
    except OSError:
        return None
    root = _XML_PROLOG.match(head)
    if root is not None:
        found = _XML_ROOTS.get(root.group(1))
        return None if found is None else _FORMATS[found]
    if _LCOV_SOURCE.search(head):
        return _FORMATS["lcov"]
    return None


def _files_in(path: Path) -> list[Path]:
    if path.is_dir():
        return sorted(found for found in path.rglob("*") if found.is_file())
    return [path] if path.is_file() else []


def _merge(into: dict[str, Lines], found: dict[str, Lines]) -> None:
    for key, lines in found.items():
        record = into.setdefault(key, {})
        for number, ran in lines.items():
            _mark(record, number, ran)


def load(reports: list[str], copy: Path, paths: list[str]) -> Reports:
    """Every report under the report paths, each relative to `copy`, for the source files at `paths`, relative to it too.

    Raises ReportError for a report path that holds no report, for a report
    that cannot be parsed, and for Xcode derived data that cannot be converted.
    """

    files: dict[str, Lines] = {}
    for report in reports:
        if llvm.is_derived_data(copy / report):
            _merge(files, _converted(report, copy, paths))
            continue
        reached = False
        for file in _files_in(copy / report):
            found = _format(file)
            if found is None:
                continue
            label, reader = found
            try:
                _merge(files, reader(file.read_text(encoding="utf-8", errors="replace"), copy))
            except (ET.ParseError, OSError, ValueError) as exc:
                where = file.relative_to(copy).as_posix()
                raise ReportError(f"the coverage report {where} is not a {label} report kleks can read: {exc}") from exc
            reached = True
        if not reached:
            raise ReportError(f"the coverage command left no report at {report}")
    return Reports(files, copy, source_parts(paths, copy))


def _converted(report: str, copy: Path, paths: list[str]) -> dict[str, Lines]:
    """Not searched: the package checkouts in derived data can hold files that read as reports."""

    if not llvm.has_profiles(copy / report):
        raise ReportError(f"the coverage command left no report at {report}")
    try:
        counts = llvm.read(copy / report, [copy / path for path in paths])
    except llvm.ConversionError as exc:
        raise ReportError(f"the coverage report {report} is Xcode derived data kleks cannot convert: {exc}") from exc
    found: dict[str, Lines] = {}
    for path, hits in counts.items():
        key = _key_in(path, copy)
        if key is not None:
            found[key] = {number: count > 0 for number, count in hits.items()}
    return found
