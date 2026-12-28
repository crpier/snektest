from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import TracebackType

from rich.console import Console

from snektest import (
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_not_in,
    cases,
    test,
)
from snektest._rerun import DEFAULT_RERUN_INVOCATION
from snektest.diagnostics import snapshot_exception
from snektest.models import (
    AssertionFailure,
    BackgroundFailure,
    DiagnosticFrame,
    ErrorResult,
    ExceptionDiagnostic,
    ExpectedFailureResult,
    FailedResult,
    PassedResult,
    RunResult,
    SkippedResult,
    TeardownFailure,
    TestName,
    TestResult,
    UnexpectedPassResult,
)
from snektest.presenter import print_test_result_to_console
from snektest.presenter.diff import render_assertion_failure, render_dict_diff
from snektest.presenter.errors import print_run_teardowns
from snektest.presenter.summary import print_summary
from snektest.presenter.traceback import render_traceback


def _traceback_from_exception(exc: BaseException) -> TracebackType:
    try:
        raise exc
    except type(exc) as e:
        return assert_is_not_none(e.__traceback__)


def _diagnostic_from_exception(exc: BaseException) -> ExceptionDiagnostic:
    return snapshot_exception(type(exc), exc, _traceback_from_exception(exc))


def _completed_run(test_results: list[TestResult]) -> RunResult:
    return RunResult.from_execution(
        run_teardown_failures=[],
        run_teardown_output=None,
        run_teardown_warnings=(),
        session_teardown_failures=[],
        session_teardown_output=None,
        session_teardown_warnings=(),
        test_results=test_results,
        total_duration=0.0,
    )


def _completed_run_with_index(result: TestResult) -> RunResult:
    other = replace(
        result,
        name=TestName(
            file_path=Path("x.py"), func_name="other_problem", params_part=""
        ),
        result=UnexpectedPassResult(reason="reason printed with the result"),
    )
    return _completed_run([result, other])


@cases
def test_print_test_result_includes_each_captured_output_once(
    *,
    body_failed: bool,
) -> None:
    console = Console(record=True, width=40)
    exception = _diagnostic_from_exception(RuntimeError("boom"))
    teardown_exception = _diagnostic_from_exception(ValueError("teardown boom"))
    body_output = "captured " * 10 + "body sentinel"
    teardown_output = "teardown " * 10 + "teardown sentinel"
    result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="t", params_part=""),
        duration=0.0,
        result=FailedResult(exception=exception) if body_failed else PassedResult(),
        markers=(),
        captured_output=body_output,
        fixture_teardown_failures=(TeardownFailure(teardown_exception, "release"),),
        fixture_teardown_output=teardown_output,
        warnings=(),
    )

    print_test_result_to_console(console, result)

    text = console.export_text()
    assert_eq(text.count("Rerun: "), 1)
    assert_eq(text.count("x.py::t ... "), 1)
    assert_in("FIXTURE TEARDOWN FAILED: release", text)
    assert_in("ValueError: teardown boom", text)
    assert_eq(text.count(f"Captured output:\n{body_output}"), 1)
    assert_eq(
        text.count(f"Captured output from fixture teardowns:\n{teardown_output}"), 1
    )


test_print_test_result_includes_each_captured_output_once.case(
    "body-passed", body_failed=False
)
test_print_test_result_includes_each_captured_output_once.case(
    "body-failed", body_failed=True
)


@test()
def test_print_session_teardown_alone_keeps_output() -> None:
    console = Console(record=True, width=30)
    failure = TeardownFailure(
        _diagnostic_from_exception(RuntimeError("boom")), "closing_the_session_fixture"
    )
    run_result = RunResult.from_execution(
        run_teardown_failures=[],
        run_teardown_output=None,
        run_teardown_warnings=(),
        session_teardown_failures=[failure],
        session_teardown_output="session-out",
        session_teardown_warnings=(),
        test_results=[],
        total_duration=0.0,
    )

    print_run_teardowns(console, run_result)
    print_summary(console, run_result)

    text = console.export_text()
    assert_in("Session fixture teardown: closing_the_session_fixture", text)
    assert_in("RuntimeError: boom", text)
    assert_in("Output from session fixture teardowns\nsession-out", text)
    assert_in("1 session fixture teardown failed, 0 passed", text)
    assert_not_in("Rerun: ", text)
    assert_not_in("SUMMARY", text)


@test()
def test_print_test_result_includes_supplemental_background_failure() -> None:
    console = Console(record=True)
    primary = _diagnostic_from_exception(AssertionFailure("body failed"))
    background = _diagnostic_from_exception(RuntimeError("thread failed"))
    result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="t", params_part=""),
        duration=0.0,
        result=FailedResult(exception=primary),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
        background_failures=(
            BackgroundFailure(
                exception=background,
                label="worker",
                origin="thread",
            ),
        ),
    )

    print_test_result_to_console(console, result)
    output = console.export_text()

    assert_in("Background thread failure (worker)", output)
    assert_in("thread failed", output)


@test()
def test_print_test_result_separates_multiple_failed_tests_with_blank_line() -> None:
    console = Console(record=True)
    first_exception = _diagnostic_from_exception(RuntimeError("one"))
    second_exception = _diagnostic_from_exception(RuntimeError("two"))

    first_result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="first", params_part=""),
        duration=0.0,
        result=FailedResult(exception=first_exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )
    second_result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="second", params_part=""),
        duration=0.0,
        result=FailedResult(exception=second_exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_test_result_to_console(console, first_result)
    print_test_result_to_console(console, second_result)

    assert_in(
        "RuntimeError: one\n\nx.py::second ... FAIL (0.00s)",
        console.export_text(),
    )


@test()
def test_print_test_result_soft_wraps_long_names() -> None:
    console = Console(record=True, width=40)
    result = TestResult(
        name=TestName(
            file_path=Path("test_example_wrapping.py"),
            func_name="test_with_really_long_name_that_wont_fit_in_a_single_line",
            params_part="at expiry",
        ),
        duration=0.0,
        result=PassedResult(),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_test_result_to_console(console, result)

    text = console.export_text()
    assert_in(
        "test_with_really_long_name_that_wont_fit_in_a_single_line[at expiry] ... OK (0.00s)",
        text,
    )
    assert_eq(text.count("\n"), 1)


@test()
def test_print_failed_result_preserves_long_selector_and_rerun() -> None:
    console = Console(record=True, width=40)
    exception = _diagnostic_from_exception(RuntimeError("boom"))
    result = TestResult(
        name=TestName(
            file_path=Path("test_example_wrapping.py"),
            func_name="test_with_really_long_name_that_wont_fit_in_a_single_line",
            params_part="with spaces",
            registration_line=29,
        ),
        duration=0.0,
        result=FailedResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_test_result_to_console(console, result)

    text = console.export_text()
    assert_in(f"{result.name} ... FAIL (0.00s)\n", text)
    assert_in(f"Case: {result.name.file_path}:29\n", text)
    command = DEFAULT_RERUN_INVOCATION.command(str(result.name))
    assert_in(f"Rerun: {command}\n", text)


@test()
def test_print_summary_soft_wraps_long_names() -> None:
    console = Console(record=True, width=40)
    exception = _diagnostic_from_exception(RuntimeError("boom"))
    result = TestResult(
        name=TestName(
            file_path=Path("test_example_wrapping.py"),
            func_name="test_with_really_long_name_that_wont_fit_in_a_single_line",
            params_part="",
        ),
        duration=0.0,
        result=FailedResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_summary(console, _completed_run_with_index(result))

    text = console.export_text()
    assert_in(f"FAILED {result.name} - RuntimeError: boom", text)
    assert_in("XPASS x.py::other_problem", text)
    assert_not_in("reason printed with the result", text)


@test()
def test_print_summary_error_without_message() -> None:
    console = Console(record=True)
    exception = _diagnostic_from_exception(RuntimeError(""))

    result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="e", params_part=""),
        duration=0.0,
        result=ErrorResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_summary(console, _completed_run_with_index(result))
    assert_in(f"ERROR {result.name}\n", console.export_text())


@test()
def test_print_summary_uses_one_line_exception_messages() -> None:
    console = Console(record=True)
    exception = _diagnostic_from_exception(RuntimeError("first line\nsecond line"))
    result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="e", params_part=""),
        duration=0.0,
        result=ErrorResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_summary(console, _completed_run_with_index(result))

    text = console.export_text()
    assert_in("ERROR x.py::e - RuntimeError: first line", text)
    assert_not_in("second line", text)


@test()
def test_print_summary_truncates_long_exception_messages() -> None:
    console = Console(record=True, width=80)
    long_message = "x" * 200
    exception = _diagnostic_from_exception(RuntimeError(long_message))
    result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="f", params_part=""),
        duration=0.0,
        result=FailedResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_summary(console, _completed_run_with_index(result))

    failed_lines = [
        line for line in console.export_text().splitlines() if line.startswith("FAILED")
    ]
    assert_eq(len(failed_lines), 1)
    assert_in("…", failed_lines[0])
    assert_not_in("x" * 100, failed_lines[0])


@test()
def test_print_summary_keeps_warnings_without_index_for_single_failure() -> None:
    console = Console(record=True)

    passed = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="p", params_part=""),
        duration=0.0,
        result=PassedResult(),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=("warning",),
    )

    exception = _diagnostic_from_exception(RuntimeError(""))
    failed = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="f", params_part=""),
        duration=0.0,
        result=FailedResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_summary(console, _completed_run([passed, failed]))
    text = console.export_text()
    assert_in("WARNINGS", text)
    assert_in("warning\n", text)
    assert_in("1 failed, 1 passed", text)
    assert_not_in("SUMMARY", text)


@test()
def test_print_summary_indexes_a_single_group_but_not_skip_or_xfail() -> None:
    console = Console(record=True, width=30)
    exception = _diagnostic_from_exception(
        ExceptionGroup("group", [RuntimeError("failure text"), OSError("other")])
    )
    failed = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="grouped", params_part=""),
        duration=0.0,
        result=ErrorResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )
    skipped = replace(
        failed,
        name=TestName(file_path=Path("x.py"), func_name="skipped", params_part=""),
        result=SkippedResult(reason="missing resource"),
    )
    expected_failure = replace(
        failed,
        name=TestName(
            file_path=Path("x.py"), func_name="known_failure", params_part=""
        ),
        result=ExpectedFailureResult(reason="known bug", exception=exception),
    )

    print_summary(console, _completed_run([skipped, expected_failure]))
    assert_not_in("SUMMARY", console.export_text())

    print_summary(console, _completed_run([skipped, failed, expected_failure]))
    text = console.export_text()
    assert_in("SUMMARY", text)
    assert_in("ERROR x.py::grouped - RuntimeError, OSError: failure text", text)
    assert_not_in("x.py::skipped", text)
    assert_not_in("x.py::known_failure", text)


# --- Finding 1: markup injection in exception messages (traceback.py) ---
@test()
def test_render_traceback_preserves_markup_chars_in_exception_message() -> None:
    """A message containing Rich markup must render literally, not crash or vanish.

    `[/]` currently raises MarkupError (aborting the whole report) and `[bold red]`
    is silently swallowed, because the message is interpolated into a
    markup-enabled `console.print`.
    """
    console = Console(record=True, width=80)
    message = "boom [/] and [bold red] stay literal"
    exception = _diagnostic_from_exception(RuntimeError(message))

    render_traceback(console, exception)

    assert_in(message, console.export_text())


# --- Finding 5: long source lines cropped with no ellipsis (traceback.py) ---
@test()
def test_render_traceback_does_not_crop_long_source_line() -> None:
    """The failing source statement must remain fully visible (wrapped), not cropped."""
    console = Console(record=True, width=40)
    long_line = "    assert_eq(" + "a" * 60 + ', msg="TAIL_SENTINEL")'
    exception = ExceptionDiagnostic(
        frames=(
            DiagnosticFrame(
                filename="test_wrapping.py",
                function_name="test_failure",
                lineno=1,
                source_line=long_line,
            ),
        ),
        message="boom",
        qualified_type_name="RuntimeError",
        type_name="RuntimeError",
    )

    render_traceback(
        console,
        exception,
        show_exception_line=False,
    )

    assert_in("TAIL_SENTINEL", console.export_text())


# --- Finding 2: summary detail vanishes behind a long name (summary.py) ---
@test()
def test_print_summary_keeps_detail_when_name_is_long() -> None:
    """A short diagnostic must survive even when the test name is very long.

    Budgeting the detail against width-minus-name drives the remaining budget to
    <=1, collapsing every diagnostic to a bare `…` even at wide terminals.
    """
    console = Console(record=True, width=120)
    long_name = TestName(
        file_path=Path(
            "/home/user/projects/deeply/nested/package/subpackage/module/test_a_module.py"
        ),
        func_name="test_a_scenario_with_a_fairly_descriptive_and_long_function_name",
        params_part="",
    )
    exception = _diagnostic_from_exception(RuntimeError("SENTINEL_DETAIL"))
    result = TestResult(
        name=long_name,
        duration=0.0,
        result=FailedResult(exception=exception),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )

    print_summary(console, _completed_run_with_index(result))

    assert_in("SENTINEL_DETAIL", console.export_text())


# --- Finding 4: diff ignores console width, hardcodes pprint width=80 (diff.py) ---
@test()
def test_render_dict_diff_uses_console_width() -> None:
    """Diffs must reflow to the actual terminal width, not a hardcoded 80 columns."""
    console = Console(record=True, width=120)
    actual = {f"key{i}": i for i in range(8)}
    expected = {f"key{i}": i + 1 for i in range(8)}

    render_dict_diff(console, actual, expected)

    # At width=120 this 88-char dict fits one line; hardcoded width=80 wraps it.
    one_line = "{'key0': 0, 'key1': 1, 'key2': 2, 'key3': 3, 'key4': 4, 'key5': 5, 'key6': 6, 'key7': 7}"
    assert_in(one_line, console.export_text())


# --- Finding 4: boundary-width diff line must not wrap and detach its marker ---
@test()
def test_render_dict_diff_keeps_marker_attached_at_width_boundary() -> None:
    """ndiff marker/caret lines must stay attached to the content they annotate.

    Each printed line is the 8-char ``E       `` prefix plus ndiff's own 2-char
    ``- ``/``? `` marker plus the pformat content. Budgeting pformat to
    ``console.width - 8`` (ignoring the 2-char marker) lets a boundary line print
    at ``width + 2``; Rich then wraps it and the trailing fragment plus its
    ``? ^`` caret detach onto lines with no ``E`` prefix. The dict below has a
    51-char single-line repr at ``width=60`` so it lands exactly in that
    off-by-2 window.
    """
    width = 60
    console = Console(record=True, width=width)
    actual = {"k0xxxxxx": 0, "k1": 1, "k2": 2, "k3": 3, "k4": 4}
    expected = {"k0xxxxxx": 9, "k1": 1, "k2": 2, "k3": 3, "k4": 4}

    render_dict_diff(console, actual, expected)

    # Every non-empty diff line must carry the "E" prefix; an orphaned
    # continuation line (starting with the wrapped pformat content) means the
    # marker detached.
    orphans = [
        line
        for line in console.export_text().splitlines()
        if line and not line.startswith("E")
    ]
    assert_eq(orphans, [])


# --- Finding 6: redundant repr blob above multiline string diff (diff.py) ---
@test()
def test_render_assertion_failure_omits_repr_blob_for_multiline_strings() -> None:
    """Multiline string failures show a clean per-line diff, not a `repr != repr` blob.

    The raw blob repeats both values on one line with literal `\\n` separators,
    duplicating the diff that follows.
    """
    console = Console(record=True, width=80)
    actual = "line one\nline two"
    expected = "line one\nline three"
    exc = AssertionFailure(
        f"{actual!r} != {expected!r}", actual=actual, expected=expected
    )

    render_assertion_failure(console, exc)

    text = console.export_text()
    assert_not_in("\\n", text)
    assert_in("line three", text)


@test()
def test_render_traceback_handles_empty_frame_snapshot() -> None:
    console = Console(record=True)
    exception = ExceptionDiagnostic(
        frames=(),
        message="x",
        qualified_type_name="RuntimeError",
        type_name="RuntimeError",
    )

    render_traceback(console, exception, show_exception_line=False)

    assert_eq(console.export_text(), "")
    render_traceback(console, exception)
    assert_eq(console.export_text(), "RuntimeError: x\n")


@test()
def test_render_traceback_handles_frame_without_source() -> None:
    console = Console(record=True)
    exception = ExceptionDiagnostic(
        frames=(
            DiagnosticFrame(
                filename="missing.py",
                function_name="test_missing",
                lineno=10,
                source_line=None,
            ),
        ),
        message="x",
        qualified_type_name="RuntimeError",
        type_name="RuntimeError",
    )

    render_traceback(console, exception)

    text = console.export_text()
    assert_in("Traceback (most recent call last):", text)
    assert_in('File "missing.py", line 10, in test_missing', text)


@test()
def test_render_traceback_includes_cause_group_members_and_notes() -> None:
    console = Console(record=True)
    root = ValueError("root")
    root.add_note("root note")
    _ = _traceback_from_exception(root)
    grouped = ExceptionGroup("group", [TypeError("member")])
    grouped.__cause__ = root
    grouped.__suppress_context__ = True
    exception = snapshot_exception(
        type(grouped),
        grouped,
        _traceback_from_exception(grouped),
    )

    render_traceback(console, exception)

    rendered = console.export_text()
    assert_in("ValueError: root", rendered)
    assert_in("root note", rendered)
    assert_in("direct cause", rendered)
    assert_in("ExceptionGroup: group (1 sub-exception)", rendered)
    assert_in("TypeError: member", rendered)


@test()
def test_multiline_diff_pairs_wrapped_rows_with_cell_markers() -> None:
    console = Console(record=True, width=24)
    render_assertion_failure(
        console,
        AssertionFailure(
            "comparison",
            actual="same\n1234567890123日本e\u0301a!\nabcdefghijklmnopAx",
            expected="same\n1234567890123日本e\u0301b!\nabcdefghijklmnopBx",
        ),
    )
    rows = console.export_text().splitlines()
    assert_eq(
        rows[1:],
        [
            "E         same",
            "E       - 1234567890123",
            "E       - 日本e\u0301b!",
            "E       ?      ^",
            "E       + 1234567890123",
            "E       + 日本e\u0301a!",
            "E       ?      ^",
            "E       - abcdefghijklmn",
            "E       - opBx",
            "E       ?   ^",
            "E       + abcdefghijklmn",
            "E       + opAx",
            "E       ?   ^",
        ],
    )


@test()
def test_structured_assertion_prefixes_continuations_and_marks_wide_change() -> None:
    console = Console(record=True, width=30)
    render_assertion_failure(
        console,
        AssertionFailure(
            "long headline " * 4,
            actual={"a": "日本語丙"},
            expected={"a": "日本語乙"},
        ),
    )
    text = console.export_text()
    for row in text.splitlines():
        if row:
            assert_eq(row[:8], "E       ")
    assert_in("E       - {'a': '日本語乙'}\nE       ?              ^^", text)


@test()
def test_source_tabs_use_same_cells_in_plain_and_highlighted_tracebacks() -> None:
    exception = ExceptionDiagnostic(
        frames=(
            DiagnosticFrame(
                filename="test_tabs.py",
                function_name="test_tabs",
                lineno=1,
                source_line="\tassert x\t# comment",
            ),
        ),
        message="boom",
        qualified_type_name="RuntimeError",
        type_name="RuntimeError",
    )
    for color in (False, True):
        console = Console(
            record=True, width=80, force_terminal=color, no_color=not color
        )
        render_traceback(console, exception)
        assert_in("        assert x    # comment", console.export_text())


@test()
def test_summary_retains_combining_marks_and_budgets_wide_text_in_cells() -> None:
    console = Console(record=True, width=66)
    result = TestResult(
        name=TestName(file_path=Path("x.py"), func_name="f", params_part=""),
        duration=0.0,
        result=FailedResult(
            exception=_diagnostic_from_exception(
                RuntimeError("日" * 22 + "e\u0301" * 5)
            )
        ),
        markers=(),
        captured_output="",
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        warnings=(),
    )
    print_summary(console, _completed_run_with_index(result))
    assert_in("RuntimeError: " + "日" * 22 + "e\u0301…", console.export_text())


@test()
def test_diff_spanning_a_wrap_keeps_both_parts_marked_after_tab() -> None:
    console = Console(record=True, width=21)
    render_assertion_failure(
        console,
        AssertionFailure(
            "comparison",
            actual="same\nabc日本\tXYabc3end",
            expected="same\nabc日本\tXYZ123end",
        ),
    )
    assert_in(
        "E       - abc日本 XYZ\n"
        "E       ?           ^\n"
        "E       - 123end\n"
        "E       ? ^^\n",
        console.export_text(),
    )
