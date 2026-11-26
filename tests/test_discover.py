# Adapted from dreck's tests/test_discover.py, adapted from doppel's tests/test_cli.py (its extra spec file test).
import pytest

from kleks.paths import cache
from kleks.discover import PathError, named, spec_of, specs
from helpers import selected, write


def test_extra_language_is_walked(stand_in, tmp_path):
    for name in ["a/One.si", "a/Two.sin", "skipped/Three.si", "notes.txt"]:
        write(tmp_path, name, "")

    assert selected(tmp_path, ".") == (["a/One.si", "a/Two.sin"], [])
    assert spec_of(tmp_path / "a/One.si").name == "Standin"
    assert "Standin" in [spec.name for spec in specs()]


def test_no_path_is_refused(tmp_path):
    with pytest.raises(PathError, match="name the files or folders to mutate"):
        named(tmp_path, [])


def test_missing_path_is_refused(tmp_path):
    with pytest.raises(PathError, match="Orders does not exist"):
        named(tmp_path, ["Orders"])


@pytest.mark.parametrize("name", ["..", "../other", "/"])
def test_outside_path_is_refused(tmp_path, name):
    (tmp_path / "project").mkdir()
    (tmp_path / "other").mkdir()

    with pytest.raises(PathError, match="lies outside the current directory"):
        named(tmp_path / "project", [name])


def test_named_link_outside_is_refused(tmp_path):
    (tmp_path / "project").mkdir()
    (tmp_path / "other").mkdir()
    (tmp_path / "project/link").symlink_to(tmp_path / "other")

    with pytest.raises(PathError, match="link lies outside the current directory"):
        named(tmp_path / "project", ["link"])


def test_inside_paths_are_kept(tmp_path):
    write(tmp_path, "a/One.si", "")

    assert named(tmp_path, ["a", str(tmp_path / "a/One.si"), "."]) == [
        (tmp_path / "a").resolve(),
        (tmp_path / "a/One.si").resolve(),
        tmp_path.resolve(),
    ]


def test_walked_test_code_is_left_out_silently(stand_in, tmp_path):
    write(tmp_path, "module/One.si", "")
    write(tmp_path, "module/checks/OneCheck.si", "")

    assert selected(tmp_path, "module") == (["module/One.si"], [])


def test_named_test_folder_is_left_out(stand_in, tmp_path):
    write(tmp_path, "module/checks/deep/OneCheck.si", "")

    assert selected(tmp_path, "module/checks/deep") == ([], [("module/checks/deep", "is test code")])


def test_named_test_file_is_left_out(stand_in, tmp_path):
    write(tmp_path, "module/checks/OneCheck.si", "")
    write(tmp_path, "module/One.si", "")

    assert selected(tmp_path, "module/checks/OneCheck.si", "module/One.si") == (
        ["module/One.si"],
        [("module/checks/OneCheck.si", "is test code")],
    )


def test_current_directory_name_is_context_only(stand_in, tmp_path):
    root = tmp_path / "checks"
    write(root, "One.si", "")

    assert selected(root, ".") == (["One.si"], [])


def test_named_skipped_or_foreign_files_are_left_out(stand_in, tmp_path):
    write(tmp_path, "skipped/Gen.si", "")
    write(tmp_path, ".git/Hook.si", "")
    write(tmp_path, "notes.txt", "")

    assert selected(tmp_path, "skipped/Gen.si", ".git", "notes.txt") == (
        [],
        [
            ("skipped/Gen.si", "lies in build output"),
            (".git", "lies in a tool's folder"),
            ("notes.txt", "is in no language kleks reads"),
        ],
    )


def test_build_configuration_is_left_out(stand_in, tmp_path):
    write(tmp_path, "module/Setup.si", "")
    write(tmp_path, "module/One.si", "")
    write(tmp_path, "only/Setup.si", "")

    assert selected(tmp_path, "module") == (["module/One.si"], [])
    assert selected(tmp_path, "module/Setup.si") == ([], [("module/Setup.si", "is build configuration")])
    assert selected(tmp_path, "only") == ([], [("only", "is build configuration")])


def test_file_named_twice_is_selected_once(stand_in, tmp_path):
    write(tmp_path, "a/One.si", "")

    assert selected(tmp_path, "a", "a/One.si") == (["a/One.si"], [])


def test_test_folders_are_per_language(
    stand_in, tmp_path
):
    write(tmp_path, "module/checks/Kept.kt", "")
    write(tmp_path, "module/checks/Check.si", "")
    write(tmp_path, "module/Main.kt", "")

    assert selected(tmp_path, "module/checks") == (["module/checks/Kept.kt"], [])
    assert selected(tmp_path, "module") == (["module/Main.kt", "module/checks/Kept.kt"], [])


def test_named_kotlin_test_folder_is_left_out(
    stand_in, tmp_path
):
    write(tmp_path, "core/src/test/Unit.kt", "")
    write(tmp_path, "core/src/test/notes.txt", "")

    assert selected(tmp_path, "core/src/test") == ([], [("core/src/test", "is test code")])


def test_walked_link_outside_is_left_out(stand_in, tmp_path):
    root = tmp_path / "project"
    write(tmp_path, "other/Far.si", "")
    write(root, "a/Near.si", "")
    (root / "a/Link.si").symlink_to(tmp_path / "other/Far.si")

    assert selected(root, "a") == (["a/Near.si"], [("a/Link.si", "lies outside the current directory")])


def test_walked_link_inside_is_kept(stand_in, tmp_path):
    write(tmp_path, "real/One.si", "")
    write(tmp_path, "a/Two.si", "")
    (tmp_path / "a/Link.si").symlink_to(tmp_path / "real/One.si")

    assert selected(tmp_path, "a") == (["a/Two.si", "real/One.si"], [])


@pytest.mark.parametrize("target", ["checks/Check.si", "skipped/Gen.si"])
def test_walked_link_to_skipped_code_is_left_out(stand_in, tmp_path, target):
    write(tmp_path, target, "")
    write(tmp_path, "a/Main.si", "")
    (tmp_path / "a/Link.si").symlink_to(tmp_path / target)

    assert selected(tmp_path, "a") == (["a/Main.si"], [])


@pytest.mark.parametrize(
    "target, reason",
    [("checks/Check.si", "is test code"), ("skipped/Gen.si", "lies in build output")],
)
def test_named_link_to_skipped_code_is_left_out(
    stand_in, tmp_path, target, reason
):
    write(tmp_path, target, "")
    (tmp_path / "a").mkdir()
    (tmp_path / "a/Link.si").symlink_to(tmp_path / target)

    assert selected(tmp_path, "a/Link.si") == ([], [("a/Link.si", reason)])


def test_named_link_in_test_code_is_left_out(stand_in, tmp_path):
    write(tmp_path, "a/Main.si", "")
    (tmp_path / "checks").mkdir()
    (tmp_path / "checks/Link.si").symlink_to(tmp_path / "a/Main.si")

    assert selected(tmp_path, "checks/Link.si") == ([], [("checks/Link.si", "is test code")])


def test_file_under_another_language_build_output_is_left_out(stand_in, tmp_path):
    # Kotlin calls a `build` folder above `src` build output, so the copy leaves it out for every language.
    write(tmp_path, "orders/One.si", "")
    write(tmp_path, "orders/build/Generated.si", "")
    write(tmp_path, "orders/src/build/Kept.si", "")

    assert selected(tmp_path, "orders") == (["orders/One.si", "orders/src/build/Kept.si"], [])
    assert selected(tmp_path, "orders/build/Generated.si") == ([], [("orders/build/Generated.si", "lies in build output")])
    assert selected(tmp_path, "orders/build") == ([], [("orders/build", "lies in build output")])


def test_folder_holding_the_cache_is_left_out(stand_in, home):
    write(home, "notes.si", "")
    held = cache().relative_to(home)
    write(home, f"{held.parts[0]}/other/One.si", "")

    assert selected(home, ".") == (["notes.si"], [])
    assert selected(home, f"{held.parts[0]}/other") == ([], [(f"{held.parts[0]}/other", "lies in a tool's folder")])
