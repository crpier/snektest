"""Console diagnostics expose grouped errors and exact, copyable rerun selectors."""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path
from textwrap import dedent

from snektest import assert_eq, assert_in, assert_not_in, cases, temporary_directory
from testutils.helpers import create_test_file


def _run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "snektest", *args],
        cwd=project,
        env={
            **os.environ,
            "COLUMNS": "60",
            "NO_COLOR": "1",
            "PYTHONIOENCODING": "utf-8",
            "XDG_CACHE_HOME": str(project / "cache"),
        },
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=20,
    )


@cases(mark="slow")
def test_actionable_console_diagnostics(worker_args: tuple[str, ...]) -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent("""
            from collections.abc import Generator

            from snektest import AssertionFailure, fixture, test

            def check_pickup() -> None:
                try:
                    raise LookupError("suppressed prior error")
                except LookupError:
                    error = ValueError("bad pickup date")
                    error.add_note("[bold]from the carrier feed[/bold]")
                    raise error from None

            @test
            def test_mixed() -> None:
                try:
                    check_pickup()
                except ValueError as pickup:
                    raise ExceptionGroup("batch could not publish", [
                        AssertionFailure("[red]invoice mismatch[/red] " + "x" * 120),
                        ExceptionGroup("nested batch", [AssertionFailure("duplicate type"), pickup]),
                    ]) from RuntimeError("batch cause")

            @fixture
            def invoice() -> Generator[None]:
                yield
                raise RuntimeError("could not release invoice")

            @fixture(scope="session")
            def ledger() -> Generator[None]:
                yield
                raise RuntimeError("could not release ledger")

            @test
            def test_failure() -> None:
                invoice()
                raise ExceptionGroup("assertions only", [AssertionFailure("bad invoice")])

            @test
            def test_teardown() -> None:
                ledger()
                invoice()
                invoice()
            """),
        name="test_freight's [batch]" if os.name != "nt" else "test_freight [batch]",
    )

    report = _run(project, *worker_args, path.name)
    assert_eq(report.returncode, 1, msg=report.stdout + report.stderr)
    details, _, summary = report.stdout.partition(" SUMMARY ")
    assert_in("Exception group member 2.1 ", details)
    assert_in("Exception group member 2.2 ", details)
    assert_in("in check_pickup", details)
    assert_in("RuntimeError: batch cause", details)
    assert_in("was the direct cause", details)
    assert_in("[bold]from the carrier feed[/bold]", details)
    assert_in("[red]invoice mismatch[/red]", details)
    assert_not_in("suppressed prior error", details)
    assert_not_in("Case: ", details)
    error_line = next(
        line for line in summary.splitlines() if line.startswith("ERROR ")
    )
    assert_in("AssertionFailure, ValueError: [red]invoice", error_line)
    assert_in("…", error_line)
    assert_not_in("ExceptionGroup", error_line)
    assert_in(
        "FAILED " + path.name + "::test_failure - AssertionFailure: bad invoice",
        summary,
    )

    # The long selectors are output as literal, unbroken shell command lines.
    commands = [
        shlex.split(line.removeprefix("Rerun: "))
        for line in details.splitlines()
        if line.startswith("Rerun: ")
    ]
    selectors = [
        f"{path.name}::{name}"
        for name in ("test_mixed", "test_failure", "test_teardown")
    ]
    selected = [command[-1] for command in commands]
    assert_eq(selected, selectors)
    for command in commands:
        assert_eq(command[:3], ["python", "-m", "snektest"])
        assert_eq(command[3:-1], list(worker_args))
    assert_in("could not release ledger", details)
    rerun = _run(project, *worker_args, "--json-output", *selected)
    assert_eq(rerun.returncode, 1, msg=rerun.stdout + rerun.stderr)
    document = json.loads(rerun.stdout)
    assert_eq(document["schema_version"], 1)
    assert_eq(
        [(row["name"], row["status"]) for row in document["tests"]],
        list(zip(selectors, ("error", "failed", "passed"), strict=True)),
    )
    assert_eq(document["fixture_teardown_failed"], 3)
    assert_eq(document["session_teardown_failed"], 1)


test_actionable_console_diagnostics.case("local", ())
test_actionable_console_diagnostics.case("worker", ("--workers", "1"))
