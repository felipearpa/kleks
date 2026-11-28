# Adapted from dreck's tests/test_coverage.py, tests/test_cobertura.py and tests/test_lcov.py: their report-path, format, Cobertura, LCOV and path-matching cases, without the scores; the per-line reading of Kover's XML is new.
from pathlib import Path

import pytest

from kleks.coverage import Reports, ReportError, load, normalize_path, read_cobertura, read_jacoco, read_lcov, source_parts
from helpers import cobertura, kover, write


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


def lcov(*records: tuple[str, str]) -> str:
    return "".join(f"SF:{path}\n{body}end_of_record\n" for path, body in records)


def lcov_record(text: str, path: str, sources: list[str] | None = None, copy=None):
    """The lines a report in LCOV gives the source file at `path`, among `sources`."""

    copy = copy or Path("/nowhere/copy")
    return Reports(files=read_lcov(text, copy), copy=copy, sources=source_parts(sources or [], copy)).record(path)


def test_lcov_line_hits_read_as_ran_and_a_missing_file_gives_nothing():
    text = lcov(("Sources/Demo/Board.si", "DA:3,1\nDA:4,0\nBRDA:4,0,0,1\nDA:9,3\n"))

    assert lcov_record(text, "Sources/Demo/Board.si") == {3: True, 4: False, 9: True}
    assert lcov_record(text, "Sources/Demo/Missing.si") is None


def test_lcov_record_without_end_is_kept():
    assert read_lcov("SF:a.si\nDA:1,1\nSF:b.si\nDA:2,0\n", Path("/nowhere/copy")) == {"a.si": {1: True}, "b.si": {2: False}}


def test_normalizing_a_path_strips_url_and_dot_prefixes():
    assert normalize_path("file:./src//demo/core.si") == "src/demo/core.si"
    assert normalize_path("%2E%2Fsrc%2Fcore.si") == "src/core.si"


def test_report_paths_with_prefixes_the_closest_wins_and_a_tie_matches_nothing():
    specific = lcov(("other/proj/src/a.si", "DA:1,0\n"), ("proj/src/a.si", "DA:1,1\n"))
    tied = lcov(("proj/a.si", "DA:1,1\n"), ("other/a.si", "DA:1,0\n"))

    assert lcov_record(specific, "src/a.si") == {1: True}
    assert lcov_record(tied, "a.si") is None
    assert lcov_record(specific, "/") is None


def test_an_exact_key_wins_over_a_suffix():
    text = lcov(("a/b/main.si", "DA:1,1\n"), ("b/main.si", "DA:1,0\n"))

    assert lcov_record(text, "b/main.si") == {1: False}
    assert lcov_record(text, "a/b/main.si") == {1: True}


def test_a_shorter_source_takes_nothing_from_a_longer_one():
    text = lcov(("a/b/main.si", "DA:1,1\n"))
    sources = ["b/main.si", "a/b/main.si"]

    assert lcov_record(text, "b/main.si", sources) is None
    assert lcov_record(text, "a/b/main.si", sources) == {1: True}


def test_a_short_report_key_matches_only_a_lone_longer_source():
    text = lcov(("board.si", "DA:4,1\n"))
    two = ["cmd/board.si", "other/board.si"]

    assert lcov_record(text, "cmd/board.si", ["cmd/board.si"]) == {4: True}
    assert lcov_record(text, "cmd/board.si", two) is None
    assert lcov_record(text, "other/board.si", two) is None


def test_a_report_keyed_by_a_longer_path_is_found():
    text = lcov(("proj/src/demo/core.si", "DA:3,1\nDA:4,0\n"))

    assert lcov_record(text, "src/demo/core.si") == {3: True, 4: False}


def test_an_lcov_file_of_any_name_is_read(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "out/any-name.data", lcov((f"{copy}/orders/Orders.si", "DA:1,1\nDA:2,0\n")))

    reports = load(["out"], copy, ["orders/Orders.si"])

    assert reports.record("orders/Orders.si") == {1: True, 2: False}


def test_cobertura_hits_read_as_ran_keyed_by_the_path_in_the_copy(tmp_path):
    copy = tmp_path / "copy"
    text = cobertura({f"{copy}/src/Board.si": {3: 4, 4: 1, 5: 0}, "lib/Relative.si": {1: 1}})

    assert read_cobertura(text, copy) == {"src/Board.si": {3: True, 4: True, 5: False}, "lib/Relative.si": {1: True}}


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_one_file_in_two_cobertura_reports_merges_in_either_order(tmp_path, order):
    copy = tmp_path / "copy"
    texts = [cobertura({f"{copy}/src/Board.si": {3: 0, 4: 0}}), cobertura({f"{copy}/src/Board.si": {3: 35, 4: 0}})]
    write(copy, "results/one/r.cobertura.xml", texts[order[0]])
    write(copy, "results/two/r.cobertura.xml", texts[order[1]])

    reports = load(["results"], copy, ["src/Board.si"])

    assert reports.record("src/Board.si") == {3: True, 4: False}


def test_a_line_under_two_classes_merges_like_two_reports(tmp_path):
    copy = tmp_path / "copy"
    text = cobertura({f"{copy}/src/Board.si": {3: 0}}, more={f"{copy}/src/Board.si": {3: 1}})

    assert read_cobertura(text, copy) == {"src/Board.si": {3: True}}


@pytest.mark.parametrize(
    "outside",
    ["/Users/runner/work/1/s/src/fsharp/src/FSharp.Core/array.si", "D:\\a\\_work\\1\\s\\src\\FSharp.Core\\array.si"],
)
def test_a_cobertura_path_outside_the_copy_is_dropped(tmp_path, outside):
    copy = tmp_path / "copy"
    write(copy, "out/r.xml", cobertura({outside: {3: 5}, f"{copy}/src/Board.si": {1: 1}}))
    sources = ["src/FSharp.Core/array.si", "FSharp.Core/array.si", "src/Board.si"]

    reports = load(["out"], copy, sources)

    assert reports.files == {"src/Board.si": {1: True}}
    assert reports.record("FSharp.Core/array.si") is None


def test_a_cobertura_report_through_a_link_to_the_copy_is_matched(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    copy = tmp_path / "copy"
    copy.symlink_to(real)

    assert read_cobertura(cobertura({f"{real}/src/Board.si": {2: 1}}), copy) == {"src/Board.si": {2: True}}


def test_same_named_cobertura_files_are_told_apart_by_their_source_folders(tmp_path):
    copy = tmp_path / "copy"
    paths = ["Shop.A/src/Orders.si", "Shop.B/src/Orders.si"]
    for path in paths:
        write(copy, path, "orders")
    write(copy, "results/a/r.xml", cobertura({"Orders.si": {1: 1}}, sources=[f"{copy}/Shop.A/src/"]))
    write(copy, "results/b/r.xml", cobertura({"Orders.si": {1: 0}}, sources=[f"{copy}/Elsewhere/", f"{copy}/Shop.B/src"]))

    reports = load(["results"], copy, paths)

    assert reports.record("Shop.A/src/Orders.si") == {1: True}
    assert reports.record("Shop.B/src/Orders.si") == {1: False}


def test_a_relative_cobertura_path_no_source_folder_holds_is_kept_as_written(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "src/Board.si", "board")
    text = cobertura({"lib/Relative.si": {1: 1}}, sources=["/elsewhere/", f"{copy}/src"])

    assert read_cobertura(text, copy) == {"lib/Relative.si": {1: True}}


def test_a_damaged_cobertura_report_is_refused(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "out/r.xml", cobertura({"src/Board.si": {1: 1}}).replace('number="1"', 'number="one"'))

    with pytest.raises(ReportError) as raised:
        load(["out"], copy, ["src/Board.si"])

    assert str(raised.value).startswith("the coverage report out/r.xml is not a Cobertura report kleks can read: ")


def test_lcov_paths_are_keyed_in_the_copy_and_one_outside_it_is_dropped(tmp_path):
    copy = tmp_path / "copy"
    text = lcov((f"{copy}/src/Board.si", "DA:1,1\n"), ("lib/Relative.si", "DA:2,0\n"), ("/elsewhere/src/Board.si", "DA:1,0\n"))

    assert read_lcov(text, copy) == {"src/Board.si": {1: True}, "lib/Relative.si": {2: False}}


def test_a_line_run_only_per_lcov_reads_as_run_beside_a_cobertura_report_of_the_same_file(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "out/r.cobertura.xml", cobertura({f"{copy}/src/Board.si": {1: 0, 2: 1}}))
    write(copy, "out/lcov.info", lcov((f"{copy}/src/Board.si", "DA:1,4\nDA:2,0\n")))

    reports = load(["out"], copy, ["src/Board.si"])

    assert reports.record("src/Board.si") == {1: True, 2: True}
