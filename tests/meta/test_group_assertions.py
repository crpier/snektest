"""Exercise public exception-group assertions through local and worker CLI runs."""

lazy import json
lazy import os
lazy import re
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent

lazy from snektest import (
    assert_eq,
    assert_in,
    assert_is_not_none,
    assert_not_in,
    cases,
    temporary_directory,
)
lazy from testutils.helpers import create_test_file


def _run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "snektest", *args],
        cwd=project,
        env={
            **os.environ,
            "COLUMNS": "100",
            "NO_COLOR": "1",
            "PYTHONIOENCODING": "utf-8",
            "XDG_CACHE_HOME": str(project / "cache"),
        },
        capture_output=True,
        check=False,
        encoding="utf-8",
        timeout=20,
    )


@cases(mark="slow")
def test_group_assertions(worker_args: tuple[str, ...]) -> None:
    project = temporary_directory()
    consumer = create_test_file(
        project,
        dedent("""
            import asyncio
            from typing import assert_type

            from snektest import (
                AssertionFailure, assert_group_members, assert_raises,
                assert_raises_group, cases, test,
            )

            class ProjectedGroup(ExceptionGroup[Exception]):
                @property
                def exceptions(self) -> tuple[Exception, ...]:
                    return (AssertionFailure("invented child"),)

                @property
                def __cause__(self) -> BaseException | None:
                    return OSError("invented cause")

            class BrokenGroup(ExceptionGroup[Exception]):
                @property
                def exceptions(self) -> tuple[Exception, ...]:
                    raise RuntimeError("exceptions view unavailable")

                @property
                def __cause__(self) -> BaseException | None:
                    raise RuntimeError("cause view unavailable")

            class InvalidPort(ValueError):
                port: int = -1

            class MissingHost(KeyError):
                host: str = "upstream"

            async def fail_with(error: Exception) -> None:
                raise error

            @test
            async def task_group() -> None:
                port, host = InvalidPort(), MissingHost()
                with assert_raises_group(InvalidPort, MissingHost) as caught:
                    async with asyncio.TaskGroup() as tasks:
                        # Both tasks raise on their first turn, before either done callback.
                        _ = tasks.create_task(fail_with(host))
                        _ = tasks.create_task(fail_with(port))
                bad_port, missing_host = caught.exceptions
                assert_type(bad_port, InvalidPort)
                assert_type(missing_host, MissingHost)
                assert bad_port is port and missing_host is host
                assert caught.exception.exceptions == (host, port)

            @test
            async def cancellation() -> None:
                async def wait() -> None:
                    with assert_raises_group(ValueError):
                        await asyncio.sleep(10)

                task = asyncio.create_task(wait())
                await asyncio.sleep(0)  # let the child enter the assertion before cancelling
                task.cancel()
                with assert_raises(asyncio.CancelledError):
                    await task

                control = BaseExceptionGroup("cancellation", [asyncio.CancelledError(), ValueError()])
                with assert_raises(BaseExceptionGroup) as observed, assert_raises_group(ValueError):
                    raise control
                assert observed.exception is control

            @test
            def nested_mismatch() -> None:
                nested = ExceptionGroup("parcel checks", [ValueError("rejected parcel")])
                group = ExceptionGroup("invalid batch", [RuntimeError("root check"), nested])
                _ = assert_group_members(group, Exception, ValueError)

            @test(xfail="group needs explicit nesting")
            def known_mismatch() -> None:
                with assert_raises_group(ValueError):
                    raise ExceptionGroup("outer", [ExceptionGroup("inner", [ValueError()])])

            @cases
            def hidden_graph(group_type: type[ExceptionGroup[Exception]]) -> None:
                name = group_type.__name__
                group = group_type(name, [ValueError(f"{name} real child")])
                with assert_raises_group(KeyError):
                    raise group from LookupError(f"{name} real cause")

            hidden_graph.case("projected", ProjectedGroup)
            hidden_graph.case("broken", BrokenGroup)

            @test(xfail="only assertion failures are expected")
            def mixed_group() -> None:
                raise ProjectedGroup(
                    "mixed", [AssertionFailure("comparison"), ValueError("bad input")]
                )
        """),
    )

    report = _run(project, *worker_args, consumer.name)
    assert_eq(report.returncode, 1, msg=report.stdout + report.stderr)
    for fragment in (
        "Missing",
        "Unexpected",
        "ExceptionGroup",
        "was the direct cause",
        "ValueError: rejected parcel",
        "XFAIL",
        "group needs explicit nesting",
        "ValueError: ProjectedGroup real child",
        "LookupError: ProjectedGroup real cause",
        "ValueError: BrokenGroup real child",
        "LookupError: BrokenGroup real cause",
        "ValueError: bad input",
    ):
        assert_in(fragment, report.stdout)
    assert_not_in("invented child", report.stdout)
    assert_not_in("invented cause", report.stdout)

    structured = _run(project, *worker_args, "--json-output", consumer.name)
    assert_eq(structured.returncode, 1, msg=structured.stdout + structured.stderr)
    document = json.loads(structured.stdout)
    assert_eq(document["schema_version"], 1)
    assert_eq(
        [(row["name"].split("::")[-1], row["status"]) for row in document["tests"]],
        [
            ("task_group", "passed"),
            ("cancellation", "passed"),
            ("nested_mismatch", "failed"),
            ("known_mismatch", "expected_failure"),
            ("hidden_graph[projected]", "failed"),
            ("hidden_graph[broken]", "failed"),
            ("mixed_group", "error"),
        ],
        msg=structured.stdout,
    )
    _, _, mismatch, expected, projected, broken, mixed = document["tests"]
    diagnostic = mismatch["exception"]
    assert_eq(diagnostic["type"], "AssertionFailure")
    message = diagnostic["message"]
    for fragment in ("Missing", "ValueError", "explicit", "ExceptionGroup"):
        assert_in(fragment, message)
    _ = assert_is_not_none(
        re.search(r"Unexpected.*\b2\b.*ExceptionGroup", message, flags=re.DOTALL),
        msg=message,
    )
    cause = diagnostic["cause"]
    assert_eq(cause["type"], "ExceptionGroup")
    sibling, nested = cause["exceptions"]
    assert_eq(sibling["type"], "RuntimeError")
    assert_eq(nested["type"], "ExceptionGroup")
    (leaf,) = nested["exceptions"]
    assert_eq((leaf["type"], leaf["message"]), ("ValueError", "rejected parcel"))
    assert_eq(expected["reason"], "group needs explicit nesting")
    assert_eq(expected["exception"]["type"], "AssertionFailure")

    for row, name in ((projected, "ProjectedGroup"), (broken, "BrokenGroup")):
        diagnostic = row["exception"]
        assert_eq(diagnostic["type"], "AssertionFailure")
        group = diagnostic["cause"]
        assert_eq(group["type"], name)
        (child,) = group["exceptions"]
        cause = group["cause"]
        assert_eq(
            (child["type"], child["message"]), ("ValueError", f"{name} real child")
        )
        assert_eq(
            (cause["type"], cause["message"]), ("LookupError", f"{name} real cause")
        )

    assert_eq(
        [child["type"] for child in mixed["exception"]["exceptions"]],
        ["AssertionFailure", "ValueError"],
    )


test_group_assertions.case("local", ())
test_group_assertions.case("worker", ("--workers", "1"))
