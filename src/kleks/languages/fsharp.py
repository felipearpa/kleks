# Reader adapted from dreck's src/dreck/languages/fsharp.py, adapted from crapper's src/crapper/languages/fsharp.py (0BSD); skip rules copied from dreck; operator pairs from mutator's src/mutator/sites.py (0BSD).
"""F#.

Functions are module- and type-level `let` functions, members, active
patterns (named by their pattern text, `|Even|Odd|`), and lambdas or object
expressions bound to a value. A function, lambda or object expression inside
another stays part of it. Other values get no mutant. One node holds a whole
`let rec … and …` group, so a site belongs to the binding whose body holds it.

Sites: `+`/`-`, `*`/`/`, `<`/`<=`, `>`/`>=`, `=`/`<>` and `&&`/`||` swapped
both ways; `not` and a prefix `-` deleted, `|> not` with its pipe;
`true`/`false` and the integer literals `0`/`1` swapped. The condition of
`if`, `elif` and an arm's `when` forced to `true` and to `false`, of `while`
to `false`; `Some x` to `None`; a call that is not the last of a sequence
deleted; a string literal that is not empty to `""`. Patterns and attributes
hold no site.

Node names are those of the F# grammar shipped in tree-sitter-language-pack
1.25.2. It reads a binding's `=` as a token of its own and an expression's as
an `infix_op`, which wraps `+`, `-` and `=` one level deeper. It reads the
arms after the first of a `match` written on one line as infix expressions
whose operators include `->` and `|`, patterns and all, so such a `match`
holds no site, its first arm's guard neither. A method call's named
argument, `T(Count = 1)`, is an `=` infix_op too.
"""

from pathlib import PurePosixPath

from kleks import pairs
from kleks.model import Function, Reading, Site
from kleks.spec import LanguageSpec
from kleks.treesitter import child, end_line, node_text, parse, start_line

_SWAPS = pairs.SWAPS | pairs.both_ways(("=", "<>"))
_PATTERNS = {"argument_patterns", "function_declaration_left", "value_declaration_left"}
_SKIPPED = _PATTERNS | {"attributes"}
# A byte string, `"…"B`, is a `bytearray`.
_STRINGS = {"string", "verbatim_string", "triple_quoted_string"}
_BODIES = {"function_or_value_defn", "method_or_prop_defn"}
_LAMBDAS = {"fun_expression", "function_expression"}
_NAME_NODES = ("identifier", "active_pattern", "op_identifier")


def _op(node) -> str | None:
    found = child(node, "infix_op")
    return None if found is None else found.text.decode("utf-8")


def _misread_arms(node) -> bool:
    """Whether the grammar folded one-line `match` arms into this expression; `->` is no F# operator."""

    stack = [node]
    while stack:
        current = stack.pop()
        if _op(current) == "->":
            return True
        stack.extend(c for c in current.children if c.type in {"infix_expression", "application_expression"})
    return False


def _named_argument(node) -> bool:
    """`Count = 1` inside `T(…)`, where the call's parenthesis is its own and not an expression's."""

    left = node.named_children[0]
    if left.type != "long_identifier_or_op" or b"." in left.text:
        return False
    # Up through the other arguments, and through what the grammar wraps
    # around `Name = f x + 1`, read as `((Name = f) x) + 1`.
    current = node
    while current.parent is not None and (
        current.parent.type == "tuple_expression"
        or (current.parent.type in {"application_expression", "infix_expression"} and current.parent.children[0] == current)
    ):
        current = current.parent
    call = current.parent
    return call is not None and call.type == "application_expression" and child(call, "(") is not None


def _not(node) -> bool:
    return node.type == "long_identifier_or_op" and node.text == b"not"


def _some(node) -> bool:
    head = node.children[0]
    return head.type == "long_identifier_or_op" and head.text == b"Some" and node.named_child_count == 2


def _literal(condition) -> bool:
    inner = _unwrap(condition)
    return inner is not None and inner.type == "const" and child(inner, "bool") is not None


def _call(node) -> bool:
    """A call, a pipeline into one, or `do` / `do!` of one; a `do` block is no call."""

    if node.type == "do_expression":
        return _call(node.children[-1])
    return node.type == "application_expression" or (node.type == "infix_expression" and _op(node) == "|>")


def _filled(node) -> bool:
    # One delimiter off each end, no more: `@""""` holds a quote.
    quote = b'"""' if node.type == "triple_quoted_string" else b'"'
    return node.text.lstrip(b"$@").removeprefix(quote).removesuffix(quote) != b""


class _Sites:
    def __init__(self, data: bytes, function: Function):
        self.data = data
        self.function = function
        self.found: list[Site] = []

    def add(self, start: int, end: int, replacement: str) -> None:
        original = self.data[start:end].decode("utf-8")
        self.found.append(Site(start, end, original, replacement, self.function))

    def force(self, condition, *replacements: str) -> None:
        if condition is None or _literal(condition):
            return
        for replacement in replacements:
            self.add(condition.start_byte, condition.end_byte, replacement)

    def delete(self, sequence: list) -> None:
        """The first of a sequence when it is a call; the last, the sequence's value, is never first."""

        first, separator = sequence[0], sequence[1]
        if not _call(first):
            return
        # `a (); b ()` on one line: `a ();` goes, or `; b ()` would be left.
        end = separator.end_byte if separator.type == ";" and separator.text else first.end_byte
        self.add(first.start_byte, end, "")

    def walk(self, node) -> None:
        stack = [node]
        while stack:
            current = stack.pop()
            if current.type in _SKIPPED or current.type.endswith("_pattern"):
                continue
            children = current.children
            if current.type == "rule":
                block = current.child_by_field_name("block")
                if block is not None and _misread_arms(block):
                    continue
                # The pattern before `when` or `->`; the guard is an expression.
                at = next((i for i, c in enumerate(children) if c.type in {"when", "->"}), len(children))
                children = children[at:]
                self.force(current.child_by_field_name("guard"), "true", "false")
            elif current.type in {"if_expression", "elif_expression"}:
                self.force(current.child_by_field_name("guard"), "true", "false")
            elif current.type == "while_expression":
                # A `while` forced to `true` would not end.
                self.force(current.children[1], "false")
            elif current.type == "sequential_expression":
                self.delete(children)
            elif current.type in _STRINGS and _filled(current):
                self.add(current.start_byte, current.end_byte, '""')
            elif current.type == "application_expression" and _some(current):
                self.add(current.start_byte, current.end_byte, "None")
            elif current.type == "infix_expression":
                if _misread_arms(current):
                    continue
                children = self.infix(current)
            elif current.type == "application_expression" and children and _not(children[0]):
                self.add(children[0].start_byte, children[0].end_byte, "")
            elif current.type == "prefixed_expression" and children and children[0].type == "prefix_op":
                if children[0].text == b"-":
                    self.add(children[0].start_byte, children[0].end_byte, "")
            elif current.type == "bool":
                self.add(current.start_byte, current.end_byte, pairs.BOOLEANS[current.text.decode("utf-8")])
            # `0L` and `0u` hold the same `int`; `0x0`, `0.0` and `-1` are other tokens.
            elif current.type == "int" and current.text.decode("utf-8") in pairs.INTEGERS:
                self.add(current.start_byte, current.end_byte, pairs.INTEGERS[current.text.decode("utf-8")])
            stack.extend(reversed(children))

    def infix(self, node) -> list:
        """The children still to walk."""

        children = node.children
        op = child(node, "infix_op")
        if op is None:
            return children
        text = op.text.decode("utf-8")
        last = children[-1]
        if text == "|>" and _not(last) and op.start_point[0] == last.start_point[0]:
            self.add(op.start_byte, last.end_byte, "")
            return children[: children.index(op)]
        if text in _SWAPS and not (text == "=" and _named_argument(node)):
            self.add(op.start_byte, op.end_byte, _SWAPS[text])
        return [c for c in children if c != op]


def _is_nested(node) -> bool:
    current = node.parent
    while current is not None:
        if current.type in _BODIES:
            return True
        current = current.parent
    return False


def _unwrap(node):
    """The expression inside parentheses and type annotations."""

    current = node
    while current is not None and current.type in {"paren_expression", "typecast_expression"}:
        current = next((c for c in current.children if c.is_named), None)
    return current


def _pattern_name(data: bytes, node) -> str:
    text = "".join(node_text(data, node).split())
    if text.startswith("(") and text.endswith(")"):
        return text[1:-1]
    return text


def _named_function(data: bytes, name) -> str | None:
    """The name of a `let` with arguments, or None for a union case pattern.

    The grammar reads `let Some y = opt` as a function named `Some`. F# names
    `let` functions in camelCase, so an uppercase name is a union case.
    """

    text = node_text(data, name)
    return None if text.split(".")[-1][:1].isupper() else text


def _function_name(data: bytes, left) -> str | None:
    name = child(left, *_NAME_NODES)
    if name is None:
        return None
    if name.type == "identifier":
        return _named_function(data, name)
    return _pattern_name(data, name)


def _name_pattern(left):
    pattern = child(left, "identifier_pattern", "attribute_pattern")
    if pattern is not None and pattern.type == "attribute_pattern":
        return child(pattern, "identifier_pattern")
    return pattern


def _is_entry_value(value) -> bool:
    if value is None:
        return False
    if value.type == "brace_expression":
        return child(value, "object_expression") is not None
    return value.type in _LAMBDAS


def _value_name(data: bytes, left, body) -> str | None:
    pattern = _name_pattern(left)
    if pattern is None:
        return None
    # The grammar reads some functions with a return type, `let f x : T =`,
    # as a value whose pattern is the name followed by its arguments.
    if pattern.named_child_count > 1:
        return _named_function(data, pattern.named_children[0])
    if not _is_entry_value(_unwrap(body)):
        return None
    return node_text(data, pattern)


def _binding_name(data: bytes, left, body) -> str | None:
    if left.type == "function_declaration_left":
        return _function_name(data, left)
    return _value_name(data, left, body)


def _bindings(defn):
    """(start node, left, body) for each binding of `let` / `let rec … and`."""

    start = defn
    left = None
    for index, node in enumerate(defn.children):
        if node.type == "and":
            start = node
        elif node.type in {"function_declaration_left", "value_declaration_left"}:
            left = node
        elif left is not None and defn.field_name_for_child(index) == "body":
            yield start, left, node
            left = None


def _member_name(data: bytes, defn) -> str | None:
    name = child(defn, "property_or_ident")
    if name is None:
        return None
    ident = name.child_by_field_name("method") or child(name, "identifier")
    return node_text(data, ident) if ident is not None else None


def _function_sites(data: bytes, defn) -> list[_Sites]:
    """Each function `defn` defines, with its sites."""

    if defn.type == "function_or_value_defn":
        found: list[_Sites] = []
        for start, left, body in _bindings(defn):
            name = _binding_name(data, left, body)
            if name is not None:
                sites = _Sites(data, Function(name, start_line(start), end_line(body)))
                sites.walk(body)
                found.append(sites)
        return found
    name = _member_name(data, defn)
    equals = child(defn, "=")
    if name is None or equals is None:
        return []
    owner = defn.parent if defn.parent is not None else defn
    sites = _Sites(data, Function(name, start_line(owner), end_line(defn)))
    for node in defn.children[defn.children.index(equals) + 1 :]:
        sites.walk(node)
    return [sites]


def _read(data: bytes) -> Reading:
    tree = parse(data, "fsharp")
    read: list[_Sites] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type in _BODIES and not _is_nested(node):
            read += _function_sites(data, node)
        stack.extend(reversed(node.children))
    sites = sorted((site for function in read for site in function.found), key=lambda site: site.start)
    return Reading(sites=sites, has_error=tree.root_node.has_error, functions=[function.function for function in read])


# .NET build output.
_BUILD = frozenset({"bin", "obj"})
_TESTS = frozenset({"test", "tests"})
_TEST_ENDINGS = (".Test", ".Tests")


def _tests(path: PurePosixPath) -> bool:
    """Test projects and folders, at any depth. The first part is the current directory's name: context only."""

    return any(part in _TESTS or part.endswith(_TEST_ENDINGS) for part in path.parts[1:])


SPEC = LanguageSpec(
    name="F#",
    extensions=frozenset({".fs", ".fsx"}),
    tests=_tests,
    read=_read,
    prunes=_BUILD,
)
