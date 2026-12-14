"""Choose CLI report policy and render versioned command errors."""

lazy import json

lazy from snektest._rerun import DEFAULT_RERUN_INVOCATION, RerunInvocation
lazy from snektest.diagnostics import snapshot_exception
lazy from snektest.models import CollectionError, RunResult
lazy from snektest.output import DescriptorOutputCapture
lazy from snektest.reporting import (
    ConsoleRunReporter,
    DeferredRunReporter,
    NullRunReporter,
    RunReporter,
)
lazy from snektest.structured import build_json_error, build_json_summary


def make_run_reporter(  # noqa: PLR0913
    *,
    json_output: bool,
    junit_output: bool,
    defer_console: bool,
    durations: int | None,
    rerun: RerunInvocation | None,
    order_replay: str | None,
    verbose: bool,
) -> RunReporter:
    if json_output:
        return NullRunReporter(retain_passed_output=True)
    reporter = ConsoleRunReporter(
        durations=durations,
        # JUnit consumes the completed result even if the console is deferred.
        retain_passed_output=junit_output,
        rerun=rerun if rerun is not None else DEFAULT_RERUN_INVOCATION,
        order_replay=order_replay,
        verbose=verbose,
    )
    return DeferredRunReporter(reporter) if defer_console else reporter


def finish_run_report(
    reporter: RunReporter,
    summary: RunResult,
    *,
    json_output: bool,
    uncaptured_output: str,
) -> None:
    if isinstance(reporter, DeferredRunReporter):
        reporter.finish()
    if json_output:
        emit_json(build_json_summary(summary, uncaptured_output=uncaptured_output))


def emit_json(document: dict[str, object]) -> None:
    print(json.dumps(document))


def emit_json_message_error(
    message: str, *, category: str, type_name: str, uncaptured_output: str = ""
) -> int:
    document = build_json_error(
        category=category, exit_code=2, message=message, type_name=type_name
    )
    document["uncaptured_output"] = uncaptured_output
    emit_json(document)
    return 2


def emit_json_exception(
    error: BaseException,
    *,
    category: str,
    exit_code: int = 2,
    capture: DescriptorOutputCapture | None = None,
) -> int:
    """Use a transported diagnostic or take one snapshot before restoring streams."""
    collection = error if isinstance(error, CollectionError) else None
    diagnostic = collection.collection_diagnostic if collection is not None else None
    if diagnostic is None:
        diagnostic = snapshot_exception(type(error), error, error.__traceback__)
    document = build_json_error(
        category=category,
        exit_code=exit_code,
        message=diagnostic.message,
        type_name=diagnostic.type_name,
        exception=diagnostic,
    )
    if collection is not None:
        document["collection_output"] = collection.collection_output
        document["collection_warnings"] = list(collection.collection_warnings)
        document["uncaptured_output"] = collection.uncaptured_output
    if capture is not None:
        # The formatter is user code and can write to either descriptor.
        document["uncaptured_output"] = capture.release()
    emit_json(document)
    return exit_code
