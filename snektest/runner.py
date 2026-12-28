"""Native async collection and execution for library callers and the CLI."""

from __future__ import annotations

lazy from collections.abc import Sequence
lazy from dataclasses import dataclass
lazy from math import isfinite
lazy from pathlib import Path
lazy from typing import Literal

lazy from snektest._case_order import CaseOrder, apply_order, validate_order
lazy from snektest._source_location import declaration_line
lazy from snektest.benchmark_baseline import BenchmarkBaseline
lazy from snektest.collection import LocalImports, collect_test_plan
lazy from snektest.decorators import VALID_MARKERS, Marker
lazy from snektest.diagnostics import snapshot_exception
lazy from snektest.execution import run_tests
lazy from snektest.keywords import KeywordExpression
lazy from snektest.models import (
    ArgsError,
    BadRequestError,
    CollectionDiagnostics,
    CollectionError,
    FilterItem,
    RunResult,
    TestCase,
    UnreachableError,
)
lazy from snektest.parallel import run_tests_parallel
lazy from snektest.reporting import NullRunReporter, RunReporter
lazy from snektest.runtime import Backend, run_sync, runtime_scope

type Targets = str | Path | Sequence[str | Path]
type WorkerCount = int | Literal["auto"]

VALID_MARKER_VALUES: set[str] = set(VALID_MARKERS)


@dataclass(frozen=True)
class CollectedTest:
    """One selected occurrence; source lines are optional navigation hints."""

    selector: str
    path: Path
    function_name: str
    case_id: str | None
    line: int | None
    registration_line: int | None
    markers: tuple[str, ...]
    ordinal: int
    mutex: str | None
    expected_failure_reason: str | None


@dataclass(frozen=True)
class CollectionResult:
    """A snapshot of selection and import diagnostics, not an executable plan."""

    tests: tuple[CollectedTest, ...]
    output: str
    warnings: tuple[str, ...]

    @property
    def selectors(self) -> tuple[str, ...]:
        """Return discovery selectors in collection order, including repeats."""
        return tuple(test.selector for test in self.tests)


def _is_valid_mark_value(mark_value: object) -> bool:
    return isinstance(mark_value, str) and mark_value in VALID_MARKER_VALUES


def _invalid_mark_message(mark_value: object) -> str:
    allowed = ", ".join(sorted(VALID_MARKER_VALUES))
    return f"Invalid --mark value: `{mark_value}`. Use one of: {allowed}"


def _validate_selection(keyword: str | None, mark: str | None) -> None:
    if keyword is not None:
        if not isinstance(keyword, str):
            msg = "keyword must be a string or None"
            raise BadRequestError(msg)
        KeywordExpression(keyword)
    if mark is not None and not _is_valid_mark_value(mark):
        raise BadRequestError(_invalid_mark_message(mark))


def _validate_bool(name: str, value: object) -> None:
    if not isinstance(value, bool):
        msg = f"{name} must be a bool"
        raise BadRequestError(msg)


def _validate_timeout(timeout: object) -> None:
    if timeout is None:
        return
    if isinstance(timeout, (float, int)) and not isinstance(timeout, bool):
        try:
            if timeout > 0 and isfinite(timeout):
                return
        except OverflowError:
            pass
    msg = "timeout must be a finite positive number or None"
    raise BadRequestError(msg)


def _target_filter(target: object) -> FilterItem:
    if isinstance(target, str):
        path_text, separator, selector = target.partition("::")
    elif isinstance(target, Path):
        path_text, separator, selector = str(target), "", ""
    else:
        msg = "Each target must be a string or a Path"
        raise BadRequestError(msg)
    if not path_text.strip() or "::" in path_text:
        msg = "Target paths must be non-blank and cannot contain '::'"
        raise BadRequestError(msg)

    try:
        # Keep the discovery spelling, including any symlink in the path.
        path = Path(path_text).absolute()
        if "::" in str(path):
            msg = "Absolute target paths cannot contain '::'"
            raise BadRequestError(msg)
        filter_item = FilterItem(f"{path}{separator}{selector}")
        if not (path.is_file() or path.is_dir()):
            msg = f"Target is not a file or directory: {path}"
            raise BadRequestError(msg)
    except (ArgsError, OSError, ValueError) as error:
        raise BadRequestError(str(error)) from error
    return filter_item


def _target_filters(targets: Targets) -> list[FilterItem]:
    if isinstance(targets, (str, Path)):
        return [_target_filter(targets)]
    if not isinstance(targets, Sequence) or isinstance(targets, (bytes, bytearray)):
        msg = "targets must be a path, selector, or sequence of paths and selectors"
        raise BadRequestError(msg)
    filters = [_target_filter(target) for target in targets]
    if not filters:
        msg = (
            "Specify at least one path or selector (use '.' for the current directory)"
        )
        raise BadRequestError(msg)
    return filters


def _absolute_typing_config(path: Path) -> Path:
    try:
        resolved = path.resolve()
        if resolved.is_file():
            return resolved
    except (OSError, ValueError) as error:
        raise BadRequestError(str(error)) from error
    msg = f"typing_config does not point to a file: {path}"
    raise BadRequestError(msg)


def _collect_with_diagnostics(  # noqa: PLR0913
    filter_items: list[FilterItem],
    *,
    allow_empty: bool,
    capture_output: bool,
    diagnostics: CollectionDiagnostics,
    imports: LocalImports | None = None,
    mark: str | None,
    keyword: str | None,
    order: CaseOrder | None = None,
) -> list[TestCase]:
    try:
        cases = collect_test_plan(
            filter_items,
            imports=imports,
            allow_empty=allow_empty,
            capture_output=capture_output,
            diagnostics=diagnostics,
            mark=mark,
            keyword=keyword,
        )
    except CollectionError as error:
        error.collection_output = diagnostics.output
        error.collection_warnings = diagnostics.warnings
        raise
    if order is not None:
        apply_order(cases, order)
    return cases


async def _snapshot_collection_error(error: CollectionError) -> None:
    if error.collection_diagnostic is None:
        error.collection_diagnostic = await run_sync(
            snapshot_exception, type(error), error, error.__traceback__
        )


def _collection_snapshot(
    targets: Targets,
    *,
    allow_empty: bool,
    capture_output: bool,
    keyword: str | None,
    mark: Marker | None,
) -> CollectionResult:
    diagnostics = CollectionDiagnostics()
    cases = _collect_with_diagnostics(
        _target_filters(targets),
        allow_empty=allow_empty,
        capture_output=capture_output,
        diagnostics=diagnostics,
        keyword=keyword,
        mark=mark,
    )
    tests: list[CollectedTest] = []
    source_paths: dict[str, Path | None] = {}
    for case in cases:
        name = case.name
        path = name.resolved_file_path
        if path is None:
            msg = "Canonical collection omitted the source path"
            raise UnreachableError(msg)
        tests.append(
            CollectedTest(
                selector=str(name),
                path=path,
                function_name=name.func_name,
                case_id=name.params_part or None,
                line=declaration_line(case.function, path, source_paths),
                registration_line=name.registration_line,
                markers=case.markers,
                ordinal=case.ordinal,
                mutex=case.mutex,
                expected_failure_reason=case.expected_failure_reason,
            )
        )
    return CollectionResult(tuple(tests), diagnostics.output, diagnostics.warnings)


async def collect(  # noqa: PLR0913
    targets: Targets,
    *,
    keyword: str | None = None,
    mark: Marker | None = None,
    allow_empty: bool = False,
    capture_output: bool = True,
    backend: Backend = "asyncio",
) -> CollectionResult:
    """Collect test metadata off-loop, without executing any test bodies.

    The caller owns a matching native runtime and must serialize runner calls.
    """
    _validate_selection(keyword, mark)
    _validate_bool("allow_empty", allow_empty)
    _validate_bool("capture_output", capture_output)
    with runtime_scope(backend):
        try:
            return await run_sync(
                _collection_snapshot,
                targets,
                allow_empty=allow_empty,
                capture_output=capture_output,
                keyword=keyword,
                mark=mark,
            )
        except CollectionError as error:
            await _snapshot_collection_error(error)
            raise


async def run(  # noqa: PLR0913
    targets: Targets,
    *,
    keyword: str | None = None,
    mark: Marker | None = None,
    allow_empty: bool = False,
    capture_output: bool = True,
    backend: Backend = "asyncio",
    workers: WorkerCount | None = None,
    timeout: float | None = None,  # noqa: ASYNC109
    typing_config: Path | None = None,
    fail_fast: bool = False,
) -> RunResult:
    """Freshly collect and run targets, without loading CLI configuration.

    The caller owns a matching native runtime and must serialize runner calls.
    """
    _validate_bool("allow_empty", allow_empty)
    _validate_bool("capture_output", capture_output)
    _validate_bool("fail_fast", fail_fast)
    _validate_timeout(timeout)
    with runtime_scope(backend):
        filters = await run_sync(_target_filters, targets)
        if typing_config is not None:
            if not isinstance(typing_config, Path):
                msg = "typing_config must be a Path or None"
                raise BadRequestError(msg)
            typing_config = await run_sync(_absolute_typing_config, typing_config)
        try:
            return await _run_tests_programmatic(
                filters,
                allow_empty=allow_empty,
                capture_output=capture_output,
                fail_fast=fail_fast,
                keyword=keyword,
                mark=mark,
                timeout=timeout,
                typing_config=typing_config,
                workers=workers,
            )
        except CollectionError as error:
            await _snapshot_collection_error(error)
            raise


async def _run_tests_with_collected_plan(  # noqa: PLR0913
    filter_items: list[FilterItem],
    *,
    allow_empty: bool,
    capture_output: bool,
    fail_fast: bool,
    pdb_on_failure: bool,
    keyword: str | None = None,
    mark: str | None = None,
    order: CaseOrder | None = None,
    timeout: float | None = None,  # noqa: ASYNC109
    reporter: RunReporter | None = None,
    benchmark_baseline: BenchmarkBaseline | None = None,
    typing_config: Path | None = None,
) -> RunResult:
    collection_diagnostics = CollectionDiagnostics()
    imports = LocalImports()
    with imports.hold():
        test_cases = await run_sync(
            _collect_with_diagnostics,
            filter_items,
            imports=imports,
            allow_empty=allow_empty,
            capture_output=capture_output,
            diagnostics=collection_diagnostics,
            mark=mark,
            keyword=keyword,
            order=order,
        )
        return await run_tests(
            test_cases,
            capture_output=capture_output,
            collection_output=collection_diagnostics.output,
            collection_warnings=collection_diagnostics.warnings,
            fail_fast=fail_fast,
            pdb_on_failure=pdb_on_failure,
            timeout=timeout,
            reporter=reporter,
            benchmark_baseline=benchmark_baseline,
            typing_config=typing_config,
        )


async def run_tests_programmatic(  # noqa: PLR0913
    filter_items: list[FilterItem],
    *,
    allow_empty: bool = False,
    capture_output: bool = True,
    fail_fast: bool = False,
    pdb_on_failure: bool = False,
    keyword: str | None = None,
    mark: str | None = None,
    timeout: float | None = None,  # noqa: ASYNC109
    reporter: RunReporter | None = None,
    benchmark_baseline: BenchmarkBaseline | None = None,
    typing_config: Path | None = None,
    workers: WorkerCount | None = None,
    backend: Backend = "asyncio",
    order: CaseOrder | None = None,
) -> RunResult:
    """Run within an explicitly matching host runtime; never replace its loop."""
    with runtime_scope(backend):
        return await _run_tests_programmatic(
            filter_items,
            allow_empty=allow_empty,
            capture_output=capture_output,
            fail_fast=fail_fast,
            pdb_on_failure=pdb_on_failure,
            keyword=keyword,
            mark=mark,
            timeout=timeout,
            reporter=reporter,
            benchmark_baseline=benchmark_baseline,
            typing_config=typing_config,
            workers=workers,
            order=order,
        )


async def _run_tests_programmatic(  # noqa: PLR0913
    filter_items: list[FilterItem],
    *,
    allow_empty: bool = False,
    capture_output: bool = True,
    fail_fast: bool = False,
    pdb_on_failure: bool = False,
    keyword: str | None = None,
    mark: str | None = None,
    timeout: float | None = None,  # noqa: ASYNC109
    reporter: RunReporter | None = None,
    benchmark_baseline: BenchmarkBaseline | None = None,
    typing_config: Path | None = None,
    workers: WorkerCount | None = None,
    order: CaseOrder | None = None,
) -> RunResult:
    """Execute through the same local or spawned runner used by the CLI."""
    _validate_selection(keyword, mark)
    if order is not None:
        validate_order(order)
        if workers is not None:
            msg = "Cannot combine order with workers"
            raise BadRequestError(msg)
    if workers is not None and (
        isinstance(workers, bool)
        or not (workers == "auto" or isinstance(workers, int))
        or (isinstance(workers, int) and workers <= 0)
    ):
        msg = "workers must be a positive integer, 'auto', or None"
        raise BadRequestError(msg)

    if typing_config is not None:
        typing_config = await run_sync(typing_config.resolve)
    selected_reporter = reporter or NullRunReporter()
    if workers is None:
        return await _run_tests_with_collected_plan(
            filter_items,
            allow_empty=allow_empty,
            capture_output=capture_output,
            fail_fast=fail_fast,
            pdb_on_failure=pdb_on_failure,
            mark=mark,
            keyword=keyword,
            timeout=timeout,
            reporter=selected_reporter,
            benchmark_baseline=benchmark_baseline,
            typing_config=typing_config,
            order=order,
        )
    if pdb_on_failure:
        msg = "Cannot combine pdb_on_failure with workers"
        raise BadRequestError(msg)
    return await run_tests_parallel(
        filter_items,
        allow_empty=allow_empty,
        capture_output=capture_output,
        fail_fast=fail_fast,
        mark=mark,
        keyword=keyword,
        reporter=selected_reporter,
        timeout=timeout,
        workers=workers,
        benchmark_baseline=benchmark_baseline,
        typing_config=typing_config,
    )
