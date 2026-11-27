# Adapted from dreck's src/dreck/cli.py, adapted from doppel's src/doppel/cli.py, adapted from dryer, https://github.com/unclebob/dryer/blob/66ff6d21a42c04afcad89c78a80066176d1294b0/src/dryer/cli.py (0BSD).
"""Command line: `kleks [options] path ...`."""

from __future__ import annotations

import os
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from kleks import runner
from kleks.changed import ChangedLines, GitStatusError, changed_files, changed_lines
from kleks.copy import OutsideCopy, clear, copy_of, forget, update
from kleks.coverage import ReportError, Reports, load
from kleks.discover import (
    BUILD_OUTPUT,
    CONFIGURATION,
    OUTSIDE,
    TEST_CODE,
    TOOL,
    PathError,
    changed_out,
    named,
    output,
    select,
    spec_of,
    specs,
)
from kleks.lock import Held, Lock, hold
from kleks.model import Function, Mutant
from kleks.mutant import DID_NOT_COMPILE, KILLED, NOT_REACHED, SURVIVED, TIMED_OUT, attempt
from kleks.paths import display_path
from kleks.report import line, no_mutant, not_reached
from kleks.scan import NOT_UTF8, PARSE_ERRORS, UNREADABLE, scan
from kleks.treesitter import ParserUnavailable

HELP = """\
Usage: kleks --build-command <command> --test-command <command>
             --timeout <seconds>
             [--coverage-command <command> --coverage-report <path>] path ...
       kleks --list path ...
       kleks --forget

Make one small change at a time (a mutant) to the functions under the paths
given, and report the mutants the tests did not catch. Each mutant is
written into a copy of the current directory kept under the user's cache
folder, then built and tested there; the project is never written. One line
per mutant that was not killed, as each ends:

  survived         app/orders/Orders.src:12:9  >= to >  total

With --list, print every mutant that would be made and run nothing. With
--forget, delete the copy of the current directory.

Languages: {languages}.

Options:
  -h, --help                  Print this help and exit.
  --list                      Print every mutant and every function with
                              none, then the count on standard error, and
                              start no command.
  --build-command <command>   Compiles the code and its tests and runs none.
                              Run through a shell in the copy, before the
                              tests, for the baseline and every mutant.
  --test-command <command>    Runs the tests, every time it is called. Run
                              through a shell in the copy.
  --timeout <seconds>         The longest one mutant's build and tests may
                              take together.
  --forget                    Delete the copy of the current directory, to
                              free its disk or start again from nothing.
                              Refused while a run holds it. Takes no path.
  --coverage-command <command>
                              Runs the tests the test command runs, with
                              coverage on, and writes a report. Run
                              through a shell in the copy, before the
                              baseline. A mutant on a line it did not
                              run, or in a file the report lacks while it
                              holds another of the language, is neither
                              built nor tested: it is not reached, and a
                              function with no mutant reached prints one
                              line. Needs --coverage-report.
  --coverage-report <path>    Where the coverage command leaves its report,
                              a file or folder inside the current
                              directory. Deleted in the copy before the
                              command runs. Repeat for each path; needs
                              --coverage-command.
  --build-output <name>       A further folder name that holds only build
                              output, such as `target`: no mutant is made
                              under it and the copy leaves it out. Once per
                              name.
  --changed                   Mutate only the files git reports as added,
                              modified or untracked, among those the paths
                              select. A changed test file or build
                              configuration the walk leaves out is named.
  --changed-functions         Mutate only the functions holding a line
                              changed since the last commit (git diff
                              HEAD, staged or not), and every function of
                              an untracked file, among the files the paths
                              select. Nothing once the change is committed.

Arguments:
  path        File or folder to mutate, inside the current directory. At
              least one is needed. With --changed or --changed-functions,
              git is asked in each named folder, or a named file's folder.

Exit codes:
  0  the run finished, whether or not mutants survived
  1  a bad or missing option, no path, a path that does not exist or lies
     outside the current directory, a language's parser that cannot be
     loaded (its first download needs the network), a build or test
     command that fails before any mutant or after the last one, a copy
     another run holds, --coverage-command without --coverage-report or
     the reverse, a coverage report path outside the current directory, a
     coverage command that fails or leaves no report kleks can read at a
     report path, a report path a link leads out of the copy, or git
     failing for --changed or --changed-functions (outside a git
     repository, for one)
  128 + the signal number: stopped by an interrupt or a termination signal,
     after stopping the command it was running
"""


def help_text() -> str:
    languages = ", ".join(f"{spec.name} ({' '.join(sorted(spec.extensions))})" for spec in specs())
    return HELP.format(languages=languages)


@dataclass
class Options:
    paths: list[str] = field(default_factory=list)
    help: bool = False
    list: bool = False
    forget: bool = False
    changed: bool = False
    changed_functions: bool = False
    build: str | None = None
    test: str | None = None
    timeout: float | None = None
    outputs: frozenset[str] = frozenset()
    coverage: str | None = None
    reports: tuple[str, ...] = ()


def parse(args: list[str]) -> Options:
    if any(arg in {"-h", "--help"} for arg in args):
        return Options(help=True)
    options = Options()
    rest = iter(args)
    for arg in rest:
        if arg == "--list":
            options.list = True
        elif arg == "--forget":
            options.forget = True
        elif arg == "--changed":
            options.changed = True
        elif arg == "--changed-functions":
            options.changed_functions = True
        elif arg == "--build-command":
            options.build = _value(rest, arg, "a command")
        elif arg == "--test-command":
            options.test = _value(rest, arg, "a command")
        elif arg == "--timeout":
            options.timeout = _seconds(_value(rest, arg, "a number of seconds"))
        elif arg == "--coverage-command":
            options.coverage = _value(rest, arg, "a command")
        elif arg == "--coverage-report":
            options.reports += (_value(rest, arg, "a path"),)
        elif arg == "--build-output":
            options.outputs |= {_name(_value(rest, arg, "a folder name"))}
        elif arg.startswith("-"):
            raise ValueError(f"Unknown option: {arg}")
        else:
            options.paths.append(arg)
    return options


def _value(rest, option: str, what: str) -> str:
    value = next(rest, None)
    if value is None:
        raise ValueError(f"{option} needs {what}")
    return value


def _seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        seconds = 0
    if not seconds > 0:
        raise ValueError(f"--timeout needs a number of seconds above 0, not {value}")
    return seconds


def _name(value: str) -> str:
    if not value or "/" in value or value in {".", ".."}:
        raise ValueError(f"--build-output needs a folder name, not a path: {value}")
    return value


_REQUIRED = {"build": "--build-command", "test": "--test-command", "timeout": "--timeout"}
_RUN_ONLY = {**_REQUIRED, "coverage": "--coverage-command", "reports": "--coverage-report"}


def run(argv: list[str] | None = None) -> int:
    started = time.perf_counter()
    try:
        options = parse(list(sys.argv[1:] if argv is None else argv))
    except ValueError as exc:
        print(f"{exc}\n\n{help_text()}", file=sys.stderr, end="")
        return 1
    if options.help:
        print(help_text(), end="")
        return 0
    if options.forget:
        return _forget(options)
    root = Path.cwd()
    if options.list:
        ignored = [option for name, option in _RUN_ONLY.items() if getattr(options, name) not in (None, ())]
        if ignored:
            print(f"kleks: --list starts no command; ignored: {', '.join(ignored)}", file=sys.stderr)
    else:
        missing = [option for name, option in _REQUIRED.items() if getattr(options, name) is None]
        if missing:
            print(
                f"kleks: a run needs --build-command, --test-command and --timeout; missing: {', '.join(missing)}",
                file=sys.stderr,
            )
            return 1
        refused = _coverage_refused(root, options)
        if refused:
            print(f"kleks: {refused}", file=sys.stderr)
            return 1
        options.reports = tuple(_inside(root, raw) for raw in options.reports)
    try:
        paths = named(root, options.paths)
    except PathError as exc:
        print(f"kleks: {exc}", file=sys.stderr)
        return 1
    files, named_out = select(root, paths, options.outputs)
    # Every file under the paths, before a change narrows them: the reports are matched against them all.
    sources = [display_path(path, root) for path in files]
    changes = None
    if options.changed or options.changed_functions:
        try:
            changes = _changes(paths, options)
        except GitStatusError as exc:
            option = "--changed-functions" if options.changed_functions else "--changed"
            print(f"kleks: {option} needs git: {exc}", file=sys.stderr)
            return 1
        named_out += changed_out(root, paths, set(changes), files, named_out, options.outputs)
        files = [path for path in files if path in changes]
    for path, reason in named_out:
        print(f"kleks: {path} {reason}; left out", file=sys.stderr)
    try:
        mutants, functions, read_out = scan(files, root)
    except ParserUnavailable as exc:
        print(f"kleks: {exc}", file=sys.stderr)
        return 1
    if changes is not None:
        holds = _holds_change(root, changes)
        mutants = [mutant for mutant in mutants if holds(mutant.path, mutant.site.function)]
        functions = [(path, function) for path, function in functions if holds(path, function)]
    for path, reason in read_out:
        print(f"kleks: {path} {reason}; left out", file=sys.stderr)
    code = 0
    # With --changed-functions, a file whose changed lines hold no mutant is not counted.
    read = len({mutant.path for mutant in mutants}) if options.changed_functions else len(files) - len(read_out)
    mutated = {(mutant.path, mutant.site.function) for mutant in mutants}
    silent = [(path, function) for path, function in functions if (path, function) not in mutated]
    count = [
        _plural(read, "file"),
        _plural(len(mutants), "mutant"),
        _plural(len(functions), "function"),
        f"{len(silent)} with no mutant",
    ]
    left_out = named_out + read_out
    after: list[str] = []
    if options.list:
        order = {display_path(path, root): index for index, path in enumerate(files)}
        for text in _listing(mutants, silent, order):
            print(text, flush=True)
    if not mutants:
        print("kleks: no mutant selected", file=sys.stderr)
    elif not options.list:
        try:
            with runner.stopping():
                ran = _locked(root, mutants, sources, options)
        except runner.Stopped as stop:
            return _stopped_by(stop, "and so is the command it was running")
        if ran is None:
            return 1
        tally, changed, trusted = ran
        count += tally
        if changed:
            their = "its" if changed == 1 else "their"
            after.append(f"{_plural(changed, 'mutant')} left out as {their} file changed")
        code = 0 if trusted else 1
    print(_summary(count, left_out, after, started), file=sys.stderr)
    return code


def _coverage_refused(root: Path, options: Options) -> str | None:
    """Why the coverage options cannot be taken, or None."""

    if (options.coverage is None) != (not options.reports):
        missing = "--coverage-report" if options.coverage is not None else "--coverage-command"
        return f"--coverage-command and --coverage-report go together; missing: {missing}"
    for raw in options.reports:
        if _inside(root, raw) is None:
            return f"--coverage-report needs a file or folder inside the current directory, not {raw}"
    return None


def _inside(root: Path, raw: str) -> str | None:
    """A report path relative to `root`, or None when it is not strictly inside it.

    Judged by its text here; a link on the way, which can lead out of the copy, is judged in the copy by `clear`.
    """

    given = Path(os.path.normpath(root / raw))
    inside = next((given.relative_to(each) for each in (root, root.resolve()) if given.is_relative_to(each)), None)
    return None if inside is None or inside == Path(".") else inside.as_posix()


def _changes(paths: list[Path], options: Options) -> ChangedLines:
    """What git reports as changed in each repository holding a named path; every line of a file for `--changed`.

    Git is asked in each named folder, or a named file's folder; folders of one repository give the same answer.
    """

    changes: ChangedLines = {}
    for folder in {path if path.is_dir() else path.parent for path in paths}:
        found = changed_lines(folder) if options.changed_functions else dict.fromkeys(changed_files(folder))
        for path, lines in found.items():
            changes.setdefault(path, lines)
    return changes


def _holds_change(root: Path, changes: ChangedLines) -> Callable[[str, Function], bool]:
    """Whether a function, by its file's displayed path, holds a changed line; every line of a file git gives as None."""

    by_file = {display_path(path, root): lines for path, lines in changes.items()}

    def holds(path: str, function: Function) -> bool:
        lines = by_file.get(path, set())
        return lines is None or any(function.start_line <= number <= function.end_line for number in lines)

    return holds


def _listing(mutants: list[Mutant], silent: list[tuple[str, Function]], order: dict[str, int]) -> list[str]:
    """A line per mutant and per function with none, each function's line where its mutants would be."""

    entries = [((order[mutant.path], mutant.line, mutant.column), line(mutant)) for mutant in mutants]
    entries += [((order[path], function.start_line, 0), no_mutant(path, function)) for path, function in silent]
    return [text for _, text in sorted(entries, key=lambda entry: entry[0])]


def _forget(options: Options) -> int:
    if options != Options(forget=True):
        print("kleks: --forget takes no path and no other option; it deletes the copy of the current directory", file=sys.stderr)
        return 1
    copy = copy_of(Path.cwd())
    try:
        with runner.stopping():
            found = forget(copy, _stopped)
    except runner.Stopped as stop:
        return _stopped_by(stop, "and the copy may be left partly deleted; the next run copies what is missing")
    except Held as held:
        _refused(held)
        return 1
    print(f"kleks: deleted the copy {copy}" if found else "kleks: this folder has no copy", file=sys.stderr)
    return 0


def _stopped_by(stop: runner.Stopped, then: str) -> int:
    print(f"kleks: stopped by {signal.Signals(stop.number).name}, {then}", file=sys.stderr)
    return 128 + stop.number


def _locked(root: Path, mutants: list[Mutant], sources: list[str], options: Options) -> tuple[list[str], int, bool] | None:
    copy = copy_of(root)
    try:
        with hold(copy, _stopped) as lock:
            return _mutate(root, copy, lock, mutants, sources, options)
    except Held as held:
        _refused(held)
        return None


def _refused(held: Held) -> None:
    print(f"kleks: another run holds the copy of this folder ({held}); wait for it to end", file=sys.stderr)


def _stopped(group: int) -> None:
    print(f"kleks: stopped process group {group}, which a run cut off left running in the copy", file=sys.stderr)


def _mutate(
    root: Path, copy: Path, lock: Lock, mutants: list[Mutant], sources: list[str], options: Options
) -> tuple[list[str], int, bool] | None:
    """Run each mutant in the copy, printing those not killed.

    The summary's counts, the number of mutants whose file changed and whether
    the closing baseline passed; None when the coverage command or the opening
    baseline fails. With no mutant reached, no baseline runs.
    """

    run = partial(runner.run, record=lock.record)
    for path in update(root, copy, lambda relative: output(relative, options.outputs)):
        print(f"kleks: {path} cannot be read; left out of the copy", file=sys.stderr)
    statuses = {DID_NOT_COMPILE: 0, KILLED: 0, TIMED_OUT: 0, SURVIVED: 0}
    reached = set(mutants)
    unreported: set[str] = set()
    if options.coverage is not None:
        reports = _coverage(run, root, copy, sources, options)
        if reports is None:
            return None
        reached, unreported, unknown = _reach(reports, sources, mutants)
        for name in unknown:
            print(
                f"kleks: the coverage report holds no {name} file under the paths named; their mutants are built and tested",
                file=sys.stderr,
            )
        statuses[NOT_REACHED] = len(mutants) - len(reached)
    idle = _idle(mutants, reached)
    if not reached:
        for mutant in mutants:
            _name_idle(mutant, idle)
        print("kleks: no mutant was reached by the coverage command; no baseline and no mutant was run", file=sys.stderr)
        return _tally(statuses, unreported, None), 0, True
    if not _baseline(run, root, copy, options, "before any mutant"):
        return None
    longest: float | None = None
    changed: list[Mutant] = []
    for mutant in mutants:
        if mutant not in reached:
            _name_idle(mutant, idle)
            continue
        outcome = attempt(mutant, copy, options.build, options.test, options.timeout, run)
        if outcome is None:
            if mutant.path not in {other.path for other in changed}:
                print(f"kleks: {mutant.path} changed since it was read; its mutants are left out", file=sys.stderr)
            changed.append(mutant)
            continue
        statuses[outcome.status] += 1
        longest = max(longest or 0.0, outcome.seconds)
        if outcome.status != KILLED:
            print(f"{outcome.status:<{len(DID_NOT_COMPILE)}}  {line(mutant)}", flush=True)
    tally = _tally(statuses, unreported, longest)
    # Also rebuilds the original, so the copy's binaries are the project's.
    trusted = _baseline(run, root, copy, options, "after the last mutant")
    if not trusted:
        print(
            "kleks: a mutant stopped midway may have damaged the copy's build output, so the counts of "
            "killed and did not compile are not to be trusted; the lines printed stand",
            file=sys.stderr,
        )
    return tally, len(changed), trusted


def _coverage(run: runner.Run, root: Path, copy: Path, sources: list[str], options: Options) -> Reports | None:
    """Run the coverage command on report paths emptied first, and read what it left; None when it fails or left none."""

    try:
        clear(copy, list(options.reports))
    except OutsideCopy as exc:
        print(f"kleks: --coverage-report {exc} leads out of the copy through a link; nothing was deleted", file=sys.stderr)
        return None
    result = run(options.coverage, copy)
    if result.code != 0:
        print(f"kleks: the coverage command failed, exit code {result.code}; its last lines:", file=sys.stderr)
        print(_tail(result.output, copy, root), file=sys.stderr)
        return None
    try:
        return load(list(options.reports), copy, sources)
    except ReportError as exc:
        print(f"kleks: {exc}", file=sys.stderr)
        return None


def _reach(reports: Reports, sources: list[str], mutants: list[Mutant]) -> tuple[set[Mutant], set[str], list[str]]:
    """The mutants to run, the files of mutants in no report, and the languages the report holds no file of.

    A mutant runs when its line ran; on a line the report does not list, when
    any line of its function ran; in a file the report does not hold, only
    when the report holds no file of its language among `sources`, every file
    under the paths named. A file the report names in a way that fits more
    files than one has no lines either, and its mutants run: in doubt, a
    mutant runs.
    """

    languages = {source: spec.name for source in sources if (spec := spec_of(Path(source))) is not None}
    known: dict[str, bool] = {}
    for source, language in languages.items():
        known[language] = known.get(language, False) or reports.names(source)
    reached: set[Mutant] = set()
    unreported: set[str] = set()
    unknown: list[str] = []
    for mutant in mutants:
        lines = reports.record(mutant.path)
        if lines is None and reports.names(mutant.path):
            reached.add(mutant)
        elif lines is None:
            language = languages[mutant.path]
            if known[language]:
                unreported.add(mutant.path)
                continue
            if language not in unknown:
                unknown.append(language)
            reached.add(mutant)
        elif mutant.line in lines:
            if lines[mutant.line]:
                reached.add(mutant)
        else:
            function = mutant.site.function
            if any(lines.get(number, False) for number in range(function.start_line, function.end_line + 1)):
                reached.add(mutant)
    return reached, unreported, unknown


def _idle(mutants: list[Mutant], reached: set[Mutant]) -> dict[tuple[str, Function], int]:
    """Each function with mutants and none of them reached, with its number of mutants."""

    count: dict[tuple[str, Function], int] = {}
    for mutant in mutants:
        key = (mutant.path, mutant.site.function)
        count[key] = count.get(key, 0) + 1
    for mutant in reached:
        count.pop((mutant.path, mutant.site.function), None)
    return count


def _name_idle(mutant: Mutant, idle: dict[tuple[str, Function], int]) -> None:
    """At the first mutant of a function none of whose mutants is reached, its `not reached` line; once."""

    key = (mutant.path, mutant.site.function)
    if key in idle:
        print(f"{NOT_REACHED:<{len(DID_NOT_COMPILE)}}  {not_reached(mutant.path, key[1], idle.pop(key))}", flush=True)


def _tally(statuses: dict[str, int], unreported: set[str], longest: float | None) -> list[str]:
    """The counts of a run; `longest` is None when no mutant was built, and then left out."""

    tally = [f"{number} {status}" for status, number in statuses.items()]
    if unreported:
        tally.append(f"{_plural(len(unreported), 'file')} in no report")
    if longest is not None:
        tally.append(f"longest {longest:.2f}s")
    return tally


def _baseline(run: runner.Run, root: Path, copy: Path, options: Options, when: str) -> bool:
    for name, command in (("build", options.build), ("test", options.test)):
        result = run(command, copy)
        if result.code != 0:
            print(f"kleks: the {name} command failed {when}, exit code {result.code}; its last lines:", file=sys.stderr)
            print(_tail(result.output, copy, root), file=sys.stderr)
            return False
    return True


# The lines a failed baseline shows; the build tool's own summary is at the end.
TAIL = 20


def _tail(output: str, copy: Path, root: Path) -> str:
    """Its last lines, with the copy's paths made the project's: an edit made in the copy is lost at the next run."""

    tail = "\n".join(output.rstrip("\n").splitlines()[-TAIL:])
    for path in {str(copy.resolve()), str(copy)}:
        tail = tail.replace(path, str(root))
    return tail


_CAUSES = {
    TEST_CODE: "test code",
    BUILD_OUTPUT: "build output",
    TOOL: "in a tool's folder",
    CONFIGURATION: "build configuration",
    PARSE_ERRORS: "with parse errors",
    NOT_UTF8: "not UTF-8",
    UNREADABLE: "unreadable",
    OUTSIDE: "outside the current directory",
}


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _summary(parts: list[str], left_out: list[tuple[str, str]], after: list[str], started: float) -> str:
    reasons = [reason for _, reason in left_out]
    causes = [f"{reasons.count(reason)} {label}" for reason, label in _CAUSES.items() if reason in reasons]
    if causes:
        parts.append("left out: " + ", ".join(causes))
    parts += after
    return f"kleks: {', '.join(parts)}, {time.perf_counter() - started:.2f}s"


def main(argv: list[str] | None = None) -> None:
    sys.exit(run(argv))
