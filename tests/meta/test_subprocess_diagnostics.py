"""Captured child stderr remains useful across local and worker results."""

import subprocess
import sys
from textwrap import dedent
from xml.etree import ElementTree

from snektest import (
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_lt,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)
from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
def test_failed_checked_subprocess_reports_bounded_stderr_but_not_stdout(
    workers: int | None,
) -> None:
    directory = temporary_directory()
    path = create_test_file(
        directory,
        dedent("""
            import subprocess
            import sys
            from snektest import test

            @test(mark="slow")
            def test_child() -> None:
                code = (
                    "import os; "
                    "os.write(1, b'not-for-failure-report'); "
                    "os.write(2, b'obsolete-start-marker' + b'x' * 2000 + b'bad-option: ' + bytes([255])); "
                    "raise SystemExit(2)"
                )
                subprocess.run([sys.executable, "-c", code], capture_output=True, check=True, timeout=5)
        """),
    )
    worker_args = [] if workers is None else ["--workers", str(workers)]
    result = run_test_subprocess(path, *worker_args)
    assert_eq(result["returncode"], 1)
    assert_eq((result["failed"], result["errors"]), (0, 1))
    diagnostic = result["tests"][0]["exception"]
    assert_eq(diagnostic["type"], "CalledProcessError")
    notes = diagnostic["notes"]
    assert_eq(len(notes), 1)
    assert_in("Captured subprocess stderr (last 512 bytes; truncated)", notes[0])
    assert_in(r"bad-option: \xff", notes[0])
    assert_not_in("obsolete-start-marker", notes[0])
    assert_not_in("not-for-failure-report", notes[0])
    assert_lt(len(notes[0]), 1000)

    junit = directory / "subprocess.xml"
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "snektest",
            *worker_args,
            "--junit-output",
            str(junit),
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert_eq(completed.returncode, 1)
    assert_in(notes[0], completed.stdout)
    xml = ElementTree.fromstring(junit.read_text(encoding="utf-8"))  # noqa: S314 -- this test wrote the report
    assert_in(notes[0], assert_is_not_none(xml.findtext(".//error")))


test_failed_checked_subprocess_reports_bounded_stderr_but_not_stdout.case("local", None)
test_failed_checked_subprocess_reports_bounded_stderr_but_not_stdout.case("worker", 1)


@test(mark="slow")
def test_timed_out_subprocess_keeps_stderr_in_the_error_snapshot() -> None:
    path = create_test_file(
        temporary_directory(),
        dedent("""
            import subprocess
            import sys
            from snektest import test

            @test(mark="slow")
            def test_wait() -> None:
                code = "import sys, threading; print('waiting for input', file=sys.stderr, flush=True); threading.Event().wait()"
                subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=2)
        """),
    )
    result = run_test_subprocess(path, timeout=10)
    assert_eq(result["returncode"], 1)
    failure = result["tests"][0]["exception"]
    assert_eq(failure["type"], "TimeoutExpired")
    assert_in("Captured subprocess stderr", failure["notes"][0])
    assert_in("waiting for input", failure["notes"][0])
