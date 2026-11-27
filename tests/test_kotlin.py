# Walk tests adapted from dreck's tests/test_kotlin.py; the site tests are new.
import pytest

from kleks.languages.kotlin import SPEC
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
    return [(original, replacement) for original, replacement, _ in sites(f"fun f() {{\n{body}\n}}\n")]


@pytest.mark.parametrize(
    "body, expected",
    [
        ("val x = a + b - c", [("+", "-"), ("-", "+")]),
        ("val x = a * b / c % d", [("*", "/"), ("/", "*")]),
        ("val x = a < b || a <= b", [("<", "<="), ("||", "&&"), ("<=", "<")]),
        ("val x = a > b && a >= b", [(">", ">="), ("&&", "||"), (">=", ">")]),
        ("val x = a == b || a != b", [("==", "!="), ("||", "&&"), ("!=", "==")]),
        ("val x = a === b || a !== b", [("===", "!=="), ("||", "&&"), ("!==", "===")]),
        ("val x = !done", [("!", "")]),
        ("val x = -a", [("-", "")]),
        ("val x = true || false", [("true", "false"), ("||", "&&"), ("false", "true")]),
        ("val x = g(0, 1)", [("0", "1"), ("1", "0")]),
    ],
)
def test_table_rows(body, expected):
    assert changes(body) == expected


@pytest.mark.parametrize(
    "body",
    [
        "val x = listOf<Int>(a)",
        "val m: Map<String, List<Int>> = mapOf()",
        "val x = g(2, 10, 0.0, 1.0, 0x1, 0b1, 1_0, 'a', \"0\")",
        "val x = a ?: b!!",
        "val x = a !in b",
        "val x = c !is String",
        "val x = a % b",
    ],
)
def test_no_site(body):
    assert changes(body) == []


def test_type_argument_is_no_site():
    assert changes("val x = h<Int>(a < b)") == [("<", "<=")]


def test_negative_one():
    assert changes("val x = -1") == [("-", ""), ("1", "0")]


def test_range_is_in_bytes():
    source = 'fun f() = "año" + 1\n'
    data = source.encode("utf-8")

    plus = SPEC.read(data).sites[0]

    assert (plus.start, plus.end) == (data.index(b"+"), data.index(b"+") + 1)
    assert plus.start != source.index("+")


def test_blanked_annotation_keeps_offsets():
    source = """
@Composable
fun Frame(content: @Composable () -> Unit, slot: @Composable (() -> Unit)? = null) {
    if (slot != null) slot()
}
"""
    assert sites(source) == [("!=", "==", "Frame")]


def test_annotation_argument_is_no_site():
    assert sites("@Preview(widthDp = 1)\nfun p() = 0\n") == [("0", "1", "p")]


def test_site_function():
    source = """
class Board(val size: Int = 1) {
    init { check(size > 0) }
    val half: Int get() = size / 2
    val full = size * 1
    constructor(a: Int, b: Int) : this(a + b)

    fun open(): Boolean {
        fun inner() = size - 1
        val pick = { n: Int -> n + 1 }
        return true
    }

    abstract fun shut(): Int
}

fun String.shout(): Int = length - 1

val top = { a: Int -> a + 1 }
"""
    reading = SPEC.read(source.encode("utf-8"))

    assert [(site.original, site.function.name, site.function.start_line) for site in reading.sites] == [
        ("-", "open", 8),
        ("1", "open", 8),
        ("+", "open", 8),
        ("1", "open", 8),
        ("true", "open", 8),
        ("-", "shout", 17),
        ("1", "shout", 17),
    ]
    assert {site.function.end_line for site in reading.sites if site.function.name == "open"} == {12}


def test_broken_file():
    assert SPEC.read(b"fun run() {\n    return 1\n}\n\nfun broken( {\n").has_error


def test_skip_rules(tmp_path):
    for name in [
        "src/main/kotlin/Keep.kt",
        "src/main/kotlin/com/acme/build/Builder.kt",
        "src/commonMain/kotlin/KeepToo.kt",
        "feature/src/androidMain/kotlin/Contest.kt",
        "build/generated/Generated.kt",
        "app/build/tmp/Stub.kt",
        ".gradle/cache/Cached.kt",
        ".git/objects/Tracked.kt",
        "src/commonTest/kotlin/Shared.kt",
        "src/test/kotlin/Unit.kt",
        "feature/src/androidTest/kotlin/Device.kt",
        "feature/src/testFixtures/kotlin/Fake.kt",
        "feature/testutils/Helper.kt",
        "checkout/build/src/main/kotlin/Keep.kt",
        "src/main/kotlin/FooTest.kt",
        "src/main/kotlin/FooTests.kt",
        "src/main/kotlin/FooSpec.kt",
        "build.gradle.kts",
    ]:
        write(tmp_path, name, "")

    kept = [
        "feature/src/androidMain/kotlin/Contest.kt",
        "feature/testutils/Helper.kt",
        "src/commonMain/kotlin/KeepToo.kt",
        "src/main/kotlin/Keep.kt",
        "src/main/kotlin/com/acme/build/Builder.kt",
    ]
    assert selected(tmp_path, ".") == (kept, [])
    # Every path is judged from the current directory, so a `build` folder is
    # build output whether it is walked into or named.
    assert selected(tmp_path, "checkout/build") == ([], [("checkout/build", "lies in build output")])
    assert selected(tmp_path, "src/test") == ([], [("src/test", "is test code")])
    assert selected(tmp_path, "src/main/kotlin/FooTest.kt") == ([], [("src/main/kotlin/FooTest.kt", "is test code")])
    # The current directory's own name is a possible `src` parent, never a reason to leave code out.
    assert selected(tmp_path / "checkout/build", ".") == (["src/main/kotlin/Keep.kt"], [])


def test_a_function_without_a_site_is_read():
    reading = SPEC.read(b"fun label(x: String) = x\n\nfun total(a: Int, b: Int) = a + b\n")

    assert {site.function.name for site in reading.sites} == {"total"}

    assert [(function.name, function.start_line, function.end_line) for function in reading.functions] == [
        ("label", 1, 1),
        ("total", 3, 3),
    ]
