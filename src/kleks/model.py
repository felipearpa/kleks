# Adapted from dreck's src/dreck/model.py, adapted from crapper's src/crapper/model.py (0BSD).
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Function:
    name: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class Site:
    """`start` and `end` are byte offsets in the file."""

    start: int
    end: int
    original: str
    replacement: str
    function: Function


@dataclass(frozen=True)
class Reading:
    """`functions` holds every function read, those without a site too."""

    sites: list[Site]
    has_error: bool
    functions: list[Function]


@dataclass(frozen=True)
class Mutant:
    """`line` and `column` from 1, the column in characters, as an editor counts them. `source` is the file as parsed."""

    path: str
    line: int
    column: int
    site: Site
    source: bytes = field(default=b"", repr=False, compare=False)
