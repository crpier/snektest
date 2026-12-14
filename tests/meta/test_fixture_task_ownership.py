"""Fixture setup failures retain task ownership through reported cleanup."""

import asyncio
from itertools import product
from textwrap import dedent

from snektest import assert_eq, assert_in, cases, temporary_directory
from testutils.fixtures import tmp_dir_fixture
from testutils.helpers import create_test_file, run_test_subprocess


@cases(mark="slow")
async def test_failed_setup_retains_task_diagnostics(
    setup_case: tuple[str, str], worker_args: tuple[str, ...]
) -> None:
    """A setup error does not hide the failed fixture's abandoned tasks."""
    directory = tmp_dir_fixture()
    scope, setup = setup_case
    test_file = await asyncio.to_thread(
        create_test_file,
        directory,
        dedent(f"""\
            import asyncio
            from collections.abc import AsyncGenerator, Generator
            from snektest import fixture, test

            background_tasks: list[asyncio.Task[object]] = []

            @fixture(scope={scope!r})
            {"async " if setup == "async" else ""}def broken() -> {"AsyncGenerator" if setup == "async" else "Generator"}[None]:
                background_tasks.append(asyncio.create_task(asyncio.Event().wait()))
                raise ValueError("setup failed")
                yield

            @test(mark="fast")
            async def test_setup() -> None:
                _ = {"await " if setup == "async" else ""}broken()
        """),
    )

    result = await asyncio.to_thread(
        run_test_subprocess, test_file, *worker_args, timeout=20
    )

    assert_in("setup failed", result["tests"][0]["exception"]["message"])
    failures = (
        result["tests"][0].get("fixture_teardown_failures", [])
        if scope == "function"
        else result[f"{scope}_teardown_failures"]
    )
    assert_eq(len(failures), 1)
    assert_eq(failures[0]["fixture_name"], "broken")
    assert_eq(failures[0]["exception"]["type"], "FixtureTaskLeakError")
    assert_in("1 pending task", failures[0]["exception"]["message"])


for (setup_case_id, setup_case), (worker_args_id, worker_args) in product(
    (
        ("async-function", ("function", "async")),
        ("sync-function", ("function", "sync")),
        ("async-session", ("session", "async")),
        ("sync-session", ("session", "sync")),
        ("async-run", ("run", "async")),
    ),
    (("local", ()), ("worker", ("--workers", "1"))),
):
    test_failed_setup_retains_task_diagnostics.case(
        f"{setup_case_id}-{worker_args_id}", setup_case, worker_args
    )


@cases(mark="slow")
def test_failed_teardown_reaps_tasks_before_closing_dependencies(
    scope: str, worker_args: tuple[str, ...]
) -> None:
    path = create_test_file(
        temporary_directory(),
        dedent(f"""\
            import asyncio
            from collections.abc import AsyncGenerator, Generator
            from snektest import assert_eq, assert_false, fixture, test

            stop = asyncio.Event()

            @fixture(scope={scope!r})
            def dependency() -> Generator[str]:
                yield "resource"
                print("dependency closed")

            @fixture(scope={scope!r})
            async def broken() -> AsyncGenerator[str]:
                value = dependency()
                started = asyncio.Event()

                async def background() -> None:
                    try:
                        started.set()
                        await stop.wait()
                    finally:
                        print("background stopped")

                task = asyncio.create_task(background())
                await started.wait()
                yield value
                assert_false(task.done())
                print("teardown started")
                raise ValueError("teardown failed")

            @test
            async def test_resource() -> None:
                assert_eq(await broken(), "resource")
        """),
    )
    result = run_test_subprocess(
        path,
        "--backend",
        "asyncio",
        "--timeout",
        "5",
        "--no-cache",
        *worker_args,
        timeout=20,
    )

    assert_eq(result["returncode"], 1, msg=result["stdout"] + result["stderr"])
    (entry,) = result["tests"]
    assert_eq(entry["status"], "passed", msg=result["stdout"])
    report, phase = (entry, "fixture") if scope == "function" else (result, scope)
    failures = report[f"{phase}_teardown_failures"]
    assert_eq(
        [
            (failure["fixture_name"], failure["exception"]["type"])
            for failure in failures
        ],
        [("broken", "ValueError"), ("broken", "FixtureTaskLeakError")],
    )
    error = failures[0]["exception"]
    assert_eq(error["message"], "teardown failed")
    assert_eq([frame["function"] for frame in error["traceback"]], ["broken"])
    assert_eq(
        report[f"{phase}_teardown_output"],
        "teardown started\nbackground stopped\ndependency closed\n",
    )
    assert_eq(result["stderr"], "")


for scope, (worker_args_id, worker_args) in product(
    ("function", "session", "run"), (("local", ()), ("worker", ("--workers", "1")))
):
    test_failed_teardown_reaps_tasks_before_closing_dependencies.case(
        f"{scope}-{worker_args_id}", scope, worker_args
    )


@cases(mark="slow")
async def test_pending_session_setup_outlives_cancelled_test_waiter(
    worker_args: tuple[str, ...],
) -> None:
    """Shared setup is fixture-owned even before its first value is ready."""
    directory = tmp_dir_fixture()
    test_file = await asyncio.to_thread(
        create_test_file,
        directory,
        dedent("""\
            import asyncio
            from collections.abc import AsyncGenerator
            from snektest import assert_eq, assert_raises, fixture, test

            started = asyncio.Event()
            release = asyncio.Event()
            attempts = 0

            @fixture(scope="session")
            async def shared() -> AsyncGenerator[str]:
                global attempts
                attempts += 1
                started.set()
                await release.wait()
                yield "ready"

            @test(mark="fast")
            async def test_cancel_waiter() -> None:
                waiter = asyncio.ensure_future(shared())
                await started.wait()
                _ = waiter.cancel()
                with assert_raises(asyncio.CancelledError):
                    _ = await waiter

            @test(mark="fast")
            async def test_reuse_pending_setup() -> None:
                release.set()
                result = await shared()
                assert_eq(result, "ready")
                assert_eq(attempts, 1)
        """),
    )

    result = await asyncio.to_thread(
        run_test_subprocess, test_file, *worker_args, timeout=20
    )

    assert_eq([entry["status"] for entry in result["tests"]], ["passed", "passed"])
    assert_eq(result["session_teardown_failures"], [])
    assert_eq(result["returncode"], 0)


test_pending_session_setup_outlives_cancelled_test_waiter.case("local", ())
test_pending_session_setup_outlives_cancelled_test_waiter.case(
    "worker", ("--workers", "1")
)


@cases(mark="slow")
async def test_failed_setup_preserves_finalizer_errors(
    scope: str, worker_args: tuple[str, ...]
) -> None:
    """Forced finalization diagnostics accompany, rather than replace, setup errors."""
    directory = tmp_dir_fixture()
    test_file = await asyncio.to_thread(
        create_test_file,
        directory,
        dedent(f"""\
            import asyncio
            from collections.abc import AsyncGenerator
            from snektest import FixtureError, fixture, test

            background_tasks: list[asyncio.Task[object]] = []

            @fixture(scope={scope!r})
            async def broken() -> AsyncGenerator[None]:
                started = asyncio.Event()

                async def background() -> None:
                    started.set()
                    try:
                        while True:
                            try:
                                await asyncio.Event().wait()
                            except asyncio.CancelledError:
                                continue
                    finally:
                        raise FixtureError("finalizer failed")

                background_tasks.append(asyncio.create_task(background()))
                await started.wait()
                raise ValueError("setup failed")
                yield

            @test(mark="fast")
            async def test_setup() -> None:
                _ = await broken()
        """),
    )

    result = await asyncio.to_thread(
        run_test_subprocess, test_file, "--timeout", "2", *worker_args, timeout=20
    )

    assert_in("setup failed", result["tests"][0]["exception"]["message"])
    failures = (
        result["tests"][0].get("fixture_teardown_failures", [])
        if scope == "function"
        else result[f"{scope}_teardown_failures"]
    )
    assert_eq(
        [(entry["fixture_name"], entry["exception"]["type"]) for entry in failures],
        [("broken", "FixtureTaskLeakError"), ("broken", "FixtureError")],
    )
    assert_eq(failures[1]["exception"]["message"], "finalizer failed")
    assert_eq(result["stderr"], "")


for scope, (worker_args_id, worker_args) in product(
    ("function", "session", "run"), (("local", ()), ("worker", ("--workers", "1")))
):
    test_failed_setup_preserves_finalizer_errors.case(
        f"{scope}-{worker_args_id}", scope, worker_args
    )


@cases(mark="slow")
async def test_pending_setup_cancellation_is_bounded(
    setup_case: tuple[str, tuple[str, ...]], finalizer_error: str | None
) -> None:
    """A cancelled waiter cannot leave resistant shared setup hanging at shutdown."""
    directory = tmp_dir_fixture()
    scope, worker_args = setup_case
    test_file = await asyncio.to_thread(
        create_test_file,
        directory,
        dedent(f"""\
            import asyncio
            from collections.abc import AsyncGenerator
            from snektest import FixtureError, assert_raises, fixture, test

            started = asyncio.Event()

            @fixture(scope={scope!r})
            async def shared() -> AsyncGenerator[None]:
                started.set()
                try:
                    while True:
                        try:
                            await asyncio.Event().wait()
                        except asyncio.CancelledError:
                            continue
                finally:
                    if {finalizer_error!r} is not None:
                        raise FixtureError({finalizer_error!r})
                yield

            @test(mark="fast")
            async def test_cancel_waiter() -> None:
                waiter = asyncio.ensure_future(shared())
                await started.wait()
                _ = waiter.cancel()
                with assert_raises(asyncio.CancelledError):
                    _ = await waiter
        """),
    )

    result = await asyncio.to_thread(
        run_test_subprocess, test_file, "--timeout", "2", *worker_args, timeout=10
    )

    assert_eq(result["tests"][0]["status"], "passed")
    failures = result[f"{scope}_teardown_failures"]
    assert_eq(
        [(entry["fixture_name"], entry["exception"]["type"]) for entry in failures],
        [("shared", "FixtureTeardownTimeoutError")]
        + ([] if finalizer_error is None else [("shared", "FixtureError")]),
    )
    if finalizer_error is not None:
        assert_in(finalizer_error, failures[1]["exception"]["message"])
    assert_eq(result["returncode"], 1)
    assert_eq(result["stderr"], "")


for (setup_case_id, setup_case), (finalizer_error_id, finalizer_error) in product(
    (
        ("session-local", ("session", ())),
        ("session-worker", ("session", ("--workers", "1"))),
        ("run-local", ("run", ())),
    ),
    (("clean-finalizer", None), ("broken-finalizer", "setup finalizer failed")),
):
    test_pending_setup_cancellation_is_bounded.case(
        f"{setup_case_id}-{finalizer_error_id}", setup_case, finalizer_error
    )


@cases(mark="slow")
async def test_pending_setup_reports_cancellation_error(
    setup_case: tuple[str, tuple[str, ...]],
) -> None:
    """Shutdown retains errors raised while cooperative setup unwinds."""
    directory = tmp_dir_fixture()
    scope, worker_args = setup_case
    test_file = await asyncio.to_thread(
        create_test_file,
        directory,
        dedent(f"""\
            import asyncio
            from collections.abc import AsyncGenerator
            from snektest import FixtureError, assert_raises, fixture, test

            started = asyncio.Event()

            @fixture(scope={scope!r})
            async def shared() -> AsyncGenerator[None]:
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    raise FixtureError("setup cleanup failed")
                yield

            @test(mark="fast")
            async def test_cancel_waiter() -> None:
                waiter = asyncio.ensure_future(shared())
                await started.wait()
                _ = waiter.cancel()
                with assert_raises(asyncio.CancelledError):
                    _ = await waiter
        """),
    )

    result = await asyncio.to_thread(
        run_test_subprocess, test_file, "--timeout", "2", *worker_args, timeout=10
    )

    assert_eq(result["tests"][0]["status"], "passed")
    failures = result[f"{scope}_teardown_failures"]
    assert_eq(len(failures), 1)
    assert_eq(failures[0]["fixture_name"], "shared")
    assert_eq(failures[0]["exception"]["type"], "FixtureError")
    assert_in("setup cleanup failed", failures[0]["exception"]["message"])
    assert_eq(result["returncode"], 1)
    assert_eq(result["stderr"], "")


test_pending_setup_reports_cancellation_error.case("session-local", ("session", ()))
test_pending_setup_reports_cancellation_error.case(
    "session-worker", ("session", ("--workers", "1"))
)
test_pending_setup_reports_cancellation_error.case("run-local", ("run", ()))


@cases(mark="slow")
async def test_unawaited_function_setup_is_cleaned_before_next_test(
    cancellation: str, worker_args: tuple[str, ...]
) -> None:
    """Ownership cannot hide unfinished function setup when its test returns."""
    directory = tmp_dir_fixture()
    test_file = await asyncio.to_thread(
        create_test_file,
        directory,
        dedent(f"""\
            import asyncio
            from collections.abc import AsyncGenerator
            from snektest import assert_true, fixture, test

            started = asyncio.Event()
            children: list[asyncio.Task[object]] = []
            setups: list[asyncio.Future[object]] = []

            @fixture
            async def unfinished() -> AsyncGenerator[None]:
                children.append(asyncio.create_task(asyncio.Event().wait()))
                started.set()
                while True:
                    try:
                        await asyncio.Event().wait()
                    except asyncio.CancelledError:
                        if {cancellation!r} == "cooperative":
                            raise
                yield

            @test(mark="fast")
            async def test_abandon_setup() -> None:
                setups.append(asyncio.ensure_future(unfinished()))
                await started.wait()

            @test(mark="fast")
            def test_following() -> None:
                assert_true(all(task.done() for task in setups + children))
        """),
    )

    result = await asyncio.to_thread(
        run_test_subprocess, test_file, "--timeout", "2", *worker_args, timeout=15
    )

    failures = result["tests"][0].get("fixture_teardown_failures", [])
    assert_eq(
        [entry["exception"]["type"] for entry in failures],
        [
            "FixtureTaskLeakError"
            if cancellation == "cooperative"
            else "FixtureTeardownTimeoutError",
            "FixtureTaskLeakError",
        ],
    )
    assert_eq(
        [entry["fixture_name"] for entry in failures], ["unfinished", "unfinished"]
    )
    assert_eq(result["tests"][1]["status"], "passed")
    assert_eq(result["returncode"], 1)
    assert_eq(result["stderr"], "")


for cancellation, (worker_args_id, worker_args) in product(
    ("cooperative", "resistant"), (("local", ()), ("worker", ("--workers", "1")))
):
    test_unawaited_function_setup_is_cleaned_before_next_test.case(
        f"{cancellation}-{worker_args_id}", cancellation, worker_args
    )
