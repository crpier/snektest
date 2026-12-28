from __future__ import annotations

lazy from collections.abc import Iterator
lazy from itertools import chain, islice

lazy from rich.console import Console
lazy from rich.text import Text

lazy from snektest.models import (
    ErrorResult,
    ExceptionDiagnostic,
    FailedResult,
    PassedResult,
    RunResult,
    UnexpectedPassResult,
)


def _ellipsize_summary_detail(detail: str, max_width: int) -> str:
    """Shorten only summary diagnostics, never the test name."""
    text = Text(detail)
    text.expand_tabs()
    text.truncate(max_width, overflow="ellipsis")
    return text.plain


def _print_rule(console: Console, title: str, *, style: str) -> None:
    # Rich truncates rule titles. Keep narrow-terminal section labels and counts.
    if console.width < len(title) + 4:
        console.out(title, style=style, highlight=False)
    else:
        console.rule(title, style=style)


_MAX_SUMMARY_LEAVES = 1_000
_MAX_SUMMARY_TYPES = 2


def _group_leaves(exception: ExceptionDiagnostic) -> Iterator[ExceptionDiagnostic]:
    if not exception.exceptions:
        yield exception
    for member in exception.exceptions:
        yield from _group_leaves(member)


def _summarize_exception(exception: ExceptionDiagnostic) -> str:
    """Use one message line, preferring member types to group boilerplate."""
    if exception.exceptions:
        leaves: dict[str, ExceptionDiagnostic] = {}
        # Causes and contexts explain a member but are not themselves members.
        for leaf in islice(_group_leaves(exception), _MAX_SUMMARY_LEAVES):
            leaves.setdefault(leaf.qualified_type_name, leaf)
            if len(leaves) == _MAX_SUMMARY_TYPES:
                break
        types = ", ".join(leaf.type_name for leaf in leaves.values())
        first = next(iter(leaves.values()))
        message = first.message.splitlines()[0] if first.message else ""
        return f"{types}: {message}" if message else types

    first_line = exception.message.splitlines()[0] if exception.message else ""
    return f"{exception.type_name}: {first_line}" if first_line else ""


def _print_warnings(console: Console, run_result: RunResult) -> None:
    """Print warnings retained across all phases of the run."""
    if warnings := run_result.warnings:
        console.print()
        _print_rule(console, "WARNINGS", style="bold yellow")
        for warning in warnings:
            console.out(warning, style="yellow", highlight=False)
        console.print()


type _ProblemEntry = tuple[tuple[str, str], str, str, ExceptionDiagnostic | None]


def _problem_entries(run_result: RunResult) -> Iterator[_ProblemEntry]:
    for result in run_result.test_results:
        match result.result:
            case FailedResult(exception=exception):
                yield ("FAILED", "red"), str(result.name), " - ", exception
            case ErrorResult(exception=exception):
                yield ("ERROR", "dark_orange"), str(result.name), " - ", exception
            case UnexpectedPassResult():
                yield ("XPASS", "red"), str(result.name), "", None
        for failure in result.fixture_teardown_failures:
            name = f"{result.name} - {failure.fixture_name}"
            yield ("FIXTURE TEARDOWN FAILED", "red"), name, ": ", failure.exception

    for scope, failures in (
        ("SESSION", run_result.session_teardown_failures),
        ("RUN", run_result.run_teardown_failures),
    ):
        for failure in failures:
            yield (
                (f"{scope} FIXTURE TEARDOWN FAILED", "red"),
                failure.fixture_name,
                ": ",
                failure.exception,
            )


def _problem_count(counts: RunResult) -> int:
    return (
        counts.failed
        + counts.errors
        + counts.unexpected_passes
        + counts.fixture_teardown_failed
        + counts.run_teardown_failed
        + counts.session_teardown_failed
    )


_MIN_SUMMARY_DETAIL_WIDTH = 60


def _print_problem_index(console: Console, run_result: RunResult) -> None:
    count = _problem_count(run_result)
    if not count:
        return
    problems = _problem_entries(run_result)
    first = next(problems)
    first_exception = first[3]
    if count == 1 and (first_exception is None or not first_exception.exceptions):
        return

    _print_rule(console, "SUMMARY", style="wheat1")
    for (label, style), name, separator, exception in chain((first,), problems):
        detail = _summarize_exception(exception) if exception is not None else ""
        # A long selector or a narrow terminal must not hide summary hints.
        detail_width = max(console.width - len(label) - 1, _MIN_SUMMARY_DETAIL_WIDTH)
        line = Text.assemble((label, style), " ", name)
        if detail:
            line.append(separator)
            line.append(_ellipsize_summary_detail(detail, detail_width))
        console.print(line, soft_wrap=True)
    console.print()


def _build_status_text(*, counts: RunResult) -> tuple[str, str]:
    """Build status text and set its color."""
    status_color = "red" if _problem_count(counts) else "green"
    status_text = ""
    if counts.failed > 0:
        status_text += f"{counts.failed} failed, "
    if counts.errors > 0:
        status_text += f"{counts.errors} error, "
    if counts.unexpected_passes > 0:
        status_text += f"{counts.unexpected_passes} unexpected pass, "
    if counts.skipped > 0:
        status_text += f"{counts.skipped} skipped, "
    if counts.expected_failures > 0:
        status_text += f"{counts.expected_failures} expected failure, "
    if counts.fixture_teardown_failed > 0:
        status_text += f"{counts.fixture_teardown_failed} fixture teardown failed, "
    if counts.session_teardown_failed > 0:
        status_text += (
            f"{counts.session_teardown_failed} session fixture teardown failed, "
        )
    if counts.run_teardown_failed > 0:
        status_text += f"{counts.run_teardown_failed} run fixture teardown failed, "
    status_text += f"{_passed_status(counts)} in {counts.total_duration:.2f}s"
    return status_text, f"bold {status_color}"


def _passed_status(counts: RunResult) -> str:
    if counts.fixture_teardown_failed:
        passed_with_teardown_failures = sum(
            isinstance(result.result, PassedResult)
            and bool(result.fixture_teardown_failures)
            for result in counts.test_results
        )
        if passed_with_teardown_failures:
            bodies = "body" if counts.passed == 1 else "bodies"
            return f"{counts.passed} test {bodies} passed ({passed_with_teardown_failures} with teardown failures)"
    return f"{counts.passed} passed"


def print_slowest_tests(
    console: Console,
    run_result: RunResult,
    *,
    count: int,
) -> None:
    """Render completed tests from slowest to fastest with reusable selectors."""
    slowest_tests = sorted(
        run_result.test_results,
        key=lambda test_result: (-test_result.duration, test_result.ordinal),
    )[:count]
    if not slowest_tests:
        return
    _print_rule(console, "SLOWEST TESTS", style="blue")
    for test_result in slowest_tests:
        console.print(
            f"{test_result.duration:.2f}s selector: {test_result.name}",
            highlight=False,
            markup=False,
            soft_wrap=True,
        )
    console.print()


def print_summary(console: Console, run_result: RunResult) -> None:
    """Render counts already normalized by the completed run."""
    _print_warnings(console, run_result)
    _print_problem_index(console, run_result)

    if run_result.stopped_early:
        console.print(
            f"Stopped early: {run_result.total_tests} of "
            f"{run_result.selected_tests} tests ran",
            markup=False,
            soft_wrap=True,
        )

    status_text, status_style = _build_status_text(counts=run_result)
    _print_rule(console, status_text, style=status_style)
