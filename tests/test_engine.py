# Adapted from dreck's tests/test_engine.py: the language names come from the specs found, and the stand-in language checks the search.
"""The engine names no language: everything about one lives in its spec, `languages/<language>.py`."""

import pkgutil
import re
from pathlib import Path

import pytest

import kleks
from kleks import languages
from kleks.discover import specs

ENGINE = sorted(Path(kleks.__file__).parent.glob("*.py"))
# The ways a first line names the file its code came from.
ORIGIN = re.compile(r"# (?:Copied|Adapted|Ported|Reader adapted) from ")


def naming(text: str) -> list[str]:
    """The language names, module names and file extensions `text` holds,
    leaving out a first-line comment naming the file the code came from."""

    lines = text.splitlines()
    if lines and ORIGIN.match(lines[0]):
        lines = lines[1:]
    body = "\n".join(lines)
    modules = {module.name for module in pkgutil.iter_modules(languages.__path__)}
    words = {spec.name for spec in specs()} | modules
    found = [word for word in sorted(words) if re.search(rf"(?<!\w){re.escape(word)}(?!\w)", body, re.IGNORECASE)]
    extensions = {extension for spec in specs() for extension in spec.extensions}
    found += [extension for extension in sorted(extensions) if re.search(rf"{re.escape(extension)}(?!\w)", body)]
    return found


@pytest.mark.parametrize("module", ENGINE, ids=lambda path: path.name)
def test_engine_names_no_language(module):
    assert naming(module.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "line",
    ['LABEL = "Standin"', "# standin needs this", "path = 'Board.si'", "from kleks.languages import standin"],
)
def test_name_below_first_line_is_found(stand_in, line):
    assert naming(f"# Adapted from somewhere.\n{line}\n") != []


def test_first_line_without_origin_is_searched(stand_in):
    assert naming("# Standin only\nx = 1\n") != []


def test_origin_line_may_name_a_language(stand_in):
    assert naming("# Adapted from somewhere's standin.py (0BSD).\nx = 1\n") == []
