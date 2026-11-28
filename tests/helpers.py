# Adapted from dreck's tests/helpers.py, adapted from doppel's tests/helpers.py.
import subprocess
from pathlib import Path

from kleks.discover import named, select


def write(root: Path, name: str, text: str | bytes) -> Path:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def selected(root: Path, *names: str) -> tuple[list[str], list[tuple[str, str]]]:
    files, left_out = select(root, named(root, list(names)))
    return [path.relative_to(root.resolve()).as_posix() for path in files], left_out


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=kleks", "-c", "user.email=kleks@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


def commit_all(root: Path) -> None:
    git(root, "init", "-q")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "committed")


def kover(sources: dict[str, dict[int, int]]) -> str:
    """Kover's XML: `sources` maps `package/File` to each line's covered instructions."""

    packages: dict[str, list[str]] = {}
    for path, counts in sources.items():
        package, _, name = path.rpartition("/")
        rows = "".join(
            f'<line nr="{number}" mi="{0 if covered else 4}" ci="{covered}" mb="0" cb="0"/>'
            for number, covered in counts.items()
        )
        packages.setdefault(package, []).append(
            f'<sourcefile name="{name}">{rows}<counter type="LINE" missed="1" covered="1"/></sourcefile>'
        )
    body = "".join(
        f'<package name="{package}"><class name="{package}/Ignored" sourcefilename="x">'
        f'<method name="m" desc="()V"><counter type="INSTRUCTION" missed="0" covered="9"/></method></class>'
        f'{"".join(files)}</package>'
        for package, files in packages.items()
    )
    return f'<?xml version="1.0" ?>\n<report name="Kover Gradle Plugin XML report for :core">{body}</report>'


def cobertura(
    files: dict[str, dict[int, int]], more: dict[str, dict[int, int]] | None = None, sources: list[str] | None = None
) -> str:
    """A Cobertura report, byte-order mark first, as `dotnet test` writes it: `files` maps a path to each line's hits;
    `more` adds a second class per file, as a closure of a function gets; `sources` are the `<source>` folders
    coverlet names its relative paths under."""

    def classes(found: dict[str, dict[int, int]], suffix: str) -> str:
        return "".join(
            f'<class name="Demo.Board{suffix}" filename="{path}"><methods/><lines>'
            + "".join(f'<line number="{number}" hits="{hits}" branch="False" />' for number, hits in lines.items())
            + "</lines></class>"
            for path, lines in found.items()
        )

    body = classes(files, "") + classes(more or {}, "/choose@3")
    folders = "".join(f"<source>{source}</source>" for source in sources or [])
    return (
        '\ufeff<?xml version="1.0" encoding="utf-8"?>\n<coverage>'
        + (f"<sources>{folders}</sources>" if folders else "")
        + f'<packages><package name="Demo"><classes>{body}</classes></package></packages></coverage>'
    )
