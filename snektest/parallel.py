"""Spawn-based persistent process execution and mutex-aware scheduling."""

from __future__ import annotations

lazy import os
lazy import sys
lazy import time
lazy from bisect import insort
lazy from collections.abc import Callable, Iterator, Sequence
lazy from contextlib import suppress
lazy from dataclasses import dataclass, field
lazy from functools import partial
lazy from io import StringIO
lazy from multiprocessing import get_context
lazy from multiprocessing.context import SpawnContext
lazy from multiprocessing.process import BaseProcess
lazy from pathlib import Path
lazy from typing import Any, Literal, cast

lazy from snektest._run_fixture_failure import RunFixtureFailure
lazy from snektest._type_names import type_name
lazy from snektest._typing_configuration import typing_configuration
lazy from snektest.annotations import AsyncFixture, Coroutine, Fixture
lazy from snektest.benchmark_baseline import BenchmarkBaseline
lazy from snektest.collection import collect_tests_from_filters
lazy from snektest.collection_errors import (
    format_collection_error,
    safe_collection_message,
)
lazy from snektest.decorators import RunFixtureIdentity, get_run_fixture_catalog
lazy from snektest.diagnostics import snapshot_exception
lazy from snektest.execution import execute_test, teardown_session_fixtures
lazy from snektest.fixtures import (
    FixtureRegistry,
    use_registry,
    use_run_fixture_loader,
)
lazy from snektest.models import (
    BadRequestError,
    CollectionError,
    EmptyCollectionError,
    ErrorResult,
    ExceptionDiagnostic,
    FilterItem,
    FixtureError,
    InvalidTestDefinitionError,
    RetainedDirectory,
    RunInfrastructureError,
    RunResult,
    RunTeardownDiagnostics,
    TeardownFailure,
    TestCase,
    TestName,
    TestResult,
)
lazy from snektest.output import maybe_capture_output
lazy from snektest.progress import ProgressSettings, observe_process, progress_settings
lazy from snektest.reporting import RunReporter, result_for_retention
lazy from snektest.run_fixture_publication import (
    LoadRunFixture,
    ProcessConnection,
    RunAborted,
    RunFixtureFailed,
    RunFixtureLoaded,
    RunFixturePublication,
    WorkerRunFixtures,
)
lazy from snektest.runtime import (
    Backend,
    bootstrap_runtime,
    cancelled_errors,
    current_backend,
    run,
    run_sync,
)
lazy from snektest.runtime import timeout as runtime_timeout
lazy from snektest.runtime_tasks import Task, spawn, wait
lazy from snektest.task_cleanup import defer_cancellation


@dataclass(frozen=True)
class CaseManifest:
    """Structural case identity with non-comparing metadata for crash reports."""

    expected_failure_reason: str | None
    file_path: str
    func_name: str
    markers: tuple[str, ...]
    mutex: str | None
    ordinal: int
    params_part: str
    registration_line: int | None = field(default=None, compare=False)


@dataclass(frozen=True)
class _BootstrapReady:
    manifest: tuple[CaseManifest, ...]
    run_fixture_catalog: tuple[RunFixtureIdentity, ...]
    collection_output: str = ""
    collection_warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class _BootstrapFailed:
    exception_type: str
    message: str
    diagnostic: ExceptionDiagnostic | None = None
    collection_full_traceback: str | None = None
    collection_console: str | None = None
    collection_output: str = ""
    collection_warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Execute:
    ordinal: int


@dataclass(frozen=True)
class _ExecutionFinished:
    result: TestResult


@dataclass(frozen=True)
class _InvalidRequest:
    message: str


@dataclass(frozen=True)
class _Shutdown: ...


@dataclass(frozen=True)
class _WorkerStopped:
    retained_directories: tuple[RetainedDirectory, ...]
    session_teardown_failures: tuple[TeardownFailure, ...]
    session_teardown_output: str | None
    session_teardown_warnings: tuple[str, ...]


@dataclass(frozen=True)
class _HostStopped:
    run_teardown_failures: tuple[TeardownFailure, ...]
    run_teardown_output: str | None
    run_teardown_warnings: tuple[str, ...]


@dataclass
class _Worker:
    """Coordinator-owned connection and lifecycle state for one process."""

    connection: ProcessConnection
    identifier: int
    process: BaseProcess
    waiting_for_run_fixture: bool = False


def _manifest(test_cases: Sequence[TestCase]) -> tuple[CaseManifest, ...]:
    return tuple(
        CaseManifest(
            expected_failure_reason=test_case.expected_failure_reason,
            file_path=str(test_case.name.file_path),
            func_name=test_case.name.func_name,
            markers=test_case.markers,
            mutex=test_case.mutex,
            ordinal=test_case.ordinal,
            params_part=test_case.name.params_part,
            registration_line=test_case.name.registration_line,
        )
        for test_case in test_cases
    )


type _RawFilters = tuple[tuple[str, bool], ...]  # (selector, exact)


def _collect_child_plan(
    raw_filters: _RawFilters,
    mark: str | None,
    keyword: str | None,
    *,
    allow_empty: bool = False,
) -> list[TestCase]:
    return collect_tests_from_filters(
        [FilterItem(selector, exact=exact) for selector, exact in raw_filters],
        allow_empty=allow_empty,
        mark=mark,
        keyword=keyword,
    )


async def _load_async_run_fixture_payload(
    registry: FixtureRegistry,
    handle: AsyncFixture[Any],
    timeout: float | None,  # noqa: ASYNC109
) -> bytes:
    """Await host setup within the publication module's allocated budget."""
    async with runtime_timeout(timeout):
        return await cast("Coroutine[bytes]", registry.load_run_payload(handle))


def _host_main(  # noqa: PLR0913, PLR0917
    connection: ProcessConnection,
    raw_filters: _RawFilters,
    mark: str | None,
    keyword: str | None,
    allow_empty: bool,  # noqa: FBT001
    capture_output: bool,  # noqa: FBT001
    timeout: float | None,
) -> None:
    """Collect the canonical manifest and remain alive as the fixture-host process."""
    output = StringIO()
    warnings: list[str] = []
    try:
        with maybe_capture_output(capture_output) as (output, warnings):
            test_cases = _collect_child_plan(
                raw_filters, mark, keyword, allow_empty=allow_empty
            )
        catalog = get_run_fixture_catalog()
        connection.send(
            _BootstrapReady(
                manifest=_manifest(test_cases),
                run_fixture_catalog=tuple(sorted(catalog)),
                collection_output=output.getvalue(),
                collection_warnings=tuple(warnings),
            )
        )
    except BaseException as exc:
        with suppress(BrokenPipeError, EOFError, OSError):
            connection.send(
                _BootstrapFailed(
                    type_name(type(exc)),
                    safe_collection_message(exc),
                    diagnostic=snapshot_exception(type(exc), exc, exc.__traceback__),
                    collection_console=(
                        format_collection_error(exc)
                        if isinstance(exc, CollectionError)
                        else None
                    ),
                    collection_full_traceback=(
                        format_collection_error(exc, full_traceback=True)
                        if isinstance(exc, CollectionError)
                        else None
                    ),
                    collection_output=output.getvalue(),
                    collection_warnings=tuple(warnings),
                )
            )
        connection.close()
        return

    run(
        partial(
            _host_commands,
            connection,
            partial(
                _serve_host,
                connection,
                catalog,
                capture_output=capture_output,
                timeout=timeout,
            ),
        ),
        backend=current_backend(),
    )
    connection.close()


async def _host_commands(
    connection: ProcessConnection, serve: Callable[[], Coroutine[None]]
) -> None:
    try:
        await serve()
    except RunInfrastructureError as error:
        diagnostic = snapshot_exception(type(error), error, error.__traceback__)
        connection.send(RunAborted(diagnostic.message))
        raise


def _host_setup_output(output: StringIO | None, warnings: Sequence[str]) -> str:
    # Publication already transports setup output, not a separate warnings field.
    # Preserve host setup warnings there instead of discarding its recorder.
    text = output.getvalue() if output is not None else ""
    return text + "".join(f"{warning}\n" for warning in warnings)


async def _shutdown_host(
    registry: FixtureRegistry,
    *,
    capture_output: bool,
    timeout: float | None,  # noqa: ASYNC109
) -> _HostStopped:
    with maybe_capture_output(capture_output) as (output, warnings):
        try:
            failures = await registry.teardown_run_fixtures(cleanup_timeout=timeout)
        except (SystemExit, KeyboardInterrupt) as error:
            failures = [_shutdown_failure("fixture host", error)]
    return _HostStopped(tuple(failures), output.getvalue() or None, tuple(warnings))


async def _serve_host(
    connection: ProcessConnection,
    catalog: dict[RunFixtureIdentity, Callable[[], Fixture[Any] | AsyncFixture[Any]]],
    *,
    capture_output: bool,
    timeout: float | None,  # noqa: ASYNC109
) -> None:
    """Keep hosted async resources running while command reception is idle."""
    registry = FixtureRegistry()
    with use_registry(registry):
        while True:
            message = await run_sync(connection.recv)
            if isinstance(message, _Shutdown):
                connection.send(
                    await _shutdown_host(
                        registry, capture_output=capture_output, timeout=timeout
                    )
                )
                break
            if not isinstance(message, LoadRunFixture):
                msg = (
                    f"Fixture host received unexpected message {type(message).__name__}"
                )
                connection.send(RunFixtureFailed(("", ""), RunFixtureFailure(msg)))
                continue
            handle = None
            output = None
            setup_warnings: list[str] = []
            try:
                with maybe_capture_output(capture_output) as (output, setup_warnings):
                    handle = catalog[message.identity]()
                    if isinstance(handle, AsyncFixture):
                        payload = await _load_async_run_fixture_payload(
                            registry, handle, message.setup_timeout
                        )
                    else:
                        payload = cast("bytes", registry.load_run_payload(handle))
            except RunInfrastructureError:
                raise
            except BaseException as exc:
                failure = (
                    registry.run_setup_failure(handle)
                    if type(exc) is FixtureError and handle is not None
                    else None
                )
                if failure is None:
                    failure = RunFixtureFailure.capture(message.identity[1], exc)
                interrupted = isinstance(
                    exc, (SystemExit, KeyboardInterrupt, *cancelled_errors())
                )
                exit_code: int | str | None = 1
                if isinstance(exc, SystemExit):
                    # Only transport supported values; arbitrary payloads use the
                    # command's interruption exit code.
                    code: object = getattr(exc, "code", 2)
                    exit_code = code if isinstance(code, (int, str, type(None))) else 2
                connection.send(
                    RunFixtureFailed(
                        message.identity,
                        failure,
                        _host_setup_output(output, setup_warnings),
                        interruption=type_name(type(exc)) if interrupted else None,
                        exit_code=exit_code,
                    )
                )
            else:
                connection.send(
                    RunFixtureLoaded(
                        message.identity,
                        _host_setup_output(output, setup_warnings),
                        payload,
                    )
                )


def _worker_main(  # noqa: PLR0913, PLR0917
    connection: ProcessConnection,
    raw_filters: _RawFilters,
    mark: str | None,
    keyword: str | None,
    capture_output: bool,  # noqa: FBT001
    timeout: float | None,
    benchmark_baseline: BenchmarkBaseline | None,
    typing_config: Path | None,
) -> None:
    """Run a worker with interactive stdin disabled."""
    with Path(os.devnull).open() as worker_stdin:
        sys.stdin = worker_stdin
        _run_worker(
            connection,
            raw_filters,
            mark,
            keyword,
            capture_output,
            timeout,
            benchmark_baseline,
            typing_config,
        )


def _run_worker(  # noqa: PLR0913, PLR0917
    connection: ProcessConnection,
    raw_filters: _RawFilters,
    mark: str | None,
    keyword: str | None,
    capture_output: bool,  # noqa: FBT001
    timeout: float | None,
    benchmark_baseline: BenchmarkBaseline | None,
    typing_config: Path | None,
) -> None:
    """Import one local plan and execute assigned ordinals on one event loop."""
    try:
        with maybe_capture_output(capture_output):
            # The host validates empty positional selections; workers verify its manifest.
            test_cases = _collect_child_plan(
                raw_filters, mark, keyword, allow_empty=True
            )
        connection.send(
            _BootstrapReady(
                manifest=_manifest(test_cases),
                run_fixture_catalog=tuple(sorted(get_run_fixture_catalog())),
            )
        )
    except BaseException as exc:
        connection.send(
            _BootstrapFailed(type_name(type(exc)), safe_collection_message(exc))
        )
        connection.close()
        return

    run(
        partial(
            _serve_worker,
            connection,
            test_cases,
            capture_output=capture_output,
            timeout=timeout,
            benchmark_baseline=benchmark_baseline,
            typing_config=typing_config,
        ),
        backend=current_backend(),
    )
    connection.close()


async def _serve_worker(  # noqa: PLR0913
    connection: ProcessConnection,
    test_cases: Sequence[TestCase],
    *,
    capture_output: bool,
    timeout: float | None,  # noqa: ASYNC109
    benchmark_baseline: BenchmarkBaseline | None,
    typing_config: Path | None,
) -> None:
    registry = FixtureRegistry()
    loader = WorkerRunFixtures(connection)
    with (
        use_registry(registry),
        typing_configuration(typing_config),
        use_run_fixture_loader(loader),
    ):
        try:
            while True:
                message = await loader.receive_command()
                if isinstance(message, _Shutdown):
                    try:
                        failures, output, warnings = await teardown_session_fixtures(
                            capture_output=capture_output, cleanup_timeout=timeout
                        )
                    except (SystemExit, KeyboardInterrupt) as error:
                        failures = [_shutdown_failure("execution worker", error)]
                        output, warnings = None, ()
                    connection.send(
                        _WorkerStopped(
                            retained_directories=registry.temporary_directories.retained_session,
                            session_teardown_failures=tuple(failures),
                            session_teardown_output=output,
                            session_teardown_warnings=warnings,
                        )
                    )
                    return
                if not isinstance(message, _Execute):
                    msg = (
                        f"Execution worker received unexpected {type(message).__name__}"
                    )
                    raise RunInfrastructureError(msg)  # noqa: TRY301 -- report fatal worker errors before native shutdown
                try:
                    result = await loader.run_case(
                        execute_test(
                            test_cases[message.ordinal],
                            capture_output=capture_output,
                            timeout=timeout,
                            benchmark_baseline=benchmark_baseline,
                        )
                    )
                except BadRequestError as error:
                    diagnostic = snapshot_exception(
                        type(error), error, error.__traceback__
                    )
                    connection.send(_InvalidRequest(diagnostic.message))
                    continue
                connection.send(_ExecutionFinished(result))
        except RunInfrastructureError as error:
            diagnostic = snapshot_exception(type(error), error, error.__traceback__)
            connection.send(RunAborted(diagnostic.message))
            raise


def _observed_child(  # noqa: PLR0913, PLR0917
    target: Callable[..., object],
    connection: ProcessConnection,
    args: tuple[object, ...],
    settings: ProgressSettings | None,
    name: str,
    backend: Backend,
) -> None:
    with bootstrap_runtime(backend), observe_process(settings, name):
        target(connection, *args)


def _spawn_process(
    context: SpawnContext,
    target: Callable[..., object],
    args: tuple[object, ...],
    *,
    name: str,
) -> tuple[BaseProcess, ProcessConnection]:
    parent_connection, child_connection = context.Pipe(duplex=True)
    process = context.Process(
        target=_observed_child,
        args=(
            target,
            child_connection,
            args,
            progress_settings(),
            name,
            current_backend(),
        ),
        daemon=False,
        name=name,
    )
    process.start()
    child_connection.close()
    return process, parent_connection


async def _receive_bootstrap(
    connection: ProcessConnection,
    *,
    child_name: str,
    collection_owner: bool = False,
    timeout: float | None,  # noqa: ASYNC109
) -> _BootstrapReady:
    try:
        async with runtime_timeout(timeout):
            message = await run_sync(connection.recv)
    except TimeoutError:
        msg = f"{child_name} did not finish bootstrap within {timeout:g}s"
        raise RunInfrastructureError(msg) from None
    except (EOFError, OSError) as exc:
        msg = f"{child_name} exited during bootstrap"
        raise RunInfrastructureError(msg) from exc
    if isinstance(message, _BootstrapFailed):
        collection_error: CollectionError | None = None
        if collection_owner and message.exception_type == "EmptyCollectionError":
            collection_error = EmptyCollectionError(message.message)
        elif (
            collection_owner and message.exception_type == "InvalidTestDefinitionError"
        ):
            collection_error = InvalidTestDefinitionError(message.message)
        elif collection_owner and message.collection_console is not None:
            # User subclasses have arbitrary names. The host supplies a report
            # only for CollectionError instances; its snapshot retains the type.
            collection_error = CollectionError(message.message)
        if collection_error is not None:
            collection_error.collection_diagnostic = message.diagnostic
            collection_error.collection_full_traceback = (
                message.collection_full_traceback
            )
            collection_error.collection_console = message.collection_console
            collection_error.collection_output = message.collection_output
            collection_error.collection_warnings = message.collection_warnings
            raise collection_error
        msg = (
            f"{child_name} bootstrap failed: "
            f"{message.exception_type}: {message.message}"
        )
        raise RunInfrastructureError(msg)
    if not isinstance(message, _BootstrapReady):
        msg = f"{child_name} sent invalid bootstrap message"
        raise RunInfrastructureError(msg)
    return message


@defer_cancellation
async def _stop_process(process: BaseProcess, connection: ProcessConnection) -> None:
    connection.close()
    if process.is_alive():
        process.terminate()
    await run_sync(process.join, 5)
    if process.is_alive():
        process.kill()
        await run_sync(process.join)


async def _start_worker(  # noqa: PLR0913
    context: SpawnContext,
    *,
    canonical_bootstrap: _BootstrapReady,
    capture_output: bool,
    benchmark_baseline: BenchmarkBaseline | None,
    identifier: int,
    mark: str | None,
    keyword: str | None,
    publication: RunFixturePublication,
    raw_filters: _RawFilters,
    timeout: float | None,  # noqa: ASYNC109
    typing_config: Path | None = None,
) -> _Worker:
    """Start one worker serially and require the canonical structural manifest."""
    process, connection = _spawn_process(
        context,
        _worker_main,
        (
            raw_filters,
            mark,
            keyword,
            capture_output,
            timeout,
            benchmark_baseline,
            typing_config,
        ),
        name=f"snektest-worker-{identifier + 1}",
    )
    try:
        worker_bootstrap = await _receive_bootstrap(
            connection,
            child_name=f"worker {identifier + 1}",
            timeout=timeout,
        )
    except BaseException:
        await _stop_process(process, connection)
        raise
    if (
        worker_bootstrap.manifest != canonical_bootstrap.manifest
        or worker_bootstrap.run_fixture_catalog
        != canonical_bootstrap.run_fixture_catalog
    ):
        await _stop_process(process, connection)
        msg = f"worker {identifier + 1} collected a different test manifest"
        raise RunInfrastructureError(msg)
    try:
        await publication.restore(connection, worker_name=f"worker {identifier + 1}")
    except (EOFError, OSError) as exc:
        await _stop_process(process, connection)
        msg = f"worker {identifier + 1} exited during run fixture restoration"
        raise RunInfrastructureError(msg) from exc
    except BaseException:
        await _stop_process(process, connection)
        raise
    return _Worker(
        connection=connection,
        identifier=identifier,
        process=process,
    )


def _shutdown_failure(name: str, error: BaseException) -> TeardownFailure:
    return TeardownFailure(
        fixture_name=name,
        exception=snapshot_exception(type(error), error, error.__traceback__),
    )


async def _lost_child(
    process: BaseProcess, connection: ProcessConnection
) -> TeardownFailure:
    connection.close()
    await run_sync(process.join)
    msg = f"{process.name} exited unexpectedly with code {process.exitcode}"
    return _shutdown_failure(process.name, RunInfrastructureError(msg))


async def _shutdown(process: BaseProcess, connection: ProcessConnection) -> object:
    try:
        connection.send(_Shutdown())
        message = await run_sync(connection.recv)
    except EOFError, OSError:
        return await _lost_child(process, connection)
    if isinstance(message, (_WorkerStopped, _HostStopped)):
        connection.close()
        await run_sync(process.join)
    else:
        await _stop_process(process, connection)
    return message


def _worker_crash_result(
    case: CaseManifest,
    *,
    exit_code: int | None,
) -> TestResult:
    message = f"execution worker exited unexpectedly with code {exit_code}"
    diagnostic = ExceptionDiagnostic(
        frames=(),
        message=message,
        qualified_type_name="snektest.models.RunInfrastructureError",
        type_name="RunInfrastructureError",
    )
    return TestResult(
        captured_output="",
        duration=0.0,
        fixture_teardown_failures=(),
        fixture_teardown_output=None,
        markers=case.markers,
        name=TestName(
            file_path=Path(case.file_path),
            func_name=case.func_name,
            params_part=case.params_part,
            registration_line=case.registration_line,
        ),
        ordinal=case.ordinal,
        result=ErrorResult(exception=diagnostic),
        warnings=(),
    )


class _DispatchSchedule:
    """Own reservations and the bounded, ordered window over one manifest.

    A reservation outlives individual reads, including publication requests.
    Its mutex is released on completion, but its window slot remains occupied
    until the result is reportable.
    """

    def __init__(
        self, manifest: tuple[CaseManifest, ...], *, workers: int, fail_fast: bool
    ) -> None:
        self._manifest: tuple[CaseManifest, ...] = manifest
        self._pending: list[int] = list(range(len(manifest)))
        self._active: dict[int, int] = {}  # worker identifier -> reserved ordinal
        self._active_mutexes: set[str] = set()
        self._retried: set[int] = set()
        self._finished: dict[int, TestResult] = {}
        self._next_report: int = 0
        self._fail_fast: bool = fail_fast
        self._window: int = 1 if fail_fast else workers * 2

    @property
    def has_pending(self) -> bool:
        return bool(self._pending)

    def stop_dispatch(self) -> None:
        self._pending.clear()

    def reserve(self, worker_id: int) -> int | None:
        if worker_id in self._active or (
            len(self._active) + len(self._finished) >= self._window
        ):
            return None
        for index, ordinal in enumerate(self._pending):
            mutex = self._manifest[ordinal].mutex
            if mutex is not None and mutex in self._active_mutexes:
                continue
            del self._pending[index]
            self._active[worker_id] = ordinal
            if mutex is not None:
                self._active_mutexes.add(mutex)
            return ordinal
        return None

    def release(self, worker_id: int) -> int:
        ordinal = self._active.pop(worker_id)
        if (mutex := self._manifest[ordinal].mutex) is not None:
            self._active_mutexes.remove(mutex)
        return ordinal

    def retry_unsent(self, worker_id: int) -> bool:
        """Requeue once; a second disconnect must complete the reservation."""
        ordinal = self._active[worker_id]
        if ordinal in self._retried:
            return False
        self._retried.add(ordinal)
        insort(self._pending, self.release(worker_id))
        return True

    def complete(self, worker_id: int, result: TestResult) -> None:
        self._finished[self.release(worker_id)] = result

    def complete_crash(self, worker_id: int, *, exit_code: int | None) -> None:
        case = self._manifest[self._active[worker_id]]
        self.complete(worker_id, _worker_crash_result(case, exit_code=exit_code))

    def drain(self) -> Iterator[TestResult]:
        while self._next_report in self._finished:
            result = self._finished.pop(self._next_report)
            self._next_report += 1
            if self._fail_fast and result.is_actionable_failure:
                self.stop_dispatch()
            yield result


async def run_tests_parallel(  # noqa: C901, PLR0912, PLR0913, PLR0915
    filter_items: list[FilterItem],
    *,
    allow_empty: bool = False,
    capture_output: bool,
    benchmark_baseline: BenchmarkBaseline | None,
    fail_fast: bool = False,
    mark: str | None,
    keyword: str | None = None,
    reporter: RunReporter,
    timeout: float | None,  # noqa: ASYNC109
    workers: int | Literal["auto"],
    teardown_diagnostics: RunTeardownDiagnostics | None = None,
    typing_config: Path | None = None,
) -> RunResult:
    """Run a canonical plan across persistent spawn workers."""
    started_at = time.monotonic()
    context = get_context("spawn")
    raw_filters = tuple(
        (str(filter_item), filter_item.exact) for filter_item in filter_items
    )
    host_process, host_connection = _spawn_process(
        context,
        _host_main,
        (raw_filters, mark, keyword, allow_empty, capture_output, timeout),
        name="snektest-fixture-host",
    )
    worker_processes: list[_Worker] = []
    try:
        canonical_bootstrap = await _receive_bootstrap(
            host_connection,
            child_name="fixture host",
            collection_owner=True,
            timeout=timeout,
        )
        canonical_manifest = canonical_bootstrap.manifest
        requested_workers = (
            min(os.process_cpu_count() or 1, len(canonical_manifest))
            if workers == "auto"
            else min(workers, len(canonical_manifest))
        )
        publication = RunFixturePublication(host_connection, timeout=timeout)
        for identifier in range(requested_workers):
            worker_processes.append(  # noqa: PERF401
                await _start_worker(
                    context,
                    canonical_bootstrap=canonical_bootstrap,
                    capture_output=capture_output,
                    benchmark_baseline=benchmark_baseline,
                    typing_config=typing_config,
                    identifier=identifier,
                    mark=mark,
                    keyword=keyword,
                    publication=publication,
                    raw_filters=raw_filters,
                    timeout=timeout,
                )
            )

        schedule = _DispatchSchedule(
            canonical_manifest, workers=requested_workers, fail_fast=fail_fast
        )
        receive_tasks: dict[Task[object], _Worker] = {}
        reported_results: list[TestResult] = []
        next_worker_identifier = requested_workers
        replacements_needed = 0
        session_failures: list[TeardownFailure] = []
        deferred_error: BadRequestError | RunInfrastructureError | None = None

        async def retire(worker: _Worker, *, reserved: bool) -> None:
            nonlocal replacements_needed
            failure = await _lost_child(worker.process, worker.connection)
            if reserved:
                schedule.complete_crash(
                    worker.identifier, exit_code=worker.process.exitcode
                )
            else:
                session_failures.append(failure)
                if fail_fast:
                    schedule.stop_dispatch()
            worker_processes.remove(worker)
            replacements_needed += 1

        def report_ready() -> None:
            for test_result in schedule.drain():
                reporter.test_finished(test_result)
                reported_results.append(result_for_retention(reporter, test_result))

        while schedule.has_pending or receive_tasks or publication.pending:
            if publication.pending and not receive_tasks:
                lost = await publication.publish(
                    [worker.connection for worker in worker_processes]
                )
                for worker in tuple(worker_processes):
                    if worker.connection in lost:
                        await retire(worker, reserved=worker.waiting_for_run_fixture)
                report_ready()
                if publication.interrupted:
                    schedule.stop_dispatch()
                for worker in worker_processes:
                    if not worker.waiting_for_run_fixture:
                        continue
                    worker.waiting_for_run_fixture = False
                    receive_task = spawn(run_sync(worker.connection.recv))
                    receive_tasks[receive_task] = worker

            if replacements_needed and not receive_tasks and schedule.has_pending:
                try:
                    for _ in range(replacements_needed):
                        worker_processes.append(
                            await _start_worker(
                                context,
                                canonical_bootstrap=canonical_bootstrap,
                                capture_output=capture_output,
                                benchmark_baseline=benchmark_baseline,
                                typing_config=typing_config,
                                identifier=next_worker_identifier,
                                mark=mark,
                                keyword=keyword,
                                publication=publication,
                                raw_filters=raw_filters,
                                timeout=timeout,
                            )
                        )
                        next_worker_identifier += 1
                except RunInfrastructureError as error:
                    # No outstanding reads: shut down surviving sessions and the
                    # host before surfacing a failed replacement bootstrap/replay.
                    deferred_error = error
                    break
                replacements_needed = 0

            if not replacements_needed and not publication.pending:
                for worker in tuple(worker_processes):
                    ordinal = schedule.reserve(worker.identifier)
                    if ordinal is None:
                        continue
                    try:
                        worker.connection.send(_Execute(ordinal))
                    except EOFError, OSError:
                        retry = schedule.retry_unsent(worker.identifier)
                        await retire(worker, reserved=not retry)
                        report_ready()
                        break
                    receive_task = spawn(run_sync(worker.connection.recv))
                    receive_tasks[receive_task] = worker

            if not receive_tasks and schedule.has_pending:
                if replacements_needed:
                    continue
                msg = "parallel scheduler has pending tests but no active workers"
                raise RunInfrastructureError(msg)
            if not receive_tasks:
                break

            completed, _ = await wait(receive_tasks, first_completed=True)
            for receive_task in completed:
                worker = receive_tasks.pop(receive_task)
                try:
                    message = receive_task.result()
                except EOFError, OSError:
                    await retire(worker, reserved=True)
                    continue
                if isinstance(message, _InvalidRequest):
                    schedule.release(worker.identifier)
                    schedule.stop_dispatch()
                    deferred_error = deferred_error or BadRequestError(message.message)
                    continue
                if isinstance(message, RunAborted):
                    msg = f"worker {worker.identifier + 1} aborted the run: {message.message}"
                    raise RunInfrastructureError(msg)
                if publication.request(message):
                    worker.waiting_for_run_fixture = True
                    continue
                if not isinstance(message, _ExecutionFinished):
                    msg = f"worker {worker.identifier + 1} sent invalid result message"
                    raise RunInfrastructureError(msg)
                schedule.complete(worker.identifier, message.result)

            report_ready()

        retained_directories: list[RetainedDirectory] = []
        session_outputs: list[str] = []
        session_warnings: list[str] = []
        shutdowns = [
            spawn(_shutdown(worker.process, worker.connection))
            for worker in worker_processes
        ]
        _ = await wait(shutdowns)
        for worker, shutdown in zip(worker_processes, shutdowns, strict=True):
            message = shutdown.result()
            if isinstance(message, TeardownFailure):
                session_failures.append(message)
                continue
            if isinstance(message, RunAborted):
                msg = f"worker {worker.identifier + 1} aborted during teardown: {message.message}"
                deferred_error = deferred_error or RunInfrastructureError(msg)
                continue
            if not isinstance(message, _WorkerStopped):
                msg = f"worker {worker.identifier + 1} failed during shutdown"
                deferred_error = deferred_error or RunInfrastructureError(msg)
                continue
            retained_directories.extend(message.retained_directories)
            session_failures.extend(message.session_teardown_failures)
            if bool(message.session_teardown_output):
                session_outputs.append(message.session_teardown_output)
            session_warnings.extend(message.session_teardown_warnings)

        host_message = await _shutdown(host_process, host_connection)
        if isinstance(host_message, TeardownFailure):
            host_message = _HostStopped((host_message,), None, ())
        if isinstance(host_message, RunAborted):
            msg = f"fixture host aborted during teardown: {host_message.message}"
            raise RunInfrastructureError(msg)
        if not isinstance(host_message, _HostStopped):
            msg = "fixture host failed during run fixture teardown"
            raise RunInfrastructureError(msg)
        run_failures = list(host_message.run_teardown_failures)
        run_output = host_message.run_teardown_output
        run_warnings = host_message.run_teardown_warnings
        session_output = "".join(session_outputs) or None
        if teardown_diagnostics is not None:
            teardown_diagnostics.run_output = run_output
            teardown_diagnostics.run_warnings = run_warnings
            teardown_diagnostics.session_output = session_output
            teardown_diagnostics.session_warnings = tuple(session_warnings)
        await publication.raise_if_interrupted()
        if deferred_error is not None:
            raise deferred_error
        completed_run = RunResult.from_execution(
            retained_directories=tuple(retained_directories),
            collection_output=canonical_bootstrap.collection_output,
            collection_warnings=canonical_bootstrap.collection_warnings,
            run_teardown_failures=run_failures,
            run_teardown_output=(publication.output + (run_output or "") or None),
            run_teardown_warnings=run_warnings,
            session_teardown_failures=session_failures,
            session_teardown_output=session_output,
            session_teardown_warnings=tuple(session_warnings),
            test_results=reported_results,
            selected_tests=len(canonical_manifest),
            total_duration=time.monotonic() - started_at,
        )
        if completed_run.exit_code and not run_failures:
            completed_run._failed_run_fixture_setup_output = (  # noqa: SLF001 -- console-only data
                publication.failed_setup_output()
            )
        reporter.run_finished(completed_run)
        return completed_run
    finally:
        await _stop_children(worker_processes, host_process, host_connection)


@defer_cancellation
async def _stop_children(
    workers: Sequence[_Worker], host: BaseProcess, connection: ProcessConnection
) -> None:
    for worker in workers:
        if worker.process.is_alive():
            await _stop_process(worker.process, worker.connection)
    if host.is_alive():
        await _stop_process(host, connection)
