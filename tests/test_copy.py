import os
import stat
from pathlib import PurePosixPath

import pytest

from kleks.cli import run
from kleks.copy import OutsideCopy, clear, copy_of, update
from kleks.lock import hold, path_of
from kleks.discover import output as discovered
from helpers import write

OLD = 1_000_000_000


def output(path: PurePosixPath) -> bool:
    return path.name == "out"


@pytest.fixture
def trees(tmp_path):
    root = tmp_path / "project"
    copy = tmp_path / "cache" / "project"
    root.mkdir()
    return root, copy


def aged(path):
    os.utime(path, (OLD, OLD))
    return path


def test_new_file_is_written_with_the_project_permissions(trees):
    root, copy = trees
    script = write(root, "gradlew", "#!/bin/sh\n")
    script.chmod(0o755)
    aged(script)

    update(root, copy, output)

    copied = copy / "gradlew"
    assert copied.read_bytes() == b"#!/bin/sh\n"
    assert stat.S_IMODE(copied.stat().st_mode) == 0o755
    assert copied.stat().st_mtime > OLD


def test_differing_file_is_written_with_a_new_time(trees):
    root, copy = trees
    write(root, "src/Orders.si", "total a + b\n")
    update(root, copy, output)
    # Same size, as a mutant left by an earlier run.
    aged(write(copy, "src/Orders.si", "total a - b\n"))

    update(root, copy, output)

    copied = copy / "src/Orders.si"
    assert copied.read_bytes() == b"total a + b\n"
    assert copied.stat().st_mtime > OLD


def test_same_file_keeps_its_time(trees):
    root, copy = trees
    write(root, "src/Orders.si", "total a + b\n")
    update(root, copy, output)
    aged(copy / "src/Orders.si")

    update(root, copy, output)

    assert (copy / "src/Orders.si").stat().st_mtime == OLD


def test_permissions_follow_the_project(trees):
    root, copy = trees
    script = write(root, "gradlew", "#!/bin/sh\n")
    update(root, copy, output)
    script.chmod(0o755)

    update(root, copy, output)

    assert stat.S_IMODE((copy / "gradlew").stat().st_mode) == 0o755


def test_copy_only_files_and_folders_are_removed(trees):
    root, copy = trees
    write(root, "src/Orders.si", "total\n")
    update(root, copy, output)
    write(copy, "src/Deleted.si", "gone\n")
    write(copy, ".kotlin/sessions/one", "x")
    write(copy, ".git/HEAD", "ref\n")

    update(root, copy, output)

    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*")) == ["src", "src/Orders.si"]


def test_build_output_is_neither_copied_nor_touched(trees):
    root, copy = trees
    write(root, "core/src/Orders.si", "total\n")
    write(root, "core/out/Orders.class", "project's build\n")
    write(root, ".git/HEAD", "ref\n")
    kept = aged(write(copy, "core/out/Orders.class", "copy's build\n"))
    aged(write(copy, "core/out/Only.class", "copy's build\n"))

    update(root, copy, output)

    assert kept.read_text() == "copy's build\n"
    assert kept.stat().st_mtime == OLD
    assert (copy / "core/out/Only.class").stat().st_mtime == OLD
    assert not (copy / ".git").exists()
    assert (copy / "core/src/Orders.si").read_text() == "total\n"


def test_build_output_is_judged_on_the_path_led_by_the_project_name(trees):
    root, copy = trees
    write(root, "out/Orders.class", "x")
    seen = []

    update(root, copy, lambda path: seen.append(path) or False)

    assert PurePosixPath("project/out") in seen


def test_copy_path_is_the_same_on_every_run_and_keeps_the_folder_name(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "home" / ".cache"))
    root = tmp_path / "Android"
    root.mkdir()

    assert copy_of(root) == copy_of(root / ".." / "Android")
    assert copy_of(root).name == "Android"
    assert copy_of(root).is_relative_to(tmp_path / "home")
    assert copy_of(root) != copy_of(tmp_path)


def test_folder_holding_the_cache_is_not_copied(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(home / ".cache"))
    write(home, "notes.si", "total\n")
    copy = copy_of(home)
    held = copy.parent.parent.relative_to(home)
    write(home, f"{held.parts[0]}/other/file", "x")

    update(home, copy, output)

    assert (copy / "notes.si").exists()
    assert not (copy / held.parts[0]).exists()


def test_absolute_link_into_the_project_points_into_the_copy(trees):
    root, copy = trees
    write(root, "shared/config.si", "total\n")
    (root / "absolute.si").symlink_to(root / "shared/config.si")
    (root / "relative.si").symlink_to("shared/config.si")
    (root / "outside.si").symlink_to(root.parent / "elsewhere.si")

    update(root, copy, output)

    assert (copy / "absolute.si").resolve() == (copy / "shared/config.si").resolve()
    assert (copy / "relative.si").resolve() == (copy / "shared/config.si").resolve()
    assert os.readlink(copy / "outside.si") == str(root.parent / "elsewhere.si")


def test_read_only_file_is_copied_again(trees):
    root, copy = trees
    source = write(root, "Orders.si", "total a + b\n")
    source.chmod(0o444)
    update(root, copy, output)
    source.chmod(0o644)
    write(root, "Orders.si", "total a - b\n")
    source.chmod(0o444)

    update(root, copy, output)

    assert (copy / "Orders.si").read_text() == "total a - b\n"
    assert stat.S_IMODE((copy / "Orders.si").stat().st_mode) == 0o444


def test_unreadable_project_file_is_named_and_left_out(trees):
    root, copy = trees
    write(root, "Orders.si", "total\n")
    secret = write(root, "secret.si", "x\n")
    secret.chmod(0)
    try:
        unreadable = update(root, copy, output)
    finally:
        secret.chmod(0o644)

    assert unreadable == ["secret.si"]
    assert (copy / "Orders.si").exists()
    assert not (copy / "secret.si").exists()


def test_unlistable_project_folder_is_named_and_absent_from_the_copy(trees):
    root, copy = trees
    write(root, "Orders.si", "total\n")
    locked = write(root, "locked/inner.si", "x\n").parent
    update(root, copy, output)
    locked.chmod(0)
    try:
        unreadable = update(root, copy, output)
    finally:
        locked.chmod(0o755)

    assert unreadable == ["locked"]
    assert (copy / "Orders.si").exists()
    assert not (copy / "locked").exists()


def test_each_language_output_and_a_named_one_are_left_out(trees):
    root, copy = trees
    write(root, "Api/src/Orders.fs", "module Orders\n")
    write(root, "Api/src/bin/Debug/Api.dll", "project's build\n")
    write(root, "Api/src/obj/project.assets.json", "project's restore\n")
    write(root, "target/coverage.xml", "project's report\n")
    write(root, "core/.kotlin/sessions/one", "x")
    kept = aged(write(copy, "Api/src/obj/project.assets.json", "copy's restore\n"))
    session = aged(write(copy, "core/.kotlin/sessions/copy", "copy's session\n"))

    update(root, copy, lambda path: discovered(path, frozenset({"target"})))

    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()) == [
        "Api/src/Orders.fs",
        "Api/src/obj/project.assets.json",
        "core/.kotlin/sessions/copy",
    ]
    assert kept.read_text() == "copy's restore\n"
    assert kept.stat().st_mtime == OLD
    assert session.stat().st_mtime == OLD


def test_clear_deletes_only_the_report_paths(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "core/build/reports/kover/reportDebug.xml", "<report/>")
    write(copy, "core/build/reports/kover/reportRelease.xml", "<report/>")
    write(copy, "core/build/classes/Orders.class", "built")
    write(copy, "results/one/report.xml", "<report/>")
    write(copy, "results/two/report.xml", "<report/>")
    write(copy, "resultsKept/report.xml", "<report/>")

    clear(copy, ["core/build/reports/kover/reportDebug.xml", "results", "missing/report.xml"])

    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()) == [
        "core/build/classes/Orders.class",
        "core/build/reports/kover/reportRelease.xml",
        "resultsKept/report.xml",
    ]


def test_clear_deletes_only_derived_data_profiles(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "Core/DerivedData/Build/ProfileData/B2F2EDFE/Coverage.profdata", "profile")
    write(copy, "Core/DerivedData/Build/ProfileData/B2F2EDFE/default.profraw", "raw")
    write(copy, "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests", "binary")
    write(copy, "Core/DerivedData/Build/Intermediates.noindex/Core.build/Ulid.o", "object")
    write(copy, "Core/DerivedData/SourcePackages/checkouts/Lib/Package.swift", "manifest")
    write(copy, "Core/Sources/Core/Ulid.swift", "source")

    clear(copy, ["Core/DerivedData"])

    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()) == [
        "Core/DerivedData/Build/Intermediates.noindex/Core.build/Ulid.o",
        "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests",
        "Core/DerivedData/SourcePackages/checkouts/Lib/Package.swift",
        "Core/Sources/Core/Ulid.swift",
    ]


def test_clear_deletes_derived_data_test_results_and_keeps_the_rest(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "Core/DerivedData/Logs/Test/Test-Core-2026.11.27_10-00-00--0500.xcresult/Info.plist", "older run")
    write(copy, "Core/DerivedData/Logs/Test/Test-Core-2026.11.27_10-05-00--0500.xcresult/Data/data.0", "newer run")
    write(copy, "Core/DerivedData/Logs/Test/LogStoreManifest.plist", "manifest")
    write(copy, "Core/DerivedData/Logs/Build/Build.xcactivitylog", "build log")
    write(copy, "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests", "binary")
    write(copy, "Core/DerivedData/Build/Intermediates.noindex/Core.build/Ulid.o", "object")
    write(copy, "out/Logs/Test/Kept.xcresult/Info.plist", "not derived data")

    clear(copy, ["Core/DerivedData"])

    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()) == [
        "Core/DerivedData/Build/Intermediates.noindex/Core.build/Ulid.o",
        "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests",
        "Core/DerivedData/Logs/Build/Build.xcactivitylog",
        "Core/DerivedData/Logs/Test/LogStoreManifest.plist",
        "out/Logs/Test/Kept.xcresult/Info.plist",
    ]


def test_clear_refuses_test_results_linked_out_of_the_copy(tmp_path):
    copy = tmp_path / "copy"
    product = write(copy, "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests", "binary")
    shared = write(tmp_path, "shared/Test/Run.xcresult/Info.plist", "someone else's result")
    (copy / "Core/DerivedData/Logs").mkdir(parents=True)
    (copy / "Core/DerivedData/Logs/Test").symlink_to(shared.parent.parent)

    with pytest.raises(OutsideCopy):
        clear(copy, ["Core/DerivedData"])

    assert shared.read_text() == "someone else's result"
    assert product.exists()


def test_clear_keeps_derived_data_without_profiles(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests", "binary")

    clear(copy, ["Core/DerivedData"])

    assert (copy / "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests").exists()


def test_clear_deletes_a_folder_above_derived_data_whole(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "out/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests", "binary")
    write(copy, "out/lcov.info", "SF:a\nend_of_record\n")

    clear(copy, ["out"])

    assert not (copy / "out").exists()


def test_clear_refuses_profiles_linked_out_of_the_copy(tmp_path):
    copy = tmp_path / "copy"
    product = write(copy, "Core/DerivedData/Build/Products/Debug-iphonesimulator/CoreTests.xctest/CoreTests", "binary")
    kept = write(copy, "out/report.xml", "<report/>")
    shared = write(tmp_path, "shared/B2F2EDFE/Coverage.profdata", "someone else's profile")
    (copy / "Core/DerivedData/Build/ProfileData").symlink_to(shared.parent.parent)

    with pytest.raises(OutsideCopy):
        clear(copy, ["out/report.xml", "Core/DerivedData"])

    assert shared.read_text() == "someone else's profile"
    assert kept.exists() and product.exists()


def test_clear_refuses_a_path_a_link_leads_out_of_the_copy_and_deletes_nothing(tmp_path):
    copy = tmp_path / "copy"
    kept = write(copy, "out/report.xml", "<report/>")
    shared = write(tmp_path, "shared/r.xml", "someone else's report")
    (copy / "reports").symlink_to(shared.parent)

    with pytest.raises(OutsideCopy):
        clear(copy, ["out/report.xml", "reports/r.xml"])

    assert shared.read_text() == "someone else's report"
    assert kept.exists()


def forgot(capsys, *args):
    code = run(["--forget", *args])
    return code, capsys.readouterr().err.splitlines()


def test_forget_deletes_the_copy_and_nothing_else(project, home, capsys):
    write(project, "Orders.si", "total a + b\n")
    assert run(["--build-command", "true", "--test-command", "true", "--timeout", "30", "Orders.si"]) == 0
    capsys.readouterr()
    copy = copy_of(project)
    assert copy.is_dir()

    code, err = forgot(capsys)

    assert code == 0
    assert err == [f"kleks: deleted the copy {copy}"]
    assert not copy.exists()
    assert path_of(copy).exists()
    assert (project / "Orders.si").read_text() == "total a + b\n"


def test_forget_is_refused_while_a_run_holds_the_copy(project, home, capsys):
    copy = copy_of(project)
    write(copy, "Orders.si", "total a + b\n")

    with hold(copy):
        code, err = forgot(capsys)

    assert code == 1
    assert err[0].startswith("kleks: another run holds the copy of this folder (process ")
    assert (copy / "Orders.si").exists()


def test_forget_without_a_copy_says_so_and_writes_nothing(project, home, capsys):
    assert forgot(capsys) == (0, ["kleks: this folder has no copy"])
    assert not home.exists()


def test_forget_takes_no_path(project, home, capsys):
    code, err = forgot(capsys, ".")

    assert code == 1
    assert err == ["kleks: --forget takes no path and no other option; it deletes the copy of the current directory"]


def test_forget_stopped_by_an_interrupt_says_so(project, home, capsys, monkeypatch):
    import signal

    import kleks.copy

    copy = copy_of(project)
    write(copy, "Orders.si", "total a + b\n")
    monkeypatch.setattr(kleks.copy, "delete_tree", lambda path: os.kill(os.getpid(), signal.SIGINT))

    code, err = forgot(capsys)

    assert code == 130
    assert err == ["kleks: stopped by SIGINT, and the copy may be left partly deleted; the next run copies what is missing"]
