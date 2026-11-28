# Adapted from dreck's src/dreck/llvm.py, adapted from crapper's src/crapper/languages/swift_coverage.py (0BSD): the reading of Xcode derived data, its messages renamed; the reading of llvm-cov JSON exports and of derived data one folder down are left out, and finding the profiles and test results to delete is new.
"""Line counts from Xcode derived data, converted in memory with `xcrun llvm-cov`.

Each profile the derived data holds (`Build/ProfileData/<device>/*.profdata`)
is read with `xcrun llvm-cov export -format=lcov` against the test bundles
and apps built next to it, which also hold the packages linked into them.
Only the lines `llvm-cov` lists, which are the executable ones, are kept,
and only those of the selected files, under their absolute paths, so a test
or third-party file cannot match a source file by suffix. A file in several
profiles, or in several binaries, is added up line by line, so a line ran
when any of them ran it. A profile that cannot be converted, or no `xcrun`,
raises ConversionError. Nothing is written.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

_PROFILE_DATA = "Build/ProfileData"
_RESULTS = "Logs/Test/*.xcresult"
# What any build leaves in derived data, with coverage or without.
_MARKS = ("Build/Products", "Build/Intermediates.noindex", _PROFILE_DATA)
_BINARIES = ("*/*.xctest", "*/*.app", "*/*.app/PlugIns/*.xctest")

Counts = dict[str, dict[int, int]]


class ConversionError(Exception):
    """Xcode derived data that cannot be converted, with the reason."""


def _selected(files: list[Path]) -> dict[str, str]:
    """Each selected file by its real path, mapped to the path written."""

    return {os.path.realpath(file): str(Path(file).resolve()) for file in files}


def _profiles(folder: Path) -> list[Path]:
    return sorted(folder.glob(f"{_PROFILE_DATA}/*/*.profdata"))


def _bundle_binaries(bundle: Path) -> list[Path]:
    """The bundle's executable, and the `.debug.dylib` that holds an app's code in a debug build."""

    found = []
    for folder in (bundle, bundle / "Contents" / "MacOS"):
        for name in (bundle.stem, f"{bundle.stem}.debug.dylib"):
            if (folder / name).is_file():
                found.append(folder / name)
    return found


def _binaries(profile: Path) -> list[Path]:
    """Test bundles, hosted test bundles, and apps in the `Build/Products` next to the profile."""

    products = profile.parents[2] / "Products"
    bundles = sorted({path for pattern in _BINARIES for path in products.glob(pattern)})
    return [binary for bundle in bundles for binary in _bundle_binaries(bundle)]


def _archs(binary: Path) -> list[str]:
    try:
        completed = subprocess.run(["xcrun", "lipo", "-archs", str(binary)], capture_output=True, text=True)
    except OSError:
        return []
    return completed.stdout.split() if completed.returncode == 0 else []


def _arch_options(binaries: list[Path]) -> list[list[str]]:
    """The `-arch` to follow each binary with, or none at all.

    `llvm-cov` refuses a universal binary, even one with a single slice such
    as Xcode's UI test runner, without `-arch`, and pairs the `-arch` options
    with the binaries in order, so every binary gets its own: `arm64` if it
    has that slice, its first slice otherwise. When `lipo` cannot read one
    binary, none gets an `-arch`.
    """

    archs = [_archs(binary) for binary in binaries]
    unread = [str(binary) for binary, found in zip(binaries, archs) if not found]
    if unread:
        print(
            f"kleks: lipo could not read the architecture of {', '.join(unread)}; llvm-cov gets no -arch",
            file=sys.stderr,
        )
        return [[] for _ in binaries]
    return [[f"-arch={'arm64' if 'arm64' in found else found[0]}"] for found in archs]


def _export(profile: Path, binaries: list[Path]) -> str:
    options = _arch_options(binaries)
    command = [
        "xcrun", "llvm-cov", "export", "-format=lcov", "-skip-functions",
        "-instr-profile", str(profile), str(binaries[0]), *options[0],
    ]
    for binary, arch in zip(binaries[1:], options[1:]):
        command.extend(["-object", str(binary), *arch])
    try:
        completed = subprocess.run(command, capture_output=True, text=True)
    except OSError as exc:
        raise ConversionError(f"{profile}: llvm-cov failed to start ({exc})") from exc
    if completed.returncode != 0:
        raise ConversionError(f"{profile}: llvm-cov exited {completed.returncode} ({completed.stderr.strip()})")
    return completed.stdout


def _counts_for(merged: Counts, path: str, selected: dict[str, str]) -> dict[int, int] | None:
    source = selected.get(os.path.realpath(path))
    return None if source is None else merged.setdefault(source, {})


def _add_lcov(merged: Counts, text: str, selected: dict[str, str]) -> None:
    counts: dict[int, int] | None = None
    for line in text.splitlines():
        if line.startswith("SF:"):
            counts = _counts_for(merged, line[3:], selected)
        elif line.startswith("DA:") and counts is not None:
            number, hits = line[3:].split(",")[:2]
            counts[int(number)] = counts.get(int(number), 0) + int(hits)
        elif line == "end_of_record":
            counts = None


def is_derived_data(folder: Path) -> bool:
    """Whether a build wrote derived data at `folder`, with a profile or not."""

    return any((folder / mark).is_dir() for mark in _MARKS)


def profile_folder(folder: Path) -> Path:
    return folder / _PROFILE_DATA


def result_bundles(folder: Path) -> list[Path]:
    """The result bundles each test run adds to the derived data, one per run; kleks reads none of them."""

    return sorted(folder.glob(_RESULTS))


def has_profiles(folder: Path) -> bool:
    return bool(_profiles(folder))


def read(folder: Path, files: list[Path]) -> Counts:
    """The selected files' line counts in the derived data at `folder`, by absolute path.

    Nothing is written. Raises ConversionError when a profile cannot be converted.
    """

    selected = _selected(files)
    profiles = _profiles(folder)
    if shutil.which("xcrun") is None:
        names = ", ".join(str(profile) for profile in profiles)
        raise ConversionError(f"xcrun is not installed, so the Xcode coverage profiles {names} cannot be read")
    merged: Counts = {}
    for profile in profiles:
        binaries = _binaries(profile)
        if not binaries:
            raise ConversionError(f"{profile}: no test bundle or app next to it")
        _add_lcov(merged, _export(profile, binaries), selected)
    return merged
