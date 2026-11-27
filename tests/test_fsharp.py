# Walk tests adapted from dreck's tests/test_fsharp.py; the site tests are new.
import pytest

from kleks.languages.fsharp import SPEC
from helpers import selected, write


def sites(source: str) -> list[tuple[str, str, str]]:
    """Each site as (original, replacement, function), after checking its bytes are the file's."""

    data = source.encode("utf-8")
    reading = SPEC.read(data)
    assert not reading.has_error
    for site in reading.sites:
        assert data[site.start : site.end].decode("utf-8") == site.original
    return [(site.original, site.replacement, site.function.name) for site in reading.sites]


def changes(body: str) -> list[tuple[str, str]]:
    return [(original, replacement) for original, replacement, _ in sites(f"module M\n\nlet f a b =\n    {body}\n")]


@pytest.mark.parametrize(
    "body, expected",
    [
        ("a + b - c", [("+", "-"), ("-", "+")]),
        ("a * b / c % d", [("*", "/"), ("/", "*")]),
        ("a < b || a <= b", [("<", "<="), ("||", "&&"), ("<=", "<")]),
        ("a > b && a >= b", [(">", ">="), ("&&", "||"), (">=", ">")]),
        ("a = b || a <> b", [("=", "<>"), ("||", "&&"), ("<>", "=")]),
        ("not a", [("not", "")]),
        ("-a", [("-", "")]),
        ("true || false", [("true", "false"), ("||", "&&"), ("false", "true")]),
        ("g 0 1", [("0", "1"), ("1", "0")]),
    ],
)
def test_table_rows(body, expected):
    assert changes(body) == expected


@pytest.mark.parametrize(
    "body",
    [
        "g 2 10 0.0 1.0 0x1 -1 \"0\" '1'",
        "a |> List.map id <| b",
        "a :: b @ c",
        "Dictionary<string, int>()",
        "x <- y",
        "ArgumentException(message = \"no\")",
        "T(Count = 2, Name = \"n\")",
        "T(Count = f x, Size = M.g(y))",
        "T(\n        Count = 2,\n        Name = f x\n    )",
        "List.filter not xs",
    ],
)
def test_no_site(body):
    assert changes(body) == []


def test_binding_is_no_site_and_equality_is():
    source = """module M

let f a b =
    let same = a = b
    let rec loop n = n
    { X = 1; Y = same }
"""
    assert sites(source) == [("=", "<>", "f"), ("1", "0", "f")]


def test_named_argument_is_no_site_and_its_value_holds_sites():
    assert changes('T(Count = n + 1, Name = "n")') == [("+", "-"), ("1", "0")]


def test_piped_not_is_deleted_with_its_pipe():
    source = """module M

let f a =
    a.IsEmpty()
    |> not
    |> g
"""
    assert sites(source) == [("|> not", "", "f")]


def test_patterns_are_no_site():
    source = """module M

let f a =
    match a with
    | 0 -> 1
    | x when x > 0 -> x
    | true, (1, -1) -> 0
    | _ -> 2

let g (0, 1) = fun (true, 0) -> 1
"""
    assert sites(source) == [
        ("1", "0", "f"),
        (">", ">=", "f"),
        ("0", "1", "f"),
        ("0", "1", "f"),
        ("1", "0", "g"),
    ]


def test_one_line_match_arm_is_no_site():
    source = """module M

let f a =
    let b = match a with | 0 -> 1 | x when x >= 2 -> x + 1 | _ -> 0
    b - (match a with true -> 1 | false -> 0)
"""
    assert sites(source) == [("-", "+", "f")]


def test_let_rec_and_group_sites_are_under_their_own_function():
    source = """module M

let rec even n = if n = 0 then true else odd (n - 1)
and odd n = if n = 0 then false else even (n - 1)
"""
    reading = SPEC.read(source.encode("utf-8"))

    assert [(site.original, site.function.name, site.function.start_line) for site in reading.sites] == [
        ("=", "even", 3),
        ("0", "even", 3),
        ("true", "even", 3),
        ("-", "even", 3),
        ("1", "even", 3),
        ("=", "odd", 4),
        ("0", "odd", 4),
        ("false", "odd", 4),
        ("-", "odd", 4),
        ("1", "odd", 4),
    ]


def test_site_function():
    source = """namespace N

module Calc =

    let limit = 1 + 1

    let handler = fun x -> x + 1

    let (|Big|_|) x = if x > 100 then Some x else None

    let total (items: int list) : int =
        let add a b = a + b
        List.fold add 0 items

type Box(size: int) =
    member this.Twice = size * 2
    member this.Grow by = Box(size + by)
"""
    reading = SPEC.read(source.encode("utf-8"))

    assert [(site.original, site.function.name, site.function.start_line) for site in reading.sites] == [
        ("+", "handler", 7),
        ("1", "handler", 7),
        (">", "|Big|_|", 9),
        ("+", "total", 11),
        ("0", "total", 11),
        ("*", "Twice", 16),
        ("+", "Grow", 17),
    ]
    assert {site.function.end_line for site in reading.sites if site.function.name == "total"} == {13}


def test_byte_order_mark_keeps_the_file_offsets():
    source = "﻿module M\n\nlet f (s: string) = \"año\" + s\n"
    data = source.encode("utf-8")

    reading = SPEC.read(data)

    assert not reading.has_error
    assert [(site.start, site.original) for site in reading.sites] == [(data.index(b"+"), "+")]


def test_broken_file():
    assert SPEC.read(b"module M\n\nlet f a =\n    (a +\n").has_error


def test_skip_rules(tmp_path):
    for name in [
        "Api/src/Orders.fs",
        "Api/src/Script.fsx",
        "Api/src/bin/Debug/Gen.fs",
        "Api/src/obj/Debug/AssemblyInfo.fs",
        "Api/test/OrdersTests.fs",
        "Api/tests/More.fs",
        "Api.Tests/Unit.fs",
        "Api.Test/Unit.fs",
        "Contest/Keep.fs",
    ]:
        write(tmp_path, name, "")

    assert selected(tmp_path, ".") == (["Api/src/Orders.fs", "Api/src/Script.fsx", "Contest/Keep.fs"], [])
    assert selected(tmp_path, "Api/test") == ([], [("Api/test", "is test code")])
    assert selected(tmp_path, "Api/src/obj") == ([], [("Api/src/obj", "lies in build output")])


def test_a_function_without_a_site_is_read():
    reading = SPEC.read(b"module M\n\nlet label x =\n    x\n\nlet total a b = a + b\n")

    assert {site.function.name for site in reading.sites} == {"total"}

    assert [(function.name, function.start_line, function.end_line) for function in reading.functions] == [
        ("label", 3, 4),
        ("total", 6, 6),
    ]
