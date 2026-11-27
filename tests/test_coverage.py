# Adapted from dreck's tests/test_coverage.py: its report-path and format cases; the per-line reading is new.
import pytest

from kleks.coverage import Reports, ReportError, load, read_jacoco
from helpers import kover, write


def test_a_line_with_covered_instructions_reads_as_ran():
    found = read_jacoco(kover({"shop/orders/Orders.si": {3: 5, 4: 0, 9: 1}}))

    assert found == {"shop/orders/Orders.si": {3: True, 4: False, 9: True}}


def test_a_jacoco_report_with_a_doctype_is_read():
    text = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<!DOCTYPE report PUBLIC "-//JACOCO//DTD Report 1.1//EN" "report.dtd">'
        '<report name="shop"><package name="shop"><sourcefile name="Orders.si">'
        '<line nr="2" mi="0" ci="3" mb="0" cb="0"/></sourcefile></package></report>'
    )

    assert read_jacoco(text) == {"shop/Orders.si": {2: True}}


def test_same_named_files_in_two_packages_are_told_apart(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "out/report.xml", kover({"shop/orders/Email.si": {3: 1}, "shop/people/Email.si": {3: 0}}))
    paths = ["core/src/main/shop/orders/Email.si", "core/src/main/shop/people/Email.si"]

    reports = load(["out/report.xml"], copy, paths)

    assert reports.record(paths[0]) == {3: True}
    assert reports.record(paths[1]) == {3: False}
    assert reports.record("core/src/main/shop/Other.si") is None


def test_a_report_naming_the_copy_absolute_path_matches_the_project_relative_path(tmp_path):
    copy = tmp_path / "copy"
    copy.mkdir()
    # As deep as the copy's: matched by its tail alone, the two would tie and neither be taken.
    elsewhere = f"{tmp_path.resolve()}/other/orders/src/Orders.si"
    reports = Reports(
        files={elsewhere: {1: False}, f"{copy.resolve()}/orders/src/Orders.si": {1: True}},
        copy=copy,
        sources=[("orders", "src", "Orders.si")],
    )

    assert reports.record("orders/src/Orders.si") == {1: True}


def test_reports_under_a_folder_merge_a_line_ran_when_any_says_so(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "out/one.xml", kover({"shop/Orders.si": {1: 0, 2: 3}}))
    write(copy, "out/nested/two.xml", kover({"shop/Orders.si": {1: 2, 2: 0}}))
    write(copy, "out/notes.txt", "not a report\n")

    reports = load(["out"], copy, ["src/shop/Orders.si"])

    assert reports.record("src/shop/Orders.si") == {1: True, 2: True}


@pytest.mark.parametrize("left", [None, "folder", "notes", "<html></html>"])
def test_a_report_path_holding_no_report_is_refused(tmp_path, left):
    copy = tmp_path / "copy"
    copy.mkdir()
    if left == "folder":
        (copy / "out").mkdir()
    elif left is not None:
        write(copy, "out", left)

    with pytest.raises(ReportError) as raised:
        load(["out"], copy, ["src/shop/Orders.si"])

    assert str(raised.value) == "the coverage command left no report at out"


def test_a_damaged_report_is_refused(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "out/report.xml", '<?xml version="1.0"?><report name="shop"><pack')

    with pytest.raises(ReportError) as raised:
        load(["out"], copy, ["src/shop/Orders.si"])

    assert str(raised.value).startswith("the coverage report out/report.xml is not a JaCoCo or Kover report kleks can read: ")
