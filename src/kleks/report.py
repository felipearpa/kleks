# Adapted from dreck's src/dreck/report.py.
"""One line per mutant, per function with none, and per function none of whose mutants is reached."""

from kleks.model import Function, Mutant
from kleks.mutant import DID_NOT_COMPILE

_WIDTH = 40


def _short(text: str) -> str:
    """On one line, cut at `_WIDTH` characters: only the printed text, the site keeps it whole."""

    one = " ".join(text.split())
    return one if len(one) <= _WIDTH else one[:_WIDTH] + "…"


def change(mutant: Mutant) -> str:
    site = mutant.site
    original = _short(site.original)
    return f"delete {original}" if not site.replacement else f"{original} to {_short(site.replacement)}"


def line(mutant: Mutant) -> str:
    # The name comes last: some languages allow spaces in it.
    return f"{mutant.path}:{mutant.line}:{mutant.column}  {change(mutant)}  {mutant.site.function.name}"


def _place(path: str, function: Function) -> str:
    return f"{path}:{function.start_line}"


def no_mutant(path: str, function: Function) -> str:
    return f"{_place(path, function)}  no mutant  {function.name}"


def not_reached(path: str, function: Function, count: int) -> str:
    return f"{_place(path, function)}  {count} mutant{'' if count == 1 else 's'}  {function.name}"


def status(outcome: str, text: str) -> str:
    """`text` after its status, padded to the longest so the texts line up."""

    return f"{outcome:<{len(DID_NOT_COMPILE)}}  {text}"
