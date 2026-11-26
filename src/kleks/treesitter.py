# Adapted from doppel's src/doppel/treesitter.py, adapted from dryer, https://github.com/unclebob/dryer/blob/66ff6d21a42c04afcad89c78a80066176d1294b0/src/dryer/treesitter.py (0BSD).
"""Shared tree-sitter helpers. A tree is parsed from a file's bytes, so its offsets are the file's."""

from functools import lru_cache


class ParserUnavailable(Exception):
    pass


@lru_cache(maxsize=None)
def parser_for(language: str):
    from tree_sitter_language_pack import Error, download, get_parser

    try:
        download([language])
        return get_parser(language)
    except Error as exc:
        raise ParserUnavailable(str(exc)) from exc


def parse(data: bytes, language: str):
    return parser_for(language).parse(data)


def node_text(data: bytes, node) -> str:
    return data[node.start_byte : node.end_byte].decode("utf-8")


def start_line(node) -> int:
    return node.start_point[0] + 1


def end_line(node) -> int:
    row, col = node.end_point
    if col == 0:
        return max(start_line(node), row)
    return row + 1


def child(node, *types: str):
    for child in node.children:
        if child.type in types:
            return child
    return None
