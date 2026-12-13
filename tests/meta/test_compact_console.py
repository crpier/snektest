"""Exercise compact and verbose reporting through the real console CLI."""

import os
import subprocess
import sys
from pathlib import Path
from textwrap import dedent
from typing import TextIO

from snektest import (
    assert_eq,
    assert_in,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)
from testutils.helpers import create_test_file


def _run(
    project: Path, *args: str, stdout: TextIO | None = None
) -> subprocess.CompletedProcess[str]:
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
        stdout=stdout if stdout is not None else subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
        check=False,
        timeout=30,
    )


@cases(mark="slow")
def test_compact_suppresses_ordinary_passes_at_scale(
    verbose: str, worker_args: tuple[str, ...]
) -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent("""
            from snektest import cases

            @cases
            def test_price(amount: int) -> None:
                pass

            for amount in range(96, 0, -1):
                test_price.case(f"amount {amount:03d}", amount)
            """),
    )
    compact = _run(project, *worker_args, path.name)
    assert_eq(compact.returncode, 0, msg=compact.stdout + compact.stderr)
    assert_not_in("::test_price[", compact.stdout)
    assert_in("96 passed", compact.stdout)

    expanded = _run(project, *worker_args, verbose, path.name)
    assert_eq(expanded.returncode, 0, msg=expanded.stdout + expanded.stderr)
    selectors = [
        line.split(" ... ", 1)[0]
        for line in expanded.stdout.splitlines()
        if " ... OK (" in line
    ]
    assert_eq(
        selectors,
        [
            f"{path.name}::test_price[amount {amount:03d}]"
            for amount in range(96, 0, -1)
        ],
    )
    assert_in("96 passed", expanded.stdout)


test_compact_suppresses_ordinary_passes_at_scale.case("local", "-v", ())
test_compact_suppresses_ordinary_passes_at_scale.case(
    "workers", "--verbose", ("--workers", "2")
)


@test(mark="slow")
def test_compact_confirms_one_pass_without_showing_its_capture() -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent("""
            from snektest import cases

            @cases
            def test_price(amount: int) -> None:
                print("captured pass output", amount)

            test_price.case("small order", 2)
            test_price.case("large order", 20)
            """),
    )
    selector = f"{path.name}::test_price[small order]"
    collected = _run(project, "--collect-only", selector)
    assert_eq(collected.returncode, 0, msg=collected.stdout + collected.stderr)
    assert_eq(collected.stdout.splitlines(), [selector, "1 test collected"])

    completed = _run(project, selector)
    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
    assert_eq(completed.stdout.count(f"{selector} ... OK ("), 1)
    assert_not_in("large order", completed.stdout)
    assert_not_in("captured pass output", completed.stdout)
    assert_in("1 passed", completed.stdout)


@cases(mark="slow")
def test_console_prints_failure_details_before_next_result(
    mode: tuple[str, ...],
) -> None:
    project = temporary_directory()
    report = project / "console.txt"
    path = create_test_file(
        project,
        dedent("""
            from collections.abc import Generator
            from pathlib import Path
            from threading import Thread

            from snektest import assert_in, cases, fail, fixture, skip, test

            @fixture
            def checkout() -> Generator[None]:
                yield
                print("checkout teardown capture")
                raise RuntimeError("could not release checkout")

            def record_order() -> None:
                raise ValueError("could not record order")

            @cases
            def test_order(member: str) -> None:
                checkout()
                worker = Thread(name="order-recorder", target=record_order)
                worker.start()
                worker.join()
                print(f"body capture for {member}")
                fail("wrong order total")

            test_order.case("member basket", "member")

            @test(xfail="gateway bug now fixed")
            def test_gateway() -> None:
                # With one execution process, the first ordinal is already complete.
                # Its details must be visible while the next test is still running.
                report = Path(__file__).with_name("console.txt").read_text(encoding="utf-8")
                assert_in("RuntimeError: could not release checkout", report)

            @test
            def test_store_closed() -> None:
                skip("store closed for renovations")
            """),
    )
    with report.open("w", encoding="utf-8") as stream:
        completed = _run(project, *mode, path.name, stdout=stream)
    output = report.read_text(encoding="utf-8")
    assert_eq(completed.returncode, 1, msg=output + completed.stderr)
    details, divider, index = output.partition(" SUMMARY ")
    assert_eq(divider, " SUMMARY ", msg=output)
    selector = f"{path.name}::test_order[member basket]"
    markers = (
        f"{selector} ... FAIL (",
        "wrong order total",
        "Background thread failure (order-recorder):",
        "RuntimeError: could not release checkout",
        f"{path.name}::test_gateway ... XPASS (",
        f"{path.name}::test_store_closed ... SKIP (",
    )
    for marker in markers:
        assert_in(marker, details)
    positions = [details.index(marker) for marker in markers]
    assert_eq(positions, sorted(positions), msg=details)
    assert_eq(details.count(f"{selector} ... FAIL ("), 1)
    assert_eq(details.splitlines().count("body capture for member"), 1)
    assert_eq(details.splitlines().count("checkout teardown capture"), 1)
    assert_eq(output.count("Case: "), 1)
    reruns = [line for line in output.splitlines() if line.startswith("Rerun: ")]
    assert_eq(len(reruns), 2)
    assert_in(selector, reruns[0])
    assert_in(f"{path.name}::test_gateway", reruns[1])
    assert_in(f"XPASS {path.name}::test_gateway", index)
    assert_eq(output.count("gateway bug now fixed"), 1)
    assert_eq(output.count("store closed for renovations"), 1)
    assert_not_in("test_store_closed", index)
    assert_in(
        "1 failed, 1 unexpected pass, 1 skipped, 1 fixture teardown failed", index
    )


test_console_prints_failure_details_before_next_result.case("compact", ())
test_console_prints_failure_details_before_next_result.case(
    "verbose-worker", ("--verbose", "--workers", "1")
)


@cases(mark="slow")
def test_single_problem_summary_depends_on_exception_group(*, grouped: bool) -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent("""
            from snektest import AssertionFailure, fail, test

            @test
            def test_simple() -> None:
                fail("simple mismatch")

            @test
            def test_grouped() -> None:
                raise ExceptionGroup("nested errors", [ValueError("bad amount"),
                    AssertionFailure("wrong order total")])

            @test
            def test_not_reached() -> None:
                pass
            """),
    )
    first = "test_grouped" if grouped else "test_simple"
    selector = f"{path.name}::{first}"
    completed = _run(project, "--fail-fast", selector, f"{path.name}::test_not_reached")
    assert_eq(completed.returncode, 1, msg=completed.stdout + completed.stderr)
    output = completed.stdout
    assert_eq(output.count("Rerun: "), 1)
    assert_in("Stopped early: 1 of 2 tests ran", output)
    if grouped:
        _, divider, index = output.partition(" SUMMARY ")
        assert_eq(divider, " SUMMARY ", msg=output)
        assert_in(f"ERROR {selector} - ValueError, AssertionFailure: bad amount", index)
    else:
        assert_not_in(" SUMMARY ", output)
        assert_in("simple mismatch", output)
        assert_in("1 failed", output)


test_single_problem_summary_depends_on_exception_group.case("simple", grouped=False)
test_single_problem_summary_depends_on_exception_group.case("group", grouped=True)


@test(mark="slow")
def test_compact_preserves_passing_results_with_diagnostics() -> None:
    project = temporary_directory()
    path = create_test_file(
        project,
        dedent("""
            import warnings
            from pathlib import Path

            from snektest import assert_benchmark, assert_memory, temporary_directory, test

            @test
            def test_plain() -> None:
                print("ordinary captured pass")

            @test
            def test_warning() -> None:
                warnings.warn("deprecated shipping option", stacklevel=1)

            @test
            def test_memory() -> None:
                with assert_memory(peak_below=1_000_000):
                    pass

            @test
            def test_benchmark() -> None:
                with assert_benchmark(name="quote", median_below=1.0, rounds=1,
                        warmup=0, median_regression_below=0.5,
                        regression_noise_floor=1.0) as timing:
                    for _ in timing.rounds:
                        pass

            @test
            def test_retained() -> None:
                _ = temporary_directory(base=Path(__file__).parent, retention="always")
            """),
    )
    baseline = _run(
        project,
        "--update-benchmark-baseline",
        "baseline.json",
        f"{path.name}::test_benchmark",
    )
    assert_eq(baseline.returncode, 0, msg=baseline.stdout + baseline.stderr)
    completed = _run(
        project, "--workers", "2", "--benchmark-baseline", "baseline.json", path.name
    )
    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
    output = completed.stdout
    assert_not_in("test_plain", output)
    assert_not_in("ordinary captured pass", output)
    for name in ("warning", "memory", "benchmark", "retained"):
        assert_in(f"{path.name}::test_{name} ... OK (", output)
    assert_in("peak=", output)
    assert_in("benchmark[quote]", output)
    assert_in("baseline limit=", output)
    assert_in("deprecated shipping option", output)
    assert_in("Retained temporary directory", output)
    assert_not_in(" SUMMARY ", output)
    assert_in("5 passed", output)
