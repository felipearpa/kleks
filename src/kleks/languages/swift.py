# Reader adapted from dreck's src/dreck/languages/swift.py, adapted from crapper's src/crapper/languages/swift.py (0BSD); skip rules adapted from dreck, which adapted them from doppel's src/doppel/languages/swift.py; operator pairs from mutator's src/mutator/sites.py (0BSD).
"""Swift.

Functions are functions, initializers (`init`), `deinit` and `subscript` with
a body, and properties with a body: computed properties (getter and setter
are one function), `willSet`/`didSet` observers, and a property initialised
by a closure. A function or closure inside one stays part of it. Stored
properties without a body get no mutant, and a property's initializer
(`var d = 0 { didSet … }`) holds no site.

Sites: `+`/`-`, `*`/`/`, `<`/`<=`, `>`/`>=`, `==`/`!=`, `===`/`!==` and
`&&`/`||` swapped both ways; a prefix `!` or `-` deleted; `true`/`false` and
the integer literals `0`/`1` swapped. Each condition of `if` and `guard`,
and of a ternary, forced to `true` and to `false`, of `while` and
`repeat … while` to `false`; a condition that binds (`if let`, `guard let`,
`if case`) or is `#available` is left alone. `a ?? b` to `b` and to `(a)!`;
a call that is a statement of its own and not the last of its block deleted.
Attribute arguments (`@available(iOS 15, *)`) are not code the function runs,
so they hold no site.

Node names are those of the alex-pinkus/tree-sitter-swift grammar shipped in
tree-sitter-language-pack 1.25.2. It reads `<=`, `>=`, `!=` and `!==` as a
`custom_operator` of an `infix_expression`, while `<`, `>`, `==` and `===`
have expressions of their own. `!` is one token (`bang`) for "not" and for
the force unwrap, told apart by its parent: `prefix_expression` against
`postfix_expression`. The brackets of type arguments (`Array<Int>`) are `<`
and `>` under `type_arguments`; only a comparison's own tokens are sites.
"""

import re
from pathlib import PurePosixPath

from kleks import pairs
from kleks.model import Function, Reading, Site
from kleks.spec import LanguageSpec
from kleks.treesitter import child, end_line, node_text, parse, start_line

# The grammar cannot parse an initializer's `where` clause, which tyche's
# paging views use. An initializer's signature, up to its opening parenthesis;
# a call such as `self.init(` or `.init(` is not one.
_INIT_SIGNATURE = re.compile(rb"(?<![.\w])init[?!]?\s*(?:<[^<>{}()]*>\s*)?\(")
_INIT_EFFECTS = re.compile(rb"\s*(?:(?:async|rethrows|throws(?:\s*\([^()]*\))?)\s*)*")
# A `where` clause up to the body's brace, crossing no other declaration.
_INIT_WHERE = re.compile(
    rb"where\b(?:(?!\b(?:func|var|let|init|subscript|typealias|associatedtype|case)\b)[^{};])*(?=\{)"
)

_NESTING = {"lambda_literal"}
_PROPERTY_BODIES = {"computed_property", "willset_didset_block"}

_SWAPS = pairs.SWAPS | pairs.EQUALITY
_BINARY = {
    "additive_expression",
    "multiplicative_expression",
    "comparison_expression",
    "equality_expression",
    "conjunction_expression",
    "disjunction_expression",
}
_CUSTOM = {"<=", ">=", "!=", "!=="}
_DELETED = {"bang", "-"}
_COMMENTS = {"comment", "multiline_comment"}
# Arguments of `@available(iOS 15, *)` and `#available(iOS 15, *)`: constants, not code the function runs.
_CONSTANTS = {"attribute", "availability_condition"}
# The grammar reads a `;` right after a statement or after a block comment, never after a space.
_SEMICOLON = re.compile(rb"(?:\s*/\*.*?\*/)*;", re.DOTALL)


def _blank(data: bytes) -> bytes:
    """Byte for byte, keeping line ends, so offsets still match the file."""

    return re.sub(rb"[^\n]", b" ", data)


def _string_end(data: bytes, start: int, hashes: int) -> int:
    """The index after the string literal whose opening quote is at `start`.

    A raw string, opened with `hashes` `#`s, has no escapes and ends at a quote
    followed by as many `#`s. A single-line string also ends at a newline, so
    an unmatched quote cannot run on.
    """

    quote = b'"""' if data.startswith(b'"""', start) else b'"'
    closing = quote + b"#" * hashes
    index = start + len(quote)
    while index < len(data):
        if data[index : index + 1] == b"\\" and not hashes:
            index += 2
        elif data.startswith(closing, index):
            return index + len(closing)
        elif data[index : index + 1] == b"\n" and quote == b'"':
            return index
        else:
            index += 1
    return index


def _skipped(data: bytes, index: int) -> int | None:
    """The index after the comment or string literal starting at `index`, if one does."""

    if data.startswith(b"//", index):
        end = data.find(b"\n", index)
        return len(data) if end < 0 else end
    if data.startswith(b"/*", index):
        end = data.find(b"*/", index + 2)
        return len(data) if end < 0 else end + 2
    quote = index
    while quote < len(data) and data[quote : quote + 1] == b"#":
        quote += 1
    if data[quote : quote + 1] == b'"':
        return _string_end(data, quote, quote - index)
    return None


def _close_paren(data: bytes, start: int) -> int:
    """The index after the parenthesis that closes the one before `start`,
    skipping comments and string literals such as a default argument's."""

    depth = 1
    index = start
    while index < len(data) and depth:
        skipped = _skipped(data, index)
        if skipped is not None:
            index = skipped
            continue
        if data[index : index + 1] == b"(":
            depth += 1
        elif data[index : index + 1] == b")":
            depth -= 1
        index += 1
    return index


def _without_init_where_clauses(data: bytes) -> bytes:
    pieces: list[bytes] = []
    done = 0
    for found in _INIT_SIGNATURE.finditer(data):
        if found.start() < done:
            continue
        after = _close_paren(data, found.end())
        effects = _INIT_EFFECTS.match(data, after)
        where = _INIT_WHERE.match(data, effects.end())
        if where is None:
            continue
        pieces.append(data[done : where.start()])
        pieces.append(_blank(where.group(0)))
        done = where.end()
    pieces.append(data[done:])
    return b"".join(pieces)


def _replacement(node, text: str) -> str | None:
    parent = node.parent.type if node.parent is not None else ""
    if parent in _BINARY and node.type in _SWAPS:
        return _SWAPS[node.type]
    if parent == "infix_expression" and node.type == "custom_operator" and text in _CUSTOM:
        return _SWAPS[text]
    if parent == "prefix_expression" and node.type in _DELETED:
        return ""
    if parent == "boolean_literal" and node.type in pairs.BOOLEANS:
        return pairs.BOOLEANS[node.type]
    # `0x0`, `0b0`, `0o0` and `0.0` are other node types.
    if node.type == "integer_literal":
        return pairs.INTEGERS.get(text)
    return None


def _code(node) -> list:
    return [c for c in node.named_children if c.type not in _COMMENTS]


def _literal(condition) -> bool:
    # `(true)` is a `tuple_expression` of one value.
    while condition.type == "tuple_expression" and len(_code(condition)) == 1:
        condition = _code(condition)[0]
    return condition.type == "boolean_literal"


def _conditions(node) -> list:
    """The grammar lists a statement's conditions flat, up to its `{` or `else`:
    a clause between commas is one node when it is an expression or
    `#available`, and more when it binds (`let y = z`, `let x`, `case .a = b`),
    which has no value to force.
    """

    clauses: list[list] = [[]]
    for part in node.children[1:]:
        if part.type in ("{", "else"):
            break
        if part.type == ",":
            clauses.append([])
        elif part.type not in _COMMENTS:
            clauses[-1].append(part)
    return [clause[0] for clause in clauses if len(clause) == 1 and clause[0].type != "availability_condition"]


def _is_defer(data: bytes, call) -> bool:
    """`defer { … }`, which the grammar reads as a call of `defer` with a trailing closure."""

    return node_text(data, call.children[0]) == "defer"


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
        """All but the last, which may be the block's value."""

        for statement in _code(statements)[:-1]:
            if statement.type == "call_expression" and not _is_defer(self.data, statement):
                self.add(statement.start_byte, _statement_end(self.data, statement.end_byte), "")

    def fallback(self, coalescing) -> None:
        value = coalescing.child_by_field_name("value")
        self.add(coalescing.start_byte, coalescing.end_byte, self.text(coalescing.child_by_field_name("if_nil")))
        # `x as? T ?? d` to `x as? T!` would unwrap the type, not the cast.
        self.add(coalescing.start_byte, coalescing.end_byte, f"({self.text(value)})!")

    def walk(self, nodes) -> None:
        stack = list(reversed(nodes))
        while stack:
            current = stack.pop()
            kind = current.type
            if kind in _CONSTANTS:
                continue
            if kind in ("if_statement", "guard_statement"):
                for condition in _conditions(current):
                    self.force(condition, "true", "false")
            elif kind == "while_statement":
                # A `while` forced to `true` would not end.
                for condition in _conditions(current):
                    self.force(condition, "false")
            elif kind == "repeat_while_statement":
                self.force(current.child_by_field_name("condition"), "false")
            elif kind == "ternary_expression":
                self.force(current.child_by_field_name("condition"), "true", "false")
            elif kind == "nil_coalescing_expression":
                self.fallback(current)
            elif kind == "statements":
                self.delete(current)
            elif current.child_count == 0 or kind == "custom_operator":
                text = self.text(current)
                replacement = _replacement(current, text)
                if replacement is not None:
                    self.add(current.start_byte, current.end_byte, replacement)
                continue
            stack.extend(reversed(current.children))


def _is_closure_value(node) -> bool:
    if node.type == "lambda_literal":
        return True
    return node.type == "call_expression" and child(node, "lambda_literal") is not None


def _function_name(data: bytes, node) -> str | None:
    """The name after `func`: an identifier, or an operator's token (`static func ==`)."""

    children = node.children
    keyword = next((i for i, c in enumerate(children) if c.type == "func"), None)
    if keyword is None or keyword + 1 >= len(children):
        return None
    return node_text(data, children[keyword + 1])


def _entry(data: bytes, node) -> tuple[str, list] | None:
    """The name of a function and the nodes that hold its code."""

    kind = node.type
    if kind == "property_declaration":
        bodies = [c for c in node.children if c.type in _PROPERTY_BODIES or _is_closure_value(c)]
        pattern = child(node, "pattern")
        ident = child(pattern, "simple_identifier") if pattern is not None else None
        if not bodies or ident is None:
            return None
        return node_text(data, ident), bodies
    if kind == "subscript_declaration":
        return ("subscript", [node]) if child(node, "computed_property") is not None else None
    if child(node, "function_body") is None:
        return None
    if kind == "function_declaration":
        name = _function_name(data, node)
        return (name, [node]) if name is not None else None
    if kind == "init_declaration":
        return "init", [node]
    if kind == "deinit_declaration":
        return "deinit", [node]
    return None


def _read(data: bytes) -> Reading:
    blanked = _without_init_where_clauses(data)
    tree = parse(blanked, "swift")
    sites: list[Site] = []
    functions: list[Function] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        entry = _entry(data, node)
        if entry is not None:
            name, nodes = entry
            function = Function(name=name, start_line=start_line(node), end_line=end_line(node))
            functions.append(function)
            walked = _Sites(data, function)
            walked.walk(nodes)
            sites.extend(walked.found)
            continue
        if node.type in _NESTING:
            continue
        stack.extend(reversed(node.children))
    return Reading(sites=sites, has_error=tree.root_node.has_error, functions=functions)


# SwiftPM's and Xcode's build output. `Pods` and `Carthage` hold dependencies a
# build needs, so the copy takes them.
_BUILD = frozenset({".build", "DerivedData"})


def _tests(path: PurePosixPath) -> bool:
    """Test targets and files at any depth: a folder ending `Tests`, a file ending `Tests.swift`.

    The first part is the current directory's name: context only.
    """

    return any(part.endswith(("Tests", "Tests.swift")) for part in path.parts[1:])


def _configuration(path: PurePosixPath) -> bool:
    """The package manifest, at any depth: build configuration no test checks."""

    return path.name == "Package.swift"


SPEC = LanguageSpec(
    name="Swift",
    extensions=frozenset({".swift"}),
    tests=_tests,
    read=_read,
    prunes=_BUILD,
    configuration=_configuration,
)
