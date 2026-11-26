# Adapted from mutator's src/mutator/runner.py (0BSD): CommandRunner.run.
"""Run a command through a shell in its own process group, stopped at a deadline."""

from __future__ import annotations

import os
import selectors
import signal
import subprocess
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# How long the output is still read once the command has ended. A process the
# command left behind, such as a build daemon, can hold it open for good.
GRACE = 1.0

SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


class Stopped(Exception):
    def __init__(self, number: int) -> None:
        super().__init__(number)
        self.number = number


# The signals that arrived while held, or None when Stopped is raised at once.
_held: list[int] | None = None


def defer() -> None:
    """Keep Stopped back until `resume`, while a step that must not be cut short runs.

    A signal is stored rather than blocked: a blocked mask is inherited by the commands started.
    """

    global _held
    if _held is None:
        _held = []


def resume() -> None:
    global _held
    held, _held = _held, None
    if held:
        raise Stopped(held[0])


@contextmanager
def stopping():
    """Turn an interrupt or a termination signal into Stopped, so the running command is killed on the way out."""

    def stop(number, frame):
        # A second signal must not cut short the stopping of the first.
        for each in SIGNALS:
            signal.signal(each, signal.SIG_IGN)
        if _held is None:
            raise Stopped(number)
        _held.append(number)

    previous = {number: signal.signal(number, stop) for number in SIGNALS}
    try:
        yield
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


@dataclass(frozen=True)
class Result:
    code: int
    timed_out: bool
    seconds: float
    output: str


class Run(Protocol):
    """`run` as the caller sees it, with `record` already bound or left to its default."""

    def __call__(self, command: str, cwd: Path, deadline: float | None = None) -> Result: ...


def run(
    command: str,
    cwd: Path,
    deadline: float | None = None,
    record: Callable[[int | None], None] = lambda group: None,
) -> Result:
    """Run `command` in `cwd`, standard output and error together.

    `deadline` is a `time.monotonic()` value. When it passes, the command's
    whole process group is killed, and so it is when an exception such as
    Stopped ends the wait. A command that ends on its own keeps what it left
    running: a build tool's compiler server can be shared with other builds.
    `record` is told the group's number before Stopped can be raised, and None
    once the command has ended. The output is decoded with replacement, as a
    build tool can print bytes that are not valid text.
    """

    started = time.monotonic()
    defer()
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            shell=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    except BaseException:
        resume()
        raise
    ended = False
    try:
        record(process.pid)
        resume()
        result = _wait(process, started, deadline)
        ended = True
        return result
    finally:
        defer()
        try:
            if not ended:
                _kill(process.pid)
            process.stdout.close()
            process.wait()
            record(None)
        finally:
            resume()


def _wait(process: subprocess.Popen, started: float, deadline: float | None) -> Result:
    chunks: list[bytes] = []
    timed_out = False
    ended: float | None = None
    closed = False
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while not (closed and ended is not None):
            now = time.monotonic()
            if ended is None and process.poll() is not None:
                ended = now
            if ended is None and deadline is not None and now >= deadline:
                _kill(process.pid)
                process.wait()
                timed_out = True
                ended = time.monotonic()
                now = ended
            if ended is not None and now - ended >= GRACE:
                break
            limit = ended + GRACE if ended is not None else deadline
            wait = 0.1 if limit is None else max(0.0, min(0.1, limit - now))
            if closed:
                # The command closed its output but runs on: keep waiting against the deadline.
                time.sleep(wait)
            elif selector.select(wait):
                data = os.read(process.stdout.fileno(), 65536)
                if data:
                    chunks.append(data)
                else:
                    closed = True
                    selector.unregister(process.stdout)
    process.wait()
    return Result(
        code=process.returncode,
        timed_out=timed_out,
        seconds=time.monotonic() - started,
        output=b"".join(chunks).decode("utf-8", errors="replace"),
    )


def _kill(group: int) -> None:
    try:
        os.killpg(group, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        # Gone, or only zombies left, which macOS answers with EPERM.
        pass
