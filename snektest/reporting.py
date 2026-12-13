"""Adapters for reporting test run progress and completion."""

lazy from dataclasses import replace
lazy from typing import Protocol

lazy from snektest._rerun import DEFAULT_RERUN_INVOCATION, RerunInvocation
lazy from snektest.models import PassedResult, RunResult, TestResult
lazy from snektest.presenter import (
    console,
    print_error,
    print_run_teardowns,
    print_slowest_tests,
    print_summary,
    print_test_result,
)


class RunReporter(Protocol):
    """Interface for observing test execution without owning execution.

    `run_tests` owns execution, fixture teardown, and debugging. A reporter owns
    presentation side effects. Keeping that seam small lets command-line runs
    print progress while programmatic and JSON runs stay machine-readable.
    """

    retain_passed_output: bool
    """Whether completed passing results must keep their captured output."""

    def test_finished(self, test_result: TestResult) -> None:
        """Observe one completed test result before retention policy is applied."""

    def run_finished(self, run_result: RunResult) -> None:
        """Observe one normalized result after all fixture teardown."""


def result_for_retention(
    reporter: RunReporter,
    test_result: TestResult,
) -> TestResult:
    """Drop clean passing output after a reporter has consumed the full result."""
    if (
        reporter.retain_passed_output
        or not isinstance(test_result.result, PassedResult)
        or test_result.fixture_teardown_failures
    ):
        return test_result
    return replace(
        test_result,
        captured_output="",
        fixture_teardown_output=None,
    )


def _is_unremarkable_pass(result: TestResult) -> bool:
    outcome = result.result
    return isinstance(outcome, PassedResult) and not (
        outcome.measurements
        or outcome.benchmarks
        or outcome.benchmark_comparisons
        or result.fixture_teardown_failures
        or result.warnings
        or result.retained_directories
        or result.background_failures
    )


class ConsoleRunReporter:
    """Reporter adapter that renders the human-readable console output."""

    def __init__(
        self,
        *,
        durations: int | None = None,
        retain_passed_output: bool = False,
        rerun: RerunInvocation = DEFAULT_RERUN_INVOCATION,
        verbose: bool = False,
        order_replay: str | None = None,
    ) -> None:
        self._durations: int | None = durations
        self._rerun: RerunInvocation = rerun
        self._verbose: bool = verbose
        self._order_replay: str | None = order_replay
        self.retain_passed_output: bool = retain_passed_output

    def _print_order_replay(self, *, actionable: bool) -> None:
        if actionable and self._order_replay is not None:
            console.out(f"Replay order: {self._order_replay}", highlight=False)
            self._order_replay = None

    def test_finished(self, test_result: TestResult) -> None:
        if self._verbose or not _is_unremarkable_pass(test_result):
            print_test_result(test_result, rerun=self._rerun)
        if self._order_replay is not None:
            self._print_order_replay(actionable=test_result.is_actionable_failure)

    def run_finished(self, run_result: RunResult) -> None:
        if not self._verbose and run_result.total_tests == 1:
            (only_result,) = run_result.test_results
            if _is_unremarkable_pass(only_result):
                print_test_result(only_result, rerun=self._rerun)
        print_run_teardowns(run_result)
        self._print_order_replay(
            actionable=bool(
                run_result.session_teardown_failed or run_result.run_teardown_failed
            )
        )
        if self._durations is not None:
            print_slowest_tests(run_result, count=self._durations)
        for result in run_result.test_results:
            directories = result.retained_directories
            if len(directories) > 1:
                print_error(
                    f"Retained temporary directories ({len(directories)}) for {result.name}:",
                    soft_wrap=True,
                )
                for directory in directories:
                    print_error(
                        f"  {directory.path} ({directory.scope}, {directory.reason})",
                        soft_wrap=True,
                    )
            elif directories:
                directory = directories[0]
                print_error(
                    f"Retained temporary directory ({directory.scope}, {directory.reason}): {directory.path}",
                    soft_wrap=True,
                )
        for directory in run_result.retained_directories:
            if directory.scope != "session":
                continue
            print_error(
                f"Retained temporary directory ({directory.scope}, {directory.reason}): {directory.path}",
                soft_wrap=True,
            )
        print_summary(run_result)


class NullRunReporter:
    """Reporter adapter for callers that need structured results only."""

    def __init__(self, *, retain_passed_output: bool = True) -> None:
        self.retain_passed_output: bool = retain_passed_output

    def test_finished(self, test_result: TestResult) -> None:
        _ = test_result

    def run_finished(self, run_result: RunResult) -> None:
        _ = run_result


class DeferredRunReporter:
    """Show test progress immediately but delay the final run summary."""

    def __init__(self, reporter: RunReporter) -> None:
        self._reporter: RunReporter = reporter
        self._run_finished: RunResult | None = None
        self.retain_passed_output: bool = reporter.retain_passed_output

    def test_finished(self, test_result: TestResult) -> None:
        self._reporter.test_finished(test_result)

    def run_finished(self, run_result: RunResult) -> None:
        self._run_finished = run_result

    def finish(self) -> None:
        """Emit the final summary after any post-run persistence succeeds."""
        run_finished = self._run_finished
        if run_finished is None:
            return
        self._reporter.run_finished(run_finished)


__all__ = [
    "ConsoleRunReporter",
    "DeferredRunReporter",
    "NullRunReporter",
    "RunReporter",
]
