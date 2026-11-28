import time

import pytest

from kleks.mutant import DID_NOT_COMPILE, KILLED, SURVIVED, TIMED_OUT, attempt
from kleks.runner import Result
from kleks.scan import scan
from helpers import write

SOURCE = b"total a + b\n"


@pytest.fixture
def mutant(stand_in, tmp_path):
    root = tmp_path / "project"
    path = write(root, "src/Orders.si", SOURCE)
    (found,), _, _ = scan([path], root)
    return found


@pytest.fixture
def copy(tmp_path):
    copy = tmp_path / "copy"
    write(copy, "src/Orders.si", SOURCE)
    return copy


class Commands:
    """Stands in for `runner.run`: each command gives the result it is mapped to, and is recorded with the file it saw."""

    def __init__(self, copy, results):
        self.copy = copy
        self.results = results
        self.seen = []

    def __call__(self, command, cwd, deadline=None):
        self.seen.append((command, cwd, deadline, (self.copy / "src/Orders.si").read_bytes()))
        code, timed_out = self.results[command]
        return Result(code=code, timed_out=timed_out, seconds=0.5, output="")


def tried(mutant, copy, results):
    commands = Commands(copy, results)
    outcome = attempt(mutant, copy, "build", "test", 60, run=commands)
    return outcome, commands.seen


def test_failing_build_did_not_compile_and_starts_no_test(mutant, copy):
    outcome, seen = tried(mutant, copy, {"build": (1, False)})

    assert outcome.status == DID_NOT_COMPILE
    assert [command for command, *_ in seen] == ["build"]
    assert (copy / "src/Orders.si").read_bytes() == SOURCE


def test_failing_test_killed_it(mutant, copy):
    outcome, seen = tried(mutant, copy, {"build": (0, False), "test": (1, False)})

    assert outcome.status == KILLED
    assert [command for command, *_ in seen] == ["build", "test"]
    assert (copy / "src/Orders.si").read_bytes() == SOURCE


def test_passing_test_let_it_survive(mutant, copy):
    outcome, seen = tried(mutant, copy, {"build": (0, False), "test": (0, False)})

    assert outcome.status == SURVIVED
    assert outcome.seconds >= 0
    assert (copy / "src/Orders.si").read_bytes() == SOURCE


@pytest.mark.parametrize(
    "results, commands",
    [
        ({"build": (-9, True)}, ["build"]),
        ({"build": (0, False), "test": (-9, True)}, ["build", "test"]),
    ],
)
def test_command_past_the_limit_timed_out(mutant, copy, results, commands):
    outcome, seen = tried(mutant, copy, results)

    assert outcome.status == TIMED_OUT
    assert [command for command, *_ in seen] == commands
    assert (copy / "src/Orders.si").read_bytes() == SOURCE


def test_commands_run_in_the_copy_on_the_mutant_with_one_deadline(mutant, copy):
    before = time.monotonic()
    _, seen = tried(mutant, copy, {"build": (0, False), "test": (0, False)})

    assert [file for *_, file in seen] == [b"total a - b\n"] * 2
    assert {cwd for _, cwd, _, _ in seen} == {copy}
    (deadline,) = {deadline for _, _, deadline, _ in seen}
    assert before + 60 <= deadline <= time.monotonic() + 60


def test_file_changed_since_it_was_parsed_is_not_mutated(mutant, copy):
    # The same operator at the same offset: only the whole file tells them apart.
    write(copy, "src/Orders.si", b"total a + c\n")

    outcome, seen = tried(mutant, copy, {})

    assert outcome is None
    assert seen == []
    assert (copy / "src/Orders.si").read_bytes() == b"total a + c\n"


def test_file_missing_from_the_copy_is_not_mutated(mutant, copy):
    (copy / "src/Orders.si").unlink()

    outcome, seen = tried(mutant, copy, {})

    assert outcome is None
    assert seen == []
    assert not (copy / "src/Orders.si").exists()


def test_real_commands(mutant, copy):
    outcome = attempt(mutant, copy, "test -f src/Orders.si", "grep -q 'a + b' src/Orders.si", 30)

    assert outcome.status == KILLED
    assert (copy / "src/Orders.si").read_bytes() == SOURCE


def test_read_only_copy_file_is_mutated_and_keeps_its_mode(mutant, copy):
    (copy / "src/Orders.si").chmod(0o444)

    outcome, seen = tried(mutant, copy, {"build": (0, False), "test": (1, False)})

    assert outcome.status == KILLED
    assert [file for *_, file in seen] == [b"total a - b\n"] * 2
    assert (copy / "src/Orders.si").read_bytes() == SOURCE
    assert (copy / "src/Orders.si").stat().st_mode & 0o777 == 0o444


def test_site_spanning_lines_is_replaced_whole(stand_in, tmp_path):
    source = b"total [alpha beta gamma\n delta epsilon zeta\n eta theta] + 1\n"
    (found, _), _, _ = scan([write(tmp_path / "project", "src/Orders.si", source)], tmp_path / "project")
    copy = tmp_path / "copy"
    write(copy, "src/Orders.si", source)

    _, seen = tried(found, copy, {"build": (0, False), "test": (0, False)})

    assert [file for *_, file in seen] == [b"total [] + 1\n"] * 2
    assert (copy / "src/Orders.si").read_bytes() == source
