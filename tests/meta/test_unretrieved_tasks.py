"""Completed asyncio failures are attributed at the owning scope's boundary."""

lazy import json
lazy import os
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from typing import Any

lazy from snektest import (
    assert_eq,
    assert_in,
    assert_not_in,
    cases,
    temporary_directory,
    test,
)
lazy from testutils.helpers import create_test_file

_TASKS = dedent("""\
    import asyncio
    import gc
    from collections.abc import AsyncGenerator, Generator

    from snektest import assert_eq, assert_raises, fixture, skip, test, xfail

    class DeliveryError(Exception):
        pass

    async def reject_delivery(name: str) -> None:
        raise DeliveryError(name)

    async def wait_done(task: asyncio.Task[None]) -> None:
        # Observe completion without clearing asyncio's unretrieved flag.
        done = asyncio.Event()
        task.add_done_callback(lambda _: done.set())
        await done.wait()

    async def fail_in_background(name: str) -> asyncio.Task[None]:
        task = asyncio.create_task(reject_delivery(name), name=name)
        await wait_done(task)
        return task

    retained: list[asyncio.Task[None]] = []
    release_session = asyncio.Event()

    @fixture
    async def function_outbox() -> AsyncGenerator[None]:
        task = await fail_in_background("function-child")
        yield
        assert task.done()

    @fixture(scope="session")
    async def session_outbox() -> AsyncGenerator[asyncio.Task[None]]:
        async def deliver() -> None:
            await release_session.wait()
            await reject_delivery("session-child")

        task = asyncio.create_task(deliver(), name="session-child")
        observed = asyncio.create_task(reject_delivery("session-observed"), eager_start=True)
        yield task
        assert task.done()
        with assert_raises(DeliveryError, match="session-observed"):
            await observed

    @fixture(scope="run")
    async def run_outbox() -> AsyncGenerator[None]:
        yield
        await fail_in_background("run-child")

    @fixture
    def observe_after_body() -> Generator[list[asyncio.Task[None]]]:
        tasks: list[asyncio.Task[None]] = []
        yield tasks
        with assert_raises(DeliveryError, match="teardown-observed"):
            tasks[0].result()

    @test
    async def test_dropped() -> None:
        await fail_in_background("dropped")
        gc.collect()

    @test
    async def test_eager_retained() -> None:
        task = asyncio.create_task(reject_delivery("eager"), name="eager", eager_start=True)
        assert task.done()
        retained.append(task)

    @test
    async def test_start_fixtures() -> None:
        retained.clear()
        gc.collect()
        await function_outbox()
        await session_outbox()
        await run_outbox()

    @test
    async def test_finish_session() -> None:
        task = await session_outbox()
        release_session.set()
        await wait_done(task)

    @test
    async def test_controls() -> None:
        with assert_raises(DeliveryError, match="body-observed"):
            await asyncio.create_task(reject_delivery("body-observed"))
        observe_after_body().append(await fail_in_background("teardown-observed"))
        task = asyncio.create_task(reject_delivery("will-not-start"))
        task.cancel()
        await wait_done(task)
        assert task.cancelled()
        eager = asyncio.create_task(reject_delivery("callback-observed"), eager_start=True)
        eager.add_done_callback(lambda task: task.exception())

    @test
    async def test_primary_failure() -> None:
        await fail_in_background("secondary")
        assert_eq(1, 2, msg="primary assertion")

    @test
    async def test_skip() -> None:
        await fail_in_background("before-skip")
        skip("body skipped")

    @test
    async def test_xfail() -> None:
        await fail_in_background("before-xfail")
        xfail("body expected to fail")
""")


def _invoke(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, *args],
        cwd=root,
        env={**os.environ, "XDG_CACHE_HOME": str(root / "cache")},
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )


def _check_exception(exception: dict[str, Any], task_name: str) -> None:
    assert_eq(exception["type"], "DeliveryError")
    assert_eq(exception["message"], task_name)
    assert_eq(exception["traceback"][-1]["function"], "reject_delivery")
    notes = [note.replace(repr(task_name), task_name) for note in exception["notes"]]
    assert_in(f"Unretrieved exception in asyncio task {task_name}", notes)


def _check_background(row: dict[str, Any], task_name: str) -> None:
    (failure,) = row["background_failures"]
    assert_eq(failure["origin"], "task_cleanup")
    _check_exception(failure["exception"], task_name)


@cases(mark="slow")
def test_scope_attribution_and_retrieval(workers: tuple[str, ...]) -> None:
    root = temporary_directory()
    source = create_test_file(root, _TASKS, name="test_outbox")
    args = ("-m", "snektest", "--no-cache", *workers, source.name)
    cli = _invoke(root, *args, "--verbose")
    structured = _invoke(root, *args, "--json-output")
    assert_eq(structured.returncode, 1, msg=structured.stdout + structured.stderr)
    report = json.loads(structured.stdout)
    dropped, eager, first, second, controls, primary, skipped, xfailed = report["tests"]
    assert_eq(
        [row["status"] for row in report["tests"]],
        ["error", "error", "passed", "passed", "passed", "failed", "error", "error"],
    )
    for row, name in (
        (dropped, "dropped"),
        (eager, "eager"),
        (skipped, "before-skip"),
        (xfailed, "before-xfail"),
    ):
        _check_exception(row["exception"], name)
        _check_background(row, name)
    for row in (first, second, controls):
        assert_eq(row.get("background_failures", []), [])
        assert_not_in("Task exception was never retrieved", row["captured_output"])
    assert_eq(primary["exception"]["type"], "AssertionFailure")
    assert_eq(primary["exception"]["message"], "primary assertion")
    _check_background(primary, "secondary")
    for failures, scope in (
        (first["fixture_teardown_failures"], "function"),
        (report["session_teardown_failures"], "session"),
        (report["run_teardown_failures"], "run"),
    ):
        (failure,) = failures
        assert_eq(failure["fixture_name"], f"{scope}_outbox")
        _check_exception(failure["exception"], f"{scope}-child")
    assert_eq(second.get("fixture_teardown_failures", []), [])
    assert_eq(controls.get("fixture_teardown_failures", []), [])

    assert_eq(cli.returncode, 1, msg=cli.stdout + cli.stderr)
    for name in ("dropped", "eager", "function-child", "session-child", "run-child"):
        assert_in(
            f"Unretrieved exception in asyncio task {name}",
            cli.stdout.replace(repr(name), name),
        )
        assert_in(f"DeliveryError: {name}", cli.stdout)


test_scope_attribution_and_retrieval.case("local", ())
test_scope_attribution_and_retrieval.case("worker", ("--workers", "1"))


@test(mark="slow")
def test_bounded_completion_notes_after_sweep() -> None:
    root = temporary_directory()
    source = create_test_file(
        root,
        dedent("""\
            import asyncio
            from snektest import assert_is, assert_raises, test

            class HostileName(str):
                def __str__(self):
                    return self

                def __len__(self):
                    raise RuntimeError("task name length hook")

                def __getitem__(self, index):
                    raise RuntimeError("task name slicing hook")

            async def fail(message):
                raise LookupError(message)

            async def succeed():
                return None

            @test
            async def test_failures() -> None:
                observed = asyncio.create_task(fail("late observation"), eager_start=True)
                hostile = asyncio.create_task(
                    fail("failure-0"), name=HostileName("hostile"), eager_start=True
                )
                assert_is(type(hostile.get_name()), HostileName)
                for index in range(1, 11):
                    asyncio.create_task(
                        fail(f"failure-{index}"),
                        name=chr(10) + "x" * 200 if index == 1 else f"child-{index}",
                        eager_start=True,
                    )
                # Give the completion callbacks and periodic sweep work before
                # retrieving the first failure, which must not count at exit.
                await asyncio.gather(*(asyncio.create_task(succeed()) for _ in range(64)))
                with assert_raises(LookupError, match="late observation"):
                    observed.result()
        """),
        name="test_census",
    )
    selector = f"{source.name}::test_failures"
    args = ("-m", "snektest", "--no-cache")
    collected = _invoke(root, *args, "--collect-only", selector)
    assert_eq(collected.returncode, 0, msg=collected.stdout + collected.stderr)
    assert_in(selector, collected.stdout)
    completed = _invoke(root, *args, "--json-output", selector)
    assert_eq(completed.returncode, 1, msg=completed.stdout + completed.stderr)
    (row,) = json.loads(completed.stdout)["tests"]
    assert_eq(row["status"], "error")
    failures = [item["exception"] for item in row["background_failures"]]
    assert_eq(
        [failure["message"] for failure in failures], [f"failure-{i}" for i in range(8)]
    )
    assert_in(
        "Unretrieved exception in asyncio task <unavailable>", failures[0]["notes"]
    )
    assert_in(
        "Unretrieved exception in asyncio task \\u000a" + "x" * 79 + "…",
        failures[1]["notes"],
    )
    assert_in(
        "Additional unretrieved task exceptions omitted (3)", failures[-1]["notes"]
    )
    assert_not_in("Task exception was never retrieved", row["captured_output"])


@test(mark="slow")
def test_embedding_preserves_host_factory_and_exception_handler() -> None:
    root = temporary_directory()
    create_test_file(
        root,
        dedent("""\
            import asyncio
            import gc
            from contextvars import copy_context
            from shared import release, finished, saved_contexts, stale_reported
            from snektest import test

            async def fail(message: str) -> None:
                raise LookupError(message)

            @test
            async def test_owned() -> None:
                release.set()
                await finished.wait()
                saved_contexts.append(copy_context())
                task = asyncio.create_task(
                    fail("owned failure"), name="owned", eager_start=True
                )
                assert task.done()
                del task
                gc.collect()

            @test
            async def test_stale_context() -> None:
                asyncio.create_task(
                    fail("stale context failure"),
                    context=saved_contexts.pop(),
                    eager_start=True,
                )
                await stale_reported.wait()
        """),
        name="test_owned",
    )
    create_test_file(
        root,
        dedent("""\
            import asyncio
            release = asyncio.Event()
            finished = asyncio.Event()
            stale_reported = asyncio.Event()
            saved_contexts = []
        """),
        name="shared",
    )
    script = create_test_file(
        root,
        dedent("""\
            import asyncio
            from shared import release, finished, stale_reported
            from snektest import assert_eq, assert_in, assert_is, assert_is_not_none, run

            async def host_work() -> None:
                await release.wait()
                raise ValueError("unrelated host failure")

            async def main() -> None:
                loop = asyncio.get_running_loop()
                created = []
                reported = []

                def factory(loop, coro, **kwargs):
                    task = asyncio.Task(coro, loop=loop, **kwargs)
                    created.append(task.get_name())
                    return task

                def handler(loop, context):
                    message = str(context["exception"])
                    reported.append(message)
                    if message == "unrelated host failure":
                        finished.set()
                    if message == "stale context failure":
                        stale_reported.set()

                loop.set_task_factory(factory)
                loop.set_exception_handler(handler)
                asyncio.create_task(host_work(), name="host")
                result = await run("test_owned.py", timeout=5)
                assert_is(loop.get_task_factory(), factory)
                assert_is(loop.get_exception_handler(), handler)
                assert_in("owned", created)
                assert_in("unrelated host failure", reported)
                assert_in("stale context failure", reported)
                assert_eq(result.exit_code, 1)
                row, stale = result.test_results
                assert_eq(stale.status, "passed")
                assert_eq(row.status, "error")
                assert_eq(assert_is_not_none(row.exception).message, "owned failure")
                (background,) = row.background_failures
                assert_eq(background.origin, "task_cleanup")
                notes = [note.replace("'owned'", "owned") for note in background.exception.notes]
                assert_in("Unretrieved exception in asyncio task owned", notes)

            asyncio.run(main())
        """),
        name="consumer",
    )
    completed = _invoke(root, script.name)
    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
