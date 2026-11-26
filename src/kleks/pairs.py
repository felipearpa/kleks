# Adapted from mutator's src/mutator/sites.py (0BSD): its operator pairs, booleans and 0/1.
"""The changes a site makes, shared by the specs. Each spec finds the tokens they apply to in its own tree."""


def both_ways(*pairs: tuple[str, str]) -> dict[str, str]:
    return {one: other for pair in pairs for one, other in (pair, pair[::-1])}


# Every language spells these the same.
SWAPS = both_ways(("+", "-"), ("*", "/"), ("<", "<="), (">", ">="), ("&&", "||"))
# Equality as most languages spell it; a language that spells it otherwise pairs its own.
EQUALITY = both_ways(("==", "!="), ("===", "!=="))
BOOLEANS = both_ways(("true", "false"))
INTEGERS = both_ways(("0", "1"))
