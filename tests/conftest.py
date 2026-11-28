# The stand-in language adapted from dreck's tests/conftest.py, adapted from doppel's tests/test_cli.py.
import sys

import pytest

import kleks.languages
from kleks.discover import specs
from helpers import write

STAND_IN_SPEC = """\
from kleks.model import Function, Reading, Site

def read(data):
    groups = []
    start = 0
    for number, line in enumerate(data.split(b"\\n"), start=1):
        if line.startswith(b" ") and groups:
            groups[-1].append((number, start, line))
        elif line:
            groups.append([(number, start, line)])
        start += len(line) + 1
    sites = []
    functions = []
    for group in groups:
        function = Function(name=group[0][2].split(b" ")[0].decode(), start_line=group[0][0], end_line=group[-1][0])
        functions.append(function)
        for _, start, line in group:
            sites += [Site(start + at, start + at + 1, "+", "-", function) for at, byte in enumerate(line) if byte == ord("+")]
    at = data.find(b"[")
    while at >= 0:
        end = data.index(b"]", at) + 1
        line = data.count(b"\\n", 0, at) + 1
        function = next(function for function in functions if function.start_line <= line <= function.end_line)
        sites.append(Site(at, end, data[at:end].decode(), "[]", function))
        at = data.find(b"[", end)
    return Reading(sites=sites, has_error=b"ERROR" in data, functions=functions)

from kleks.spec import LanguageSpec

SPEC = LanguageSpec(
    name="Standin",
    extensions=frozenset({".si", ".sin"}),
    tests=lambda path: "checks" in path.parts[1:],
    skips=lambda path: "skipped" in path.parts[1:],
    read=read,
    configuration=lambda path: path.name == "Setup.si",
)
"""


@pytest.fixture
def stand_in(tmp_path, monkeypatch):
    """A language file `standin` (`.si`, `.sin`) in a folder of its own,
    appended to the languages package and listed nowhere. Its test code lies in
    `checks` folders, it skips `skipped` folders, and a file named
    `Setup.si` is build configuration.

    Each line of a file that is not empty is a function named by its first
    word, and each `+` in it is a site that becomes `-`; a line that starts
    with a space continues the function above it. Text from `[` to the next
    `]`, across lines too, is a site that becomes `[]`. A file holding `ERROR` has parse errors.
    """

    folder = tmp_path / "extra"
    write(folder, "standin.py", STAND_IN_SPEC)
    monkeypatch.setattr(kleks.languages, "__path__", [*kleks.languages.__path__, str(folder)])
    monkeypatch.delitem(sys.modules, "kleks.languages.standin", raising=False)
    specs.cache_clear()
    yield
    specs.cache_clear()


@pytest.fixture
def project(stand_in, tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    monkeypatch.chdir(root)
    return root


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    return home
