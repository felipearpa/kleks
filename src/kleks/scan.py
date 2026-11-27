# Adapted from dreck's src/dreck/scan.py, adapted from doppel's src/doppel/scan.py, adapted from dryer, https://github.com/unclebob/dryer/blob/66ff6d21a42c04afcad89c78a80066176d1294b0/src/dryer/scan.py (0BSD).
"""Read the selected files as bytes and place their sites."""

from __future__ import annotations

from bisect import bisect_right
from pathlib import Path

from kleks.discover import spec_of
from kleks.model import Function, Mutant, Site
from kleks.paths import display_path
from kleks.treesitter import ParserUnavailable

UNREADABLE = "cannot be read"
NOT_UTF8 = "is not UTF-8"
PARSE_ERRORS = "has parse errors"

_BOM = b"\xef\xbb\xbf"


def _place(data: bytes, path: str, sites: list[Site]) -> list[Mutant]:
    """Sites whose range holds their original text, with line and column in characters."""

    starts = [0, *(index + 1 for index, byte in enumerate(data) if byte == ord("\n"))]
    # An editor shows no byte-order mark, so the first line's columns start after it.
    if data.startswith(_BOM):
        starts[0] = len(_BOM)
    placed: list[Mutant] = []
    for site in sorted(sites, key=lambda site: (site.start, site.end)):
        if data[site.start : site.end] != site.original.encode("utf-8"):
            continue
        line = bisect_right(starts, site.start)
        column = len(data[starts[line - 1] : site.start].decode("utf-8")) + 1
        placed.append(Mutant(path=path, line=line, column=column, site=site, source=data))
    return placed


def scan(files: list[Path], root: Path) -> tuple[list[Mutant], list[tuple[str, Function]], list[tuple[str, str]]]:
    """The mutants of `files`, each function read with its file, and each file left out with why.

    A file with parse errors is left out whole, its functions too: with the
    structure around an error lost, a site can be the wrong operator or in the
    wrong function.
    """

    mutants: list[Mutant] = []
    functions: list[tuple[str, Function]] = []
    left_out: list[tuple[str, str]] = []
    for path in files:
        spec = spec_of(path)
        if spec is None:
            continue
        file = display_path(path, root)
        try:
            data = path.read_bytes()
        except OSError:
            left_out.append((file, UNREADABLE))
            continue
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            left_out.append((file, NOT_UTF8))
            continue
        try:
            reading = spec.read(data)
        except ParserUnavailable as exc:
            raise ParserUnavailable(f"the {spec.name} parser cannot be loaded: {exc}") from exc
        if reading.has_error:
            left_out.append((file, PARSE_ERRORS))
            continue
        mutants.extend(_place(data, file, reading.sites))
        functions.extend((file, function) for function in reading.functions)
    return mutants, functions, left_out
