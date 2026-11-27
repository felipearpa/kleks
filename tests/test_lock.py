import json
import os
import subprocess
import time

from kleks.cli import run
from kleks.copy import copy_of
from kleks.lock import hold, path_of
from helpers import write
from test_runner import gone

RUN = ["--build-command", "true", "--test-command", "grep -q 'a + b' Orders.si", "--timeout", "30", "Orders.si"]


def ran(capsys):
    code = run(RUN)
    out, err = capsys.readouterr()
    return code, out.splitlines(), err.splitlines()


def recorded(project, group: int, since: float) -> None:
    lock = path_of(copy_of(project))
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"pid": 1, "started": "2026-11-26 09:00:00", "group": group, "since": since}))


def test_second_run_exits_1_naming_the_first(project, home, capsys):
    write(project, "Orders.si", "total a + b\n")

    with hold(copy_of(project)):
        code, out, err = ran(capsys)

    assert (code, out) == (1, [])
    assert len(err) == 1
    assert err[0].startswith(f"kleks: another run holds the copy of this folder (process {os.getpid()}, started ")
    assert err[0].endswith("); wait for it to end")
    assert not copy_of(project).exists()


def test_run_after_another_ended_takes_the_lock_and_clears_its_record(project, home, capsys):
    write(project, "Orders.si", "total a + b\n")

    assert ran(capsys)[0] == 0
    assert ran(capsys)[0] == 0
    assert "group" not in json.loads(path_of(copy_of(project)).read_text())


def test_leftover_group_is_stopped_before_the_run_starts(project, home, capsys):
    write(project, "Orders.si", "total a + b\n")
    # The shell exits at once and leaves its background child in its group, as a cut-off run leaves a build.
    shell = subprocess.Popen(["sh", "-c", "sleep 300 >/dev/null & echo $!"], stdout=subprocess.PIPE, text=True, start_new_session=True)
    child = int(shell.communicate()[0])
    recorded(project, shell.pid, time.time())

    code, out, err = ran(capsys)

    assert code == 0
    assert err[0] == f"kleks: stopped process group {shell.pid}, which a run cut off left running in the copy"
    assert err[1].startswith("kleks: 1 file, 1 mutant, 1 function, 0 with no mutant, 0 did not compile, 1 killed, ")
    assert gone(child)


def test_leftover_group_with_its_first_process_alive_is_stopped(project, home, capsys):
    write(project, "Orders.si", "total a + b\n")
    leftover = subprocess.Popen(["sleep", "300"], start_new_session=True)
    recorded(project, leftover.pid, time.time())

    code, _, err = ran(capsys)

    assert code == 0
    assert err[0] == f"kleks: stopped process group {leftover.pid}, which a run cut off left running in the copy"
    assert leftover.wait(timeout=5) == -9


def test_group_number_taken_by_a_later_process_is_left_alone(project, home, capsys):
    write(project, "Orders.si", "total a + b\n")
    later = subprocess.Popen(["sleep", "300"], start_new_session=True)
    recorded(project, later.pid, time.time() - 3600)
    try:
        code, _, err = ran(capsys)

        assert code == 0
        assert len(err) == 1
        assert later.poll() is None
    finally:
        later.kill()
        later.wait()
