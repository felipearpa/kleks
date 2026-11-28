"""What the language specs share while they find a function's sites. A spec subclasses `Sites` and walks its own tree."""

import re

from kleks.model import Function, Site
from kleks.treesitter import node_text


class Sites:
    """The sites of one function.

    Texts come from `data`, the file's own bytes, never from a rewritten copy
    that was parsed. `comments` names the grammar's comment nodes, which
    `code` leaves out; `semicolon` matches from a statement's end through the
    `;` a grammar keeps out of the tree.
    """

    comments: frozenset[str] = frozenset()
    semicolon: re.Pattern[bytes] | None = None

    def __init__(self, data: bytes, function: Function):
        self.data = data
        self.function = function
        self.found: list[Site] = []

    def text(self, node) -> str:
        return node_text(self.data, node)

    def add(self, start: int, end: int, replacement: str) -> None:
        original = self.data[start:end].decode("utf-8")
        self.found.append(Site(start, end, original, replacement, self.function))

    def literal(self, condition) -> bool:
        """Whether `condition` is already `true` or `false`: forced, it would give itself back or repeat the literal swap."""

        return False

    def force(self, condition, *replacements: str) -> None:
        if condition is None or self.literal(condition):
            return
        for replacement in replacements:
            self.add(condition.start_byte, condition.end_byte, replacement)

    def code(self, node) -> list:
        return [c for c in node.named_children if c.type not in self.comments]

    def statement_end(self, end: int) -> int:
        found = self.semicolon.match(self.data, end) if self.semicolon is not None else None
        return found.end() if found else end

    def replacement(self, node, text: str) -> str | None:
        """What a token becomes, or None when it is no site."""

        return None

    def token(self, node) -> None:
        replacement = self.replacement(node, self.text(node))
        if replacement is not None:
            self.add(node.start_byte, node.end_byte, replacement)
