"""Text mismatch diagnostics through helpers and collected native assertions."""

lazy from textwrap import dedent

lazy from snektest import (
    AssertionFailure,
    assert_eq,
    assert_in,
    assert_not_in,
    assert_raises,
    cases,
    test,
)
lazy from testutils.fixtures import tmp_dir_fixture
lazy from testutils.helpers import create_test_file, run_test_subprocess


def _mismatch(actual: object, expected: object) -> str:
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)
    return str(caught.exception)


@test(mark="fast")
def test_plain_appended_line_does_not_replace_preceding_line() -> None:
    message = _mismatch("first\nold\nnew", "first\nold")
    assert_in(
        "--- expected\n+++ actual\n@@ -1,2 +1,3 @@\n first\n old\n+new",
        message,
    )
    assert_not_in("-old", message)
    assert_not_in("Final line ending", message)


@test(mark="fast")
def test_nested_diff_makes_trailing_spaces_visible() -> None:
    message = _mismatch(
        {"entries": ["net=24.00 USD  \ngross=25.00 USD\n"]},
        {"entries": ["net=24.00 USD \ngross=25.00 USD\n"]},
    )
    assert_in("At $['entries'][0]", message)
    assert_in("--- expected\n+++ actual", message)
    assert_in("-'net=24.00 USD '\n+'net=24.00 USD  '", message)


@cases(mark="fast")
def test_changed_content_keeps_unusual_line_endings_visible(boundary: str) -> None:
    message = _mismatch(f"header{boundary}count=3\n", "header\ncount=2\n")
    assert_in("-'header\\n'", message)
    assert_in("+" + repr("header" + boundary), message)
    assert_in("-'count=2\\n'", message)
    assert_in("+'count=3\\n'", message)


test_changed_content_keeps_unusual_line_endings_visible.case("crlf", "\r\n")
test_changed_content_keeps_unusual_line_endings_visible.case("cr", "\r")
test_changed_content_keeps_unusual_line_endings_visible.case("unicode", "\u2028")


@test(mark="fast")
def test_changed_content_keeps_eof_newline_difference_visible() -> None:
    message = _mismatch("header\ncount=3", "header\ncount=2\n")
    assert_in("Final line ending: actual '<end>', expected '\\n'", message)
    assert_in("-count=2\n+count=3", message)


@test(mark="fast")
def test_mixed_line_ending_only_change_keeps_character_context() -> None:
    message = _mismatch("header\r\nfirst\nsecond\r\n", "header\nfirst\nsecond\r\n")
    assert_in("First difference at character 6 (0-based)", message)
    assert_in(r"'header\r\nfirst\nsecond\r\n'", message)
    assert_in(r"'header\nfirst\nsecond\r\n'", message)
    assert_not_in("--- expected", message)


@test(mark="fast")
def test_clipped_line_keeps_first_mismatch_before_later_hunk() -> None:
    common = "x" * 256
    message = _mismatch(common + "A\nactual", common + "B\nexpected")
    assert_in("First difference at character 256 (0-based)", message)
    assert_in(r"xA\nactual'", message)
    assert_in(r"xB\nexpected'", message)
    assert_in("-expected\n+actual", message)
    assert_in("Comparison truncated: multiline diff limits reached.", message)


@test(mark="fast")
def test_unicode_line_limit_uses_same_boundaries_as_diff() -> None:
    common = "\u2028".join(str(i) for i in range(199)) + "\u2028"
    exact_limit = _mismatch(common + "A", common + "B")
    assert_in("-'B'\n+'A'", exact_limit)
    assert_not_in("truncated", exact_limit)

    over_limit = _mismatch(common + "A\u2028tail", common + "B\u2028tail")
    assert_in("-'B\\u2028'\n+'A\\u2028'", over_limit)
    assert_in("Comparison truncated: multiline diff limits reached.", over_limit)


@test(mark="fast")
def test_diff_output_limit_counts_header_and_hunk_lines() -> None:
    message = _mismatch("actual\n" * 70, "expected\n" * 70)
    lines = message.splitlines()
    start = lines.index("--- expected")
    end = lines.index("Comparison truncated: multiline diff limits reached.")
    assert_eq(end - start, 80)


@test(mark="slow")
def test_native_worker_reports_controls_as_escaped_text() -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent(r"""
        from snektest import test

        @test
        def test_report():
            assert {"body": "start\n\x1b[31mred\x00"} == {"body": "start\nplain"}
        """),
    )
    result = run_test_subprocess(path, "--workers", "1", "--no-cache", timeout=20)
    assert_eq(result["returncode"], 1, msg=result["stdout"])
    assert_eq(result["failed"], 1)
    message = result["tests"][0]["exception"]["message"]
    assert_in("At $['body']", message)
    assert_in("-'plain'\n+" + r"'\x1b[31mred\x00'", message)
    assert_not_in("\x1b", message)
    assert_not_in("\x00", message)


@test(mark="fast")
def test_moving_a_break_or_inserting_blank_lines_changes_the_diff() -> None:
    assert_in("-a\n-bc\n+ab\n+c", _mismatch("ab\nc", "a\nbc"))
    blank = _mismatch("a\n\nb", "a\nb")
    assert_in("--- expected\n+++ actual", blank)
    assert_in(" a\n+\n b", blank)
    assert_in("--- expected\n+++ actual", _mismatch("\n", "\n\n"))
