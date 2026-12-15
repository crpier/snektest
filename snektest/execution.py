"""Test execution, fixture teardown, debugging, and run orchestration."""

lazy import asyncio
lazy import pdb  # noqa: T100
lazy import sys
lazy import time
lazy from collections.abc import Callable, Coroutine, Sequence
lazy from contextlib import nullcontext
lazy from dataclasses import replace
lazy from pathlib import Path
lazy from types import AsyncGeneratorType, CoroutineType, GeneratorType, TracebackType
lazy from typing import Any, cast

lazy from snektest._exception_groups import walk_group_members
lazy from snektest._typing_configuration import typing_configuration
lazy from snektest.benchmark import collect_benchmarks
lazy from snektest.benchmark_baseline import BenchmarkBaseline
lazy from snektest.diagnostics import (
    LiveDiagnosticStore,
    append_diagnostic_notes,
    snapshot_exception,
    use_live_diagnostic_store,
)
lazy from snektest.fixtures import FixtureRegistry, current_registry, use_registry
lazy from snektest.memory import collect_measurements
lazy from snektest.models import (
    DEFAULT_CLEANUP_TIMEOUT_SECONDS,
    AssertionFailure,
    BackgroundFailure,
    BadRequestError,
    ErrorResult,
    ExpectedFailureResult,
    FailedResult,
    PassedResult,
    RunInfrastructureError,
    RunResult,
    RunTeardownDiagnostics,
    SkippedResult,
    TeardownFailure,
    TestCase,
    TestResult,
    TestTimeoutError,
    UnexpectedPassResult,
    UnreachableError,
    _ExpectedFailureSignal,
    _SkipSignal,
)
lazy from snektest.output import maybe_capture_output
lazy from snektest.progress import activity, case_context
lazy from snektest.reporting import (
    ConsoleRunReporter,
    RunReporter,
    result_for_retention,
)
lazy from snektest.runtime import cancelled_errors, current_backend
lazy from snektest.runtime import timeout as runtime_timeout
lazy from snektest.runtime_tasks import current_task
lazy from snektest.task_cleanup import (
    cancel_owned_tasks,
    collect_cleanup,
    task_scope,
)
lazy from snektest.thread_observation import observe_background_failures


async def _await_test_body(
    coro: Coroutine[Any, Any, object],
    timeout: float | None,  # noqa: ASYNC109
) -> object:
    """Await an async test body and return its value, optionally with a timeout.

    The timeout only fires while the body is suspended on an `await`; a test that
    never yields to the loop (sync work, or a CPU-bound coroutine) cannot be
    interrupted. A fired timeout raises `TestTimeoutError` even if the body
    swallows cancellation and returns. A `TimeoutError` the test raised itself
    is left to propagate unchanged.
    """
    if timeout is None:
        return await coro
    cancel_scope = runtime_timeout(timeout)
    value: object = None
    cancellation_traceback = None
    body_raised_timeout = False
    try:
        async with cancel_scope:
            try:
                value = await coro
            except cancelled_errors() as error:
                # Drop this wrapper's await frame; the raise below adds it back.
                cancellation_traceback = error.__traceback__
                if cancellation_traceback is not None:
                    cancellation_traceback = cancellation_traceback.tb_next
                raise
            except TimeoutError:
                # Expiry alone cannot distinguish a body error raised during unwind.
                body_raised_timeout = True
                raise
    except TimeoutError:
        if not body_raised_timeout and cancel_scope.expired():
            raise TestTimeoutError(timeout).with_traceback(
                cancellation_traceback
            ) from None
        raise
    if cancel_scope.expired():
        raise TestTimeoutError(timeout)
    return value


def _reject_test_return(kind: type[object]) -> None:
    # Read the native type name without invoking an instance or metaclass hook.
    name = type.__dict__["__name__"].__get__(kind)
    name_limit = 80
    prefix = cast("str", str.__getitem__(name, slice(name_limit + 1)))
    name = prefix if len(prefix) <= name_limit else prefix[:name_limit] + "…"
    message = f"Tests must return None, got {name}. Use assert instead of return to check a value."
    if kind is GeneratorType or kind is AsyncGeneratorType:
        message += (
            " Snektest did not run the generator body; write a test without yield."
        )
    elif kind is CoroutineType:
        message += (
            " Snektest did not await the returned coroutine; did you forget an await?"
        )
    raise TypeError(message)


def _is_assertion_failure(error: Exception) -> bool:
    if not issubclass(type(error), ExceptionGroup):
        return issubclass(type(error), AssertionFailure)

    # Inspect the original members, not the bounded diagnostic.
    group = cast("BaseExceptionGroup[BaseException]", error)
    return all(
        issubclass(type(member), (ExceptionGroup, AssertionFailure))
        for member in walk_group_members(group)
    )


def _task_leak_message(
    leaked_task_count: int, resistant_task_count: int, cleanup_timeout: float
) -> str:
    task_word = "task" if leaked_task_count == 1 else "tasks"
    message = f"async test leaked {leaked_task_count} pending {task_word}"
    if resistant_task_count:
        message += (
            f"; {resistant_task_count} resisted cancellation for {cleanup_timeout:g}s"
        )
    return message


def _task_leak_result(
    message: str,
    outcome_result: (
        PassedResult | SkippedResult | ExpectedFailureResult | UnexpectedPassResult
    ),
    task_notes: tuple[str, ...],
) -> FailedResult:
    """Build the failure reported after fixture teardown leaves tasks pending."""
    try:
        failure = AssertionFailure(message)
        for note in task_notes:
            failure.add_note(note)
        raise failure
    except AssertionFailure as error:
        traceback = error.__traceback__
        if traceback is None:
            msg = "Task leak failure had no traceback. This shouldn't be possible!"
            raise UnreachableError(msg) from None
        return FailedResult(
            exception=snapshot_exception(type(error), error, traceback),
            benchmarks=outcome_result.benchmarks,
            benchmark_comparisons=outcome_result.benchmark_comparisons,
        )


def _with_background_failures(
    test_result: TestResult,
    failures: list[BackgroundFailure],
) -> TestResult:
    """Classify newly observed failures without promoting earlier diagnostics."""
    if not failures:
        return test_result
    all_failures = (*test_result.background_failures, *failures)
    if isinstance(test_result.result, (FailedResult, ErrorResult)):
        return replace(test_result, background_failures=all_failures)

    primary = next(
        (failure for failure in failures if failure.origin != "thread_leak"),
        failures[0],
    )
    outcome = test_result.result
    if primary.origin == "thread_leak":
        result: FailedResult | ErrorResult = FailedResult(
            exception=primary.exception,
            benchmarks=outcome.benchmarks,
            benchmark_comparisons=outcome.benchmark_comparisons,
        )
    else:
        result = ErrorResult(
            exception=primary.exception,
            benchmarks=outcome.benchmarks,
            benchmark_comparisons=outcome.benchmark_comparisons,
        )
    return replace(
        test_result,
        result=result,
        background_failures=all_failures,
    )


async def execute_test(
    test_case: TestCase,
    *,
    capture_output: bool = True,
    timeout: float | None = None,  # noqa: ASYNC109
    benchmark_baseline: BenchmarkBaseline | None = None,
    exc_info_provider: Callable[
        [], tuple[object | None, object | None, TracebackType | None]
    ] = sys.exc_info,
) -> TestResult:
    """Execute one test while observing failures outside its call stack."""
    with (
        case_context(str(test_case.name), test_case.ordinal),
        activity("test") as observation,
    ):
        result = await _execute_observed_test(
            test_case,
            capture_output=capture_output,
            timeout=timeout,
            benchmark_baseline=benchmark_baseline,
            exc_info_provider=exc_info_provider,
        )
        observation.status = result.status
        return result


async def _execute_observed_test(
    test_case: TestCase,
    *,
    capture_output: bool,
    timeout: float | None,  # noqa: ASYNC109
    benchmark_baseline: BenchmarkBaseline | None,
    exc_info_provider: Callable[
        [], tuple[object | None, object | None, TracebackType | None]
    ],
) -> TestResult:
    entry_cancellations = 0
    if (
        current_backend() == "asyncio"
        and (task := asyncio.current_task()) is not None
        and task.cancelling()
    ):
        # A positive count can include both stale and undelivered requests.
        # Deliver pending cancellation before opening a case's fixture lifetime
        # or observing its body; only the remaining count is a baseline.
        await asyncio.sleep(0)
        entry_cancellations = task.cancelling()

    registry = current_registry()
    registry.start_test()
    directories = registry.temporary_directories
    test_result: TestResult | None = None
    try:
        with observe_background_failures() as background_failures:
            test_result = await _execute_test(
                test_case,
                entry_cancellations=entry_cancellations,
                capture_output=capture_output,
                timeout=timeout,
                benchmark_baseline=benchmark_baseline,
                exc_info_provider=exc_info_provider,
            )
        test_result = _with_background_failures(test_result, background_failures)
    finally:
        (
            failures,
            retained,
        ) = await directories.finish_function(
            failed=test_result is None or test_result.is_actionable_failure,
        )
    return replace(
        test_result,
        fixture_teardown_failures=(*test_result.fixture_teardown_failures, *failures),
        retained_directories=retained,
    )


async def _execute_test(  # noqa: C901, PLR0912, PLR0913, PLR0915
    test_case: TestCase,
    *,
    entry_cancellations: int,
    capture_output: bool = True,
    timeout: float | None = None,  # noqa: ASYNC109
    benchmark_baseline: BenchmarkBaseline | None = None,
    exc_info_provider: Callable[
        [], tuple[object | None, object | None, TracebackType | None]
    ] = sys.exc_info,
) -> TestResult:
    """Execute a collected test case with fixtures and output capture."""
    compare_benchmark = (
        benchmark_baseline.comparator(test_case.name)
        if benchmark_baseline is not None
        else None
    )
    bad_request: BadRequestError | None = None
    interruption: BaseException | None = None
    result: (
        PassedResult
        | SkippedResult
        | ExpectedFailureResult
        | UnexpectedPassResult
        | FailedResult
        | ErrorResult
        | None
    ) = None
    registry = current_registry()
    test_task_owner = object()
    with (
        task_scope(test_task_owner),
        maybe_capture_output(capture_output) as (output_buffer, captured_warnings),
        collect_benchmarks(compare=compare_benchmark) as benchmark_capture,
        collect_cleanup(timeout) as body_cleanup_failures,
        collect_measurements() as measurements,
    ):
        test_start = time.monotonic()
        try:
            with activity("body"):
                value: object = test_case.call()
                # Unlike isinstance (and inspect.iscoroutine), identity doesn't
                # consult a user-defined __class__ on a returned object.
                if type(value) is CoroutineType:
                    value = await _await_test_body(value, timeout)
                if value is not None:
                    kind = type(value)
                    # Don't retain the value in the error traceback or assume
                    # ownership of a returned generator or coroutine.
                    del value
                    _reject_test_return(kind)
            duration = time.monotonic() - test_start
            if test_case.expected_failure_reason is None:
                result = PassedResult(
                    measurements=tuple(measurements),
                    benchmarks=tuple(benchmark_capture.measurements),
                    benchmark_comparisons=tuple(benchmark_capture.comparisons),
                )
            else:
                result = UnexpectedPassResult(
                    reason=test_case.expected_failure_reason,
                    benchmarks=tuple(benchmark_capture.measurements),
                    benchmark_comparisons=tuple(benchmark_capture.comparisons),
                )
        except _ExpectedFailureSignal as expected_failure:
            duration = time.monotonic() - test_start
            result = ExpectedFailureResult(
                reason=expected_failure.reason,
                benchmarks=tuple(benchmark_capture.measurements),
                benchmark_comparisons=tuple(benchmark_capture.comparisons),
            )
        except _SkipSignal as skipped:
            duration = time.monotonic() - test_start
            result = SkippedResult(
                reason=skipped.reason,
                benchmarks=tuple(benchmark_capture.measurements),
                benchmark_comparisons=tuple(benchmark_capture.comparisons),
            )
        except cancelled_errors() as error:
            duration = time.monotonic() - test_start
            task = current_task()
            if task is not None and task.cancelling() > entry_cancellations:
                interruption = error
            else:
                exc_type, exc_value, traceback = exc_info_provider()
                if exc_type is None or exc_value is None or traceback is None:
                    msg = "Invalid exception info gathered. This shouldn't be possible!"
                    raise UnreachableError(msg) from None
                result = FailedResult(
                    exception=snapshot_exception(
                        cast("type[BaseException]", exc_type),
                        cast("BaseException", exc_value),
                        traceback,
                    ),
                    benchmarks=tuple(benchmark_capture.measurements),
                    benchmark_comparisons=tuple(benchmark_capture.comparisons),
                )
        except BadRequestError as error:
            duration = time.monotonic() - test_start
            bad_request = error
        except RunInfrastructureError as error:
            duration = time.monotonic() - test_start
            interruption = error
        except Exception as error:
            duration = time.monotonic() - test_start
            is_assertion = _is_assertion_failure(error)
            exc_type, exc_value, traceback = exc_info_provider()
            if exc_type is None or exc_value is None or traceback is None:
                msg = "Invalid exception info gathered. This shouldn't be possible!"
                raise UnreachableError(msg) from None
            diagnostic = snapshot_exception(
                cast("type[BaseException]", exc_type),
                cast("BaseException", exc_value),
                traceback,
            )
            benchmarks = tuple(benchmark_capture.measurements)
            comparisons = tuple(benchmark_capture.comparisons)
            if not is_assertion:
                result = ErrorResult(
                    exception=diagnostic,
                    benchmarks=benchmarks,
                    benchmark_comparisons=comparisons,
                )
            elif (reason := test_case.expected_failure_reason) is None:
                result = FailedResult(
                    exception=diagnostic,
                    benchmarks=benchmarks,
                    benchmark_comparisons=comparisons,
                )
            else:
                result = ExpectedFailureResult(
                    reason=reason,
                    exception=diagnostic,
                    benchmarks=benchmarks,
                    benchmark_comparisons=comparisons,
                )
        except BaseException as error:
            duration = time.monotonic() - test_start
            interruption = error

    with (
        task_scope(test_task_owner),
        maybe_capture_output(capture_output) as (
            fixture_teardown_buffer,
            fixture_teardown_warnings,
        ),
    ):
        fixture_teardown_failures: list[TeardownFailure] = []
        try:
            fixture_teardown_failures = await registry.teardown_function_fixtures(
                cleanup_timeout=timeout
            )
        except cancelled_errors() as error:
            if interruption is None:
                interruption = error

    fixture_teardown_output_value = fixture_teardown_buffer.getvalue() or None

    cleanup_timeout = DEFAULT_CLEANUP_TIMEOUT_SECONDS if timeout is None else timeout
    try:
        task_cleanup = await cancel_owned_tasks(
            test_task_owner, timeout=cleanup_timeout
        )
    except cancelled_errors():
        if interruption is not None:
            raise interruption from None
        raise
    if interruption is not None:
        raise interruption
    if bad_request is not None and fixture_teardown_failures:
        traceback = bad_request.__traceback__
        if traceback is None:
            msg = "Baseline configuration error had no traceback. This shouldn't be possible!"
            raise UnreachableError(msg)
        result = ErrorResult(
            exception=snapshot_exception(
                type(bad_request),
                bad_request,
                traceback,
            ),
            benchmarks=tuple(benchmark_capture.measurements),
            benchmark_comparisons=tuple(benchmark_capture.comparisons),
        )
    elif bad_request is not None:
        raise bad_request
    if result is None:
        msg = "Test execution completed without a result. This shouldn't be possible!"
        raise UnreachableError(msg)

    if task_cleanup.total:
        message = _task_leak_message(
            task_cleanup.total, task_cleanup.resistant, cleanup_timeout
        )
        if isinstance(result, (FailedResult, ErrorResult)):
            result = replace(
                result,
                exception=append_diagnostic_notes(
                    result.exception, (message, *task_cleanup.notes)
                ),
            )
        else:
            result = _task_leak_result(message, result, task_cleanup.notes)

    test_result = TestResult(
        name=test_case.name,
        duration=duration,
        result=result,
        markers=test_case.markers,
        captured_output=output_buffer.getvalue(),
        fixture_teardown_failures=tuple(fixture_teardown_failures),
        fixture_teardown_output=fixture_teardown_output_value,
        ordinal=test_case.ordinal,
        warnings=(*captured_warnings, *fixture_teardown_warnings),
        background_failures=tuple(
            BackgroundFailure(
                exception=diagnostic,
                label="Abandoned task finalization",
                origin="task_cleanup",
            )
            for diagnostic in (*body_cleanup_failures, *task_cleanup.failures)
        ),
    )
    return _with_background_failures(
        test_result,
        [
            BackgroundFailure(
                exception=diagnostic,
                label="Unretrieved asyncio task exception",
                origin="task_cleanup",
            )
            for diagnostic in task_cleanup.unretrieved
        ],
    )


async def teardown_session_fixtures(
    *, capture_output: bool, cleanup_timeout: float | None = None
) -> tuple[list[TeardownFailure], str | None, tuple[str, ...]]:
    """Teardown all session fixtures and return failures and output."""
    registry = current_registry()
    with maybe_capture_output(capture_output) as (teardown_output, teardown_warnings):
        failures: list[TeardownFailure] = []
        interrupted = True
        try:
            failures = await registry.teardown_session_fixtures(
                cleanup_timeout=cleanup_timeout
            )
            interrupted = False
        finally:
            directory_failures = await registry.temporary_directories.finish_session(
                failed=interrupted or bool(failures)
            )
            failures.extend(directory_failures)
    return failures, teardown_output.getvalue() or None, tuple(teardown_warnings)


async def teardown_run_fixtures(
    *, capture_output: bool, cleanup_timeout: float | None = None
) -> tuple[list[TeardownFailure], str | None, tuple[str, ...]]:
    """Tear down host-owned run fixtures and return failures and output."""
    with maybe_capture_output(capture_output) as (
        teardown_output,
        teardown_warnings,
    ):
        failures = await current_registry().teardown_run_fixtures(
            cleanup_timeout=cleanup_timeout
        )
    return failures, teardown_output.getvalue() or None, tuple(teardown_warnings)


def has_any_failures(
    test_results: list[TestResult],
    session_teardown_failures: list[TeardownFailure],
    run_teardown_failures: list[TeardownFailure] | None = None,
) -> tuple[bool, bool, bool, bool]:
    """Check for test failures, fixture failures, and session failures."""
    has_test_failures = any(
        isinstance(result.result, (FailedResult, ErrorResult, UnexpectedPassResult))
        for result in test_results
    )
    has_fixture_teardown_failures = any(
        result.fixture_teardown_failures for result in test_results
    )
    has_session_teardown_failures = len(session_teardown_failures) > 0
    has_run_teardown_failures = bool(run_teardown_failures)
    return (
        has_test_failures,
        has_fixture_teardown_failures,
        has_session_teardown_failures,
        has_run_teardown_failures,
    )


def _resolve_path(
    path: Path | None,
    *,
    resolver: Callable[[Path], Path] = Path.resolve,
) -> Path | None:
    if path is None:
        return None
    try:
        resolved = resolver(path)
    except FileNotFoundError:
        return path
    if resolved is path:
        return resolved
    if str(resolved):
        return resolved
    return resolved


def _trim_traceback(
    traceback: TracebackType, *, stop_at: TracebackType
) -> TracebackType:
    frames: list[TracebackType] = []
    current = traceback
    while current is not None:
        frames.append(current)
        if current is stop_at:
            break
        current = current.tb_next
    new_traceback: TracebackType | None = None
    for frame in reversed(frames):
        new_traceback = TracebackType(
            new_traceback, frame.tb_frame, frame.tb_lasti, frame.tb_lineno
        )
    if new_traceback is None:
        return traceback
    return new_traceback


def _traceback_for_file(
    traceback: TracebackType,
    *,
    preferred_file: Path | None,
    resolver: Callable[[Path], Path] = Path.resolve,
) -> TracebackType:
    preferred = _resolve_path(preferred_file, resolver=resolver)
    if preferred is None:
        return traceback

    selected: TracebackType | None = None
    current = traceback
    while current is not None:
        frame_path = Path(current.tb_frame.f_code.co_filename)
        resolved = _resolve_path(frame_path, resolver=resolver)
        if resolved == preferred:
            selected = current
        current = current.tb_next
    if selected is None:
        return traceback
    return _trim_traceback(traceback, stop_at=selected)


def _post_mortem(traceback: TracebackType) -> None:
    pdb.post_mortem(traceback)


def _maybe_debug_test_result(
    test_result: TestResult,
    *,
    live_diagnostics: LiveDiagnosticStore,
    pdb_on_failure: bool,
    post_mortem: Callable[[TracebackType], None] = _post_mortem,
    resolver: Callable[[Path], Path] = Path.resolve,
) -> bool:
    if not pdb_on_failure:
        return False
    if isinstance(test_result.result, (FailedResult, ErrorResult)):
        live_traceback = live_diagnostics.traceback_for(test_result.result.exception)
        if live_traceback is None:
            return False
        traceback = _traceback_for_file(
            live_traceback,
            preferred_file=test_result.name.file_path,
            resolver=resolver,
        )
        post_mortem(traceback)
        return True
    if test_result.fixture_teardown_failures:
        live_traceback = live_diagnostics.traceback_for(
            test_result.fixture_teardown_failures[0].exception
        )
        if live_traceback is None:
            return False
        traceback = _traceback_for_file(
            live_traceback,
            preferred_file=test_result.name.file_path,
            resolver=resolver,
        )
        post_mortem(traceback)
        return True
    return False


def _maybe_debug_session_teardown(
    session_teardown_failures: list[TeardownFailure],
    *,
    live_diagnostics: LiveDiagnosticStore,
    pdb_on_failure: bool,
    post_mortem: Callable[[TracebackType], None] = _post_mortem,
) -> bool:
    if not pdb_on_failure or not session_teardown_failures:
        return False
    live_traceback = live_diagnostics.traceback_for(
        session_teardown_failures[0].exception
    )
    if live_traceback is None:
        return False
    post_mortem(live_traceback)
    return True


async def run_tests(  # noqa: PLR0913
    test_cases: Sequence[TestCase],
    *,
    capture_output: bool = True,
    collection_output: str = "",
    collection_warnings: tuple[str, ...] = (),
    fail_fast: bool = False,
    pdb_on_failure: bool = False,
    timeout: float | None = None,  # noqa: ASYNC109
    post_mortem: Callable[[TracebackType], None] = _post_mortem,
    reporter: RunReporter | None = None,
    resolver: Callable[[Path], Path] = Path.resolve,
    benchmark_baseline: BenchmarkBaseline | None = None,
    teardown_diagnostics: RunTeardownDiagnostics | None = None,
    typing_config: Path | None = None,
) -> RunResult:
    """Run a completed test plan and report one normalized completion."""
    if reporter is None:
        reporter = ConsoleRunReporter()

    total_duration = time.monotonic()
    test_results: list[TestResult] = []
    session_teardown_failures: list[TeardownFailure] = []
    run_teardown_failures: list[TeardownFailure] = []
    pdb_triggered = False
    live_diagnostics = LiveDiagnosticStore()
    diagnostic_context = (
        use_live_diagnostic_store(live_diagnostics) if pdb_on_failure else nullcontext()
    )
    with (
        diagnostic_context,
        use_registry(FixtureRegistry()),
        typing_configuration(typing_config),
    ):
        try:
            for test_case in test_cases:
                test_result = await execute_test(
                    test_case,
                    capture_output=capture_output,
                    timeout=timeout,
                    benchmark_baseline=benchmark_baseline,
                )
                reporter.test_finished(test_result)
                test_results.append(result_for_retention(reporter, test_result))
                if _maybe_debug_test_result(
                    test_result,
                    live_diagnostics=live_diagnostics,
                    pdb_on_failure=pdb_on_failure,
                    post_mortem=post_mortem,
                    resolver=resolver,
                ):
                    pdb_triggered = True
                if pdb_triggered or (fail_fast and test_result.is_actionable_failure):
                    break
        finally:
            try:
                (
                    session_teardown_failures,
                    session_output,
                    session_warnings,
                ) = await teardown_session_fixtures(
                    capture_output=capture_output, cleanup_timeout=timeout
                )
            finally:
                (
                    run_teardown_failures,
                    run_output,
                    run_warnings,
                ) = await teardown_run_fixtures(
                    capture_output=capture_output, cleanup_timeout=timeout
                )
            if teardown_diagnostics is not None:
                teardown_diagnostics.run_output = run_output
                teardown_diagnostics.run_warnings = run_warnings
                teardown_diagnostics.session_output = session_output
                teardown_diagnostics.session_warnings = session_warnings
            if not pdb_triggered and _maybe_debug_session_teardown(
                session_teardown_failures,
                live_diagnostics=live_diagnostics,
                pdb_on_failure=pdb_on_failure,
                post_mortem=post_mortem,
            ):
                pdb_triggered = True

            completed_run = RunResult.from_execution(
                collection_output=collection_output,
                collection_warnings=collection_warnings,
                retained_directories=current_registry().temporary_directories.retained_session,
                run_teardown_failures=run_teardown_failures,
                run_teardown_output=run_output,
                run_teardown_warnings=run_warnings,
                session_teardown_failures=session_teardown_failures,
                session_teardown_output=session_output,
                session_teardown_warnings=session_warnings,
                test_results=test_results,
                selected_tests=len(test_cases),
                total_duration=time.monotonic() - total_duration,
            )
            reporter.run_finished(completed_run)
    return completed_run
