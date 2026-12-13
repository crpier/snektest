lazy import asyncio
lazy import json
lazy import sys
lazy from collections.abc import Callable, Coroutine, Generator
lazy from contextlib import closing, contextmanager, nullcontext, suppress
lazy from dataclasses import dataclass, replace
lazy from math import isfinite
lazy from pathlib import Path
lazy from typing import Literal, Never, cast

lazy from snektest._case_order import MAX_SHUFFLE_SEED, CaseOrder
lazy from snektest._failure_history import History
lazy from snektest._rerun import RerunInvocation, order_replay_command
lazy from snektest._version import __version__
lazy from snektest.agent_docs import (
    get_agent_docs,
    get_example_source,
    get_examples_listing,
)
lazy from snektest.benchmark_baseline import BenchmarkBaseline
lazy from snektest.collection_errors import format_collection_error
lazy from snektest.configuration import (
    ProjectConfig,
    discover_project_root,
    load_project_config,
)
lazy from snektest.diagnostics import snapshot_exception
lazy from snektest.junit import build_junit_xml
lazy from snektest.keywords import KeywordExpression
lazy from snektest.models import (
    ArgsError,
    BadRequestError,
    BenchmarkBaselineRun,
    CollectionDiagnostics,
    CollectionError,
    FilterItem,
    RunInfrastructureError,
    RunResult,
    UnreachableError,
)
lazy from snektest.output import DescriptorOutputCapture
lazy from snektest.presenter import print_error
lazy from snektest.progress import note_interruption, observe_run
lazy from snektest.reporting import (
    ConsoleRunReporter,
    DeferredRunReporter,
    NullRunReporter,
    RunReporter,
)
lazy from snektest.runner import VALID_MARKER_VALUES as VALID_MARKER_VALUES  # noqa: PLC0414
lazy from snektest.runner import WorkerCount as WorkerCount  # noqa: PLC0414
lazy from snektest.runner import (
    _collect_with_diagnostics,
    _invalid_mark_message,
    _is_valid_mark_value,
)
lazy from snektest.runner import run_tests_programmatic as run_tests_programmatic  # noqa: PLC0414
lazy from snektest.runtime import (
    Backend,
    backend_name,
    cancelled_errors,
    host_cancelled_errors,
    host_run_sync,
    run,
    run_sync,
    runtime_scope,
)
lazy from snektest.structured import (
    SUPPORTED_SCHEMA_VERSIONS,
    build_json_collection,
    build_json_summary,
)
lazy from snektest.structured import (
    build_json_error as _json_error_document,
)


def _configuration_cli_error(error: BadRequestError, *, json_output: bool) -> int:
    """Keep configuration errors machine-readable in JSON mode."""
    if json_output:
        print(
            json.dumps(
                _json_error_document(
                    category="configuration",
                    exception=snapshot_exception(
                        type(error), error, error.__traceback__
                    ),
                    exit_code=2,
                    message=str(error),
                    type_name=type(error).__name__,
                )
            )
        )
        return 2
    raise error


TestRunSummary = RunResult
"""Compatibility name for the normalized programmatic run result."""


type CliAction = Literal[
    "agent_docs",
    "help",
    "list_examples",
    "output_schema_versions",
    "show_example",
    "version",
]

_DEFAULT_TIMEOUT_SECONDS = 60.0
_MIN_PROGRESS_INTERVAL = 0.05


@dataclass(frozen=True)
class CliOptions:
    action: CliAction | None = None
    allow_empty: bool = False
    backend: Backend = "asyncio"
    benchmark_baseline: str | None = None
    capture_output: bool = True
    collect_only: bool = False
    durations: int | None = None
    example_name: str | None = None
    fail_fast: bool = False
    failed: bool = False
    filters: tuple[str, ...] = ()
    full_traceback: bool = False
    json_output: bool = False
    junit_output: str | None = None
    pdb_on_failure: bool = False
    progress_output: str | None = None
    progress_interval: float = 5.0
    keyword: str | None = None
    mark: str | None = None
    no_cache: bool = False
    order: Literal["reverse"] | int | None = None
    timeout: float | None = _DEFAULT_TIMEOUT_SECONDS
    typing_config: str | None = None
    update_benchmark_baseline: str | None = None
    verbose: bool = False
    workers: WorkerCount | None = None
    agent_docs_topic: str | None = None


@dataclass(frozen=True)
class ParseError:
    """A CLI usage error, returned by the parser so the caller renders it once.

    Parsing stays pure: every invalid-argument path returns one of these instead
    of printing, so the single render seam lives in `run_script`.
    """

    message: str


HELP_TEXT = """Usage: snektest [OPTIONS] [FILTER ...]

Run snektest tests.
Standalone startup enables context-aware warnings unless Python startup settings
explicitly override it. Opt out with PYTHON_CONTEXT_AWARE_WARNINGS=0 or use
python -X context_aware_warnings=0 -m snektest. Library calls retain host policy.

Filters:
  .                                      Run tests below current directory
  tests/test_file.py                     Run one test file
  tests/test_file.py::test_name          Run one test function
  tests/test_file.py::test_name[param]   Run one parameterized case

Options:
  -h, --help        Show this help message
  --version         Show the installed snektest version
  --output-schema-versions
                    Show supported JSON output schema versions
  -s                Disable stdout/stderr capture
  --capture-output  Capture stdout/stderr, overriding a project default
  --agent-docs [TOPIC]
                    Print the quick start and topic index, one topic, or all topics
  --llms [TOPIC]    Alias for --agent-docs
  --examples        List bundled examples
  --example NAME    Print a bundled example
  --json-output     Print one versioned JSON document to stdout
  --no-json-output  Use console output, overriding a project default
  -v, --verbose     Show every test result in console progress
                    With --collect-only, show console source and fixture hints
  --junit-output PATH
                    Write a JUnit XML report
  --no-junit-output Disable a configured JUnit report
  --progress-output PATH
                    Write lifecycle JSONL to a new sidecar (never stdout)
  --progress-interval SECONDS
                    Still-running interval, at least 0.05 seconds (default: 5)
  --collect-only    List selected test identifiers without running test bodies
  --full-traceback  Include framework frames in collection error diagnostics
  --allow-empty     Exit successfully when no tests are selected
  --reverse         Reverse the selected occurrences after collection and filtering
  --shuffle SEED    Shuffle the selected occurrences with an ASCII decimal seed (0..4294967295)
                    Order options are local-only and cannot combine with --failed
                    or informational commands; also apply to --collect-only
  --failed          Run actionable tests from the last completed run in this project
                    Narrow with -k or --mark instead of positional filters
  --no-cache        Do not read or update failure history
  --benchmark-baseline PATH
                    Compare opted-in benchmarks with a machine-bound baseline
  --update-benchmark-baseline PATH
                    Atomically update opted-in benchmarks after a passing run
  -k, --keyword EXPR
                    Select names and markers with and/or/not and parentheses
  --mark MARK       Run tests marked fast, medium, or slow; marking tests is recommended
  --no-mark         Run every marker, overriding a project default
  --backend NAME   Use asyncio (default) or native Trio for the whole run
  -n, --workers N   Run in N worker processes, or use auto
  --typing-config FILE
                    Use an explicit native ty configuration for static contracts
  --timeout SECONDS Set a finite positive async-test timeout (default: 60)
  --no-timeout      Disable async-test body timeout; cleanup remains bounded
  -x, --fail-fast   Stop after the first actionable failure
  --durations N     Show the N slowest completed tests and their selectors
  --pdb             Drop into post-mortem debugger on first failure

Example commands:
  snektest --agent-docs
  snektest --agent-docs cases
  snektest --agent-docs all
  snektest --examples
  snektest --example async
  snektest examples
  snektest example async
  python -m snektest --agent-docs
"""


# Args that select a CLI action, both as `--flags` and as bare positional words.
_ACTION_ARGS: dict[str, CliAction] = {
    "--agent-docs": "agent_docs",
    "--example": "show_example",
    "--examples": "list_examples",
    "--help": "help",
    "--llms": "agent_docs",
    "--output-schema-versions": "output_schema_versions",
    "--version": "version",
    "-h": "help",
    "example": "show_example",
    "examples": "list_examples",
}


class _InvalidOptionError(Exception):
    """Reject one argument while keeping its consumed position for recovery."""


def _invalid_option(message: str) -> Never:
    raise _InvalidOptionError(message)


@dataclass
class _CliArguments:
    argv: list[str]
    index: int = 0

    def peek(self) -> str | None:
        return self.argv[self.index] if self.index < len(self.argv) else None

    def value(
        self, flag: str, *, duplicate: str | None = None, allow_dash: bool = False
    ) -> str:
        value = self.peek()
        if value is not None and (allow_dash or not value.startswith("-")):
            self.index += 1
        else:
            value = None
        if duplicate is not None:
            _invalid_option(duplicate)
        if value is None:
            if allow_dash:  # --backend reports its accepted names.
                _invalid_option("--backend requires asyncio or trio")
            _invalid_option(f"Missing value for {flag}")
        return value


def _project_timeout(project_config: ProjectConfig | None) -> float | None:
    configured_timeout = project_config.timeout if project_config else None
    if configured_timeout is False:
        return None
    return (
        _DEFAULT_TIMEOUT_SECONDS if configured_timeout is None else configured_timeout
    )


def _parse_timeout(raw_value: str) -> float:
    try:
        timeout = float(raw_value)
    except ValueError:
        _invalid_option(f"Invalid --timeout value: `{raw_value}`. Expected seconds.")
    if not isfinite(timeout):
        _invalid_option(f"Invalid --timeout value: `{raw_value}`. Must be finite.")
    if timeout <= 0:
        _invalid_option(f"Invalid --timeout value: `{raw_value}`. Must be positive.")
    return timeout


def _parse_durations(raw_value: str) -> int:
    try:
        count = int(raw_value)
    except ValueError:
        _invalid_option(
            f"Invalid --durations value: `{raw_value}`. Expected a positive integer."
        )
    if count <= 0:
        _invalid_option(
            f"Invalid --durations value: `{raw_value}`. Must be a positive integer."
        )
    return count


def _parse_shuffle(raw_seed: str) -> int:
    message = "--shuffle requires an ASCII decimal seed from 0 to 4294967295"
    if not raw_seed.isascii() or not raw_seed.isdecimal():
        _invalid_option(message)
    # Only leading zeros can precede the bounded conversion suffix.
    max_digits = len(str(MAX_SHUFFLE_SEED))
    prefix_length = len(raw_seed) - max_digits
    if prefix_length > 0 and raw_seed.count("0", 0, prefix_length) != prefix_length:
        _invalid_option(message)
    seed = int(raw_seed[-max_digits:])
    if seed > MAX_SHUFFLE_SEED:
        _invalid_option(message)
    return seed


def _parse_workers(raw_value: str) -> WorkerCount:
    if raw_value == "auto":
        return "auto"
    try:
        workers = int(raw_value)
    except ValueError:
        _invalid_option(
            f"Invalid --workers value: `{raw_value}`. Expected a positive integer or auto."
        )
    if workers <= 0:
        _invalid_option(
            f"Invalid --workers value: `{raw_value}`. Must be a positive integer."
        )
    return workers


def _print_cli_action(options: CliOptions) -> int:
    output = ""
    if options.action == "help":
        output = HELP_TEXT
    elif options.action == "agent_docs":
        try:
            output = get_agent_docs(options.agent_docs_topic)
        except BadRequestError as e:
            print_error(str(e))
            return 2
    elif options.action == "version":
        output = f"snektest {__version__}\n"
    elif options.action == "output_schema_versions":
        versions = ", ".join(str(version) for version in SUPPORTED_SCHEMA_VERSIONS)
        output = f"JSON output schema versions: {versions}\n"
    elif options.action == "list_examples":
        output = get_examples_listing()
    elif options.action == "show_example":
        if options.example_name is None:
            print_error("Missing example name")
            return 2
        try:
            output = get_example_source(options.example_name)
        except BadRequestError as e:
            print_error(str(e))
            return 2
    print(output, end="")
    return 0


def parse_cli_args(
    argv: list[str], *, project_config: ProjectConfig | None = None
) -> CliOptions | ParseError:
    invocation = _CliInvocation(argv, config=project_config)
    return invocation.configure(invocation.parse())


def _parse_cli_args(  # noqa: C901, PLR0911, PLR0912, PLR0915
    invocation: _CliInvocation,
) -> _CliOverrides | ParseError:
    """Parse argv into CliOptions, or a ParseError on invalid usage.

    Pure: never prints. The caller renders any ParseError once. Value-taking
    flags (`--mark`, `--example`) consume the following arg. `--agent-docs`
    and `--llms` consume an optional topic only if the next arg is neither
    a flag nor an action word; the informational action validates the topic.
    Bare `example`/`examples` select an action; other unconsumed bare args
    are filters.

    The flat per-flag dispatch is intentionally branchy: it is the body of a
    deep module behind a one-call interface. Splitting it to satisfy the
    complexity metric would only re-spread parsing state across helpers.
    """
    action: CliAction | None = None
    agent_docs_topic: str | None = None
    allow_empty = False
    benchmark_baseline: str | None = None
    capture_output: bool | None = None
    collect_only = False
    example_name: str | None = None
    fail_fast = False
    failed = False
    full_traceback = False
    junit_output: str | None = None
    junit_option_seen = False
    keyword: str | None = None
    mark: str | None = None
    mark_option_seen = False
    no_cache = False
    order: CaseOrder | None = None
    pdb_on_failure = False
    progress_output: str | None = None
    progress_interval = 5.0
    progress_interval_seen = False
    timeout: float | None = None
    timeout_option_seen = False
    typing_config: str | None = None
    update_benchmark_baseline: str | None = None
    verbose = False
    workers: WorkerCount | None = None
    backend: Backend | None = None
    filters: list[str] = []
    durations: int | None = None

    arguments = _CliArguments(invocation.arguments)
    first_error: ParseError | None = None
    while (arg := arguments.peek()) is not None:
        arguments.index += 1
        if arg == "--":
            first_error = first_error or ParseError("Invalid option: `--`")
            break
        try:
            chosen_action = _ACTION_ARGS.get(arg)
            if chosen_action is not None:
                duplicate = (
                    "Only one informational command is supported" if action else None
                )
                action = chosen_action
                if chosen_action == "show_example":
                    example_name = arguments.value("--example", duplicate=duplicate)
                elif duplicate is not None:
                    _invalid_option(duplicate)
                elif chosen_action == "agent_docs":
                    candidate = arguments.peek()
                    if (
                        candidate is not None
                        and not candidate.startswith("-")
                        and candidate not in _ACTION_ARGS
                    ):
                        agent_docs_topic = candidate
                        arguments.index += 1
            elif arg == "-s":
                capture_output = False
            elif arg == "--capture-output":
                capture_output = True
            elif arg in {"--json-output", "--no-json-output"}:
                invocation.json_override = arg == "--json-output"
            elif arg in {"-v", "--verbose"}:
                if verbose:
                    _invalid_option("Only one -v or --verbose option is supported")
                verbose = True
            elif arg in {"--progress-output", "--progress-interval"}:
                repeated = (
                    progress_output is not None
                    if arg == "--progress-output"
                    else progress_interval_seen
                )
                value = arguments.value(
                    arg,
                    duplicate=f"Only one {arg} value is supported"
                    if repeated
                    else None,
                )
                if arg == "--progress-output":
                    if value == "-":
                        _invalid_option(
                            "--progress-output requires a file path, not stdout"
                        )
                    progress_output = value
                else:
                    try:
                        progress_interval = float(value)
                    except ValueError:
                        _invalid_option(
                            "--progress-interval must be finite seconds >= 0.05"
                        )
                    if (
                        not isfinite(progress_interval)
                        or progress_interval < _MIN_PROGRESS_INTERVAL
                    ):
                        _invalid_option(
                            "--progress-interval must be finite seconds >= 0.05"
                        )
                    progress_interval_seen = True
            elif arg == "--collect-only":
                collect_only = True
            elif arg == "--full-traceback":
                full_traceback = True
            elif arg == "--junit-output":
                junit_output = arguments.value(
                    arg,
                    duplicate="Only one --junit-output value is supported"
                    if junit_option_seen
                    else None,
                )
                junit_option_seen = True
            elif arg == "--no-junit-output":
                if junit_option_seen:
                    _invalid_option(
                        "Only one --junit-output or --no-junit-output option is supported"
                    )
                junit_output = None
                junit_option_seen = True
            elif arg == "--allow-empty":
                allow_empty = True
            elif arg in {"--reverse", "--shuffle"}:
                duplicate = (
                    "Only one --reverse or --shuffle option is supported"
                    if order is not None
                    else None
                )
                if arg == "--reverse":
                    if duplicate:
                        _invalid_option(duplicate)
                    order = "reverse"
                else:
                    order = _parse_shuffle(arguments.value(arg, duplicate=duplicate))
            elif arg == "--failed":
                if failed:
                    _invalid_option("Only one --failed option is supported")
                failed = True
            elif arg == "--no-cache":
                if no_cache:
                    _invalid_option("Only one --no-cache option is supported")
                no_cache = True
            elif arg in {"--benchmark-baseline", "--update-benchmark-baseline"}:
                duplicate = (
                    "Only one --benchmark-baseline or --update-benchmark-baseline option is supported"
                    if benchmark_baseline is not None
                    or update_benchmark_baseline is not None
                    else None
                )
                baseline_path = arguments.value(arg, duplicate=duplicate)
                if arg == "--benchmark-baseline":
                    benchmark_baseline = baseline_path
                else:
                    update_benchmark_baseline = baseline_path
            elif arg == "--typing-config":
                typing_config = arguments.value(
                    arg,
                    duplicate="Only one --typing-config value is supported"
                    if typing_config is not None
                    else None,
                )
            elif arg == "--pdb":
                pdb_on_failure = True
            elif arg == "--durations":
                durations = _parse_durations(
                    arguments.value(
                        arg,
                        duplicate="Only one --durations option is supported"
                        if durations is not None
                        else None,
                    )
                )
            elif arg in {"-x", "--fail-fast"}:
                fail_fast = True
            elif arg in {"-k", "--keyword"}:
                keyword = arguments.value(
                    arg,
                    duplicate="Only one -k or --keyword expression is supported"
                    if keyword is not None
                    else None,
                )
                KeywordExpression(keyword)
            elif arg == "--mark":
                mark = arguments.value(
                    arg,
                    duplicate="Only one --mark value is supported"
                    if mark_option_seen
                    else None,
                )
                if not _is_valid_mark_value(mark):
                    _invalid_option(_invalid_mark_message(mark))
                mark_option_seen = True
            elif arg == "--no-mark":
                if mark_option_seen:
                    _invalid_option("Only one --mark or --no-mark option is supported")
                mark = None
                mark_option_seen = True
            elif arg == "--timeout":
                timeout = _parse_timeout(
                    arguments.value(
                        arg,
                        duplicate="Only one --timeout or --no-timeout option is supported"
                        if timeout_option_seen
                        else None,
                    )
                )
                timeout_option_seen = True
            elif arg == "--no-timeout":
                if timeout_option_seen:
                    _invalid_option(
                        "Only one --timeout or --no-timeout option is supported"
                    )
                timeout = None
                timeout_option_seen = True
            elif arg == "--backend":
                backend = backend_name(
                    arguments.value(
                        arg,
                        duplicate="Only one --backend option is supported"
                        if backend is not None
                        else None,
                        allow_dash=True,
                    )
                )
            elif arg in {"-n", "--workers"}:
                workers = _parse_workers(
                    arguments.value(
                        arg,
                        duplicate="Only one -n or --workers option is supported"
                        if workers is not None
                        else None,
                    )
                )
            elif arg.startswith("-"):
                _invalid_option(f"Invalid option: `{arg}`")
            else:
                filters.append(arg)
        except (_InvalidOptionError, BadRequestError) as error:
            # Keep the first diagnostic, but continue parsing option positions
            # so the last explicit output flag controls its rendering.
            first_error = first_error or ParseError(str(error))

    if first_error is not None:
        return first_error
    if order is not None:
        if workers is not None:
            return ParseError("Cannot combine --reverse or --shuffle with --workers")
        if failed:
            return ParseError("Cannot combine --reverse or --shuffle with --failed")
        if action is not None:
            return ParseError(
                "Cannot combine --reverse or --shuffle with informational commands"
            )
    if failed:
        if filters:
            return ParseError("Cannot combine --failed with positional selectors")
        if action is not None:
            return ParseError("Cannot combine --failed with informational commands")
        if update_benchmark_baseline is not None:
            return ParseError(
                "Cannot combine --failed with --update-benchmark-baseline"
            )
        if no_cache:
            return ParseError("Cannot combine --failed with --no-cache")
        if not mark_option_seen:
            mark = None
    if action is not None and invocation.json_override is True:
        return ParseError("Cannot combine informational commands with --json-output")
    if action is not None and (
        filters
        or benchmark_baseline is not None
        or keyword is not None
        or junit_option_seen
        or update_benchmark_baseline is not None
        or typing_config is not None
    ):
        return ParseError(
            "Cannot combine informational commands with test filters or baseline options"
        )
    if pdb_on_failure and invocation.json_override is True:
        return ParseError("Cannot combine --pdb with --json-output")
    if pdb_on_failure and workers is not None:
        return ParseError(
            "Cannot combine --pdb with --workers; rerun without --workers to debug locally"
        )
    if progress_interval_seen and progress_output is None:
        return ParseError("--progress-interval requires --progress-output")
    options = CliOptions(
        action=action,
        agent_docs_topic=agent_docs_topic,
        allow_empty=allow_empty,
        backend=backend or "asyncio",
        benchmark_baseline=benchmark_baseline,
        capture_output=True if capture_output is None else capture_output,
        collect_only=collect_only,
        durations=durations,
        example_name=example_name,
        fail_fast=fail_fast,
        failed=failed,
        filters=tuple(filters),
        full_traceback=full_traceback,
        json_output=invocation.json_override is True,
        junit_output=junit_output,
        mark=mark,
        keyword=keyword,
        no_cache=no_cache,
        order=order,
        pdb_on_failure=pdb_on_failure,
        progress_output=progress_output,
        progress_interval=progress_interval,
        timeout=timeout if timeout_option_seen else _DEFAULT_TIMEOUT_SECONDS,
        typing_config=typing_config,
        update_benchmark_baseline=update_benchmark_baseline,
        verbose=verbose,
        workers=workers,
    )
    return _CliOverrides(
        options,
        backend=backend is not None,
        capture=capture_output is not None,
        junit=junit_option_seen,
        mark=mark_option_seen or failed,
        timeout=timeout_option_seen,
    )


def _validate_progress_outputs(options: CliOptions) -> None:
    if options.progress_output is not None:
        progress_path = Path(options.progress_output).resolve()
        if any(
            value is not None and Path(value).resolve() == progress_path
            for value in (options.junit_output, options.update_benchmark_baseline)
        ):
            msg = "Lifecycle progress output must differ from report and baseline output paths"
            raise BadRequestError(msg)


def exit_code_from_summary(summary: RunResult) -> int:
    return summary.exit_code


@dataclass(frozen=True)
class _CliOverrides:
    options: CliOptions
    backend: bool
    capture: bool
    junit: bool
    mark: bool
    timeout: bool


@dataclass
class _CliInvocation:
    arguments: list[str]
    config: ProjectConfig | None = None
    config_started: bool = False
    info: bool = False
    json_override: bool | None = None
    parse_started: bool = False

    def parse(self) -> _CliOverrides | ParseError:
        self.parse_started = True
        parsed = _parse_cli_args(self)
        self.info = (
            isinstance(parsed, _CliOverrides) and parsed.options.action is not None
        )
        return parsed

    def needs_config(self, parsed: _CliOverrides | ParseError) -> bool:
        # Valid info actions bypass defaults. A usage error only needs them
        # if no explicit output flag decides how it will be reported.
        if self.info:
            return False
        return not isinstance(parsed, ParseError) or self.json_override is None

    def configure(self, parsed: _CliOverrides | ParseError) -> CliOptions | ParseError:
        if isinstance(parsed, ParseError):
            return parsed
        options = parsed.options
        if self.info:
            return options
        config = self.config
        json_output = self.json_output()
        if options.pdb_on_failure and json_output:
            return ParseError("Cannot combine --pdb with --json-output")
        filters = options.filters
        if not filters and not options.failed:
            filters = (config.test_paths if config else ()) or (".",)
        return replace(
            options,
            backend=config.backend
            if config and not parsed.backend
            else options.backend,
            capture_output=config.capture_output
            if config and not parsed.capture
            else options.capture_output,
            filters=filters,
            json_output=json_output,
            junit_output=config.junit_output
            if config and not parsed.junit
            else options.junit_output,
            mark=config.mark if config and not parsed.mark else options.mark,
            timeout=_project_timeout(config) if not parsed.timeout else options.timeout,
        )

    def json_output(self) -> bool:
        if self.json_override is not None:
            return self.json_override
        return not self.info and self.config is not None and self.config.json_output

    def error_json_output(self, *, read_default: bool = True) -> bool:
        if not self.parse_started:
            # A caller's runner can fail before awaiting the CLI. Reuse its
            # argument rules without replacing the runner's diagnostic.
            with suppress(Exception):
                _ = self.parse()
        if (
            read_default
            and not self.config_started
            and not self.info
            and self.json_override is None
        ):
            # Opening progress can fail before the normal configuration read.
            # An invalid/unreadable default cannot replace the original error.
            with suppress(Exception):
                self.config = load_project_config(start=Path.cwd())
        return self.json_output()


@dataclass
class _CliCompletion:
    code: int = 2
    status: str = "error"

    def finish(self, code: int) -> int:
        self.code = code
        self.status = "completed" if code == 0 else "failed" if code == 1 else "error"
        return code


@contextmanager
def _cli_observation(options: CliOptions | ParseError) -> Generator[_CliCompletion]:
    completion = _CliCompletion()
    if (
        isinstance(options, ParseError)
        or options.action is not None
        or options.progress_output is None
    ):
        yield completion
        return
    with observe_run(
        Path(options.progress_output), interval=options.progress_interval
    ) as progress:
        try:
            yield completion
        except SystemExit as error:
            completion.status = "interrupted"
            completion.code = (
                error.code
                if isinstance(error.code, int)
                else 0
                if error.code is None
                else 1
            )
            raise
        except (*host_cancelled_errors(), KeyboardInterrupt):
            completion.status = "interrupted"
            raise
        except (
            CollectionError,
            BadRequestError,
            RunInfrastructureError,
            UnreachableError,
        ):
            raise
        except Exception:
            completion.code = 1
            raise
        finally:
            if progress is not None:
                progress.complete(completion.status, completion.code)


async def run_script(
    argv: list[str] | None = None,
    *,
    run_tests_programmatic_fn: Callable[..., Coroutine[object, object, object]]
    | None = None,
) -> int:
    """Run CLI arguments within the caller's async runtime."""
    return await _run_script(
        _CliInvocation(sys.argv[1:] if argv is None else argv),
        run_tests_programmatic_fn=run_tests_programmatic_fn,
    )


async def _run_script(
    invocation: _CliInvocation,
    *,
    run_tests_programmatic_fn: Callable[..., Coroutine[object, object, object]]
    | None = None,
) -> int:
    parsed = invocation.parse()
    with _cli_observation(invocation.configure(parsed)) as completion:
        if invocation.needs_config(parsed):
            invocation.config_started = True
            invocation.config = await host_run_sync(
                load_project_config, start=Path.cwd()
            )
        return completion.finish(
            await _execute_cli(
                invocation, invocation.configure(parsed), run_tests_programmatic_fn
            )
        )


async def _execute_cli(
    invocation: _CliInvocation,
    parsed: CliOptions | ParseError,
    run_tests_programmatic_fn: Callable[..., Coroutine[object, object, object]]
    | None = None,
) -> int:
    if isinstance(parsed, ParseError):
        if invocation.json_output():
            print(
                json.dumps(
                    _json_error_document(
                        category="usage",
                        exit_code=2,
                        message=parsed.message,
                        type_name="ParseError",
                    )
                )
            )
        else:
            print_error(parsed.message)
        return 2

    options = parsed
    if options.action is not None:
        return _print_cli_action(options)
    project_config = invocation.config
    if project_config is None:
        msg = "CLI execution requires validated project configuration"
        raise UnreachableError(msg)
    try:
        with runtime_scope(options.backend):
            return await _run_configured_script(
                options,
                project_config=project_config,
                run_tests_programmatic_fn=run_tests_programmatic_fn,
            )
    except BadRequestError as error:
        return _configuration_cli_error(error, json_output=options.json_output)


def _order_replay_flags(
    options: CliOptions, config: ProjectConfig, order: CaseOrder
) -> list[str]:
    flags = ["--reverse"] if order == "reverse" else ["--shuffle", str(order)]
    if options.mark is not None:
        flags.extend(("--mark", options.mark))
    elif config.mark is not None:
        flags.append("--no-mark")
    if options.keyword is not None:
        flags.extend(("-k", options.keyword))
    if options.durations is not None:
        flags.extend(("--durations", str(options.durations)))
    for enabled, flag in (
        (options.allow_empty, "--allow-empty"),
        (options.fail_fast, "--fail-fast"),
        (options.full_traceback, "--full-traceback"),
        (options.verbose, "--verbose"),
    ):
        if enabled:
            flags.append(flag)
    return flags


def _rerun_invocation(
    options: CliOptions, config: ProjectConfig, *, order: CaseOrder | None = None
) -> RerunInvocation:
    # The canonical CLI module is imported by both module launchers and the
    # installed script. Their initial __main__ module distinguishes the two.
    main_module = sys.modules.get("__main__")
    spec = main_module.__spec__ if main_module is not None else None
    argv = (
        ["python", "-m", "snektest"]
        if spec is not None and spec.name in {"snektest.__main__", "snektest.cli"}
        else ["snektest"]
    )
    if options.backend != config.backend:
        argv.extend(("--backend", options.backend))
    if options.timeout != _project_timeout(config):
        argv.extend(
            ("--no-timeout",)
            if options.timeout is None
            else ("--timeout", str(options.timeout))
        )
    if options.capture_output != config.capture_output:
        argv.append("--capture-output" if options.capture_output else "-s")
    if order is None and config.mark is not None and options.mark != config.mark:
        argv.append("--no-mark")
    if options.workers is not None:
        argv.extend(("--workers", str(options.workers)))
    for flag, path in (
        ("--typing-config", options.typing_config),
        ("--benchmark-baseline", options.benchmark_baseline),
    ):
        if path is not None:
            argv.extend((flag, path))
    for enabled, flag in (
        (config.junit_output is not None, "--no-junit-output"),
        (config.json_output, "--no-json-output"),
        (options.no_cache or order is not None, "--no-cache"),
    ):
        if enabled:
            argv.append(flag)
    replay_flags = (
        _order_replay_flags(options, config, order) if order is not None else []
    )
    return RerunInvocation((*argv, *replay_flags))


def _open_failure_history() -> History:
    # Capture the project and cwd before any selected module can change them.
    return History.open(discover_project_root())


_NO_FAILED_TESTS = "No failed tests in the last completed run."


async def _run_configured_script(  # noqa: C901, PLR0911, PLR0912, PLR0915
    options: CliOptions,
    *,
    project_config: ProjectConfig,
    run_tests_programmatic_fn: Callable[..., Coroutine[object, object, object]] | None,
) -> int:
    history: History | None = None
    try:
        if options.failed:
            history = await run_sync(_open_failure_history)
            filter_items = await run_sync(history.load)
        else:
            filter_items = [FilterItem(item) for item in options.filters]
    except ArgsError as error:
        if options.json_output:
            print(
                json.dumps(
                    _json_error_document(
                        category="usage",
                        exception=snapshot_exception(
                            type(error), error, error.__traceback__
                        ),
                        exit_code=2,
                        message=str(error),
                        type_name=type(error).__name__,
                    )
                )
            )
        else:
            print_error(str(error))
        return 2

    if options.progress_output is not None:
        await run_sync(_validate_progress_outputs, options)

    empty_history = options.failed and not filter_items
    allow_empty = options.allow_empty or empty_history
    # An empty expression selects all names, but still applies the marker
    # globally, after validating every cached occurrence.
    keyword = options.keyword
    if options.failed and options.mark is not None and keyword is None:
        keyword = ""

    if options.collect_only:
        listing_cwd = None
        if options.verbose and not options.json_output:
            # Imports may change cwd; navigation is relative to the invocation.
            with suppress(OSError, ValueError):
                listing_cwd = Path.cwd().resolve()
        collection_diagnostics = CollectionDiagnostics()
        descriptor_capture = DescriptorOutputCapture() if options.json_output else None
        capture_context = descriptor_capture or nullcontext()
        try:
            with capture_context:
                test_cases = await run_sync(
                    _collect_with_diagnostics,
                    filter_items,
                    allow_empty=allow_empty,
                    capture_output=options.capture_output,
                    diagnostics=collection_diagnostics,
                    mark=options.mark,
                    keyword=keyword,
                    order=options.order,
                )
        except CollectionError as error:
            if descriptor_capture is not None:
                error.uncaptured_output = descriptor_capture.release()
            if not options.json_output:
                raise
            document = _json_error_document(
                category="collection",
                exception=(
                    error.collection_diagnostic
                    or snapshot_exception(type(error), error, error.__traceback__)
                ),
                exit_code=2,
                message=str(error),
                type_name=type(error).__name__,
            )
            document["collection_output"] = error.collection_output
            document["collection_warnings"] = list(error.collection_warnings)
            document["uncaptured_output"] = error.uncaptured_output
            print(json.dumps(document))
            return 2
        uncaptured_output = descriptor_capture.release() if descriptor_capture else ""
        if options.json_output:
            print(
                json.dumps(
                    build_json_collection(
                        test_cases,
                        collection_diagnostics,
                        uncaptured_output=uncaptured_output,
                    )
                )
            )
        else:
            if options.verbose:
                from snektest._collection_listing import (  # noqa: PLC0415 -- opt-in console only
                    print_collection_listing,
                )

                print_collection_listing(test_cases, cwd=listing_cwd)
            else:
                for test_case in test_cases:
                    print(test_case.name)
            test_word = "test" if len(test_cases) == 1 else "tests"
            print(f"{len(test_cases)} {test_word} collected")
            if empty_history:
                print(_NO_FAILED_TESTS)
        return 0

    if history is None and not options.no_cache:
        history = await run_sync(_open_failure_history)
    project_root = (
        await run_sync(discover_project_root)
        if options.benchmark_baseline is not None
        or options.update_benchmark_baseline is not None
        else None
    )
    benchmark_baseline: BenchmarkBaseline | None = None
    if options.benchmark_baseline is not None and project_root is not None:
        try:
            benchmark_baseline = await run_sync(
                BenchmarkBaseline.load,
                Path(options.benchmark_baseline),
                project_root=project_root,
            )
        except BadRequestError as error:
            return _configuration_cli_error(error, json_output=options.json_output)

    runner = run_tests_programmatic_fn or run_tests_programmatic
    deferred_reporter: DeferredRunReporter | None = None
    if options.json_output:
        reporter: RunReporter = NullRunReporter(retain_passed_output=True)
    else:
        defer = (
            options.update_benchmark_baseline is not None
            or options.benchmark_baseline is not None
        )
        reporter = ConsoleRunReporter(
            durations=options.durations,
            retain_passed_output=not defer and options.junit_output is not None,
            rerun=_rerun_invocation(options, project_config),
            order_replay=(
                order_replay_command(
                    _rerun_invocation(
                        options, project_config, order=options.order
                    ).argv,
                    options.filters,
                )
                if options.order is not None
                else None
            ),
            verbose=options.verbose,
        )
        if defer:
            deferred_reporter = DeferredRunReporter(reporter)
            reporter = deferred_reporter
    descriptor_capture = DescriptorOutputCapture() if options.json_output else None
    capture_context = descriptor_capture or nullcontext()
    structured_error: dict[str, object] | None = None
    structured_exit_code = 2
    summary: RunResult | None = None
    with capture_context:
        try:
            summary = cast(
                "RunResult",
                await runner(
                    filter_items,
                    allow_empty=allow_empty,
                    capture_output=options.capture_output,
                    fail_fast=options.fail_fast,
                    pdb_on_failure=options.pdb_on_failure,
                    mark=options.mark,
                    keyword=keyword,
                    timeout=options.timeout,
                    reporter=reporter,
                    benchmark_baseline=benchmark_baseline,
                    typing_config=Path(options.typing_config)
                    if options.typing_config is not None
                    else None,
                    workers=options.workers,
                    backend=options.backend,
                    **({"order": options.order} if options.order is not None else {}),
                ),
            )
        except cancelled_errors() as error:
            note_interruption()
            if not options.json_output:
                return 2
            structured_error = _json_error_document(
                category="interrupted",
                exception=snapshot_exception(type(error), error, error.__traceback__),
                exit_code=2,
                message=str(error),
                type_name=type(error).__name__,
            )
        except CollectionError as error:
            if not options.json_output:
                raise
            structured_error = _json_error_document(
                category="collection",
                exception=(
                    error.collection_diagnostic
                    or snapshot_exception(type(error), error, error.__traceback__)
                ),
                exit_code=2,
                message=str(error),
                type_name=type(error).__name__,
            )
            structured_error["collection_output"] = error.collection_output
            structured_error["collection_warnings"] = list(error.collection_warnings)
        except BadRequestError as error:
            if not options.json_output:
                raise
            structured_error = _json_error_document(
                category="configuration",
                exception=snapshot_exception(type(error), error, error.__traceback__),
                exit_code=2,
                message=str(error),
                type_name=type(error).__name__,
            )
        except RunInfrastructureError as error:
            if not options.json_output:
                raise
            structured_error = _json_error_document(
                category="infrastructure",
                exception=snapshot_exception(type(error), error, error.__traceback__),
                exit_code=2,
                message=str(error),
                type_name=type(error).__name__,
            )
        except UnreachableError as error:
            if not options.json_output:
                raise
            structured_error = _json_error_document(
                category="internal",
                exception=snapshot_exception(type(error), error, error.__traceback__),
                exit_code=2,
                message=str(error),
                type_name=type(error).__name__,
            )
        except SystemExit as error:
            note_interruption()
            if not options.json_output:
                raise
            structured_exit_code = error.code if isinstance(error.code, int) else 2
            structured_error = _json_error_document(
                category="interrupted",
                exception=snapshot_exception(type(error), error, error.__traceback__),
                exit_code=structured_exit_code,
                message=str(error),
                type_name=type(error).__name__,
            )
        except KeyboardInterrupt as error:
            note_interruption()
            if not options.json_output:
                raise
            structured_error = _json_error_document(
                category="interrupted",
                exception=snapshot_exception(type(error), error, error.__traceback__),
                exit_code=2,
                message=str(error),
                type_name=type(error).__name__,
            )
        except Exception as error:
            if not options.json_output:
                raise
            structured_exit_code = 1
            structured_error = _json_error_document(
                category="unexpected",
                exception=snapshot_exception(type(error), error, error.__traceback__),
                exit_code=structured_exit_code,
                message=str(error),
                type_name=type(error).__name__,
            )
    uncaptured_output = descriptor_capture.release() if descriptor_capture else ""
    if structured_error is not None:
        structured_error["uncaptured_output"] = uncaptured_output
        print(json.dumps(structured_error))
        return structured_exit_code
    if summary is None:
        message = "test runner returned neither a run nor an error"
        raise UnreachableError(message)

    if benchmark_baseline is not None:
        summary.benchmark_baseline = BenchmarkBaselineRun(
            machine=benchmark_baseline.machine,
            mode="compare",
            path=options.benchmark_baseline or "",
        )
    elif options.update_benchmark_baseline is not None and project_root is not None:
        baseline_run = BenchmarkBaselineRun(
            mode="update",
            path=options.update_benchmark_baseline,
        )
        if exit_code_from_summary(summary) == 0:
            try:
                baseline_update = await run_sync(
                    BenchmarkBaseline.update,
                    Path(options.update_benchmark_baseline),
                    project_root=project_root,
                    test_results=summary.test_results,
                    filter_items=filter_items,
                    mark=options.mark,
                    keyword=options.keyword,
                )
            except BadRequestError as error:
                return _configuration_cli_error(error, json_output=options.json_output)
            baseline_run = BenchmarkBaselineRun(
                machine=baseline_update.baseline.machine,
                mode="update",
                path=options.update_benchmark_baseline,
                updated_entries=baseline_update.updated_entries,
                written=True,
            )
            if not options.json_output:
                print(
                    f"Updated {baseline_update.updated_entries} benchmark baseline "
                    f"entries in {options.update_benchmark_baseline}"
                )
        summary.benchmark_baseline = baseline_run

    if options.junit_output is not None:
        try:
            _ = await run_sync(
                Path(options.junit_output).write_text,
                build_junit_xml(summary),
                encoding="utf-8",
            )
        except OSError as error:
            message = f"Could not write JUnit output `{options.junit_output}`: {error}"
            if options.json_output:
                document = _json_error_document(
                    category="configuration",
                    exit_code=2,
                    message=message,
                    type_name="BadRequestError",
                )
                document["uncaptured_output"] = uncaptured_output
                print(json.dumps(document))
                return 2
            raise BadRequestError(message) from error

    if deferred_reporter is not None:
        deferred_reporter.finish()

    if options.json_output:
        print(
            json.dumps(
                build_json_summary(
                    summary,
                    uncaptured_output=uncaptured_output,
                )
            )
        )

    elif empty_history:
        print(_NO_FAILED_TESTS)

    # Report/baseline failures and incomplete commands leave the prior run alone.
    if history is not None:
        saved = await run_sync(history.save, summary.rerun_selectors)
        if not saved and not options.json_output:
            with suppress(OSError, ValueError):
                print(
                    "Warning: could not update Snektest failure history.",
                    file=sys.stderr,
                )

    return exit_code_from_summary(summary)


def _standalone_runner(invocation: _CliInvocation) -> int:
    parsed = invocation.parse()
    with _cli_observation(invocation.configure(parsed)) as completion:
        if invocation.needs_config(parsed):
            invocation.config_started = True
            invocation.config = load_project_config(start=Path.cwd())
        options = invocation.configure(parsed)
        if isinstance(options, ParseError) or options.action is not None:
            with closing(_execute_cli(invocation, options)) as coroutine:
                return completion.finish(asyncio.run(coroutine))
        return completion.finish(
            run(lambda: _execute_cli(invocation, options), backend=options.backend)
        )


def main() -> None:
    """Main entry point for the CLI."""
    sys.exit(_main_inner(_CliInvocation(sys.argv[1:])))


def main_inner(
    *,
    async_runner: Callable[[Coroutine[object, object, int]], int],
    argv: list[str] | None = None,
) -> int:
    return _main_inner(
        _CliInvocation(sys.argv[1:] if argv is None else argv),
        async_runner=async_runner,
    )


def _main_inner(  # noqa: C901, PLR0911, PLR0912
    invocation: _CliInvocation,
    *,
    async_runner: Callable[[Coroutine[object, object, int]], int] | None = None,
) -> int:

    def render_error(
        error: BaseException,
        *,
        category: str,
        exit_code: int,
    ) -> int:
        diagnostic = (
            error.collection_diagnostic if isinstance(error, CollectionError) else None
        ) or snapshot_exception(type(error), error, error.__traceback__)
        document = _json_error_document(
            category=category,
            exception=diagnostic,
            exit_code=exit_code,
            message=str(error),
            type_name=type(error).__name__,
        )
        if isinstance(error, CollectionError):
            document["collection_output"] = error.collection_output
            document["collection_warnings"] = list(error.collection_warnings)
            document["uncaptured_output"] = error.uncaptured_output
        print(json.dumps(document))
        return exit_code

    try:
        if async_runner is None:
            return _standalone_runner(invocation)
        with closing(_run_script(invocation)) as coroutine:
            return async_runner(coroutine)
    except CollectionError as error:
        if invocation.error_json_output():
            return render_error(error, category="collection", exit_code=2)
        print_error(
            format_collection_error(
                error, full_traceback="--full-traceback" in invocation.arguments
            ),
            soft_wrap=True,
        )
        return 2
    except BadRequestError as error:
        if invocation.error_json_output():
            return render_error(error, category="configuration", exit_code=2)
        print_error(f"Bad request error: {error}")
        return 2
    except RunInfrastructureError as error:
        if invocation.error_json_output():
            return render_error(error, category="infrastructure", exit_code=2)
        print_error(f"Run infrastructure error: {error}")
        return 2
    except UnreachableError as error:
        if invocation.error_json_output():
            return render_error(error, category="internal", exit_code=2)
        print_error(f"Internal error: {error}")
        return 2
    except KeyboardInterrupt as error:
        if invocation.error_json_output(read_default=False):
            return render_error(error, category="interrupted", exit_code=2)
        print_error("Interrupted by user")
        return 2
    except Exception as error:
        if invocation.error_json_output():
            return render_error(error, category="unexpected", exit_code=1)
        print_error(f"Unexpected error: {error}")
        return 1


if __name__ == "__main__":
    lazy from snektest._bootstrap import main as bootstrap_main

    bootstrap_main()
