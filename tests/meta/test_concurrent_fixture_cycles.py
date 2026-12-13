"""Concurrent cached setup must diagnose cycles without wedging a fixture host."""

lazy from itertools import product
lazy from textwrap import dedent

lazy from snektest import (
    assert_eq,
    assert_in,
    assert_not_in,
    cases,
    temporary_directory,
)
lazy from testutils.helpers import create_test_file, run_test_subprocess

_CONSUMER = dedent("""
    lazy import anyio
    lazy import os
    lazy from anyio.abc import TaskStatus
    lazy from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
    lazy from contextlib import contextmanager
    lazy from pathlib import Path
    lazy from snektest import FixtureError, assert_eq, assert_in, assert_not_in, fixture, test

    directory = Path(__file__).parent

    @contextmanager
    def tracked(name: str) -> Generator[None]:
        try:
            yield
        finally:
            with (directory / name).open("x", encoding="utf-8") as marker:
                print(os.getpid(), file=marker)

    async def concurrent_cycle(
        left: Callable[[], Awaitable[None]], right: Callable[[], Awaitable[None]],
        *names: str,
    ) -> None:
        async def load_root(load: Callable[[], Awaitable[None]]) -> None:
            # Catch inside the task so one error cannot cancel the other waiter.
            try:
                await load()
            except FixtureError as error:
                errors.append(error)

        errors: list[FixtureError] = []
        async with anyio.create_task_group() as group:
            group.start_soon(load_root, left)
            group.start_soon(load_root, right)
        assert_eq(len(errors), 2)
        for error in errors:
            message = str(error)
            assert_in("cycle", message.lower())
            assert_not_in("TimeoutError", message)
            for name in names:
                assert_in(name, message)
        raise errors[0]

    right_started = anyio.Event()
    close_session_cycle = anyio.Event()
    retry = False

    @fixture(scope="session")
    async def session_left() -> AsyncGenerator[None]:
        if retry:
            with tracked("session_retry"):
                yield
            return

        with tracked("session_left"):
            await right_started.wait()
            cancelled = anyio.Event()
            errors: list[FixtureError] = []

            async def wait_right(*, task_status: TaskStatus[anyio.CancelScope]) -> None:
                with anyio.CancelScope() as scope:
                    task_status.started(scope)
                    try:
                        await session_right()
                    except FixtureError as error:
                        errors.append(error)
                if scope.cancelled_caught:
                    cancelled.set()

            async with anyio.create_task_group() as group:
                first = await group.start(wait_right)
                _ = await group.start(wait_right)
                first.cancel()
                await cancelled.wait()
                # Cancelling one duplicate must not erase the still-active edge.
                close_session_cycle.set()
            assert_eq(len(errors), 1)
            raise errors[0]

    @fixture(scope="session")
    async def session_right() -> AsyncGenerator[None]:
        with tracked("session_right"):
            right_started.set()
            await close_session_cycle.wait()
            await session_left()
            yield

    run_left_started = anyio.Event()
    run_right_started = anyio.Event()

    @fixture(scope="run")
    async def run_left() -> AsyncGenerator[None]:
        with tracked("run_left"):
            run_left_started.set()
            await run_right_started.wait()
            await run_bridge()
            yield

    @fixture(scope="run")
    async def run_bridge() -> AsyncGenerator[None]:
        with tracked("run_bridge"):
            await run_right()
            yield

    @fixture(scope="run")
    async def run_right() -> AsyncGenerator[None]:
        with tracked("run_right"):
            run_right_started.set()
            await run_left_started.wait()
            await run_left()
            yield

    @fixture(scope="run")
    async def run_root() -> AsyncGenerator[None]:
        # Both roots must be acquired concurrently in the host, not by workers.
        await concurrent_cycle(run_left, run_right, "run_left", "run_bridge", "run_right")
        yield

    diamond_left_started = anyio.Event()
    diamond_right_started = anyio.Event()
    shared_starts = 0

    @fixture(scope="session")
    async def shared() -> AsyncGenerator[int]:
        global shared_starts
        shared_starts += 1
        await diamond_left_started.wait()
        await diamond_right_started.wait()
        yield 7

    @fixture(scope="session")
    async def diamond_left() -> AsyncGenerator[int]:
        diamond_left_started.set()
        yield await shared()

    @fixture(scope="session")
    async def diamond_right() -> AsyncGenerator[int]:
        diamond_right_started.set()
        yield await shared()

    @fixture(scope="session")
    async def diamond() -> AsyncGenerator[None]:
        async def check(load: Callable[[], Awaitable[int]]) -> None:
            assert_eq(await load(), 7)

        async with anyio.create_task_group() as group:
            group.start_soon(check, diamond_left)
            group.start_soon(check, diamond_right)
        assert_eq(shared_starts, 1)
        yield

    @fixture(scope="run")
    async def healthy_run_fixture() -> AsyncGenerator[int]:
        yield os.getpid()

    @test
    async def test_diamond() -> None:
        await diamond()

    @test
    async def test_session_cycle() -> None:
        await concurrent_cycle(session_left, session_right, "session_left", "session_right")

    @test
    async def test_run_cycle() -> None:
        await run_root()

    @test
    async def test_following() -> None:
        global retry
        # Failed setups finished cleanup before the next test, not just at shutdown.
        for name in ("session_left", "session_right", "run_left", "run_bridge", "run_right"):
            assert_eq((directory / name).is_file(), True, msg=name)
        retry = True
        await session_left()
        assert_eq(await healthy_run_fixture(), int((directory / "run_left").read_text(encoding="utf-8")))
    """)


@cases(mark="slow")
def test_concurrent_fixture_cycles(backend: str, workers: tuple[str, ...]) -> None:
    directory = temporary_directory()
    consumer = create_test_file(directory, _CONSUMER)
    result = run_test_subprocess(
        consumer,
        "--backend",
        backend,
        "--timeout",
        "5",
        "--no-cache",
        *workers,
        timeout=20,
    )
    assert_eq(result["returncode"], 1, msg=result["stdout"] + result["stderr"])
    diamond, session, run, following = result["tests"]
    assert_eq(diamond["status"], "passed", msg=str(diamond))
    for item, names in (
        (session, ("session_left", "session_right")),
        (run, ("run_left", "run_bridge", "run_right")),
    ):
        assert_eq(item["status"], "error", msg=str(item))
        error = item["exception"]
        assert_eq(error["type"], "FixtureError", msg=str(error))
        assert_in("cycle", error["message"].lower())
        assert_not_in("TimeoutError", error["message"])
        for name in names:
            assert_in(name, error["message"])
    assert_eq(following["status"], "passed", msg=str(following))
    for key in (
        "fixture_teardown_failed",
        "session_teardown_failed",
        "run_teardown_failed",
    ):
        assert_eq(result[key], 0, msg=result["stdout"])

    session_pid = (directory / "session_left").read_text(encoding="utf-8")
    run_pid = (directory / "run_left").read_text(encoding="utf-8")
    assert_eq((directory / "session_retry").read_text(encoding="utf-8"), session_pid)
    assert_eq(run_pid != session_pid, bool(workers))


for backend, (mode, workers) in product(
    ("asyncio", "trio"), (("local", ()), ("worker", ("--workers", "1")))
):
    test_concurrent_fixture_cycles.case(f"{backend}-{mode}", backend, workers)
