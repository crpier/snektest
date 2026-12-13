"""Meta tests for default async-hygiene checks."""

import asyncio
import subprocess
import sys
from itertools import product
from textwrap import dedent

from snektest import assert_false, assert_in, assert_not_in, assert_true, cases, test
from snektest.assertions import assert_eq
from snektest.cli import run_tests_programmatic
from snektest.models import FilterItem
from testutils.fixtures import tmp_dir_fixture
from testutils.helpers import create_test_file, run_test_subprocess


@test()
async def test_pending_task_fails_async_test() -> None:
    """An async test cannot pass while a spawned task remains pending."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            import asyncio
            from snektest import test

            @test()
            async def test_leaks_task() -> None:
                _ = asyncio.create_task(asyncio.Event().wait())
                await asyncio.sleep(0)
        """),
    )

    result = run_test_subprocess(test_file)

    assert_eq(result["passed"], 0)
    assert_eq(result["failed"], 1)
    assert_eq(result["errors"], 0)
    assert_eq(result["returncode"], 1)
    assert_eq(result["tests"][0]["exception"]["type"], "AssertionFailure")
    assert_eq(
        result["tests"][0]["exception"]["message"],
        "async test leaked 1 pending task",
    )


@test()
async def test_cancellation_resistant_task_reports_bounded_failure() -> None:
    """A leaked task cannot hang the CLI by suppressing cancellation."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            import asyncio

            from snektest import test

            async def resist_cancellation() -> None:
                while True:
                    try:
                        await asyncio.Event().wait()
                    except asyncio.CancelledError:
                        continue

            @test()
            async def test_leaks_resistant_task() -> None:
                _ = asyncio.create_task(resist_cancellation())
                await asyncio.sleep(0)
        """),
        name="test_resistant_task",
    )

    result = run_test_subprocess(test_file, "--timeout", "0.05", timeout=5)

    assert_eq(result["passed"], 0)
    assert_eq(result["failed"], 1)
    assert_eq(result["errors"], 0)
    assert_eq(result["returncode"], 1)
    assert_eq(result["tests"][0]["exception"]["type"], "AssertionFailure")
    assert_eq(
        result["tests"][0]["exception"]["message"],
        "async test leaked 1 pending task; 1 resisted cancellation for 0.05s",
    )


@test()
async def test_function_fixture_owns_background_task_through_teardown() -> None:
    """A function fixture can stop its background task during teardown."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            import asyncio
            from collections.abc import AsyncGenerator

            from snektest import assert_false, fixture, test

            async def serve() -> None:
                await asyncio.Event().wait()

            @fixture
            async def server() -> AsyncGenerator[asyncio.Task[None]]:
                task = asyncio.create_task(serve())
                yield task
                assert_false(task.done())
                task.cancel()
                _ = await asyncio.gather(task, return_exceptions=True)

            @test()
            async def test_uses_server() -> None:
                _ = await server()
                await asyncio.sleep(0)
        """),
        name="test_fixture_owned_task",
    )

    result = run_test_subprocess(test_file)

    assert_eq(result["passed"], 1)
    assert_eq(result["failed"], 0)
    assert_eq(result["errors"], 0)
    assert_eq(result["fixture_teardown_failed"], 0)
    assert_eq(result["returncode"], 0)


@test()
async def test_session_fixture_owns_background_task_through_teardown() -> None:
    """A session fixture can stop its task after every test has finished."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            import asyncio
            from collections.abc import AsyncGenerator

            from snektest import assert_false, fixture, test

            async def serve() -> None:
                await asyncio.Event().wait()

            @fixture(scope="session")
            async def server() -> AsyncGenerator[asyncio.Task[None]]:
                task = asyncio.create_task(serve())
                yield task
                assert_false(task.done())
                task.cancel()
                _ = await asyncio.gather(task, return_exceptions=True)

            @test()
            async def test_uses_server_first() -> None:
                _ = await server()
                await asyncio.sleep(0)

            @test()
            async def test_uses_server_second() -> None:
                task = await server()
                assert_false(task.done())
        """),
        name="test_session_fixture_owned_task",
    )

    result = run_test_subprocess(test_file)

    assert_eq(result["passed"], 2)
    assert_eq(result["failed"], 0)
    assert_eq(result["errors"], 0)
    assert_eq(result["session_teardown_failed"], 0)
    assert_eq(result["returncode"], 0)


@cases(mark="slow")
def test_abandoned_task_survives_gc_until_fixture_cleanup(
    scope: str, workers: tuple[str, ...]
) -> None:
    """Fixture cleanup finds abandoned tasks that user code no longer holds."""
    tmp_dir = tmp_dir_fixture()
    cancelled = tmp_dir / "cancelled"
    test_file = create_test_file(
        tmp_dir,
        dedent(f"""
            import asyncio
            import gc
            from collections.abc import AsyncGenerator
            from pathlib import Path

            from snektest import fixture, test

            async def serve(started: asyncio.Event) -> None:
                started.set()
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    Path({str(cancelled)!r}).touch()
                    raise

            @fixture(scope={scope!r})
            async def leaky_server() -> AsyncGenerator[None]:
                started = asyncio.Event()
                asyncio.create_task(serve(started))
                await started.wait()
                yield None
                gc.collect()

            @test()
            async def test_uses_server() -> None:
                await leaky_server()
        """),
        name="test_fixture_task_survives_gc",
    )

    result = run_test_subprocess(test_file, *workers)

    assert_eq(result["returncode"], 1, msg=result["stdout"] + result["stderr"])
    assert_eq(result["passed"], 1)
    assert_eq(result["failed"], 0)
    if scope == "function":
        assert_eq(result["fixture_teardown_failed"], 1)
        failures = result["tests"][0]["fixture_teardown_failures"]
    else:
        assert_eq(result[f"{scope}_teardown_failed"], 1)
        failures = result[f"{scope}_teardown_failures"]
    assert_eq(failures[0]["fixture_name"], "leaky_server")
    assert_eq(failures[0]["exception"]["type"], "FixtureTaskLeakError")
    assert_true(cancelled.exists())
    assert_not_in("Task was destroyed", result["stdout"] + result["stderr"])


for _scope in ("function", "session", "run"):
    test_abandoned_task_survives_gc_until_fixture_cleanup.case(
        f"local-{_scope}", _scope, ()
    )
    test_abandoned_task_survives_gc_until_fixture_cleanup.case(
        f"worker-{_scope}", _scope, ("--workers", "1")
    )


@test()
async def test_embedded_run_does_not_cancel_new_host_task() -> None:
    """A task created by the host during a run remains host-owned."""
    tmp_dir = tmp_dir_fixture()
    started_file = tmp_dir / "test-started"
    child_started_file = tmp_dir / "host-child-started"
    host_children: list[asyncio.Task[None]] = []

    test_file = create_test_file(
        tmp_dir,
        dedent(f"""
            import asyncio
            from pathlib import Path

            from snektest import test

            @test()
            async def test_waits_for_host_child() -> None:
                await asyncio.to_thread(Path({str(started_file)!r}).write_text, "")
                child_started = Path({str(child_started_file)!r})
                while not await asyncio.to_thread(child_started.exists):
                    await asyncio.sleep(0)
        """),
        name="test_embedded_host_task",
    )

    async def wait_forever() -> None:
        _ = await asyncio.Event().wait()

    async def create_host_child() -> None:
        while not await asyncio.to_thread(started_file.exists):  # noqa: ASYNC110
            await asyncio.sleep(0)
        child = asyncio.create_task(wait_forever())
        host_children.append(child)
        _ = await asyncio.to_thread(child_started_file.write_text, "")

    host_task = asyncio.create_task(create_host_child())
    try:
        summary = await run_tests_programmatic([FilterItem(str(test_file))])
        await host_task
        child = host_children[0]

        assert_eq(summary.passed, 1)
        assert_false(child.cancelled())
    finally:
        for child in host_children:
            if not child.done():
                _ = child.cancel()
                _ = await asyncio.gather(child, return_exceptions=True)
        if not host_task.done():
            _ = host_task.cancel()
            _ = await asyncio.gather(host_task, return_exceptions=True)


@cases(mark="slow")
def test_embedded_task_factory_preserves_native_task_options(*, custom: bool) -> None:
    tmp_dir = tmp_dir_fixture()
    nested = create_test_file(
        tmp_dir,
        "from snektest import test\n\n@test\ndef test_noop() -> None:\n    pass\n",
        name="test_nested_noop",
    )
    consumer = create_test_file(
        tmp_dir,
        dedent(f"""
            import asyncio
            import gc
            import weakref
            from contextvars import Context, ContextVar, copy_context
            from snektest import assert_eq, assert_false, assert_is, assert_is_none
            from snektest import assert_is_not_none, assert_true, test
            from snektest.cli import run_tests_programmatic
            from snektest.models import FilterItem

            label = ContextVar("label", default="ambient")

            async def metadata() -> tuple[str, str]:
                task = assert_is_not_none(asyncio.current_task())
                return label.get(), task.get_name()

            @test
            async def test_native_options() -> None:
                nested = await run_tests_programmatic([FilterItem({str(nested)!r})])
                assert_eq(nested.exit_code, 0)

                context = copy_context()
                context.run(label.set, "explicit")
                eager = asyncio.create_task(metadata(), name="eager", context=context)
                assert_eq(eager.done(), {custom!r})
                assert_eq(type(eager).__name__, {"HostTask" if custom else "Task"!r})
                assert_eq(await eager, ("explicit", "eager"))

                deferred = asyncio.create_task(
                    metadata(), name="deferred", context=context, eager_start=False
                )
                assert_false(deferred.done())
                assert_is(deferred.get_context(), context)
                assert_eq(await deferred, ("explicit", "deferred"))
                completed = weakref.ref(deferred)
                del deferred
                await asyncio.sleep(0)  # let native done callbacks run
                gc.collect()
                assert_is_none(completed())

                started = asyncio.Event()

                async def wait_forever() -> None:
                    started.set()
                    await asyncio.Event().wait()

                unrelated = weakref.ref(asyncio.create_task(
                    wait_forever(), name="unowned", context=Context(), eager_start=True
                ))
                assert_true(started.is_set())
                gc.collect()
                assert_is_none(unrelated())

                # The same operation with the managed context must survive GC
                # and the outer run must diagnose it after the nested run exits.
                started.clear()
                asyncio.create_task(wait_forever(), context=context, eager_start=True)
                gc.collect()
        """),
        name="test_embedded_task_options",
    )
    launcher = dedent(f"""
        import asyncio
        from snektest import assert_eq, assert_is
        from snektest.cli import run_tests_programmatic
        from snektest.models import FilterItem

        class HostTask(asyncio.Task):
            pass

        async def main() -> None:
            loop = asyncio.get_running_loop()
            factory = asyncio.create_eager_task_factory(HostTask) if {custom!r} else None
            loop.set_task_factory(factory)
            destroyed = []

            def handle_exception(loop, context):
                if context.get("message") == "Task was destroyed but it is pending!":
                    destroyed.append(context["task"].get_name())
                else:
                    loop.default_exception_handler(context)

            loop.set_exception_handler(handle_exception)
            result = await run_tests_programmatic([FilterItem({str(consumer)!r})])
            assert_is(loop.get_task_factory(), factory)
            assert_eq(result.failed, 1)
            assert_eq(result.test_results[0].result.exception.message,
                      "async test leaked 1 pending task")
            assert_eq(destroyed, ["unowned"])

        asyncio.run(main())
    """)
    completed = subprocess.run(
        [sys.executable, "-c", launcher],
        check=False,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert_eq(completed.returncode, 0, msg=completed.stdout + completed.stderr)
    assert_eq(completed.stderr, "")


test_embedded_task_factory_preserves_native_task_options.case("default", custom=False)
test_embedded_task_factory_preserves_native_task_options.case(
    "custom-eager", custom=True
)


@cases(mark="slow")
async def test_forced_finalizer_failure_is_contained(
    owner: str, worker_args: tuple[str, ...]
) -> None:
    """A finalizer error is attributed without preventing the next selected body."""
    tmp_dir = tmp_dir_fixture()
    test_file = await asyncio.to_thread(
        create_test_file,
        tmp_dir,
        dedent(f"""
            import asyncio
            from collections.abc import AsyncGenerator
            from snektest import FixtureError, fixture, test

            children: list[asyncio.Task[None]] = []

            async def child() -> None:
                try:
                    while True:
                        try:
                            await asyncio.Event().wait()
                        except asyncio.CancelledError:
                            continue
                finally:
                    raise FixtureError("child finalizer failed")

            @fixture
            async def resource() -> AsyncGenerator[None]:
                children.extend([asyncio.create_task(child()), asyncio.create_task(child())])
                await asyncio.sleep(0)
                yield None

            @test(mark="fast")
            async def test_leaks() -> None:
                if {owner!r} == "fixture":
                    _ = await resource()
                else:
                    children.extend([asyncio.create_task(child()), asyncio.create_task(child())])
                    await asyncio.sleep(0)

            @test(mark="fast")
            def test_later() -> None:
                pass
        """),
        name="test_finalizer_failure",
    )

    result = await asyncio.to_thread(
        run_test_subprocess, test_file, "--timeout", "2", *worker_args, timeout=30
    )

    assert_eq(result["returncode"], 1)
    assert_eq(len(result["tests"]), 2)
    assert_eq(result["tests"][1]["status"], "passed")
    assert_in("child finalizer failed", str(result["tests"][0]))
    assert_eq(result["stderr"], "")
    diagnostics = result["tests"][0][
        "background_failures" if owner == "test" else "fixture_teardown_failures"
    ]
    assert_eq(len(diagnostics), 2 if owner == "test" else 3)


for owner, (worker_args_id, worker_args) in product(
    ("test", "fixture"), (("local", ()), ("worker", ("--workers", "1")))
):
    test_forced_finalizer_failure_is_contained.case(
        f"{owner}-{worker_args_id}", owner, worker_args
    )
