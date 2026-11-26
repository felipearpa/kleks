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
