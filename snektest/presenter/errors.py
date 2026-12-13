from __future__ import annotations

lazy from rich.console import Console

lazy from snektest._rerun import RerunInvocation
lazy from snektest.models import (
    BackgroundFailure,
    ErrorResult,
    ExceptionDiagnostic,
    FailedResult,
    RunResult,
    TeardownFailure,
    TestResult,
)
lazy from snektest.presenter.diff import render_assertion_failure
lazy from snektest.presenter.traceback import render_exception_notes, render_traceback


def _print_optional_output(console: Console, *, title: str, output: str | None) -> None:
    if output is not None and output:
        console.print()
        console.out(title, style="yellow", highlight=False)
        console.out(output, highlight=False)


def _print_rerun(console: Console, result: TestResult, rerun: RerunInvocation) -> None:
    name = result.name
    if name.registration_line is not None:
        console.out(f"Case: {name.file_path}:{name.registration_line}", highlight=False)
    console.out(f"Rerun: {rerun.command(str(name))}", highlight=False)


def _print_background_failure(console: Console, failure: BackgroundFailure) -> None:
    console.print()
    origin = failure.origin.replace("_", " ")
    console.out(
        f"Background {origin} failure ({failure.label}):",
        style="bold dark_orange",
        highlight=False,
    )
    render_traceback(console, failure.exception)


def _print_body_exception(console: Console, exception: ExceptionDiagnostic) -> None:
    if exception.assertion is not None:
        render_traceback(console, exception, show_exception_line=False)
        render_assertion_failure(console, exception.assertion)
        render_exception_notes(console, exception)
    else:
        render_traceback(console, exception)


def print_test_details(
    console: Console, result: TestResult, rerun: RerunInvocation
) -> None:
    """Print all actionable details immediately below the test's status line."""
    if result.is_actionable_failure:
        _print_rerun(console, result, rerun)

    outcome = result.result
    primary = (
        outcome.exception if isinstance(outcome, (FailedResult, ErrorResult)) else None
    )
    if primary is not None:
        _print_body_exception(console, primary)

    for failure in result.background_failures:
        if failure.exception != primary:
            _print_background_failure(console, failure)

    for failure in result.fixture_teardown_failures:
        console.print()
        console.out(
            f"FIXTURE TEARDOWN FAILED: {failure.fixture_name}",
            style="bold red",
            highlight=False,
        )
        render_traceback(console, failure.exception)

    _print_optional_output(
        console, title="Captured output:", output=result.captured_output
    )
    _print_optional_output(
        console,
        title="Captured output from fixture teardowns:",
        output=result.fixture_teardown_output,
    )
    console.print()


def _print_teardown_failures(
    console: Console, scope: str, failures: list[TeardownFailure]
) -> None:
    for failure in failures:
        console.print()
        console.out(
            f"{scope} fixture teardown: {failure.fixture_name}",
            style="bold red",
            highlight=False,
        )
        render_traceback(console, failure.exception)


def print_run_teardowns(console: Console, result: RunResult) -> None:
    """Print fixture diagnostics that cannot be attributed to an individual test."""
    _print_teardown_failures(console, "Session", result.session_teardown_failures)
    _print_teardown_failures(console, "Run", result.run_teardown_failures)

    if (
        result.failed
        or result.errors
        or result.unexpected_passes
        or result.fixture_teardown_failed
        or result.session_teardown_failed
    ):
        _print_optional_output(
            console,
            title="Output from session fixture teardowns",
            output=result.session_teardown_output,
        )
    failed_setup_output = result._failed_run_fixture_setup_output  # noqa: SLF001 -- console-only data
    if result.run_teardown_failed:
        _print_optional_output(
            console,
            title="Output from run fixture lifecycle",
            output=result.run_teardown_output,
        )
    elif failed_setup_output is not None:
        _print_optional_output(
            console,
            title="Output from failed run fixture setup",
            output=failed_setup_output,
        )
    if (
        result.session_teardown_failed
        or result.run_teardown_failed
        or failed_setup_output is not None
    ):
        console.print()
