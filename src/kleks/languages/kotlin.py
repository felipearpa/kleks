# Reader adapted from dreck's src/dreck/languages/kotlin.py, adapted from crapper's src/crapper/languages/kotlin.py (0BSD); skip rules copied from dreck, which copied them from doppel's src/doppel/languages/kotlin.py; operator pairs from mutator's src/mutator/sites.py (0BSD).
"""Kotlin.

Functions have a body and are not inside another function, a lambda or an
anonymous object, which stay part of the enclosing function. Constructors,
`init` blocks, property accessors and initializers, and abstract functions
get no mutant.

Sites: `+`/`-`, `*`/`/`, `<`/`<=`, `>`/`>=`, `==`/`!=`, `===`/`!==` and
`&&`/`||` swapped both ways; a prefix `!` or `-` deleted; `true`/`false` and
the integer literals `0`/`1` swapped. The condition of `if` and of an entry of
a `when` without subject forced to `true` and to `false`, of `while` and
`do … while` to `false`; `a ?: b` to `b` and to `(a)!!`; a call that is a
statement of its own and not the last of its block deleted. Annotation
arguments are constants, not code the function runs, so they hold no site.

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
_COMMENTS = {"line_comment", "multiline_comment"}
# Past spaces, line breaks and comments.
_SEMICOLON = re.compile(rb"(?:\s|//[^\n]*|/\*.*?\*/)*;", re.DOTALL)


def _blank(data: bytes) -> bytes:
    """Byte for byte, so offsets still match the file."""

    return _TYPE_ANNOTATION.sub(lambda found: b" " * len(found.group(0)), data)


def _code(node) -> list:
    return [c for c in node.named_children if c.type not in _COMMENTS]


def _first(node):
    code = _code(node)
    return code[0] if code else None


def _last(node):
    code = _code(node)
    return code[-1] if code else None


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


def _literal(condition) -> bool:
    while condition.type == "parenthesized_expression" and _first(condition) is not None:
        condition = _first(condition)
    return condition.type == "boolean_literal"


def _statement_end(data: bytes, end: int) -> int:
    """With its `;`, which the grammar keeps out of the tree."""

    found = _SEMICOLON.match(data, end)
    return found.end() if found else end


class _Sites:
    """Texts come from `data`, the file's own bytes, never from the blanked copy that was parsed."""

    def __init__(self, data: bytes, function: Function):
        self.data = data
        self.function = function
        self.found: list[Site] = []

    def text(self, node) -> str:
        return node_text(self.data, node)

    def add(self, start: int, end: int, replacement: str) -> None:
        original = self.data[start:end].decode("utf-8")
        self.found.append(Site(start, end, original, replacement, self.function))

    def force(self, condition, *replacements: str) -> None:
        if condition is None or _literal(condition):
            return
        for replacement in replacements:
            self.add(condition.start_byte, condition.end_byte, replacement)

    def delete(self, statements) -> None:
        """Each call that is a statement of its own, but the last: it is the block's value."""

        for statement in _code(statements)[:-1]:
            if statement.type == "call_expression":
                self.add(statement.start_byte, _statement_end(self.data, statement.end_byte), "")

    def fallback(self, elvis) -> None:
        left, right = _first(elvis), _last(elvis)
        self.add(elvis.start_byte, elvis.end_byte, self.text(right))
        # `x as? T ?: b` to `x as? T!!` would parse as a cast to `T!!`.
        self.add(elvis.start_byte, elvis.end_byte, f"({self.text(left)})!!")

    def walk(self, node) -> None:
        stack = [node]
        while stack:
            current = stack.pop()
            kind = current.type
            if kind == "annotation":
                continue
            if kind == "if_expression":
                self.force(_first(current), "true", "false")
            elif kind == "while_statement":
                # A `while` forced to `true` would not end.
                self.force(_first(current), "false")
            elif kind == "do_while_statement":
                # The body comes first, the condition last.
                self.force(_last(current), "false")
            elif kind == "when_entry" and child(current.parent, "when_subject") is None:
                # An entry of a `when` with a subject holds a pattern, which has no value to force.
                for condition in current.children:
                    if condition.type == "when_condition":
                        self.force(_first(condition), "true", "false")
            elif kind == "elvis_expression":
                self.fallback(current)
            elif kind == "statements":
                self.delete(current)
            elif current.child_count == 0:
                text = self.text(current)
                replacement = _replacement(current, text)
                if replacement is not None:
                    self.add(current.start_byte, current.end_byte, replacement)
            stack.extend(reversed(current.children))


def _function(data: bytes, node) -> Function | None:
    ident = child(node, "simple_identifier")
    if ident is None or child(node, "function_body") is None:
        return None
    return Function(name=node_text(data, ident), start_line=start_line(node), end_line=end_line(node))


def _read(data: bytes) -> Reading:
    tree = parse(_blank(data), "kotlin")
    sites: list[Site] = []
    functions: list[Function] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "function_declaration":
            function = _function(data, node)
            if function is not None:
                functions.append(function)
                walked = _Sites(data, function)
                walked.walk(node)
                sites.extend(walked.found)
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
