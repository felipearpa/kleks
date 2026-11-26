import os
import signal
import subprocess
import sys
import time

import pytest

from conftest import STAND_IN_SPEC
from helpers import write
from kleks import runner
from kleks.runner import run


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def gone(pid: int, within: float = 5.0) -> bool:
    end = time.monotonic() + within
    while time.monotonic() < end:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


def test_passing_command(tmp_path):
    result = run("echo out; echo err >&2; pwd", tmp_path)

    assert (result.code, result.timed_out) == (0, False)
    assert result.output.splitlines() == ["out", "err", str(tmp_path.resolve())]


def test_failing_command(tmp_path):
    result = run("exit 3", tmp_path)

    assert (result.code, result.timed_out) == (3, False)


def test_command_is_stopped_at_its_deadline_with_its_children(tmp_path):
    started = time.monotonic()

    result = run("sleep 30 & echo $! > child; echo started; wait", tmp_path, deadline=started + 1)

    assert result.timed_out
    assert result.code != 0
    assert 1 <= result.seconds < 5
    assert "started" in result.output
    assert gone(int((tmp_path / "child").read_text()))


def test_deadline_already_passed_stops_the_command(tmp_path):
    result = run("sleep 30", tmp_path, deadline=time.monotonic() - 1)

    assert result.timed_out
    assert result.seconds < 5


def test_output_that_is_not_valid_text_is_kept(tmp_path):
    result = run(r"printf 'caf\351 ok\n'", tmp_path)

    assert result.code == 0
    assert result.output == "caf� ok\n"


def test_child_holding_the_output_open_does_not_hold_the_run_and_keeps_running(tmp_path):
    # Such as a compiler server a build leaves for the next one.
    result = run("sleep 30 & echo $! > child; echo done", tmp_path)

    child = int((tmp_path / "child").read_text())
    try:
        assert result.code == 0
        assert result.seconds < 5
        assert result.output == "done\n"
        assert alive(child)
    finally:
        os.kill(child, signal.SIGKILL)


def test_signal_while_the_command_starts_still_records_and_stops_it(tmp_path, monkeypatch):
    real = subprocess.Popen

    def signalled(*args, **kwargs):
        process = real(*args, **kwargs)
        # Lands after the fork, before run has the group: the handler runs before this returns.
        os.kill(os.getpid(), signal.SIGTERM)
        return process

    monkeypatch.setattr(runner.subprocess, "Popen", signalled)
    seen = []

    with pytest.raises(runner.Stopped) as stop, runner.stopping():
        run("sleep 30 & echo $! > child; wait", tmp_path, record=seen.append)

    assert stop.value.number == signal.SIGTERM
    group, cleared = seen
    assert cleared is None
    with pytest.raises((ProcessLookupError, PermissionError)):
        # Gone, or only zombies, which macOS answers with EPERM.
        os.killpg(group, 0)


def test_group_is_recorded_while_the_command_runs(tmp_path):
    seen = []

    result = run("echo $$", tmp_path, record=seen.append)

    assert seen == [int(result.output), None]


def test_command_closing_its_output_is_still_stopped_at_its_deadline(tmp_path):
    started = time.monotonic()

    result = run("sleep 30 >/dev/null 2>&1 & echo $! > child; exec >/dev/null 2>&1; sleep 30", tmp_path, deadline=started + 1)

    assert result.timed_out
    assert result.seconds < 5
    assert gone(int((tmp_path / "child").read_text()))


# kleks in a process of its own, with the stand-in language beside the real ones.
KLEKS = """\
import sys
import kleks.languages
kleks.languages.__path__.append(sys.argv[1])
from kleks.cli import main
main(sys.argv[2:])
"""


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_signal_stops_kleks_and_the_command_with_its_children(tmp_path, number):
    write(tmp_path / "extra", "standin.py", STAND_IN_SPEC)
    project = tmp_path / "project"
    write(project, "Orders.si", "total a + b\n")
    marks = tmp_path / "marks"
    marks.mkdir()
    test = f"if grep -q 'a - b' Orders.si; then sleep 300 & echo $! > {marks}/child; echo $$ > {marks}/shell; wait; fi"
    env = {**os.environ, "HOME": str(tmp_path / "home"), "XDG_CACHE_HOME": str(tmp_path / "home")}
    kleks = subprocess.Popen(
        [sys.executable, "-c", KLEKS, str(tmp_path / "extra"), "--build-command", "true", "--test-command", test, "--timeout", "120", "Orders.si"],
        cwd=project,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    end = time.monotonic() + 30
    while not (marks / "shell").exists() and time.monotonic() < end:
        time.sleep(0.05)
    child, shell = int((marks / "child").read_text()), int((marks / "shell").read_text())

    kleks.send_signal(number)
    out, err = kleks.communicate(timeout=10)

    assert kleks.returncode == 128 + number
    assert out == ""
    assert err.splitlines()[-1] == f"kleks: stopped by {signal.Signals(number).name}, and so is the command it was running"
    assert gone(child) and gone(shell)
    (copy,) = (tmp_path / "home").rglob("Orders.si")
    assert copy.read_text() == "total a + b\n"
