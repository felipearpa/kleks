"""The lock a run holds on its copy, in a file beside the copy.

The system releases it when the process ends, however it ends. The file also
records the process group of the command running in the copy, so a run that
follows one cut off outright can stop what it left running.
"""

from __future__ import annotations

import fcntl
import json
import os
import signal
import subprocess
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


class Held(Exception):
    """Another run holds the copy."""


def path_of(copy: Path) -> Path:
    # Beside the copy, so bringing it up to date and forgetting it leave the lock alone.
    return copy.with_name(copy.name + ".lock")


class Lock:
    def __init__(self, fd: int) -> None:
        self._fd = fd
        self._holder = {"pid": os.getpid(), "started": datetime.now().isoformat(sep=" ", timespec="seconds")}

    def record(self, group: int | None) -> None:
        """The process group of the command now running in the copy, or None when none runs."""

        entry = dict(self._holder)
        if group is not None:
            entry |= {"group": group, "since": time.time()}
        data = json.dumps(entry).encode("utf-8")
        os.ftruncate(self._fd, 0)
        os.pwrite(self._fd, data, 0)


@contextmanager
def hold(copy: Path, stopped=lambda group: None):
    """Hold the lock on `copy`, or raise Held naming the run that holds it.

    A process group recorded by a run that ended without clearing it is
    stopped first, and `stopped` is told its number.
    """

    lock = path_of(copy)
    lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Held(_holder(lock)) from None
        left = _read(fd)
        if "group" in left and _stop(left["group"], left["since"]):
            stopped(left["group"])
        held = Lock(fd)
        held.record(None)
        yield held
    finally:
        os.close(fd)


def _read(fd: int) -> dict:
    try:
        return json.loads(os.pread(fd, 4096, 0) or b"{}")
    except ValueError:
        return {}


def _holder(lock: Path) -> str:
    try:
        entry = json.loads(lock.read_bytes())
        return f"process {entry['pid']}, started {entry['started']}"
    except (OSError, ValueError, KeyError):
        # Read while the holder rewrote it.
        return "a process that is starting"


def _stop(group: int, since: float, within: float = 5.0) -> bool:
    if not _alive(group) or not _ours(group, since):
        return False
    try:
        os.killpg(group, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        return False
    end = time.monotonic() + within
    while _alive(group) and time.monotonic() < end:
        time.sleep(0.05)
    return True


def _alive(group: int) -> bool:
    try:
        os.killpg(group, 0)
    except (ProcessLookupError, PermissionError):
        # macOS answers a group of zombies with EPERM.
        return False
    return True


def _ours(group: int, since: float) -> bool:
    """Whether `group` is the one recorded at `since`, not a later one given the same number.

    A group's number is its first process's: while the group lives, no new
    process takes it. With that process gone, the group is the recorded one; a
    process holding the number now and started after `since` is another.
    """

    found = subprocess.run(
        ["ps", "-o", "lstart=", "-p", str(group)],
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C"},
    ).stdout.strip()
    if not found:
        return True
    return time.mktime(time.strptime(found, "%a %b %d %H:%M:%S %Y")) <= since
