# Adapted from mutator's src/mutator/workers.py (0BSD): _execute.
"""One mutant: write it into the copy, build, test, and put the original back."""

from __future__ import annotations

import stat
import time
from dataclasses import dataclass
from pathlib import Path

from kleks import runner
from kleks.model import Mutant

SURVIVED = "survived"
TIMED_OUT = "timed out"
DID_NOT_COMPILE = "did not compile"
KILLED = "killed"
# Not built nor tested: the coverage command did not run its line.
NOT_REACHED = "not reached"


@dataclass(frozen=True)
class Outcome:
    status: str
    seconds: float


def attempt(
    mutant: Mutant,
    copy: Path,
    build: str,
    test: str,
    timeout: float,
    run: runner.Run = runner.run,
) -> Outcome | None:
    """None when the copy's file is no longer the bytes parsed, or is gone: the project changed since.

    The whole file is compared, not the site's range, where an operator can
    sit at the same offset by chance. `timeout` covers both commands.
    """

    file = copy / mutant.path
    try:
        if file.read_bytes() != mutant.source:
            return None
    except FileNotFoundError:
        return None
    site = mutant.site
    source = mutant.source
    started = time.monotonic()
    deadline = started + timeout
    mode = stat.S_IMODE(file.stat().st_mode)
    # A signal while a write is half done would leave the file neither the mutant nor the original.
    runner.defer()
    try:
        # A read-only source is still written; its mode is put back with the original bytes.
        file.chmod(mode | stat.S_IWUSR)
        file.write_bytes(source[: site.start] + site.replacement.encode("utf-8") + source[site.end :])
        runner.resume()
        status = _status(run(build, copy, deadline), DID_NOT_COMPILE)
        if status is None:
            status = _status(run(test, copy, deadline), KILLED) or SURVIVED
    finally:
        runner.defer()
        try:
            file.write_bytes(source)
            file.chmod(mode)
        finally:
            runner.resume()
    return Outcome(status, time.monotonic() - started)


def _status(result: runner.Result, failed: str) -> str | None:
    if result.timed_out:
        return TIMED_OUT
    if result.code != 0:
        return failed
    return None
