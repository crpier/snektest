"""Run fixture publication failures retain useful, process-safe diagnostics."""

import json
import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from xml.etree import ElementTree

from snektest import (
    assert_eq,
    assert_gt,
    assert_in,
    assert_is_not_none,
    assert_lt,
    assert_not_in,
    assert_true,
    cases,
    temporary_directory,
)
from testutils.helpers import create_test_file

_SETUP_SOURCE = dedent("""\
    import os
    import warnings
    from collections.abc import AsyncGenerator, Generator
    from pathlib import Path

    from snektest import FixtureError, assert_raises, fixture, test, xfail

    class HostedSetupError(RuntimeError):
        def __str__(self) -> str:
            with Path(__file__).with_name("formatting").open("a") as log:
                _ = log.write("formatted\\n")
            return str(self.args[0])

    def open_host_channel() -> None:
        # A local callable in the arguments makes the original error unpickleable.
        def only_here() -> None:
            pass

        error = HostedSetupError("host connection refused", only_here)
        error.add_note("check [tenant] connection settings")
        try:
            raise LookupError("shadowed setup context")
        except LookupError:
            raise error from ValueError("visible upstream cause")

    @fixture(scope="run")
    async def unavailable() -> AsyncGenerator[None]:
        print("failed-host-setup-stdout", flush=True)
        warning = "failed-host-setup-warning"
        warnings.warn(warning, stacklevel=1)
        open_host_channel()
        yield None

    @fixture(scope="run")
    def healthy() -> Generator[None]:
        print("healthy-host-setup-stdout", flush=True)
        yield None
        print("healthy-host-teardown-stdout", flush=True)

    @fixture(scope="run")
    def bad_cleanup() -> Generator[None]:
        yield None
        print("broken-host-teardown-stdout", flush=True)
        raise ValueError("cleanup rejected")

    @test
    def test_healthy() -> None:
        _ = healthy()

    @test
    async def test_first() -> None:
        _ = await unavailable()

    @test
    async def test_again() -> None:
        _ = await unavailable()

    @test
    async def test_caught() -> None:
        with assert_raises(FixtureError):
            _ = await unavailable()

    @test
    async def test_expected() -> None:
        with assert_raises(FixtureError):
            _ = await unavailable()
        xfail("service is disabled")

    @test
    def test_bad_cleanup() -> None:
        _ = bad_cleanup()

    @test
    def test_exit_worker() -> None:
        os._exit(7)
""")

_FAILED_SETUP = ("failed-host-setup-stdout", "failed-host-setup-warning")
_HEALTHY_LIFECYCLE = ("healthy-host-setup-stdout", "healthy-host-teardown-stdout")
_ORIGINAL_NOTE = "check [tenant] connection settings"


def _run_cli(
    consumer: Path, *args: str, selectors: tuple[str, ...]
) -> subprocess.CompletedProcess[str]:
    cache = consumer.parent / "cache"
    cache.mkdir(exist_ok=True)
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "snektest",
            "--no-cache",
            *args,
            *(f"{consumer}::{selector}" for selector in selectors),
        ],
        cwd=consumer.parent,
        env={**os.environ, "XDG_CACHE_HOME": str(cache)},
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )


def _source_location(consumer: Path, source: str, statement: str) -> str:
    (line,) = (
        number
        for number, content in enumerate(source.splitlines(), start=1)
        if content.strip() == statement
    )
    return f"{consumer.name}:{line}"


def _assert_headline(message: str, expected: str) -> None:
    assert_true(message.startswith(expected), msg=message)
    assert_eq(message.count("publication failed:"), 1)


def _assert_setup_notes(text: str, location: str) -> None:
    assert_in(location, text)
    assert_in("open_host_channel", text)
    assert_in(_ORIGINAL_NOTE, text)
    assert_in("ValueError", text)
    assert_in("visible upstream cause", text)
    assert_not_in("shadowed setup context", text)


def _assert_setup_output_once(text: str) -> None:
    for marker in _FAILED_SETUP:
        assert_eq(text.count(marker), 1, msg=text)


def _assert_junit_diagnostics(junit: Path, headline: str, location: str) -> None:
    xml = ElementTree.fromstring(junit.read_text(encoding="utf-8"))  # noqa: S314 -- this test wrote the report
    errors = xml.findall(".//error[@type='FixtureError']")
    assert_eq(len(errors), 2)
    for error in errors:
        _assert_headline(assert_is_not_none(error.get("message")), headline)
        _assert_setup_notes(assert_is_not_none(error.text), location)


@cases(mark="slow")
def test_failed_run_setup_reports_original_diagnostics(
    workers: int | None, *, replace: bool = False
) -> None:
    directory = temporary_directory()
    consumer = create_test_file(directory, _SETUP_SOURCE, name="test_hosted_setup")
    location = _source_location(
        consumer, _SETUP_SOURCE, 'raise error from ValueError("visible upstream cause")'
    )
    headline = "Run fixture unavailable publication failed: HostedSetupError: host connection refused"
    worker_args = [] if workers is None else ["--workers", str(workers)]
    selectors = (
        "test_healthy",
        "test_first",
        *(("test_exit_worker",) if replace else ()),
        "test_again",
    )
    formatting = directory / "formatting"

    junit = directory / "result.xml"
    structured = _run_cli(
        consumer,
        *worker_args,
        "--json-output",
        "--junit-output",
        str(junit),
        selectors=selectors,
    )
    assert_eq(structured.returncode, 1, msg=structured.stdout + structured.stderr)
    report = json.loads(structured.stdout)
    assert_eq(
        (report["kind"], report["schema_version"], report["exit_code"]),
        ("test_run", 1, 1),
    )
    assert_eq(report["run_teardown_failed"], 0)
    assert_eq(report["passed"], 1)
    assert_eq(report["errors"], 3 if replace else 2)
    first, again = report["tests"][1], report["tests"][-1]
    for entry in (first, again):
        assert_eq(entry["status"], "error")
        diagnostic = entry["exception"]
        assert_eq(diagnostic["type"], "FixtureError")
        _assert_headline(diagnostic["message"], headline)
        _assert_setup_notes("\n".join(diagnostic["notes"]), location)
        assert_eq(diagnostic["cause"], None)
    assert_eq(first["exception"]["notes"], again["exception"]["notes"])
    assert_eq(first["exception"]["message"], again["exception"]["message"])
    if replace:
        assert_in("exited unexpectedly", report["tests"][2]["exception"]["message"])
    assert_eq(formatting.read_text().splitlines(), ["formatted"])
    if workers is None:
        _assert_setup_output_once(
            first["captured_output"] + "\n".join(first["warnings"])
        )
        for marker in _FAILED_SETUP:
            assert_not_in(
                marker, again["captured_output"] + "\n".join(again["warnings"])
            )
            assert_not_in(marker, report["run_teardown_output"] or "")
    else:
        lifecycle = report["run_teardown_output"]
        _assert_setup_output_once(lifecycle)
        for marker in _HEALTHY_LIFECYCLE:
            assert_in(marker, lifecycle)

    _assert_junit_diagnostics(junit, headline, location)

    console = _run_cli(consumer, *worker_args, selectors=selectors)
    assert_eq(console.returncode, 1, msg=console.stdout + console.stderr)
    lines = [
        line for line in console.stdout.splitlines() if line.startswith("FixtureError:")
    ]
    assert_eq(len(lines), 2)
    for line in lines:
        _assert_headline(line.removeprefix("FixtureError: "), headline)
    _assert_setup_notes(console.stdout, location)
    assert_eq(console.stdout.count(_ORIGINAL_NOTE), 2)
    _assert_setup_output_once(console.stdout + console.stderr)
    assert_eq(formatting.read_text().splitlines(), ["formatted"] * 2)
    if workers is not None:
        for marker in _HEALTHY_LIFECYCLE:
            assert_not_in(marker, console.stdout + console.stderr)
        assert_gt(
            console.stdout.index(_FAILED_SETUP[0]), console.stdout.rindex(location)
        )


test_failed_run_setup_reports_original_diagnostics.case("local", None)
test_failed_run_setup_reports_original_diagnostics.case("workers", 2)
test_failed_run_setup_reports_original_diagnostics.case("replacement", 1, replace=True)


@cases(mark="slow")
def test_failed_host_output_not_duplicated_or_exposed_on_green(mode: str) -> None:
    consumer = create_test_file(temporary_directory(), _SETUP_SOURCE)
    worker_args = ["--workers", "1"]
    selectors = ("test_healthy", "test_first", "test_again")
    if mode == "green":
        selectors = ("test_healthy", "test_expected", "test_caught")
    elif mode == "uncaptured":
        worker_args.append("-s")
    elif mode == "teardown":
        selectors = (*selectors, "test_bad_cleanup")

    console = _run_cli(consumer, *worker_args, selectors=selectors)
    output = console.stdout + console.stderr
    if mode == "green":
        assert_eq(console.returncode, 0, msg=output)
        assert_in("2 passed", output)
        assert_in("XFAIL", output)
        for marker in (
            *_FAILED_SETUP,
            *_HEALTHY_LIFECYCLE,
            "test_caught",
            "test_healthy",
        ):
            assert_not_in(marker, output)
    else:
        assert_eq(console.returncode, 1, msg=output)
        _assert_setup_output_once(output)
        for marker in _HEALTHY_LIFECYCLE:
            assert_eq(output.count(marker), 1, msg=output)
        if mode == "teardown":
            assert_eq(output.count("broken-host-teardown-stdout"), 1, msg=output)
            assert_in("cleanup rejected", output)


test_failed_host_output_not_duplicated_or_exposed_on_green.case("green", "green")
test_failed_host_output_not_duplicated_or_exposed_on_green.case(
    "uncaptured", "uncaptured"
)
test_failed_host_output_not_duplicated_or_exposed_on_green.case("teardown", "teardown")


@cases(mark="slow")
def test_serialization_failure_reports_user_site_and_visible_chain(
    workers: int | None, *, suppress: bool
) -> None:
    statement = "raise error from None" if suppress else "raise error"
    source = dedent(f"""\
        from collections.abc import Generator
        from snektest import fixture, test

        class Descriptor:
            def __reduce__(self) -> object:
                print("serialize-descriptor-once")
                try:
                    raise OSError("descriptor ambient context")
                except OSError:
                    error = TypeError("descriptor cannot be serialized")
                    error.add_note("export only inert connection details")
                    error.add_note("x" * 20_000 + "end of oversized note")
                    {statement}

        @fixture(scope="run")
        def descriptor() -> Generator[Descriptor]:
            yield Descriptor()

        @test
        def test_first() -> None:
            _ = descriptor()

        @test
        def test_again() -> None:
            _ = descriptor()
    """)
    consumer = create_test_file(temporary_directory(), source, name="test_descriptor")
    location = _source_location(consumer, source, statement)
    worker_args = [] if workers is None else ["--workers", str(workers)]
    completed = _run_cli(
        consumer, *worker_args, "--json-output", selectors=("test_first", "test_again")
    )
    assert_eq(completed.returncode, 1, msg=completed.stdout + completed.stderr)
    report = json.loads(completed.stdout)
    assert_eq(report["errors"], 2)
    assert_eq(report["run_teardown_failed"], 0)
    first, again = report["tests"]
    for entry in (first, again):
        diagnostic = entry["exception"]
        assert_eq(diagnostic["type"], "FixtureError")
        _assert_headline(
            diagnostic["message"],
            "Run fixture descriptor publication failed: TypeError: descriptor cannot be serialized",
        )
        notes = "\n".join(diagnostic["notes"])
        assert_in(location, notes)
        assert_in("__reduce__", notes)
        assert_in("export only inert connection details", notes)
        assert_lt(len(notes), 10_000)
        assert_not_in("end of oversized note", notes)
        if suppress:
            assert_not_in("descriptor ambient context", notes)
        else:
            assert_in("OSError", notes)
            assert_in("descriptor ambient context", notes)
    assert_eq(first["exception"]["notes"], again["exception"]["notes"])
    captured = (
        (report["run_teardown_output"] or "")
        + first["captured_output"]
        + again["captured_output"]
    )
    assert_eq(captured.count("serialize-descriptor-once"), 1)


test_serialization_failure_reports_user_site_and_visible_chain.case(
    "local-context", None, suppress=False
)
test_serialization_failure_reports_user_site_and_visible_chain.case(
    "worker-context", 1, suppress=False
)
test_serialization_failure_reports_user_site_and_visible_chain.case(
    "local-suppressed", None, suppress=True
)
test_serialization_failure_reports_user_site_and_visible_chain.case(
    "worker-suppressed", 1, suppress=True
)
