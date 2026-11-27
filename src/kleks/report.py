# Adapted from dreck's src/dreck/report.py.
"""One line per mutant, and per function with none."""

from kleks.model import Function, Mutant


def change(mutant: Mutant) -> str:
    site = mutant.site
    return f"delete {site.original}" if not site.replacement else f"{site.original} to {site.replacement}"


def line(mutant: Mutant) -> str:
    # The name comes last: some languages allow spaces in it.
    return f"{mutant.path}:{mutant.line}:{mutant.column}  {change(mutant)}  {mutant.site.function.name}"


def no_mutant(path: str, function: Function) -> str:
    return f"{path}:{function.start_line}  no mutant  {function.name}"
