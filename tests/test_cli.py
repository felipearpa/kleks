import pytest

from kleks.cli import run
from helpers import cobertura, commit_all, kover, write


def listed(capsys, *args):
    code = run(["--list", *args])
    out, err = capsys.readouterr()
    return code, out.splitlines(), err.splitlines()


def test_list_prints_each_site(project, capsys):
    write(project, "orders/Orders.si", "total a + b\nlabel x\nrest +\n")
    write(project, "orders/Other.sin", "first +\n")

    code, out, err = listed(capsys, "orders")

    assert code == 0
    assert out == [
        "orders/Orders.si:1:9  + to -  total",
        "orders/Orders.si:2  no mutant  label",
        "orders/Orders.si:3:6  + to -  rest",
        "orders/Other.sin:1:7  + to -  first",
    ]
    assert len(err) == 1
    assert err[0].startswith("kleks: 2 files, 3 mutants, 4 functions, 1 with no mutant, ")


def test_list_names_a_function_with_no_mutant_at_its_first_line(project, capsys):
    write(project, "orders/Orders.si", "label x\n\nplain y\n")

    code, out, err = listed(capsys, "orders")

    assert code == 0
    assert out == ["orders/Orders.si:1  no mutant  label", "orders/Orders.si:3  no mutant  plain"]
    assert err[0] == "kleks: no mutant selected"
    assert err[1].startswith("kleks: 1 file, 0 mutants, 2 functions, 2 with no mutant, ")


def test_change_spanning_lines_prints_on_one_line_cut_at_40_characters(project, capsys):
    write(project, "orders/Orders.si", "total [alpha  beta gamma\n delta epsilon zeta\n eta theta]\n")

    code, out, err = listed(capsys, "orders")

    assert code == 0
    assert out == ["orders/Orders.si:1:7  [alpha beta gamma delta epsilon zeta eta… to []  total"]


def test_column_counts_characters(project, capsys):
    write(project, "Names.si", "año ñ + 1\n")

    assert listed(capsys, "Names.si")[1] == ["Names.si:1:7  + to -  año"]


def test_column_skips_byte_order_mark(project, capsys):
    write(project, "Marked.si", "﻿m +\n".encode("utf-8"))

    assert listed(capsys, "Marked.si")[1] == ["Marked.si:1:3  + to -  ﻿m"]


def test_broken_or_non_utf8_file_is_left_out(project, capsys):
    write(project, "src/Broken.si", "ERROR +\nplain\n")
    write(project, "src/Latin.si", b"caf\xe9 +\n")
    write(project, "src/Good.si", "good +\n")

    code, out, err = listed(capsys, "src")

    assert code == 0
    assert out == ["src/Good.si:1:6  + to -  good"]
    # The functions of a file left out are not counted.
    assert err[:2] == [
        "kleks: src/Broken.si has parse errors; left out",
        "kleks: src/Latin.si is not UTF-8; left out",
    ]
    assert err[2].startswith("kleks: 1 file, 1 mutant, 1 function, 0 with no mutant, left out: 1 with parse errors, 1 not UTF-8, ")


def test_named_test_code_is_counted(project, capsys):
    write(project, "checks/OrdersCheck.si", "check +\n")

    code, out, err = listed(capsys, "checks")

    assert code == 0
    assert out == []
    assert err[:2] == ["kleks: checks is test code; left out", "kleks: no mutant selected"]
    assert err[2].startswith("kleks: 0 files, 0 mutants, 0 functions, 0 with no mutant, left out: 1 test code, ")


def test_named_build_configuration_is_counted(project, capsys):
    write(project, "Setup.si", "setup +\n")

    code, out, err = listed(capsys, "Setup.si")

    assert code == 0
    assert out == []
    assert err[:2] == ["kleks: Setup.si is build configuration; left out", "kleks: no mutant selected"]
    assert err[2].startswith("kleks: 0 files, 0 mutants, 0 functions, 0 with no mutant, left out: 1 build configuration, ")


@pytest.mark.parametrize(
    "args, reason",
    [
        ([], "kleks: name the files or folders to mutate, inside the current directory"),
        (["Missing.si"], "kleks: Missing.si does not exist"),
        (["..", ], "kleks: .. lies outside the current directory; start kleks in a folder that holds it"),
    ],
)
def test_refused_path_exits_1(project, capsys, args, reason):
    code, out, err = listed(capsys, *args)

    assert (code, out, err) == (1, [], [reason])


def test_unknown_option_exits_1(project, capsys):
    assert run(["--lsit", "."]) == 1
    assert capsys.readouterr().err.startswith("Unknown option: --lsit\n\nUsage: kleks")


RUN = ["--build-command", "test -f orders/Orders.si", "--test-command", "grep -q 'a + b' orders/Orders.si", "--timeout", "30"]


def ran(capsys, *args):
    code = run(list(args))
    out, err = capsys.readouterr()
    return code, out.splitlines(), err.splitlines()


@pytest.mark.parametrize(
    "drop, missing",
    [
        ("--build-command", "--build-command"),
        ("--test-command", "--test-command"),
        ("--timeout", "--timeout"),
    ],
)
def test_run_without_a_required_option_exits_1(project, home, capsys, drop, missing):
    write(project, "orders/Orders.si", "total a + b\n")
    at = RUN.index(drop)
    args = RUN[:at] + RUN[at + 2 :]

    code, out, err = ran(capsys, *args, "orders")

    assert (code, out) == (1, [])
    assert err == [f"kleks: a run needs --build-command, --test-command and --timeout; missing: {missing}"]
    assert not home.exists()


def test_list_needs_no_run_option(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\n")

    assert listed(capsys, "orders")[:2] == (0, ["orders/Orders.si:1:9  + to -  total"])
    assert not home.exists()


@pytest.mark.parametrize("timeout", ["0", "-1", "soon"])
def test_timeout_must_be_a_positive_number(project, capsys, timeout):
    code, _, err = ran(capsys, *RUN[:-1], timeout, ".")

    assert code == 1
    assert err[0] == f"--timeout needs a number of seconds above 0, not {timeout}"


def test_run_prints_survivors_and_others_not_killed(project, home, capsys):
    # Each line a function: `+` in `kept` survives, in `broken` breaks the build, in `slow` passes the limit.
    write(project, "orders/Orders.si", "total a + b\nkept c + d\nbroken e + f\nslow g + h\n")
    build = "! grep -q 'e - f' orders/Orders.si"
    test = "if grep -q 'g - h' orders/Orders.si; then sleep 30; fi; grep -q 'a + b' orders/Orders.si"

    code, out, err = ran(capsys, "--build-command", build, "--test-command", test, "--timeout", "2", "orders")

    assert code == 0
    assert out == [
        "survived         orders/Orders.si:2:8  + to -  kept",
        "did not compile  orders/Orders.si:3:10  + to -  broken",
        "timed out        orders/Orders.si:4:8  + to -  slow",
    ]
    assert len(err) == 1
    assert err[0].startswith(
        "kleks: 1 file, 4 mutants, 4 functions, 0 with no mutant, 1 did not compile, 1 killed, 1 timed out, 1 survived, longest "
    )
    assert (project / "orders/Orders.si").read_text() == "total a + b\nkept c + d\nbroken e + f\nslow g + h\n"


def test_run_writes_only_its_copy(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\n")

    code, out, err = ran(capsys, "--build-command", "touch built", "--test-command", "pwd > ran", "--timeout", "30", "orders")

    assert (code, out) == (0, ["survived         orders/Orders.si:1:9  + to -  total"])
    assert sorted(path.name for path in project.rglob("*")) == ["Orders.si", "orders"]
    (copy,) = [path for path in home.rglob("project") if path.is_dir()]
    assert (copy / "built").exists()
    assert (copy / "ran").read_text().strip() == str(copy.resolve())


@pytest.mark.parametrize("failing", ["build", "test"])
def test_failing_baseline_prints_the_project_paths_and_exits_1(project, home, capsys, failing):
    write(project, "orders/Orders.si", "total a + b\n")
    fails = "echo first; echo \"error in $PWD/orders/Orders.si\"; exit 2"
    commands = {"build": "true", "test": "true", failing: fails}

    code, out, err = ran(
        capsys, "--build-command", commands["build"], "--test-command", commands["test"], "--timeout", "30", "orders"
    )

    assert (code, out) == (1, [])
    assert err == [
        f"kleks: the {failing} command failed before any mutant, exit code 2; its last lines:",
        "first",
        f"error in {project}/orders/Orders.si",
    ]


def test_empty_selection_says_so_and_runs_nothing(project, home, capsys):
    write(project, "orders/Orders.si", "total a\n")

    code, out, err = ran(capsys, *RUN, "orders")

    assert (code, out) == (0, [])
    assert err[0] == "kleks: no mutant selected"
    assert err[1].startswith("kleks: 1 file, 0 mutants, 1 function, 1 with no mutant, ")
    assert not home.exists()


def test_run_counts_a_function_with_no_mutant_and_prints_no_line_for_it(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\nlabel x\nkept c + d\n")

    code, out, err = ran(capsys, *RUN, "orders")

    assert (code, out) == (0, ["survived         orders/Orders.si:3:8  + to -  kept"])
    assert err[0].startswith("kleks: 1 file, 2 mutants, 3 functions, 1 with no mutant, 0 did not compile, 1 killed, ")


def test_file_changed_since_it_was_read_is_left_out(project, home, capsys, monkeypatch):
    write(project, "orders/Orders.si", "total a + b\nkept c + d\n")
    import kleks.cli

    real = kleks.cli.update

    def edited_meanwhile(root, copy, output):
        write(project, "orders/Orders.si", "total a + b\nkept c + e\n")
        return real(root, copy, output)

    monkeypatch.setattr(kleks.cli, "update", edited_meanwhile)

    code, out, err = ran(capsys, *RUN, "orders")

    assert (code, out) == (0, [])
    assert err[0] == "kleks: orders/Orders.si changed since it was read; its mutants are left out"
    assert err[1].startswith(
        "kleks: 1 file, 2 mutants, 2 functions, 0 with no mutant, 0 did not compile, 0 killed, 0 timed out, 0 survived, "
    )
    assert err[1].endswith("left out as their file changed, " + err[1].rsplit(", ", 1)[1])
    assert ", 2 mutants left out as their file changed, " in err[1]
    assert "longest" not in err[1]


def test_one_changed_mutant_reads_in_the_singular(project, home, capsys, monkeypatch):
    write(project, "orders/Orders.si", "total a + b\n")
    import kleks.cli

    real = kleks.cli.update

    def edited_meanwhile(root, copy, output):
        write(project, "orders/Orders.si", "total a + b\nedited\n")
        return real(root, copy, output)

    monkeypatch.setattr(kleks.cli, "update", edited_meanwhile)

    err = ran(capsys, *RUN, "orders")[2]
    assert ", 1 mutant left out as its file changed, " in err[1]


def test_unreadable_project_file_is_named(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\n")
    secret = write(project, "secret.txt", "x\n")
    secret.chmod(0)
    try:
        code, out, err = ran(capsys, *RUN, "orders")
    finally:
        secret.chmod(0o644)

    assert code == 0
    assert err[0] == "kleks: secret.txt cannot be read; left out of the copy"


def test_build_output_is_neither_mutated_nor_copied(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\n")
    write(project, "orders/target/Generated.si", "gen c + d\n")
    write(project, "reports/target/index.si", "page e + f\n")

    code, out, err = ran(capsys, *RUN, "--build-output", "target", "--build-output", "reports", "orders")

    assert (code, out) == (0, [])
    assert err[0].startswith("kleks: 1 file, 1 mutant, 1 function, 0 with no mutant, 0 did not compile, 1 killed, ")
    (copy,) = [path for path in home.rglob("project") if path.is_dir()]
    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*")) == ["orders", "orders/Orders.si"]


def test_file_under_another_language_build_output_is_neither_mutated_nor_copied(project, home, capsys):
    # Kotlin calls a `build` folder above `src` build output; the copy leaves it out whatever the file's language.
    write(project, "orders/Orders.si", "total a + b\n")
    write(project, "orders/build/Generated.si", "gen c + d\n")

    code, out, err = ran(capsys, *RUN, "orders")

    assert (code, out) == (0, [])
    assert len(err) == 1
    assert err[0].startswith("kleks: 1 file, 1 mutant, 1 function, 0 with no mutant, 0 did not compile, 1 killed, ")


def test_named_build_output_is_counted(project, capsys):
    write(project, "orders/build/Generated.si", "gen c + d\n")

    code, out, err = listed(capsys, "orders/build")

    assert (code, out) == (0, [])
    assert err[:2] == ["kleks: orders/build lies in build output; left out", "kleks: no mutant selected"]
    assert err[2].startswith("kleks: 0 files, 0 mutants, 0 functions, 0 with no mutant, left out: 1 build output, ")


@pytest.mark.parametrize("name", ["a/target", "..", ""])
def test_build_output_must_be_a_folder_name(project, capsys, name):
    code, _, err = ran(capsys, "--list", "--build-output", name, ".")

    assert code == 1
    assert err[0] == f"--build-output needs a folder name, not a path: {name}"


def test_baseline_failing_only_at_the_end_keeps_the_lines_and_exits_1(project, home, capsys):
    # The mutant of `total` breaks the copy's build output on its way, as a build stopped midway can.
    write(project, "orders/Orders.si", "kept c + d\ntotal a + b\n")
    build = "test ! -f damaged || { echo 'broken cache'; exit 4; }"
    test = "if grep -q 'a - b' orders/Orders.si; then touch damaged; exit 1; fi"

    code, out, err = ran(capsys, "--build-command", build, "--test-command", test, "--timeout", "30", "orders")

    assert code == 1
    assert out == ["survived         orders/Orders.si:1:8  + to -  kept"]
    assert err[:3] == [
        "kleks: the build command failed after the last mutant, exit code 4; its last lines:",
        "broken cache",
        "kleks: a mutant stopped midway may have damaged the copy's build output, so the counts of "
        "killed and did not compile are not to be trusted; the lines printed stand",
    ]
    assert err[3].startswith(
        "kleks: 1 file, 2 mutants, 2 functions, 0 with no mutant, 0 did not compile, 1 killed, 0 timed out, 1 survived, "
    )


def test_closing_baseline_puts_the_original_build_back(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\n")

    code, out, err = ran(capsys, "--build-command", "cp orders/Orders.si built", "--test-command", "true", "--timeout", "30", "orders")

    assert code == 0
    (copy,) = [path for path in home.rglob("project") if path.is_dir()]
    assert (copy / "built").read_text() == "total a + b\n"


@pytest.mark.parametrize(
    "given, missing",
    [
        (["--coverage-command", "true"], "--coverage-report"),
        (["--coverage-report", "report.xml"], "--coverage-command"),
    ],
)
def test_coverage_option_alone_exits_1(project, home, capsys, given, missing):
    write(project, "orders/Orders.si", "total a + b\n")

    code, out, err = ran(capsys, *RUN, *given, "orders")

    assert (code, out) == (1, [])
    assert err == [f"kleks: --coverage-command and --coverage-report go together; missing: {missing}"]
    assert not home.exists()


@pytest.mark.parametrize("report", ["..", "../report.xml", "/elsewhere/report.xml", "."])
def test_coverage_report_outside_the_current_directory_exits_1(project, home, capsys, report):
    write(project, "orders/Orders.si", "total a + b\n")

    code, out, err = ran(capsys, *RUN, "--coverage-command", "true", "--coverage-report", report, "orders")

    assert (code, out) == (1, [])
    assert err == [f"kleks: --coverage-report needs a file or folder inside the current directory, not {report}"]
    assert not home.exists()


def leaves(report: str, text: str) -> str:
    """A shell command that writes `text` at `report`, in the copy."""

    return f"mkdir -p $(dirname {report}) && printf '%s' '{text}' > {report}"


def test_coverage_command_runs_before_the_baseline_on_a_fresh_report_path(project, home, capsys, tmp_path):
    write(project, "orders/Orders.si", "total a + b\n")
    # An old report in the project, which the copy takes: the command must not find it.
    write(project, "out/report.xml", "stale")
    log = tmp_path / "log"
    coverage = f"test ! -e out/report.xml && echo coverage >> {log} && " + leaves("out/report.xml", kover({"orders/Orders.si": {1: 3}}))
    build = f"echo build >> {log}"
    test = f"echo test >> {log}; grep -q 'a + b' orders/Orders.si"

    code, out, err = ran(
        capsys, "--build-command", build, "--test-command", test, "--timeout", "30",
        "--coverage-command", coverage, "--coverage-report", "out/report.xml", "orders",
    )

    assert (code, out) == (0, [])
    assert log.read_text().splitlines() == ["coverage", "build", "test", "build", "test", "build", "test"]
    assert err[0].startswith("kleks: 1 file, 1 mutant, 1 function, 0 with no mutant, 0 did not compile, 1 killed, ")
    assert (project / "out/report.xml").read_text() == "stale"


def test_failing_coverage_command_prints_the_project_paths_and_exits_1(project, home, capsys, tmp_path):
    write(project, "orders/Orders.si", "total a + b\n")
    log = tmp_path / "log"
    fails = "echo first; echo \"error in $PWD/orders/Orders.si\"; exit 3"

    code, out, err = ran(
        capsys, "--build-command", f"echo build >> {log}", "--test-command", "true", "--timeout", "30",
        "--coverage-command", fails, "--coverage-report", "out/report.xml", "orders",
    )

    assert (code, out) == (1, [])
    assert err == [
        "kleks: the coverage command failed, exit code 3; its last lines:",
        "first",
        f"error in {project}/orders/Orders.si",
    ]
    assert not log.exists()


@pytest.mark.parametrize("left", ["", "notes"])
def test_coverage_command_leaving_no_report_exits_1(project, home, capsys, tmp_path, left):
    write(project, "orders/Orders.si", "total a + b\n")
    log = tmp_path / "log"
    command = leaves("out/report.xml", left) if left else "true"

    code, out, err = ran(
        capsys, "--build-command", f"echo build >> {log}", "--test-command", "true", "--timeout", "30",
        "--coverage-command", command, "--coverage-report", "out/report.xml", "orders",
    )

    assert (code, out) == (1, [])
    assert err == ["kleks: the coverage command left no report at out/report.xml"]
    assert not log.exists()


def test_mutant_on_a_line_that_did_not_run_is_neither_built_nor_tested(project, home, capsys, tmp_path):
    # `kept` ran and survives; `idle` did not run.
    write(project, "orders/Orders.si", "total a + b\nkept c + d\nidle e + f\n")
    log = tmp_path / "log"
    report = kover({"orders/Orders.si": {1: 3, 2: 3, 3: 0}})
    build = f"cat orders/Orders.si >> {log}"
    test = "grep -q 'a + b' orders/Orders.si"
    commands = ["--build-command", build, "--test-command", test, "--timeout", "30"]

    code, out, err = ran(
        capsys, *commands, "--coverage-command", leaves("out/report.xml", report), "--coverage-report", "out/report.xml", "orders"
    )

    assert (code, out) == (0, ["survived         orders/Orders.si:2:8  + to -  kept", "not reached      orders/Orders.si:3  1 mutant  idle"])
    assert "idle e - f" not in log.read_text()
    assert err[0].startswith(
        "kleks: 1 file, 3 mutants, 3 functions, 0 with no mutant, 0 did not compile, 1 killed, 0 timed out, 1 survived, 1 not reached, longest "
    )

    log.unlink()
    code, out, err = ran(capsys, *commands, "orders")

    assert out == ["survived         orders/Orders.si:2:8  + to -  kept", "survived         orders/Orders.si:3:8  + to -  idle"]
    assert "idle e - f" in log.read_text()
    assert "not reached" not in err[0]


def test_results_folder_left_from_before_the_command_is_not_read(project, home, capsys, tmp_path):
    # As `dotnet test` does, each coverage run adds a folder of its own beside those of the runs before it.
    write(project, "orders/Orders.si", "total a + b\nkept c + d\n")
    log = tmp_path / "log"
    marker = tmp_path / "second"
    first = leaves("results/one/r.cobertura.xml", cobertura({"orders/Orders.si": {1: 3, 2: 3}}))
    second = leaves("results/two/r.cobertura.xml", cobertura({"orders/Orders.si": {1: 3, 2: 0}}))
    coverage = f"if [ -e {marker} ]; then {second}; else touch {marker} && {first}; fi"
    args = [
        "--build-command", f"cat orders/Orders.si >> {log}", "--test-command", "grep -q 'a + b' orders/Orders.si",
        "--timeout", "30", "--build-output", "results", "--coverage-command", coverage, "--coverage-report", "results", "orders",
    ]

    code, out, err = ran(capsys, *args)

    assert (code, out) == (0, ["survived         orders/Orders.si:2:8  + to -  kept"])
    assert "kept c - d" in log.read_text()

    log.unlink()
    code, out, err = ran(capsys, *args)

    # Line 2 ran only in the folder of the first run, which the copy keeps as build output.
    assert (code, out) == (0, ["not reached      orders/Orders.si:2  1 mutant  kept"])
    assert "kept c - d" not in log.read_text()
    assert ", 0 survived, 1 not reached, longest " in err[0]


def test_report_path_through_a_link_out_of_the_copy_deletes_nothing_and_exits_1(project, home, capsys, tmp_path):
    write(project, "orders/Orders.si", "total a + b\n")
    shared = write(tmp_path, "shared/r.xml", "someone else's report")
    (project / "reports").symlink_to(shared.parent)
    log = tmp_path / "log"

    code, out, err = ran(
        capsys, "--build-command", f"echo build >> {log}", "--test-command", "true", "--timeout", "30",
        "--coverage-command", f"echo coverage >> {log}", "--coverage-report", "reports/r.xml", "orders",
    )

    assert (code, out) == (1, [])
    assert err == ["kleks: --coverage-report reports/r.xml leads out of the copy through a link; nothing was deleted"]
    assert shared.read_text() == "someone else's report"
    assert not log.exists()


def test_derived_data_loses_only_its_profiles(project, home, capsys, tmp_path):
    # As `xcodebuild -derivedDataPath out/DerivedData` does, the coverage run writes a profile beside the build it keeps.
    write(project, "orders/Orders.si", "total a + b\n")
    log = tmp_path / "log"
    derived = "out/DerivedData/Build"
    product = f"{derived}/Products/Debug-iphonesimulator/OrdersTests.xctest/OrdersTests"
    coverage = (
        f"(test -e {derived}/ProfileData/OLD/Coverage.profdata && echo old profile; test -e {product} && echo product) >> {log}"
        f" ; mkdir -p {derived}/ProfileData/OLD $(dirname {product})"
        f" && echo profile > {derived}/ProfileData/OLD/Coverage.profdata && echo binary > {product}"
        f" && echo command >> {log} && false"
    )
    args = [
        "--build-command", "true", "--test-command", "true", "--timeout", "30", "--build-output", "out",
        "--coverage-command", coverage, "--coverage-report", "out/DerivedData", "orders",
    ]

    ran(capsys, *args)
    ran(capsys, *args)

    # The second command found the first one's product, and not its profile.
    assert log.read_text().splitlines() == ["command", "product", "command"]


def test_list_says_it_ignores_the_options_only_a_run_uses(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\n")

    code, out, err = listed(capsys, "--build-command", "true", "--coverage-command", "true", "orders")

    assert (code, out) == (0, ["orders/Orders.si:1:9  + to -  total"])
    assert err[0] == "kleks: --list starts no command; ignored: --build-command, --coverage-command"
    assert err[1].startswith("kleks: 1 file, 1 mutant, ")
    assert not home.exists()


def covered(capsys, report: dict[str, dict[int, int]], *paths: str, log=None, more=()):
    """A run whose coverage command leaves `report`; each build appends the files built to `log`."""

    build = f"cat orders/*.si* >> {log}" if log else "true"
    text = kover(report)
    return ran(
        capsys, "--build-command", build, "--test-command", "grep -q 'a + b' orders/Orders.si", "--timeout", "30",
        "--coverage-command", leaves("out/report.xml", text), "--coverage-report", "out/report.xml", *more, *paths,
    )


def test_mutant_on_an_unlisted_line_runs_when_a_line_of_its_function_ran(project, home, capsys, tmp_path):
    # Line 3 is listed and ran, line 4 of the same function is not listed; `idle` holds no line that ran.
    write(project, "orders/Orders.si", "total a + b\nkept c\n  + d\nidle e\n  + f\n")
    log = tmp_path / "log"

    code, out, err = covered(capsys, {"orders/Orders.si": {1: 3, 2: 3, 4: 0}}, "orders", log=log)

    assert (code, out) == (0, [
        "survived         orders/Orders.si:3:3  + to -  kept",
        "not reached      orders/Orders.si:4  1 mutant  idle",
    ])
    assert "  - d" in log.read_text()
    assert "  - f" not in log.read_text()
    assert ", 1 survived, 1 not reached, longest " in err[0]


def test_function_with_no_mutant_reached_prints_one_line_and_one_partly_reached_none(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\nhalf c + d\n  + e\nidle f + g\n  + h\nlast i + j\n")

    code, out, err = covered(capsys, {"orders/Orders.si": {1: 3, 2: 3, 3: 0, 4: 0, 5: 0, 6: 3}}, "orders")

    assert (code, out) == (0, [
        "survived         orders/Orders.si:2:8  + to -  half",
        "not reached      orders/Orders.si:4  2 mutants  idle",
        "survived         orders/Orders.si:6:8  + to -  last",
    ])
    assert ", 2 survived, 3 not reached, longest " in err[0]


def test_file_in_no_report_is_not_reached_when_another_file_of_its_language_is(project, home, capsys):
    write(project, "orders/Orders.si", "total a + b\n")
    write(project, "orders/Unseen.si", "lone c + d\n")

    code, out, err = covered(capsys, {"orders/Orders.si": {1: 3}}, "orders")

    assert (code, out) == (0, ["not reached      orders/Unseen.si:1  1 mutant  lone"])
    assert ", 1 not reached, 1 file in no report, longest " in err[0]


def test_changed_file_in_no_report_is_not_reached_though_the_only_one_left(project, home, capsys, tmp_path):
    # The report holds the committed file, which the narrowing leaves out; the new file has no test.
    write(project, "orders/Orders.si", "total a + b\n")
    commit_all(project)
    write(project, "orders/New.si", "fresh c + d\n")
    log = tmp_path / "log"

    code, out, err = covered(capsys, {"orders/Orders.si": {1: 3}}, "orders", log=log, more=("--changed-functions",))

    assert (code, out) == (0, ["not reached      orders/New.si:1  1 mutant  fresh"])
    assert not log.exists()
    assert err[0] == "kleks: no mutant was reached by the coverage command; no baseline and no mutant was run"
    assert err[1].startswith("kleks: 1 file, 1 mutant, 1 function, 0 with no mutant, ")
    assert ", 1 not reached, 1 file in no report, " in err[1]


def test_language_the_report_holds_no_file_of_runs_every_mutant_and_says_so(project, home, capsys, tmp_path):
    write(project, "orders/Orders.si", "total a + b\nkept c + d\n")
    log = tmp_path / "log"

    code, out, err = covered(capsys, {"elsewhere/Other.si": {1: 0}}, "orders", log=log)

    assert (code, out) == (0, ["survived         orders/Orders.si:2:8  + to -  kept"])
    assert "kept c - d" in log.read_text()
    assert err[0] == "kleks: the coverage report holds no Standin file under the paths named; their mutants are built and tested"
    assert ", 1 survived, 0 not reached, longest " in err[1]


def test_nothing_reached_ends_before_the_baseline(project, home, capsys, tmp_path):
    write(project, "orders/Orders.si", "total a + b\nidle c + d\n")
    log = tmp_path / "log"

    code, out, err = covered(capsys, {"orders/Orders.si": {1: 0, 2: 0}}, "orders", log=log)

    assert (code, out) == (0, [
        "not reached      orders/Orders.si:1  1 mutant  total",
        "not reached      orders/Orders.si:2  1 mutant  idle",
    ])
    assert not log.exists()
    assert err[0] == "kleks: no mutant was reached by the coverage command; no baseline and no mutant was run"
    assert err[1].startswith(
        "kleks: 1 file, 2 mutants, 2 functions, 0 with no mutant, 0 did not compile, 0 killed, 0 timed out, 0 survived, 2 not reached, "
    )
    # No mutant ran, so there is no longest one.
    assert "longest" not in err[1]


def test_file_more_than_one_report_entry_could_be_runs(project, home, capsys, tmp_path):
    # The report names `orders/Orders.si` by its folder and name, which fits both files; in doubt they run.
    write(project, "a/orders/Orders.si", "first a + b\n")
    write(project, "b/orders/Orders.si", "second c + d\n")
    write(project, "c/Other.si", "other e + f\n")
    log = tmp_path / "log"
    report = kover({"orders/Orders.si": {1: 3}, "c/Other.si": {1: 3}})

    code, out, err = ran(
        capsys, "--build-command", f"cat a/orders/Orders.si b/orders/Orders.si >> {log}", "--test-command", "true",
        "--timeout", "30", "--coverage-command", leaves("out/report.xml", report), "--coverage-report", "out/report.xml",
        "a", "b", "c",
    )

    assert code == 0
    assert "first a - b" in log.read_text()
    assert "second c - d" in log.read_text()
    assert out == [
        "survived         a/orders/Orders.si:1:9  + to -  first",
        "survived         b/orders/Orders.si:1:10  + to -  second",
        "survived         c/Other.si:1:9  + to -  other",
    ]
    assert "in no report" not in err[-1]


def test_cobertura_name_two_source_folders_hold_runs_both_files(project, home, capsys, tmp_path):
    # One report names `Calc.si` under two `<source>` folders that both hold one; in doubt both run.
    write(project, "a/Calc.si", "first a + b\n")
    write(project, "b/Calc.si", "second c + d\n")
    log = tmp_path / "log"
    # `'"$PWD"'` leaves the quotes `leaves` writes the report in, so the folders are the copy's.
    report = cobertura({"Calc.si": {1: 0}}, more={"Calc.si": {1: 3}}, sources=[f"'\"$PWD\"'/{folder}/" for folder in "ab"])

    code, out, err = ran(
        capsys, "--build-command", f"cat a/Calc.si b/Calc.si >> {log}", "--test-command", "true",
        "--timeout", "30", "--coverage-command", leaves("out/report.xml", report), "--coverage-report", "out/report.xml",
        "a", "b",
    )

    assert code == 0
    assert "first a - b" in log.read_text()
    assert "second c - d" in log.read_text()
    assert out == ["survived         a/Calc.si:1:9  + to -  first", "survived         b/Calc.si:1:10  + to -  second"]
    assert "in no report" not in err[-1]


def test_file_whose_only_report_entry_belongs_to_a_longer_path_is_in_no_report(project, home, capsys, tmp_path):
    # `x/b/main.si` names the longer file; `b/main.si` is a file the report lacks.
    write(project, "b/main.si", "short a + b\n")
    write(project, "x/b/main.si", "long c + d\n")
    log = tmp_path / "log"
    report = kover({"x/b/main.si": {1: 3}})

    code, out, err = ran(
        capsys, "--build-command", f"cat b/main.si x/b/main.si >> {log}", "--test-command", "true",
        "--timeout", "30", "--coverage-command", leaves("out/report.xml", report), "--coverage-report", "out/report.xml",
        "b", "x",
    )

    assert code == 0
    assert out == ["not reached      b/main.si:1  1 mutant  short", "survived         x/b/main.si:1:8  + to -  long"]
    assert "short a - b" not in log.read_text()
    assert ", 1 not reached, 1 file in no report, longest " in err[-1]
