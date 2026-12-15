"""A delivered cancellation is not a request to interrupt a later case."""

lazy import asyncio
lazy import json
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from typing import override

lazy from snektest import (
    assert_eq,
    assert_is_not_none,
    assert_raises,
    cases,
    run,
    temporary_directory,
    test,
)
lazy from snektest.cli import run_tests_programmatic
lazy from snektest.models import FilterItem, TestResult
lazy from snektest.reporting import NullRunReporter

_SOURCE = dedent("""\
    import asyncio
    import os
    from collections.abc import AsyncGenerator, Generator
    from contextvars import ContextVar
    from pathlib import Path

    from snektest import assert_eq, assert_is_not_none, assert_raises, cases, fixture, test

    context = ContextVar("consumer context", default="unset")

    def record(event: str) -> None:
        with Path(__file__).with_suffix(".events").open("a", encoding="utf-8") as out:
            _ = out.write(event + "\\n")

    def report_task() -> None:
        task = assert_is_not_none(asyncio.current_task())
        print(os.getpid(), id(task), task.cancelling(), context.get())

    @fixture(scope="run")
    def root() -> Generator[None]:
        yield None
        record("run closed")

    @fixture(scope="session")
    def session() -> Generator[None]:
        root()
        yield None
        record("session closed")

    @cases
    async def test_first(*, stale: bool) -> None:
        session()
        _ = context.set("consumer")
        if stale:
            task = assert_is_not_none(asyncio.current_task())
            assert_eq(task.cancel("deliberately handled"), True)
            with assert_raises(asyncio.CancelledError, match="deliberately handled"):
                await asyncio.sleep(0)
        report_task()

    test_first.case("stale", stale=True)
    test_first.case("clean", stale=False)

    @test
    async def test_explicit() -> None:
        report_task()
        raise asyncio.CancelledError("application cancellation")

    @test
    async def test_later() -> None:
        record("later entered")
        await asyncio.sleep(0)
        report_task()

    @fixture
    async def resource(caller: asyncio.Task[object]) -> AsyncGenerator[None]:
        yield None
        record("function closing")
        assert_eq(caller.cancel("first cleanup request"), True)
        await asyncio.sleep(0)
        assert_eq(caller.cancel("second cleanup request"), True)
        try:
            # Never complete normally; the runner's cleanup deadline must close it.
            async with asyncio.timeout(5):
                await asyncio.Event().wait()
        except TimeoutError:
            record("fallback deadline fired")
        finally:
            record("function closed")

    @test
    async def test_cancel_body() -> None:
        caller = assert_is_not_none(asyncio.current_task())
        await resource(caller)
        handle = asyncio.get_running_loop().call_soon(caller.cancel, "body request")
        try:
            await asyncio.Event().wait()
        finally:
            handle.cancel()
            record("body unwound")
    """)


def _suite(root: Path) -> Path:
    source = root / "test_consumer.py"
    _ = source.write_text(_SOURCE, encoding="utf-8")
    return source


@cases(mark="slow")
def test_cli_stale_count_does_not_interrupt(workers: tuple[str, ...]) -> None:
    root = temporary_directory()
    name = _suite(root).name
    selectors = tuple(
        f"{name}::{case}"
        for case in ("test_first[stale]", "test_explicit", "test_later")
    )
    command = [
        sys.executable,
        "-m",
        "snektest",
        "--no-cache",
        "--json-output",
        *workers,
    ]
    preview = subprocess.run(
        [*command, "--collect-only", *selectors],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert_eq(preview.returncode, 0, msg=preview.stdout + preview.stderr)
    assert_eq(
        tuple(row["name"] for row in json.loads(preview.stdout)["tests"]), selectors
    )

    completed = subprocess.run(
        [*command, "--progress-output", "progress.jsonl", *selectors],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    doc = json.loads(completed.stdout)
    assert_eq(
        (completed.returncode, doc["kind"]),
        (1, "test_run"),
        msg=completed.stdout + completed.stderr,
    )
    rows = doc["tests"]
    assert_eq(tuple(row["name"] for row in rows), selectors)
    assert_eq([row["status"] for row in rows], ["passed", "failed", "passed"])
    failure = rows[1]["exception"]
    assert_eq(
        (failure["type"], failure["message"]),
        ("CancelledError", "application cancellation"),
    )
    evidence = [row["captured_output"].split() for row in rows]
    assert_eq([row[2:] for row in evidence], [["1", "consumer"]] * 3)
    assert_eq(len({tuple(row[:2]) for row in evidence}), 1)
    progress = [
        json.loads(line)
        for line in (root / "progress.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert_eq(
        sum(
            event["event"] == "process_started"
            and event["worker"].startswith("snektest-worker-")
            for event in progress
        ),
        int(bool(workers)),
    )


test_cli_stale_count_does_not_interrupt.case("local", ())
test_cli_stale_count_does_not_interrupt.case("worker", ("--workers", "1"))


@test(mark="medium")
async def test_embedded_run_preserves_task_and_application_failure() -> None:
    source = _suite(temporary_directory())

    async def host() -> None:
        caller = assert_is_not_none(asyncio.current_task())
        result = await run(
            tuple(
                f"{source}::{case}"
                for case in ("test_first[stale]", "test_explicit", "test_later")
            ),
            timeout=3,
        )
        first, failure, later = result.test_results
        assert_eq(
            (first.status, failure.status, later.status), ("passed", "failed", "passed")
        )
        diagnostic = assert_is_not_none(failure.exception)
        assert_eq(
            (diagnostic.type_name, diagnostic.message),
            ("CancelledError", "application cancellation"),
        )
        assert_eq(
            [row.captured_output.split()[1:] for row in result.test_results],
            [[str(id(caller)), "1", "consumer"]] * 3,
        )
        assert_eq(caller.cancelling(), 1)

    # The host intentionally retains its cancellation count; don't leave it
    # on the task running this outer regression suite.
    await asyncio.wait_for(asyncio.create_task(host()), timeout=8)


class _CancelAfterFirst(NullRunReporter):
    @override
    def test_finished(self, test_result: TestResult) -> None:
        if "::test_first[" in test_result.selector:
            assert_eq(test_result.status, "passed")
            caller = assert_is_not_none(asyncio.current_task())
            assert_eq(caller.cancel("between cases"), True)


@cases(mark="medium")
async def test_pending_cancellation_interrupts_before_next_body(*, stale: bool) -> None:
    source = _suite(temporary_directory())

    async def host() -> None:
        caller = assert_is_not_none(asyncio.current_task())
        first = "stale" if stale else "clean"
        with assert_raises(asyncio.CancelledError, match="between cases"):
            _ = await run_tests_programmatic(
                [
                    FilterItem(f"{source}::test_first[{first}]"),
                    FilterItem(f"{source}::test_later"),
                ],
                reporter=_CancelAfterFirst(),
                timeout=3,
            )
        assert_eq(caller.cancelling(), 2 if stale else 1)

    await asyncio.wait_for(asyncio.create_task(host()), timeout=8)
    assert_eq(
        source.with_suffix(".events").read_text(encoding="utf-8").splitlines(),
        ["session closed", "run closed"],
    )


test_pending_cancellation_interrupts_before_next_body.case("clean", stale=False)
test_pending_cancellation_interrupts_before_next_body.case("stale", stale=True)


@test(mark="medium")
async def test_new_cancellation_with_stale_count_and_repeated_cleanup_requests() -> (
    None
):
    source = _suite(temporary_directory())

    async def host() -> None:
        caller = assert_is_not_none(asyncio.current_task())
        with assert_raises(
            asyncio.CancelledError, match="body request|cleanup request"
        ):
            _ = await run(
                tuple(
                    f"{source}::{case}"
                    for case in ("test_first[stale]", "test_cancel_body", "test_later")
                ),
                timeout=0.5,
            )
        assert_eq(caller.cancelling(), 4)

    await asyncio.wait_for(asyncio.create_task(host()), timeout=8)
    assert_eq(
        source.with_suffix(".events").read_text(encoding="utf-8").splitlines(),
        [
            "body unwound",
            "function closing",
            "function closed",
            "session closed",
            "run closed",
        ],
    )
