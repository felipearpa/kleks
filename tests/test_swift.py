# Walk tests adapted from dreck's tests/test_swift.py; the site tests are new.
import pytest

from kleks.languages.swift import SPEC
from kleks.treesitter import parse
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
    return [(original, replacement) for original, replacement, _ in sites(f"func f() {{\n{body}\n}}\n")]


@pytest.mark.parametrize(
    "body, expected",
    [
        ("let x = a + b - c", [("+", "-"), ("-", "+")]),
        ("let x = a * b / c % d", [("*", "/"), ("/", "*")]),
        ("let x = a < b || a <= b", [("<", "<="), ("||", "&&"), ("<=", "<")]),
        ("let x = a > b && a >= b", [(">", ">="), ("&&", "||"), (">=", ">")]),
        ("let x = a == b || a != b", [("==", "!="), ("||", "&&"), ("!=", "==")]),
        ("let x = a === b || a !== b", [("===", "!=="), ("||", "&&"), ("!==", "===")]),
        ("let x = !done", [("!", "")]),
        ("let x = -a", [("-", "")]),
        ("let x = true || false", [("true", "false"), ("||", "&&"), ("false", "true")]),
        ("let x = g(0, 1)", [("0", "1"), ("1", "0")]),
    ],
)
def test_table_rows(body, expected):
    assert changes(body) == expected


@pytest.mark.parametrize(
    "body",
    [
        "let x = Array<Int>()",
        "let m: [String: Set<Int>] = [:]",
        "let x = g(2, 10, 0.0, 1.0, 0x1, 0b1, 1_0, \"0\")",
        "let x = a ..< b",
        "x += y",
        "let x = y as! Int",
        "let x = try! g()",
        "let x = a % b",
    ],
)
def test_no_site(body):
    assert changes(body) == []


def test_force_unwrap_is_no_site():
    assert changes("let x = opt!.count + !flag!") == [("+", "-"), ("!", "")]


def test_custom_operators():
    assert changes("return a.count >= 1 && b != c") == [(">=", ">"), ("1", "0"), ("&&", "||"), ("!=", "==")]


def test_type_argument_is_no_site():
    assert changes("let x = h<Int>(a < b)") == [("<", "<=")]


def test_negative_one():
    assert changes("let x = -1") == [("-", ""), ("1", "0")]


def test_empty_tuple_is_parsed_unchanged():
    source = 'func f() {\n    completion(.success(()))\n    let x = a + 1\n}\n'
    assert sites(source) == [("completion(.success(()))", "", "f"), ("+", "-", "f"), ("1", "0", "f")]


def test_range_is_in_bytes():
    source = 'func f() -> String { "año" + s }\n'
    data = source.encode("utf-8")

    plus = SPEC.read(data).sites[0]

    assert (plus.start, plus.end) == (data.index(b"+"), data.index(b"+") + 1)
    assert plus.start != source.index("+")


def test_blanked_where_clause_keeps_offsets():
    # The grammar rejects this clause, split over lines as tyche's paging views write it.
    source = """
extension Box {
    init(value: Int) where
        Contenu == Caractère,
        Boîte == EmptyView
    {
        self.init(value: value + 1)
    }
}
"""
    data = source.encode("utf-8")
    assert parse(data, "swift").root_node.has_error
    reading = SPEC.read(data)

    assert not reading.has_error
    assert [(site.original, site.function.name) for site in reading.sites] == [("+", "init"), ("1", "init")]
    assert reading.sites[0].start == data.index(b"+")
    assert reading.sites[0].start != source.index("+")


def test_whole_site_keeps_a_blanked_where_clause():
    source = """
func f() {
    let b = make {
        struct Box<T, U> {
            init(value: T) where
                T == Int,
                U == String
            {
            }
        }
        return nil
    } ?? fallback
}
"""
    data = source.encode("utf-8")
    assert parse(data, "swift").root_node.has_error
    whole = source[source.index("make {") : source.index("fallback") + len("fallback")]
    left = whole[: whole.index(" ?? ")]

    assert sites(source) == [(whole, "fallback", "f"), (whole, f"({left})!", "f")]
    assert "U == String" in whole


def test_attribute_argument_is_no_site():
    assert sites("@available(iOS 1, *)\nfunc p() -> Int { 0 }\n") == [("0", "1", "p")]


def test_site_function():
    source = """
struct Board {
    var size: Int = 1
    var half: Int { size / 2 }
    var full: Int = 0 {
        didSet { size = full - 1 }
    }
    let make: () -> Int = { 0 + 1 }

    init(size: Int) { self.size = size + 1 }

    subscript(i: Int) -> Int { i * 1 }

    func open() -> Bool {
        func inner() -> Int { size - 1 }
        let pick = { (n: Int) in n + 1 }
        return true
    }

    static func == (l: Board, r: Board) -> Bool { l.size == r.size }
}

protocol Shape {
    func area() -> Int
}

let top = { (a: Int) in a + 1 }
"""
    reading = SPEC.read(source.encode("utf-8"))

    assert [(site.original, site.function.name, site.function.start_line) for site in reading.sites] == [
        ("/", "half", 4),
        ("-", "full", 5),
        ("1", "full", 5),
        ("0", "make", 8),
        ("+", "make", 8),
        ("1", "make", 8),
        ("+", "init", 10),
        ("1", "init", 10),
        ("*", "subscript", 12),
        ("1", "subscript", 12),
        ("-", "open", 14),
        ("1", "open", 14),
        ("+", "open", 14),
        ("1", "open", 14),
        ("true", "open", 14),
        ("==", "==", 20),
        ("+", "top", 27),
        ("1", "top", 27),
    ]
    assert {site.function.end_line for site in reading.sites if site.function.name == "open"} == {18}


def test_broken_file():
    assert SPEC.read(b"func run() {\n    return 1\n}\n\nfunc broken( {\n").has_error


def test_skip_rules(tmp_path):
    for name in [
        "Core/Sources/Core/Keep.swift",
        "Core/Sources/Core/Contest.swift",
        "Core/Package.swift",
        "Core/Tests/CoreTests/KeepTests.swift",
        "Core/Sources/Core/FooTests.swift",
        "App/AppUITests/Flow.swift",
        "Core/.build/checkouts/Dep.swift",
        "DerivedData/Build/Gen.swift",
        "Checks/AppTests/Sources/Keep.swift",
    ]:
        write(tmp_path, name, "")

    assert selected(tmp_path, "Core", "App") == (
        ["Core/Sources/Core/Contest.swift", "Core/Sources/Core/Keep.swift"],
        [("App", "is test code")],
    )
    assert selected(tmp_path, "Core/Package.swift") == (
        [],
        [("Core/Package.swift", "is build configuration")],
    )
    assert selected(tmp_path, "DerivedData") == ([], [("DerivedData", "lies in build output")])
    assert selected(tmp_path, "Core/Tests") == ([], [("Core/Tests", "is test code")])
    assert selected(tmp_path, "Core/.build") == ([], [("Core/.build", "lies in build output")])
    # The current directory's own name never leaves code out.
    assert selected(tmp_path / "Checks/AppTests", ".") == (["Sources/Keep.swift"], [])


def test_a_function_without_a_site_is_read():
    reading = SPEC.read(b"func label(_ x: String) -> String {\n    x\n}\n\nfunc total(a: Int, b: Int) -> Int { a + b }\n")

    assert {site.function.name for site in reading.sites} == {"total"}

    assert [(function.name, function.start_line, function.end_line) for function in reading.functions] == [
        ("label", 1, 3),
        ("total", 5, 5),
    ]


@pytest.mark.parametrize(
    "body, expected",
    [
        ("if a { g() }", [("a", "true"), ("a", "false")]),
        ("if a { } else if b { }", [("a", "true"), ("a", "false"), ("b", "true"), ("b", "false")]),
        ("guard a else { return }", [("a", "true"), ("a", "false")]),
        ("let x = a ? b : c", [("a", "true"), ("a", "false")]),
        ("while a { }", [("a", "false")]),
        ("repeat { } while a", [("a", "false")]),
        ("if a, b { }", [("a", "true"), ("a", "false"), ("b", "true"), ("b", "false")]),
        ("guard a, let b = c else { return }", [("a", "true"), ("a", "false")]),
    ],
)
def test_forced_condition(body, expected):
    assert changes(body) == expected


@pytest.mark.parametrize(
    "body, expected",
    [
        ("if let y = z { }", []),
        ("if let y { }", []),
        ("guard let w = v else { return }", []),
        ("if case .some(let q) = r { }", []),
        ("if #available(iOS 1, *) { }", []),
        ("while let y = it.next() { }", []),
        ("while true { }", [("true", "false")]),
        ("if (false) { }", [("false", "true")]),
    ],
)
def test_condition_left_alone(body, expected):
    assert changes(body) == expected


def test_fallback():
    assert changes("let x = a ?? b") == [("a ?? b", "b"), ("a ?? b", "(a)!")]


def test_fallback_after_a_cast():
    assert changes("let x = y as? T ?? d") == [("y as? T ?? d", "d"), ("y as? T ?? d", "(y as? T)!")]


def test_deleted_call():
    assert changes("a()\nx?.b(1)\nlast()") == [("a()", ""), ("x?.b(1)", ""), ("1", "0")]


@pytest.mark.parametrize(
    "body, expected",
    [
        ("a();b(); last()", [("a();", ""), ("b();", "")]),
        ("a() /* c */; last()", [("a() /* c */;", "")]),
        ("a()\n/* c */ /* d */; last()", [("a()\n/* c */ /* d */;", "")]),
    ],
)
def test_deleted_call_takes_its_semicolon(body, expected):
    assert changes(body) == expected


def test_deleted_call_leaves_a_later_semicolon():
    assert changes("a() /* c */\nlet x = 2; last()") == [("a()", "")]


@pytest.mark.parametrize(
    "body",
    [
        "last()",
        "let x = 2\nlast()",
        "x = 2\nlast()",
        "try g()\nawait g()\nlast()",
        "defer { g() }\nlast()",
        "run {\n    last()\n}",
        "run { last() } // done",
    ],
)
def test_no_deleted_call(body):
    assert changes(body) == []


def test_closure_keeps_its_last_statement():
    assert changes("run {\n    a()\n    b()\n}") == [("a()", "")]
