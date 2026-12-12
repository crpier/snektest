"""Only exception groups made entirely of Snektest assertions are failures."""

import subprocess
import sys
from asyncio import CancelledError
from textwrap import dedent
from xml.etree import ElementTree

from snektest import (
    AssertionFailure,
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_raises,
    cases,
    temporary_directory,
    test,
)
from snektest.cli import run_tests_programmatic
from snektest.models import FilterItem
from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
def test_grouped_assertions_and_errors_in_reports(worker_args: tuple[str, ...]) -> None:
    directory = temporary_directory()
    path = create_test_file(
        directory,
        dedent("""
            from asyncio import TaskGroup

            from snektest import AssertionFailure, test


            async def fail_in_child() -> None:
                expected = "expected"
                assert expected == "actual", "child assertion"


            async def nested_task_group() -> None:
                async with TaskGroup() as tasks:
                    _ = tasks.create_task(fail_in_child())


            @test()
            async def test_group_failure() -> None:
                async with TaskGroup() as tasks:
                    _ = tasks.create_task(nested_task_group())


            @test(xfail="known concurrent defect")
            async def test_group_xfail() -> None:
                await nested_task_group()


            @test(xfail="must not suppress an application AssertionError")
            def test_mixed_group() -> None:
                plain = AssertionError("plain application assertion")
                nested = ExceptionGroup("nested error", [plain])
                raise ExceptionGroup("mixed group", [AssertionFailure("framework assertion"), nested])
        """),
    )

    junit = directory / "grouped.xml"
    result = run_test_subprocess(
        path, *worker_args, "--junit-output", str(junit), timeout=20
    )
    assert_eq(result["returncode"], 1)
    assert_eq(
        (result["failed"], result["errors"], result["expected_failures"]), (1, 1, 1)
    )
    failed, xfailed, errored = result["tests"]

    assert_eq(failed["status"], "failed")
    group = failed["exception"]
    assert_eq(group["type"], "ExceptionGroup")
    inner = group["exceptions"][0]
    assert_eq(inner["type"], "ExceptionGroup")
    leaf = inner["exceptions"][0]
    assert_eq(leaf["type"], "AssertionFailure")
    assert_in("child assertion", leaf["message"])
    assert_eq(leaf["traceback"][-1]["function"], "fail_in_child")

    assert_eq(xfailed["status"], "expected_failure")
    assert_eq(xfailed["reason"], "known concurrent defect")
    xfail_leaf = xfailed["exception"]["exceptions"][0]
    assert_eq(xfail_leaf["type"], "AssertionFailure")
    assert_in("child assertion", xfail_leaf["message"])

    assert_eq(errored["status"], "error")
    assert_eq(errored["exception"]["type"], "ExceptionGroup")
    assertion, nested = errored["exception"]["exceptions"]
    assert_eq(assertion["type"], "AssertionFailure")
    assert_eq(nested["exceptions"][0]["type"], "AssertionError")

    xml = ElementTree.fromstring(junit.read_text(encoding="utf-8"))  # noqa: S314 -- written by this test
    assert_eq(
        (xml.get("tests"), xml.get("failures"), xml.get("errors"), xml.get("skipped")),
        ("3", "1", "1", "1"),
    )
    assert_in("child assertion", assert_is_not_none(xml.findtext(".//failure")))
    assert_in(
        "plain application assertion", assert_is_not_none(xml.findtext(".//error"))
    )
    assert_eq(assert_is_not_none(xml.find(".//skipped")).get("type"), "xfail")

    console = subprocess.run(
        [sys.executable, "-m", "snektest", *worker_args, str(path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert_eq(console.returncode, 1)
    assert_in("::test_group_failure ... FAIL (", console.stdout)
    assert_in("::test_group_xfail ... XFAIL (", console.stdout)
    assert_in("::test_mixed_group ... ERROR (", console.stdout)
    assert_in("child assertion", console.stdout)
    assert_in("plain application assertion", console.stdout)


test_grouped_assertions_and_errors_in_reports.case("local", ())
test_grouped_assertions_and_errors_in_reports.case("worker", ("--workers", "1"))


@test(mark="slow")
def test_exception_classification_sees_leaves_beyond_snapshot_limits() -> None:
    path = create_test_file(
        temporary_directory(),
        dedent("""
            import sys

            from snektest import AssertionFailure, test


            def wrap_deeply(leaf: Exception) -> ExceptionGroup[Exception]:
                group = ExceptionGroup("inner", [leaf])
                for _ in range(sys.getrecursionlimit() + 100):
                    group = ExceptionGroup("outer", [group])
                return group


            @test()
            def test_deep_assertions() -> None:
                raise wrap_deeply(AssertionFailure("deep assertion")) from ValueError("cause, not a member")


            @test(xfail="does not cover mixed groups")
            def test_deep_mixed() -> None:
                raise ExceptionGroup(
                    "mixed",
                    [AssertionFailure("visible assertion"), wrap_deeply(ValueError("deep error"))],
                )
        """),
    )
    result = run_test_subprocess(path, timeout=20)
    assert_eq(result["returncode"], 1)
    failed, errored = result["tests"]
    assert_eq(failed["status"], "failed")
    assert_eq(failed["exception"]["cause"]["message"], "cause, not a member")
    assert_eq(errored["status"], "error")


@test(mark="medium")
async def test_grouped_cancellation_propagates_after_fixture_teardown() -> None:
    directory = temporary_directory()
    teardown_log = directory / "teardown.txt"
    path = create_test_file(
        directory,
        dedent(f"""
            from asyncio import CancelledError
            from collections.abc import Generator
            from pathlib import Path

            from snektest import AssertionFailure, fixture, test


            @fixture
            def resource() -> Generator[None]:
                try:
                    yield
                finally:
                    _ = Path({str(teardown_log)!r}).write_text("finished", encoding="utf-8")


            @test(xfail="does not suppress cancellation")
            def test_interrupted() -> None:
                resource()
                raise BaseExceptionGroup(
                    "interrupted", [AssertionFailure("assertion"), CancelledError()]
                )
        """),
    )

    with assert_raises(BaseExceptionGroup) as caught:
        _ = await run_tests_programmatic([FilterItem(str(path))])
    assert_eq(
        tuple(type(member) for member in caught.exception.exceptions),
        (
            AssertionFailure,
            CancelledError,
        ),
    )
    assert_eq(teardown_log.read_text(encoding="utf-8"), "finished")
