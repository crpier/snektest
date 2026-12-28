from __future__ import annotations

import asyncio
import contextlib
import json
import runpy
import sys
import tempfile
from collections.abc import Callable
from io import StringIO
from pathlib import Path
from typing import cast

from snektest import (
    __version__,
    assert_eq,
    assert_in,
    assert_is_none,
    assert_isinstance,
    assert_raises,
    cases,
    test,
)
from snektest.cli import (
    CliOptions,
    ParseError,
    main,
    main_inner,
    parse_cli_args,
    run_script,
    run_tests_programmatic,
)
from snektest.models import (
    BadRequestError,
    CollectionError,
    ExpectedFailureResult,
    FilterItem,
    PassedResult,
    RunResult,
    SkippedResult,
    TestName,
    TestResult,
    UnexpectedPassResult,
    UnreachableError,
)
from snektest.reporting import ConsoleRunReporter


@test()
def test_parse_cli_args_invalid_option_returns_error() -> None:
    result = parse_cli_args(["--nope"])
    result = assert_isinstance(result, ParseError)
    assert_in("Invalid option", result.message)


@test()
def test_parse_cli_args_defaults_to_dot() -> None:
    options = parse_cli_args([])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.filters, (".",))
    assert_eq(options.action, None)
    assert_eq(options.allow_empty, False)
    assert_eq(options.capture_output, True)
    assert_eq(options.json_output, False)
    assert_eq(options.pdb_on_failure, False)
    assert_eq(options.mark, None)
    assert_eq(options.order, None)
    assert_eq(options.verbose, False)
    assert_eq(options.workers, None)


@test()
def test_parse_cli_args_verbose_allows_json_and_collection() -> None:
    for flag in ("-v", "--verbose"):
        options = assert_isinstance(
            parse_cli_args([flag, "--json-output", "--collect-only", "."]), CliOptions
        )
        assert_eq(options.verbose, True)
        assert_eq(options.json_output, True)
        assert_eq(options.collect_only, True)


@test()
def test_parse_cli_args_verbose_rejects_repeated_flags() -> None:
    for flags in (["-v", "-v"], ["--verbose", "--verbose"], ["-v", "--verbose"]):
        result = assert_isinstance(parse_cli_args(flags), ParseError)
        assert_eq(result.message, "Only one -v or --verbose option is supported")


@test()
def test_parse_cli_args_allow_empty() -> None:
    options = assert_isinstance(parse_cli_args(["--allow-empty", "."]), CliOptions)

    assert_eq(options.allow_empty, True)


@test()
def test_parse_cli_args_reverse_keeps_input_occurrences() -> None:
    filters = ("test_first.py", "test_other.py::test_case[row]", "test_first.py")
    options = assert_isinstance(
        parse_cli_args(
            [*filters, "--reverse", "--collect-only", "--json-output", "-v"]
        ),
        CliOptions,
    )
    assert_eq(options.order, "reverse")
    assert_eq(options.filters, filters)
    assert_eq(options.collect_only, True)
    assert_eq(options.json_output, True)
    assert_eq(options.verbose, True)


@cases
def test_parse_cli_args_shuffle_seed(raw: str, *, seed: int) -> None:
    options = assert_isinstance(parse_cli_args(["--shuffle", raw]), CliOptions)
    assert_eq(options.order, seed)


test_parse_cli_args_shuffle_seed.case("zero", "0", seed=0)
test_parse_cli_args_shuffle_seed.case("maximum", "4294967295", seed=4_294_967_295)
test_parse_cli_args_shuffle_seed.case("leading-zeros", "0" * 10_000 + "7", seed=7)


@cases
def test_parse_cli_args_rejects_bad_shuffle_seed(raw: str) -> None:
    error = assert_isinstance(parse_cli_args(["--shuffle", raw]), ParseError)
    assert_in("--shuffle", error.message)


test_parse_cli_args_rejects_bad_shuffle_seed.case("overflow", "4294967296")
test_parse_cli_args_rejects_bad_shuffle_seed.case("enormous", "9" * 10_000)
test_parse_cli_args_rejects_bad_shuffle_seed.case("unicode", "\uff11\uff12")
test_parse_cli_args_rejects_bad_shuffle_seed.case("negative", "-1")
test_parse_cli_args_rejects_bad_shuffle_seed.case("plus", "+1")
test_parse_cli_args_rejects_bad_shuffle_seed.case("underscores", "1_2")
test_parse_cli_args_rejects_bad_shuffle_seed.case("whitespace", " 1")
test_parse_cli_args_rejects_bad_shuffle_seed.case("empty", "")


@test()
def test_parse_cli_args_shuffle_requires_seed() -> None:
    error = assert_isinstance(
        parse_cli_args(["--shuffle", "--collect-only"]), ParseError
    )
    assert_in("Missing value for --shuffle", error.message)


@cases
def test_parse_cli_args_rejects_order_conflicts(
    flags: tuple[str, ...], *, message: str
) -> None:
    for order in (("--reverse",), ("--shuffle", "0")):
        for args in ((*flags, *order), (*order, *flags)):
            error = assert_isinstance(parse_cli_args(list(args)), ParseError)
            assert_in(message, error.message)


test_parse_cli_args_rejects_order_conflicts.case(
    "workers-one", ("-n", "1"), message="--workers"
)
test_parse_cli_args_rejects_order_conflicts.case(
    "workers-auto", ("--workers", "auto"), message="--workers"
)
test_parse_cli_args_rejects_order_conflicts.case(
    "history", ("--failed",), message="--failed"
)
test_parse_cli_args_rejects_order_conflicts.case(
    "help", ("--help",), message="informational commands"
)
test_parse_cli_args_rejects_order_conflicts.case(
    "example", ("example", "basic"), message="informational commands"
)
test_parse_cli_args_rejects_order_conflicts.case(
    "reverse", ("--reverse",), message="Only one"
)
test_parse_cli_args_rejects_order_conflicts.case(
    "shuffle-zero", ("--shuffle", "0"), message="Only one"
)


@test()
def test_parse_cli_args_workers_accepts_count_and_auto() -> None:
    count_options = assert_isinstance(parse_cli_args(["-n", "3", "."]), CliOptions)
    auto_options = assert_isinstance(
        parse_cli_args(["--workers", "auto", "."]), CliOptions
    )

    assert_eq(count_options.workers, 3)
    assert_eq(auto_options.workers, "auto")


@test()
def test_parse_cli_args_workers_rejects_invalid_and_repeated_values() -> None:
    zero = assert_isinstance(parse_cli_args(["-n", "0"]), ParseError)
    invalid = assert_isinstance(parse_cli_args(["--workers", "many"]), ParseError)
    repeated = assert_isinstance(
        parse_cli_args(["-n", "2", "--workers", "3"]), ParseError
    )

    assert_in("positive", zero.message)
    assert_in("positive integer or auto", invalid.message)
    assert_in("Only one", repeated.message)


@test()
def test_parse_cli_args_rejects_workers_with_pdb() -> None:
    result = assert_isinstance(
        parse_cli_args(["--pdb", "--workers", "1", "."]), ParseError
    )

    assert_in("rerun without --workers", result.message)


@test()
def test_parse_cli_args_allows_uncaptured_json_output() -> None:
    options = assert_isinstance(
        parse_cli_args(["-s", "--json-output", "."]), CliOptions
    )

    assert_eq(options.capture_output, False)
    assert_eq(options.json_output, True)


@test()
async def test_programmatic_workers_rejects_non_positive_and_bool() -> None:
    with assert_raises(BadRequestError):
        _ = await run_tests_programmatic([], workers=0)
    with assert_raises(BadRequestError):
        _ = await run_tests_programmatic([], workers=True)


@test()
def test_parse_cli_args_timeout_flag_parses_seconds() -> None:
    options = parse_cli_args(["--timeout", "1.5", "."])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.timeout, 1.5)


@test()
def test_parse_cli_args_timeout_defaults_to_sixty_seconds() -> None:
    options = parse_cli_args(["."])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.timeout, 60.0)


@test()
def test_parse_cli_args_no_timeout_disables_default() -> None:
    options = parse_cli_args(["--no-timeout", "."])
    options = assert_isinstance(options, CliOptions)

    assert_is_none(options.timeout)


@test()
def test_parse_cli_args_timeout_rejects_non_numeric() -> None:
    result = parse_cli_args(["--timeout", "abc"])
    result = assert_isinstance(result, ParseError)
    assert_in("Expected seconds", result.message)


@test()
def test_parse_cli_args_timeout_rejects_non_positive() -> None:
    result = parse_cli_args(["--timeout", "0"])
    result = assert_isinstance(result, ParseError)
    assert_in("Must be positive", result.message)


@test()
def test_parse_cli_args_timeout_rejects_non_finite_values() -> None:
    for raw_timeout in ("nan", "inf", "+inf", "1e309"):
        result = parse_cli_args(["--timeout", raw_timeout])
        result = assert_isinstance(result, ParseError)
        assert_in("finite", result.message)


@test()
def test_parse_cli_args_timeout_boundaries() -> None:
    smallest = assert_isinstance(parse_cli_args(["--timeout", "5e-324"]), CliOptions)
    largest = assert_isinstance(
        parse_cli_args(["--timeout", "1.7976931348623157e308"]), CliOptions
    )

    assert_eq(smallest.timeout, 5e-324)
    assert_eq(largest.timeout, 1.7976931348623157e308)
    for raw_timeout in ("1e-999", "-1", "-inf"):
        _ = assert_isinstance(
            parse_cli_args(["--timeout", raw_timeout]),
            ParseError,
        )


@test()
def test_parse_cli_args_timeout_rejects_repeats() -> None:
    result = parse_cli_args(["--timeout", "1", "--timeout", "2"])
    result = assert_isinstance(result, ParseError)
    assert_in("Only one --timeout", result.message)


@test()
def test_parse_cli_args_timeout_rejects_no_timeout_conflict() -> None:
    result = parse_cli_args(["--timeout", "1", "--no-timeout"])
    result = assert_isinstance(result, ParseError)
    assert_in("Only one --timeout", result.message)


@test()
def test_parse_cli_args_timeout_requires_value() -> None:
    result = parse_cli_args(["--timeout"])
    result = assert_isinstance(result, ParseError)
    assert_in("Missing value for --timeout", result.message)


@test()
def test_parse_cli_args_s_flag_disables_capture() -> None:
    options = parse_cli_args(["-s", "."])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.capture_output, False)
    assert_eq(options.mark, None)


@test()
def test_parse_cli_args_benchmark_baseline() -> None:
    options = parse_cli_args(["--benchmark-baseline", "benchmarks.json", "."])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.benchmark_baseline, "benchmarks.json")
    assert_eq(options.update_benchmark_baseline, None)


@test()
def test_parse_cli_args_update_benchmark_baseline() -> None:
    options = parse_cli_args(["--update-benchmark-baseline", "benchmarks.json", "."])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.benchmark_baseline, None)
    assert_eq(options.update_benchmark_baseline, "benchmarks.json")


@test()
def test_parse_cli_args_rejects_baseline_mode_conflict() -> None:
    result = parse_cli_args(
        [
            "--benchmark-baseline",
            "old.json",
            "--update-benchmark-baseline",
            "new.json",
        ]
    )
    result = assert_isinstance(result, ParseError)

    assert_in("Only one --benchmark-baseline", result.message)


@test()
def test_parse_cli_args_version_action() -> None:
    result = assert_isinstance(parse_cli_args(["--version"]), CliOptions)

    assert_eq(result.action, "version")
    assert_eq(result.filters, ())


@test()
def test_parse_cli_args_agent_docs_action() -> None:
    for flag in ("--agent-docs", "--llms"):
        options = assert_isinstance(parse_cli_args([flag]), CliOptions)
        assert_eq(options.filters, ())
        assert_eq(options.action, "agent_docs")
        assert_is_none(options.agent_docs_topic)

        for topic in ("cases", "all", "unknown-topic"):
            options = assert_isinstance(parse_cli_args([flag, topic]), CliOptions)
            assert_eq(options.filters, ())
            assert_eq(options.action, "agent_docs")
            assert_eq(options.agent_docs_topic, topic)


@test()
def test_parse_cli_args_agent_docs_does_not_consume_flags() -> None:
    options = assert_isinstance(
        parse_cli_args(["--agent-docs", "--no-cache"]), CliOptions
    )
    assert_is_none(options.agent_docs_topic)
    assert_eq(options.no_cache, True)


@test()
def test_parse_cli_args_agent_docs_conflicts_with_other_actions() -> None:
    for argv in (
        ["--agent-docs", "examples"],
        ["--llms", "example", "async"],
        ["--agent-docs", "--example", "basic"],
        ["--agent-docs", "--help"],
        ["--agent-docs", "cases", "--agent-docs"],
        ["--llms", "--agent-docs", "all"],
    ):
        result = assert_isinstance(parse_cli_args(argv), ParseError)
        assert_in("Only one informational command", result.message)


@test()
def test_parse_cli_args_agent_docs_conflicts_with_test_filters() -> None:
    for argv in (
        ["--agent-docs", "cases", "test_price.py"],
        ["test_price.py", "--llms", "cases"],
        ["--agent-docs", "--no-cache", "cases"],
        ["--llms", "all", "-k", "price"],
    ):
        result = assert_isinstance(parse_cli_args(argv), ParseError)
        assert_in(
            "Cannot combine informational commands with test filters", result.message
        )


@test()
def test_parse_cli_args_example_command_action() -> None:
    options = parse_cli_args(["example", "async"])
    options = assert_isinstance(options, CliOptions)

    assert_eq(options.filters, ())
    assert_eq(options.action, "show_example")
    assert_eq(options.example_name, "async")


@test()
def test_parse_cli_args_duplicate_action_returns_error() -> None:
    result = parse_cli_args(["--help", "--examples"])
    result = assert_isinstance(result, ParseError)
    assert_in("Only one informational command", result.message)


@test()
def test_parse_cli_args_action_with_filter_returns_error() -> None:
    result = parse_cli_args(["--help", "."])
    result = assert_isinstance(result, ParseError)
    assert_in("Cannot combine", result.message)


@test()
async def test_run_script_returns_2_on_args_error() -> None:
    result = await run_script(["does-not-exist"])
    assert_eq(result, 2)


@test()
async def test_run_script_returns_parse_cli_args_exit_code() -> None:
    result = await run_script(["--nope"])
    assert_eq(result, 2)


@test()
async def test_run_script_prints_version() -> None:
    buffer = StringIO()
    with contextlib.redirect_stdout(buffer):
        result = await run_script(["--version"])

    assert_eq(result, 0)
    assert_eq(buffer.getvalue(), f"snektest {__version__}\n")


@test()
async def test_run_script_prints_agent_docs() -> None:
    buffer = StringIO()
    with contextlib.redirect_stdout(buffer):
        result = await run_script(["--llms"])

    assert_eq(result, 0)
    assert_in("'test_price.py::test_price[small]'", buffer.getvalue())


@test()
async def test_run_script_prints_help_with_agent_docs_option() -> None:
    buffer = StringIO()
    with contextlib.redirect_stdout(buffer):
        result = await run_script(["--help"])

    assert_eq(result, 0)
    assert_in("--agent-docs [TOPIC]", buffer.getvalue())
    assert_in("--llms [TOPIC]", buffer.getvalue())
    assert_in("snektest --agent-docs all", buffer.getvalue())
    assert_in("--version", buffer.getvalue())
    assert_in("-v, --verbose", buffer.getvalue())
    assert_in("--reverse", buffer.getvalue())
    assert_in("--shuffle SEED", buffer.getvalue())


@test()
async def test_run_script_lists_examples() -> None:
    buffer = StringIO()
    with contextlib.redirect_stdout(buffer):
        result = await run_script(["--examples"])

    assert_eq(result, 0)
    assert_in("basic", buffer.getvalue())
    assert_in("async", buffer.getvalue())


@test()
async def test_run_script_prints_named_example() -> None:
    buffer = StringIO()
    with contextlib.redirect_stdout(buffer):
        result = await run_script(["--example", "fixtures"])

    assert_eq(result, 0)
    assert_in("@fixture(scope=Scope.SESSION)", buffer.getvalue())


@test()
async def test_run_script_rejects_unknown_example() -> None:
    result = await run_script(["--example", "missing"])
    assert_eq(result, 2)


@test()
async def test_run_script_returns_2_on_cancelled_error() -> None:
    async def raise_cancelled(*args: object, **kwargs: object) -> object:
        _ = (args, kwargs)
        raise asyncio.CancelledError

    result = await run_script(["."], run_tests_programmatic_fn=raise_cancelled)
    assert_eq(result, 2)


@test()
async def test_run_script_forwards_default_timeout() -> None:
    received_timeouts: list[object] = []

    async def record_timeout(*args: object, **kwargs: object) -> object:
        _ = args
        received_timeouts.append(kwargs["timeout"])
        raise asyncio.CancelledError

    _ = await run_script(["."], run_tests_programmatic_fn=record_timeout)

    assert_eq(received_timeouts, [60.0])


@test()
async def test_run_tests_programmatic_allows_intentional_empty_plan() -> None:
    summary = await run_tests_programmatic([], allow_empty=True)

    assert_eq(summary.total_tests, 0)
    assert_eq(summary.test_results, [])


@test()
async def test_run_tests_programmatic_rejects_unknown_marker() -> None:
    with assert_raises(BadRequestError):
        _ = await run_tests_programmatic([FilterItem(".")], mark="needs-s3")


@test()
async def test_run_tests_programmatic_rejects_missing_explicit_test_name() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_missing_explicit_name.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def test_one() -> None:
    pass
""".lstrip()
        )

        with assert_raises(CollectionError) as raised:
            _ = await run_tests_programmatic([FilterItem(f"{test_file}::aaa")])
        with assert_raises(CollectionError):
            _ = await run_tests_programmatic(
                [FilterItem(f"{test_file}::aaa")], allow_empty=True
            )

    assert_in("No test named `aaa`", str(raised.exception))


@test()
async def test_run_script_json_output_is_machine_readable() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_json_output.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def test_one() -> None:
    pass
""".lstrip()
        )

        buffer = StringIO()
        with contextlib.redirect_stdout(buffer):
            result = await run_script(["--json-output", str(test_file)])

    assert_eq(result, 0)
    assert_eq(json.loads(buffer.getvalue())["passed"], 1)


@test(mark="medium")
async def test_run_script_updates_and_compares_benchmark_baseline() -> None:
    """The non-interactive CLI can create and then enforce a baseline snapshot."""
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary_directory:
        temporary_path = Path(temporary_directory)
        test_file = temporary_path / "test_baseline_cli.py"
        baseline_path = temporary_path / "benchmarks.json"
        _ = test_file.write_text(
            """
from snektest import assert_benchmark, test


@test(mark="fast")
def test_timed_region() -> None:
    with assert_benchmark(
        name="region",
        median_below=1,
        median_regression_below=0.01,
        regression_noise_floor=1,
        rounds=1,
        warmup=0,
    ) as timing:
        for _ in timing.rounds:
            pass
""".lstrip()
        )

        update_output = StringIO()
        with contextlib.redirect_stdout(update_output):
            update_exit = await run_script(
                [
                    "--json-output",
                    "--update-benchmark-baseline",
                    str(baseline_path),
                    str(test_file),
                ]
            )

        compare_output = StringIO()
        with contextlib.redirect_stdout(compare_output):
            compare_exit = await run_script(
                [
                    "--json-output",
                    "--benchmark-baseline",
                    str(baseline_path),
                    str(test_file),
                ]
            )

    update_json = json.loads(update_output.getvalue())
    compare_json = json.loads(compare_output.getvalue())
    assert_eq(update_exit, 0)
    assert_eq(update_json["benchmark_baseline"]["written"], True)
    assert_eq(update_json["benchmark_baseline"]["updated_entries"], 1)
    assert_eq(compare_exit, 0)
    comparison = compare_json["tests"][0]["benchmark_measurements"][0][
        "baseline_comparison"
    ]
    assert_eq(comparison["verdict"], "passed")


@test(mark="medium")
async def test_json_baseline_error_is_machine_readable() -> None:
    """Malformed baseline errors do not leak Rich text into JSON mode."""
    with tempfile.TemporaryDirectory() as temporary_directory:
        baseline_path = Path(temporary_directory) / "benchmarks.json"
        _ = baseline_path.write_text('{"schema_version": 2}')
        output = StringIO()

        with contextlib.redirect_stdout(output):
            exit_code = await run_script(
                ["--json-output", "--benchmark-baseline", str(baseline_path), "."]
            )

    payload = json.loads(output.getvalue())
    assert_eq(exit_code, 2)
    assert_eq(payload["error"]["type"], "BadRequestError")
    assert_in("Invalid benchmark baseline", payload["error"]["message"])


@test(mark="medium")
async def test_invalid_update_snapshot_stops_before_import() -> None:
    """Do not spend a benchmark run on a snapshot that cannot be merged."""
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
        root = Path(directory)
        baseline = root / "benchmarks.json"
        source = root / "test_expensive.py"
        _ = source.write_text(
            "from pathlib import Path\n"
            "from snektest import test\n"
            "Path(__file__).with_suffix('.started').touch()\n"
            "@test\ndef test_expensive() -> None: pass\n"
        )
        for invalid in (b'{"schema_version": 2}', b"\xff"):
            _ = baseline.write_bytes(invalid)
            with assert_raises(BadRequestError, match="Invalid benchmark baseline"):
                _ = await run_script(
                    [
                        "--no-cache",
                        "--update-benchmark-baseline",
                        str(baseline),
                        str(source),
                    ]
                )
            assert_eq(source.with_suffix(".started").exists(), False)
            assert_eq(baseline.read_bytes(), invalid)


@test(mark="medium")
async def test_update_error_does_not_print_success_summary() -> None:
    """Persistence must succeed before the console declares the run successful."""
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary_directory:
        temporary_path = Path(temporary_directory)
        test_file = temporary_path / "test_baseline_update_error.py"
        baseline_path = temporary_path / "benchmarks.json"
        # Failure at commit time, after a successful preflight.
        (temporary_path / ".benchmarks.json.lock").touch()
        _ = test_file.write_text(
            """
from snektest import assert_benchmark, test


@test(mark="fast")
def test_timed_region() -> None:
    with assert_benchmark(
        name="region",
        median_below=1,
        median_regression_below=0.10,
        rounds=1,
        warmup=0,
    ) as timing:
        for _ in timing.rounds:
            pass
""".lstrip()
        )
        output = StringIO()

        with contextlib.redirect_stdout(output), assert_raises(BadRequestError):
            _ = await run_script(
                [
                    "--update-benchmark-baseline",
                    str(baseline_path),
                    str(test_file),
                ]
            )

    rendered = output.getvalue()
    assert_in("OK", rendered)
    assert_eq("SUMMARY" in rendered, False)


@test(mark="medium")
async def test_overlapping_filters_repeat_tests_without_reimporting() -> None:
    """Each filter occurrence runs while the selected module imports once."""
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary_directory:
        temporary_path = Path(temporary_directory)
        test_file = temporary_path / "test_overlapping_filters.py"
        import_count_file = temporary_path / "import-count.txt"
        _ = test_file.write_text(
            f"""
from pathlib import Path

from snektest import test

import_count_file = Path({str(import_count_file)!r})
import_count = int(import_count_file.read_text()) if import_count_file.exists() else 0
_ = import_count_file.write_text(str(import_count + 1))


@test(mark="fast")
def test_once() -> None:
    pass
""".lstrip()
        )
        relative_directory = temporary_path.relative_to(Path.cwd())

        summary = await run_tests_programmatic(
            [FilterItem(str(relative_directory)), FilterItem(str(test_file))]
        )
        import_count = int(import_count_file.read_text())

    assert_eq(summary.total_tests, 2)
    assert_eq(summary.passed, 2)
    assert_eq(import_count, 1)


@test(mark="medium")
async def test_failed_run_does_not_update_benchmark_baseline() -> None:
    """An intentional update remains atomic when any test fails."""
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as temporary_directory:
        temporary_path = Path(temporary_directory)
        test_file = temporary_path / "test_failed_baseline_update.py"
        baseline_path = temporary_path / "benchmarks.json"
        _ = test_file.write_text(
            """
from snektest import assert_benchmark, fail, test


@test(mark="fast")
def test_timed_region() -> None:
    with assert_benchmark(
        name="region",
        median_below=1,
        median_regression_below=0.10,
        rounds=1,
        warmup=0,
    ) as timing:
        for _ in timing.rounds:
            pass
    fail("not accepted")
""".lstrip()
        )
        output = StringIO()

        with contextlib.redirect_stdout(output):
            exit_code = await run_script(
                [
                    "--json-output",
                    "--update-benchmark-baseline",
                    str(baseline_path),
                    str(test_file),
                ]
            )

        baseline_exists = baseline_path.exists()

    payload = json.loads(output.getvalue())
    assert_eq(exit_code, 1)
    assert_eq(baseline_exists, False)
    assert_eq(payload["benchmark_baseline"]["written"], False)


@test()
async def test_run_tests_programmatic_does_not_print() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        test_file = Path(tmp) / "test_programmatic_output.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def test_one() -> None:
    pass
""".lstrip()
        )

        buffer = StringIO()
        with contextlib.redirect_stdout(buffer):
            summary = await run_tests_programmatic([FilterItem(str(test_file))])

    assert_eq(summary.passed, 1)
    assert_eq(buffer.getvalue(), "")


@test(mark="medium")
async def test_console_reporter_discards_passing_output_after_reporting() -> None:
    """Console runs do not retain output that no later report consumes."""

    with tempfile.TemporaryDirectory() as temporary_directory:
        test_file = Path(temporary_directory) / "test_noisy_pass.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def test_noisy_pass() -> None:
    print("noise")
""".lstrip()
        )

        with contextlib.redirect_stdout(StringIO()):
            summary = await run_tests_programmatic(
                [FilterItem(str(test_file))],
                reporter=ConsoleRunReporter(),
            )

    assert_eq(summary.test_results[0].captured_output, "")


@test(mark="medium")
async def test_programmatic_reporter_retains_passing_output() -> None:
    """Structured callers keep passing output unless their reporter opts out."""

    with tempfile.TemporaryDirectory() as temporary_directory:
        test_file = Path(temporary_directory) / "test_programmatic_pass.py"
        _ = test_file.write_text(
            """
from snektest import test

@test()
def test_noisy_pass() -> None:
    print("needed by caller")
""".lstrip()
        )

        summary = await run_tests_programmatic([FilterItem(str(test_file))])

    assert_eq(summary.test_results[0].captured_output, "needed by caller\n")


@test(mark="medium")
async def test_console_reporter_retains_failing_output() -> None:
    """Failure diagnostics keep captured output regardless of pass policy."""

    with tempfile.TemporaryDirectory() as temporary_directory:
        test_file = Path(temporary_directory) / "test_noisy_failure.py"
        _ = test_file.write_text(
            """
from snektest import fail, test

@test()
def test_noisy_failure() -> None:
    print("failure context")
    fail("boom")
""".lstrip()
        )

        with contextlib.redirect_stdout(StringIO()):
            summary = await run_tests_programmatic(
                [FilterItem(str(test_file))],
                reporter=ConsoleRunReporter(),
            )

    assert_eq(summary.test_results[0].captured_output, "failure context\n")


@test(mark="medium")
async def test_programmatic_summary_exposes_outcome_types() -> None:
    """Programmatic callers receive typed states, reasons, and counts."""
    with tempfile.TemporaryDirectory() as temporary_directory:
        test_file = Path(temporary_directory) / "test_programmatic_outcomes.py"
        _ = test_file.write_text(
            """
from snektest import skip, test, xfail

@test()
def test_skip() -> None:
    skip("environment unavailable")

@test()
def test_xfail() -> None:
    xfail("known defect")

@test(xfail="fixed defect")
def test_xpass() -> None:
    pass
""".lstrip()
        )

        summary = await run_tests_programmatic([FilterItem(str(test_file))])

    skipped = assert_isinstance(summary.test_results[0].result, SkippedResult)
    expected = assert_isinstance(summary.test_results[1].result, ExpectedFailureResult)
    unexpected = assert_isinstance(summary.test_results[2].result, UnexpectedPassResult)
    assert_eq(summary.skipped, 1)
    assert_eq(summary.expected_failures, 1)
    assert_eq(summary.unexpected_passes, 1)
    assert_eq(skipped.reason, "environment unavailable")
    assert_eq(expected.reason, "known defect")
    assert_eq(unexpected.reason, "fixed defect")


@test()
async def test_run_script_json_output_includes_markers() -> None:
    async def fake_run(*args: object, **kwargs: object) -> object:
        _ = (args, kwargs)
        test_result = TestResult(
            name=TestName(
                file_path=Path("tests/test_fake.py"), func_name="t", params_part=""
            ),
            duration=0.0,
            result=PassedResult(),
            markers=("fast",),
            captured_output="",
            fixture_teardown_failures=(),
            fixture_teardown_output=None,
            warnings=(),
        )
        return RunResult.from_execution(
            run_teardown_failures=[],
            run_teardown_output=None,
            run_teardown_warnings=(),
            session_teardown_failures=[],
            session_teardown_output=None,
            session_teardown_warnings=(),
            test_results=[test_result],
            total_duration=0.0,
        )

    buffer = StringIO()
    with contextlib.redirect_stdout(buffer):
        result = await run_script(
            ["--json-output"],
            run_tests_programmatic_fn=fake_run,
        )
    assert_eq(result, 0)
    payload = json.loads(buffer.getvalue())
    assert_eq(payload["tests"][0]["markers"], ["fast"])


@test()
def test_main_runs_and_exits() -> None:
    original_argv = list(sys.argv)
    try:
        sys.argv = ["snektest", "--nope"]
        with assert_raises(SystemExit):
            main()
    finally:
        sys.argv = original_argv


@test()
def test_run_path_main_invokes_cli() -> None:
    original_argv = list(sys.argv)
    try:
        sys.argv = ["snektest", "--nope"]
        with assert_raises(SystemExit):
            _ = runpy.run_path(str(Path("snektest/cli.py")), run_name="__main__")
    finally:
        sys.argv = original_argv


@test()
def test_main_exit_paths() -> None:
    def assert_exit_code(exc: BaseException | None, expected: int) -> None:
        def fake_run(coro: object) -> int:
            closer_obj = getattr(coro, "close", None)
            if callable(closer_obj):
                closer = cast("Callable[[], None]", closer_obj)
                closer()
            if exc is not None:
                raise exc
            return 0

        result = main_inner(async_runner=fake_run, argv=["."])
        assert_eq(result, expected)
        result = main_inner(async_runner=fake_run, argv=["."])
        assert_eq(result, expected)
        result = main_inner(async_runner=fake_run, argv=["."])
        assert_eq(result, expected)

    assert_exit_code(None, 0)
    assert_exit_code(CollectionError("x"), 2)
    assert_exit_code(BadRequestError("x"), 2)
    assert_exit_code(UnreachableError("x"), 2)
    assert_exit_code(KeyboardInterrupt(), 2)
    assert_exit_code(RuntimeError("x"), 1)
