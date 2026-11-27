# The tests of changed_lines copied from dreck's tests/test_changed.py, copied from doppel's tests/test_changed.py.
import os

import pytest

from kleks.changed import changed_lines
from kleks.cli import run
from helpers import commit_all, git, write

BEFORE = "one\ntwo\nthree\nfour\nfive\n"


def test_given_an_edited_tracked_file_when_read_then_only_its_edited_lines_are_changed(tmp_path):
    write(tmp_path, "a.kt", BEFORE)
    write(tmp_path, "same.kt", BEFORE)
    commit_all(tmp_path)
    write(tmp_path, "a.kt", "one\nTWO\nthree\nfour\nfive\nsix\n")

    assert changed_lines(tmp_path) == {(tmp_path / "a.kt").resolve(): {2, 6}}


def test_given_deleted_lines_when_read_then_the_line_above_them_is_changed(tmp_path):
    write(tmp_path, "a.kt", BEFORE)
    commit_all(tmp_path)
    write(tmp_path, "a.kt", "one\ntwo\nfive\n")

    assert changed_lines(tmp_path) == {(tmp_path / "a.kt").resolve(): {2}}


def test_given_an_untracked_file_when_read_then_every_line_is_changed(tmp_path):
    write(tmp_path, "a.kt", BEFORE)
    commit_all(tmp_path)
    write(tmp_path, "new/b.kt", BEFORE)

    assert changed_lines(tmp_path) == {(tmp_path / "new/b.kt").resolve(): None}


def test_given_no_commit_yet_when_read_then_every_line_of_each_file_is_changed(tmp_path):
    write(tmp_path, "a.kt", BEFORE)
    write(tmp_path, "b.kt", BEFORE)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "a.kt")

    assert changed_lines(tmp_path) == {(tmp_path / "a.kt").resolve(): None, (tmp_path / "b.kt").resolve(): None}


def listed(capsys, *args):
    code = run(["--list", *args])
    out, err = capsys.readouterr()
    return code, out.splitlines(), err.splitlines()


@pytest.fixture
def committed(project):
    """A repository whose `orders` folder holds one function per line, `first`, `second` and `third`, each with one site."""

    write(project, "orders/Same.si", "same +\n")
    write(project, "orders/Edited.si", "first +\nsecond +\nthird +\n")
    write(project, "orders/checks/EditedCheck.si", "check +\n")
    write(project, "other/Elsewhere.si", "elsewhere +\n")
    commit_all(project)
    return project


def test_changed_keeps_added_modified_and_untracked_files(committed, capsys):
    write(committed, "orders/Edited.si", "first +\nsecond +\nthird +\nfourth\n")
    write(committed, "orders/Added.si", "added +\n")
    git(committed, "add", "orders/Added.si")
    write(committed, "orders/Loose.si", "loose +\n")
    write(committed, "other/Elsewhere.si", "elsewhere + +\n")

    code, out, err = listed(capsys, "--changed", "orders")

    assert code == 0
    assert out == [
        "orders/Added.si:1:7  + to -  added",
        "orders/Edited.si:1:7  + to -  first",
        "orders/Edited.si:2:8  + to -  second",
        "orders/Edited.si:3:7  + to -  third",
        "orders/Edited.si:4  no mutant  fourth",
        "orders/Loose.si:1:7  + to -  loose",
    ]
    assert err[0].startswith("kleks: 3 files, 5 mutants, ")


def test_changed_names_a_changed_test_file(committed, capsys):
    write(committed, "orders/checks/EditedCheck.si", "check + +\n")

    code, out, err = listed(capsys, "--changed", "orders")

    assert code == 0
    assert out == []
    assert err[:2] == ["kleks: orders/checks/EditedCheck.si is test code; left out", "kleks: no mutant selected"]
    assert err[2].startswith("kleks: 0 files, 0 mutants, 0 functions, 0 with no mutant, left out: 1 test code, ")
    assert len(err) == 3


def test_changed_names_a_changed_build_configuration(committed, capsys):
    write(committed, "orders/Setup.si", "setup +\n")

    code, out, err = listed(capsys, "--changed", "orders")

    assert code == 0
    assert out == []
    assert err[:2] == ["kleks: orders/Setup.si is build configuration; left out", "kleks: no mutant selected"]
    assert err[2].startswith("kleks: 0 files, 0 mutants, 0 functions, 0 with no mutant, left out: 1 build configuration, ")


def test_changed_names_a_named_test_folder_once(committed, capsys):
    write(committed, "orders/checks/EditedCheck.si", "check + +\n")

    err = listed(capsys, "--changed", "orders/checks")[2]

    assert err[0] == "kleks: orders/checks is test code; left out"
    assert err[1] == "kleks: no mutant selected"


@pytest.mark.parametrize("option", ["--changed", "--changed-functions"])
def test_outside_a_repository_git_failing_exits_1(project, capsys, option):
    write(project, "Orders.si", "orders +\n")

    code, out, err = listed(capsys, option, "Orders.si")

    assert (code, out) == (1, [])
    assert len(err) == 1
    assert err[0].startswith(f"kleks: {option} needs git: ")


@pytest.mark.parametrize("option", ["--changed", "--changed-functions"])
def test_without_git_installed_exits_1(committed, capsys, monkeypatch, option):
    monkeypatch.setenv("PATH", "")

    code, out, err = listed(capsys, option, "orders")

    assert (code, out) == (1, [])
    assert err == [f"kleks: {option} needs git: git is not installed"]


def test_changed_does_not_name_changed_build_output(committed, capsys):
    write(committed, "orders/build/Generated.si", "gen +\n")
    write(committed, "orders/Edited.si", "first + +\n")

    code, out, err = listed(capsys, "--changed", "orders")

    assert code == 0
    assert out == ["orders/Edited.si:1:7  + to -  first", "orders/Edited.si:1:9  + to -  first"]
    assert len(err) == 1


def test_changed_functions_counts_only_files_left_with_a_mutant(committed, capsys):
    write(committed, "orders/Edited.si", "first +\nsecond + \nthird +\n")
    # A changed line in a function with no site: the file is read, but no mutant is left in it.
    write(committed, "orders/Same.si", "same +\nplain\n")

    code, out, err = listed(capsys, "--changed-functions", "orders")

    assert code == 0
    assert out == ["orders/Edited.si:2:8  + to -  second", "orders/Same.si:2  no mutant  plain"]
    assert err[0].startswith("kleks: 1 file, 1 mutant, 2 functions, 1 with no mutant, ")


def test_changed_functions_counts_only_functions_holding_a_changed_line(committed, capsys):
    write(committed, "orders/Edited.si", "first +\nsecond +\nthird +\nfourth\nfifth\n")

    code, out, err = listed(capsys, "--changed-functions", "orders")

    assert code == 0
    assert out == ["orders/Edited.si:4  no mutant  fourth", "orders/Edited.si:5  no mutant  fifth"]
    assert err[0] == "kleks: no mutant selected"
    assert err[1].startswith("kleks: 0 files, 0 mutants, 2 functions, 2 with no mutant, ")


def test_changed_functions_keeps_the_function_holding_a_changed_line(committed, capsys):
    write(committed, "orders/Edited.si", "first +\nsecond + \nthird +\n")

    code, out, err = listed(capsys, "--changed-functions", "orders")

    assert code == 0
    assert out == ["orders/Edited.si:2:8  + to -  second"]
    assert err[0].startswith("kleks: 1 file, 1 mutant, ")


def test_changed_functions_keeps_the_function_above_a_deletion(committed, capsys):
    write(committed, "orders/Edited.si", "first +\nthird +\n")

    assert listed(capsys, "--changed-functions", "orders")[1] == ["orders/Edited.si:1:7  + to -  first"]


def test_changed_functions_keeps_every_function_of_an_untracked_file(committed, capsys):
    write(committed, "orders/Loose.si", "one +\ntwo +\n")

    assert listed(capsys, "--changed-functions", "orders")[1] == [
        "orders/Loose.si:1:5  + to -  one",
        "orders/Loose.si:2:5  + to -  two",
    ]


def test_changed_functions_ignores_a_change_outside_the_named_folder(committed, capsys):
    write(committed, "other/Elsewhere.si", "elsewhere + +\n")
    write(committed, "other/Loose.si", "loose +\n")

    code, out, err = listed(capsys, "--changed-functions", "orders")

    assert (code, out) == (0, [])
    assert err[0] == "kleks: no mutant selected"


def test_changed_functions_names_a_changed_test_file(committed, capsys):
    write(committed, "orders/checks/EditedCheck.si", "check + +\n")

    err = listed(capsys, "--changed-functions", "orders")[2]

    assert err[:2] == ["kleks: orders/checks/EditedCheck.si is test code; left out", "kleks: no mutant selected"]


def test_changed_functions_on_a_clean_tree_runs_nothing(committed, capsys, home):
    code = run(["--changed-functions", "--build-command", "false", "--test-command", "false", "--timeout", "1", "orders"])
    out, err = capsys.readouterr()

    assert (code, out) == (0, "")
    assert err.splitlines()[0] == "kleks: no mutant selected"


@pytest.mark.parametrize("option", ["--changed", "--changed-functions"])
def test_a_stale_file_leaves_the_git_index_unwritten(committed, capsys, option):
    edited = committed / "orders/Edited.si"
    index = committed / ".git/index"
    os.utime(edited, (edited.stat().st_atime, edited.stat().st_mtime + 10))
    before = index.stat().st_mtime_ns, index.read_bytes()

    listed(capsys, option, "orders")

    assert (index.stat().st_mtime_ns, index.read_bytes()) == before
