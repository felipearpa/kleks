# Reader adapted from dreck's src/dreck/languages/kotlin.py, adapted from crapper's src/crapper/languages/kotlin.py (0BSD); skip rules copied from dreck, which copied them from doppel's src/doppel/languages/kotlin.py; operator pairs from mutator's src/mutator/sites.py (0BSD).
"""Kotlin.

Functions have a body and are not inside another function, a lambda or an
anonymous object, which stay part of the enclosing function. Constructors,
`init` blocks, property accessors and initializers, and abstract functions
get no mutant.

Sites: `+`/`-`, `*`/`/`, `<`/`<=`, `>`/`>=`, `==`/`!=`, `===`/`!==` and
`&&`/`||` swapped both ways; a prefix `!` or `-` deleted; `true`/`false` and
the integer literals `0`/`1` swapped. Annotation arguments are constants, not
code the function runs, so they hold no site.

Node names are those of the fwcd/tree-sitter-kotlin grammar shipped in
tree-sitter-language-pack 1.25.2. It gives the brackets of type arguments
(`listOf<Int>`) the same `<` and `>` tokens as a comparison, under
`type_arguments`; only a comparison's own tokens are sites.
"""

import re
from pathlib import PurePosixPath

from kleks import pairs
from kleks.model import Function, Reading, Site
from kleks.spec import LanguageSpec
from kleks.treesitter import child, end_line, node_text, parse, start_line

# `@Composable () -> Unit`: an annotation without arguments, a space, then a
# parenthesis. The grammar reads the parenthesis as the annotation's arguments
# and loses the rest of the file.
_TYPE_ANNOTATION = re.compile(rb"@[A-Za-z_][\w.]*(?=[ \t]+\()")
_NESTING = {"lambda_literal", "object_literal", "anonymous_function"}

_SWAPS = pairs.SWAPS | pairs.EQUALITY
_BINARY = {
    "additive_expression",
    "multiplicative_expression",
    "comparison_expression",
    "equality_expression",
    "conjunction_expression",
    "disjunction_expression",
}
# `!in` and `!is` hold a `!` too, under `check_expression`; `!!` is a token of its own.
_DELETED = {"!", "-"}


def _blank(data: bytes) -> bytes:
    """Byte for byte, so offsets still match the file."""

    return _TYPE_ANNOTATION.sub(lambda found: b" " * len(found.group(0)), data)


def _replacement(node, text: str) -> str | None:
    parent = node.parent.type if node.parent is not None else ""
    if parent in _BINARY and node.type in _SWAPS:
        return _SWAPS[node.type]
    if parent == "prefix_expression" and node.type in _DELETED:
        return ""
    if parent == "boolean_literal" and node.type in pairs.BOOLEANS:
        return pairs.BOOLEANS[node.type]
    # `0L` and `0u` wrap the same `integer_literal`; `0x0`, `0b0` and `0.0` are other node types.
    if node.type == "integer_literal":
        return pairs.INTEGERS.get(text)
    return None


def _sites(data: bytes, node, function: Function) -> list[Site]:
    found: list[Site] = []
    stack = [node]
    while stack:
        current = stack.pop()
        if current.type == "annotation":
            continue
        if current.child_count == 0:
            text = node_text(data, current)
            replacement = _replacement(current, text)
            if replacement is not None:
                found.append(Site(current.start_byte, current.end_byte, text, replacement, function))
        stack.extend(reversed(current.children))
    return found


def _function(data: bytes, node) -> Function | None:
    ident = child(node, "simple_identifier")
    if ident is None or child(node, "function_body") is None:
        return None
    return Function(name=node_text(data, ident), start_line=start_line(node), end_line=end_line(node))


def _read(data: bytes) -> Reading:
    blanked = _blank(data)
    tree = parse(blanked, "kotlin")
    sites: list[Site] = []
    functions: list[Function] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "function_declaration":
            function = _function(blanked, node)
            if function is not None:
                functions.append(function)
                sites.extend(_sites(blanked, node, function))
            continue
        if node.type in _NESTING:
            continue
        stack.extend(reversed(node.children))
    return Reading(sites=sites, has_error=tree.root_node.has_error, functions=functions)


_BUILD = frozenset({"build", ".gradle"})
_TEST_ENDINGS = ("Test.kt", "Tests.kt", "Spec.kt")


def _tests(path: PurePosixPath) -> bool:
    """Test source sets and test files.

    A test source set is a folder right under `src` whose name contains
    "test": `test`, `androidTest`, `commonTest`, `testFixtures`.
    """

    parts = path.parts
    below = parts[1:]
    if below and below[-1].endswith(_TEST_ENDINGS):
        return True
    return any(
        parent == "src" and "test" in child.lower() and not child.endswith(".kt")
        for parent, child in zip(parts, parts[1:])
    )


def _skips(path: PurePosixPath) -> bool:
    """Build output, which sits beside `src`: a package called `build` inside it is code.

    The first part, the current directory's name, counts as a `src` parent, never as a `build`.
    """

    parts = path.parts
    above_src = parts[1 : parts.index("src")] if "src" in parts else parts[1:]
    return bool(_BUILD.intersection(above_src))


SPEC = LanguageSpec(
    name="Kotlin",
    extensions=frozenset({".kt"}),
    tests=_tests,
    skips=_skips,
    read=_read,
    # `build` is left out: a package folder called `build` inside `src/` is code.
    # `.kotlin` holds the compiler's session state, which a build makes again when it is removed.
    prunes=frozenset({".gradle", ".kotlin"}),
)
