# Adapted from dreck's tests/test_llvm.py, ported from crapper's tests/test_swift_coverage.py: the tests of derived data; those of llvm-cov JSON exports and of dreck's scores are left out, and the runs through kleks are new.
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from kleks.cli import run
from kleks.coverage import ReportError, load
from kleks.llvm import read
from helpers import write


def _derived_data(
    root: Path, name: str = "DerivedData", device: str = "B2F2EDFE", folder: Path | None = None
) -> Path:
    """What `xcodebuild test -enableCodeCoverage YES -derivedDataPath ...` leaves."""

    derived = (folder or root) / name
    profile = write(derived, f"Build/ProfileData/{device}/Coverage.profdata", "profile")
    products = derived / "Build" / "Products" / "Debug-iphonesimulator"
    write(products, "FeatureTests.xctest/FeatureTests", "binary")
    write(products, "Shop.app/Shop", "binary")
    write(products, "Shop.app/Shop.debug.dylib", "binary")
    write(products, "Shop.app/PlugIns/ShopTests.xctest/ShopTests", "binary")
    write(products, "Feature.o", "object")
    return profile


def _record(path: Path | str, lines: dict[int, int]) -> str:
    """One file as `llvm-cov export -format=lcov` writes it: a DA line per executable line."""

    body = "".join(f"DA:{number},{hits}\n" for number, hits in lines.items())
    return f"SF:{path}\nFN:2,place\nFNDA:1,place\n{body}LF:{len(lines)}\nLH:0\nend_of_record\n"


def _lipo(command, archs: dict[str, str]):
    """`xcrun lipo -archs` lists each binary's slices: `archs[name]`, or one arm64 slice.

    An empty `archs[name]` is a file lipo cannot read.
    """

    if command[:2] != ["xcrun", "lipo"]:
        return None
    found = archs.get(Path(command[-1]).name, "arm64")
    if not found:
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="can't figure out the architecture")
    return subprocess.CompletedProcess(command, 0, stdout=found + "\n")


def _fake_xcrun(monkeypatch, llvm_cov, archs: dict[str, str] | None = None, xcrun: bool = True) -> None:
    """`xcrun` on the PATH or not, `lipo` naming `archs`, and `llvm-cov` answering `llvm_cov(command)`.

    Only kleks's `llvm` sees the fakes: the commands a run starts still run.
    """

    def fake(command, **_kwargs):
        lipo = _lipo(command, archs or {})
        return lipo if lipo is not None else llvm_cov(command)

    monkeypatch.setattr("kleks.llvm.subprocess", SimpleNamespace(run=fake))
    which = (lambda name: f"/usr/bin/{name}") if xcrun else (lambda name: None)
    monkeypatch.setattr("kleks.llvm.shutil", SimpleNamespace(which=which))


def _prints(exports: dict[Path, str], calls: list | None = None):
    """An `llvm-cov` that prints `exports[profile]` for each profile."""

    by_real_path = {profile.resolve(): text for profile, text in exports.items()}

    def llvm_cov(command):
        if calls is not None:
            calls.append(command)
        profile = Path(command[command.index("-instr-profile") + 1]).resolve()
        return subprocess.CompletedProcess(command, 0, stdout=by_real_path[profile], stderr="")

    return llvm_cov


def test_only_selected_files_are_kept(tmp_path, monkeypatch):
    board = write(tmp_path, "Feature/Sources/Feature/Board.swift", "")
    profile = _derived_data(tmp_path)
    _fake_xcrun(
        monkeypatch,
        _prints({
            profile: _record(board, {2: 3, 3: 0})
            + _record(tmp_path / "Feature/Tests/FeatureTests/BoardTests.swift", {1: 5})
            + _record("/Users/ci/checkouts/Lib/Sources/Lib/Lib.swift", {1: 5})
        }),
    )
    assert read(tmp_path / "DerivedData", [board]) == {str(board): {2: 3, 3: 0}}


def test_two_profiles_add_up(tmp_path, monkeypatch):
    board = write(tmp_path, "Feature/Sources/Feature/Board.swift", "")
    first = _derived_data(tmp_path, device="IPHONE")
    second = _derived_data(tmp_path, device="IPAD")
    _fake_xcrun(
        monkeypatch,
        _prints({
            first: _record(board, {2: 1, 3: 0, 4: 0}),
            # One input can list a file once per binary it is linked into.
            second: _record(board, {2: 0, 3: 2}) + _record(board, {4: 0, 5: 0}),
        }),
    )
    assert read(tmp_path / "DerivedData", [board]) == {str(board): {2: 1, 3: 2, 4: 0, 5: 0}}


def _files_under(folder: Path) -> list[Path]:
    return sorted(path for path in folder.rglob("*") if path.is_file())


def test_reading_writes_nothing(tmp_path, monkeypatch):
    board = write(tmp_path, "project/Feature/Sources/Feature/Board.swift", "")
    elsewhere = tmp_path / "Library" / "Developer" / "Xcode" / "DerivedData"
    profile = _derived_data(tmp_path, name="App-abc", folder=elsewhere)
    _fake_xcrun(monkeypatch, _prints({profile: _record(board, {2: 3, 3: 0}) + _record("/Users/ci/Lib.swift", {1: 5})}))
    before = _files_under(tmp_path)

    counts = read(elsewhere / "App-abc", [board])

    assert counts == {str(board): {2: 3, 3: 0}}
    assert _files_under(tmp_path) == before


def _llvm_cov_calls(tmp_path, monkeypatch, archs: dict[str, str]) -> tuple[list, Path, Path]:
    board = write(tmp_path, "Board.swift", "")
    profile = _derived_data(tmp_path)
    calls = []
    _fake_xcrun(monkeypatch, _prints({profile: _record(board, {1: 1})}, calls), archs)
    read(tmp_path / "DerivedData", [board])
    return calls, profile, profile.parents[2] / "Products" / "Debug-iphonesimulator"


def test_profile_is_read_against_the_binaries_beside_it(tmp_path, monkeypatch):
    # llvm-cov pairs the -arch options with the binaries in order, so each
    # binary names its own; it refuses a universal binary without one.
    calls, profile, products = _llvm_cov_calls(tmp_path, monkeypatch, {})
    assert calls == [
        [
            "xcrun", "llvm-cov", "export", "-format=lcov", "-skip-functions",
            "-instr-profile", str(profile),
            str(products / "FeatureTests.xctest" / "FeatureTests"), "-arch=arm64",
            "-object", str(products / "Shop.app" / "Shop"), "-arch=arm64",
            "-object", str(products / "Shop.app" / "Shop.debug.dylib"), "-arch=arm64",
            "-object", str(products / "Shop.app" / "PlugIns" / "ShopTests.xctest" / "ShopTests"), "-arch=arm64",
        ]
    ]


def test_arm64_else_the_first_slice(tmp_path, monkeypatch):
    archs = {"FeatureTests": "x86_64", "Shop": "x86_64 arm64", "ShopTests": "x86_64 i386"}
    calls, _profile, _products = _llvm_cov_calls(tmp_path, monkeypatch, archs)
    assert [part for part in calls[0] if part.startswith("-arch")] == [
        "-arch=x86_64", "-arch=arm64", "-arch=arm64", "-arch=x86_64",
    ]


def test_one_slice_universal_binary_gets_its_slice(tmp_path, monkeypatch):
    # Xcode's UI test runner is a universal binary whose only slice is arm64:
    # lipo lists one architecture, as for a thin binary, and llvm-cov still
    # refuses it without -arch.
    runner = write(
        tmp_path, "DerivedData/Build/Products/Debug-iphonesimulator/ShopUITests-Runner.app/ShopUITests-Runner", "binary"
    )
    calls, _profile, _products = _llvm_cov_calls(tmp_path, monkeypatch, {"ShopUITests-Runner": "arm64"})
    at = calls[0].index(str(runner))
    assert calls[0][at - 1 : at + 2] == ["-object", str(runner), "-arch=arm64"]


def test_unreadable_arch_gives_no_binary_an_arch(tmp_path, monkeypatch, capsys):
    calls, _profile, products = _llvm_cov_calls(tmp_path, monkeypatch, {"Shop.debug.dylib": ""})
    assert calls and not [part for part in calls[0] if part.startswith("-arch")]
    err = capsys.readouterr().err
    assert err.startswith(f"kleks: lipo could not read the architecture of {products / 'Shop.app' / 'Shop.debug.dylib'};")


def test_derived_data_is_keyed_in_the_copy_and_not_searched(tmp_path, monkeypatch):
    copy = tmp_path / "copy"
    board = write(copy, "Feature/Sources/Feature/Board.swift", "")
    profile = _derived_data(copy / "Feature")
    # A report-like file in a package checkout inside the derived data.
    write(copy, "Feature/DerivedData/SourcePackages/checkouts/Lib/lcov.info", f"SF:{board}\nDA:3,9\nend_of_record\n")
    _fake_xcrun(monkeypatch, _prints({profile: _record(board, {2: 3, 3: 0})}))

    reports = load(["Feature/DerivedData"], copy, ["Feature/Sources/Feature/Board.swift"])

    assert reports.record("Feature/Sources/Feature/Board.swift") == {2: True, 3: False}


def test_folder_above_derived_data_is_searched_whole(tmp_path, monkeypatch):
    copy = tmp_path / "copy"
    board = write(copy, "Feature/Sources/Feature/Board.swift", "")
    _derived_data(copy / "out")
    write(copy, "out/lcov.info", f"SF:{board}\nDA:2,1\nDA:3,0\nend_of_record\n")
    _fake_xcrun(monkeypatch, lambda command: pytest.fail(f"ran {command}"))

    reports = load(["out"], copy, ["Feature/Sources/Feature/Board.swift"])

    assert reports.record("Feature/Sources/Feature/Board.swift") == {2: True, 3: False}


def test_derived_data_with_no_profile_is_no_report(tmp_path, monkeypatch):
    copy = tmp_path / "copy"
    write(copy, "Feature/Sources/Feature/Board.swift", "")
    profile = _derived_data(copy / "Feature")
    profile.unlink()
    _fake_xcrun(monkeypatch, lambda command: pytest.fail(f"ran {command}"))

    with pytest.raises(ReportError, match="^the coverage command left no report at Feature/DerivedData$"):
        load(["Feature/DerivedData"], copy, ["Feature/Sources/Feature/Board.swift"])


def _xcodebuild(derived: str) -> str:
    """A coverage command leaving what `xcodebuild test -enableCodeCoverage YES -derivedDataPath <derived>` leaves."""

    return (
        f"mkdir -p {derived}/Build/ProfileData/B2F2EDFE {derived}/Build/Products/Debug-iphonesimulator/OrdersTests.xctest"
        f" && echo profile > {derived}/Build/ProfileData/B2F2EDFE/Coverage.profdata"
        f" && echo binary > {derived}/Build/Products/Debug-iphonesimulator/OrdersTests.xctest/OrdersTests"
    )


def _run(capsys, log: Path):
    code = run([
        "--build-command", f"cat orders/Orders.si >> {log}", "--test-command", "grep -q 'a + b' orders/Orders.si",
        "--timeout", "30", "--coverage-command", _xcodebuild("out/DerivedData"), "--coverage-report", "out/DerivedData", "orders",
    ])
    out, err = capsys.readouterr()
    return code, out.splitlines(), err.splitlines()


def test_run_reads_derived_data(project, home, capsys, tmp_path, monkeypatch):
    write(project, "orders/Orders.si", "total a + b\nidle c + d\n")
    log = tmp_path / "log"

    def llvm_cov(command):
        # The copy holds `out/DerivedData/Build/ProfileData/<device>/Coverage.profdata`.
        copy = Path(command[command.index("-instr-profile") + 1]).parents[5]
        return subprocess.CompletedProcess(command, 0, stdout=_record(copy / "orders/Orders.si", {1: 1, 2: 0}), stderr="")

    _fake_xcrun(monkeypatch, llvm_cov)

    code, out, err = _run(capsys, log)

    assert (code, out) == (0, ["not reached      orders/Orders.si:2  1 mutant  idle"])
    assert "idle c - d" not in log.read_text()
    assert ", 1 killed, 0 timed out, 0 survived, 1 not reached, longest " in err[0]


@pytest.mark.parametrize("cause", ["no xcrun", "llvm-cov fails", "no test bundle"])
def test_failed_conversion_stops_the_run(
    project, home, capsys, tmp_path, monkeypatch, cause
):
    write(project, "orders/Orders.si", "total a + b\n")
    log = tmp_path / "log"
    failed = subprocess.CompletedProcess([], 1, stdout="", stderr="malformed instrumentation profile data")
    _fake_xcrun(monkeypatch, lambda command: failed, xcrun=cause != "no xcrun")
    if cause == "no test bundle":
        monkeypatch.setattr("kleks.llvm._BINARIES", ())

    code, out, err = _run(capsys, log)

    reason = {
        "no xcrun": "xcrun is not installed",
        "llvm-cov fails": "llvm-cov exited 1 (malformed instrumentation profile data)",
        "no test bundle": "no test bundle or app next to it",
    }[cause]
    assert (code, out) == (1, [])
    assert len(err) == 1
    assert err[0].startswith("kleks: the coverage report out/DerivedData is Xcode derived data kleks cannot convert: ")
    assert reason in err[0] and "Build/ProfileData/B2F2EDFE/Coverage.profdata" in err[0]
    assert not log.exists()
