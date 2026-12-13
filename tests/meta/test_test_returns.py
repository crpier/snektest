"""Exercise the test return contract through real local and worker CLI runs."""

lazy import json
lazy import os
lazy import subprocess
lazy import sys
lazy from pathlib import Path
lazy from textwrap import dedent
lazy from typing import Any, cast

lazy from snektest import assert_eq, assert_in, cases, temporary_directory
lazy from testutils.helpers import create_test_file


def _run(directory: Path, expected_exit: int, *args: str) -> dict[str, Any]:
    completed = subprocess.run(
        [sys.executable, "-m", "snektest", "--no-cache", "--json-output", *args],
        cwd=directory,
        env=os.environ | {"XDG_CACHE_HOME": str(directory / "xdg-cache")},
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    assert_eq(
        completed.returncode, expected_exit, msg=completed.stdout + completed.stderr
    )
    assert_eq(completed.stderr, "")
    return cast("dict[str, Any]", json.loads(completed.stdout))


@cases(mark="slow")
def test_terminal_returns_are_checked_at_execution(options: tuple[str, ...]) -> None:
    directory = temporary_directory()
    path = create_test_file(
        directory,
        dedent("""
            from functools import wraps
            from inspect import getcoroutinestate
            from types import CoroutineType

            from anyio.lowlevel import checkpoint
            from snektest import assert_eq, cases, test

            @test(xfail="a return is not an assertion")
            def test_sync_value():
                print("sync body ran")
                return False

            @cases
            async def test_async_value(value):
                await checkpoint()
                print("async body ran")
                return value

            test_async_value.case("false", False)
            test_async_value.case("none", None)

            @test
            def test_generator():
                print("generator advanced")
                yield None

            @cases
            async def test_async_generator(value):
                print("async generator advanced")
                yield value

            test_async_generator.case("value", None)

            def wrap_with_generator(function):
                @wraps(function)
                def wrapper():
                    print("wrapper ran")
                    return function()
                return wrapper

            @wrap_with_generator
            @test
            def test_wrapped_generator():
                print("wrapped generator advanced")
                yield None

            class HostileMeta(type):
                @property
                def __name__(cls):
                    raise RuntimeError("metaclass name hook called")

            class HostileAwaitable(metaclass=HostileMeta):
                @property
                def __class__(self):
                    print("class hook called")
                    return CoroutineType

                def __repr__(self):
                    raise RuntimeError("repr hook called")

                def __await__(self):
                    print("await hook called")
                    yield

            @test
            def test_spoof():
                return HostileAwaitable()

            async def inner():
                try:
                    await checkpoint()
                    print("inner resumed")
                finally:
                    print("inner finalized")

            pending = []

            @cases
            async def test_nested(started):
                nested = inner()
                pending.append(nested)
                if started:
                    nested.send(None)
                return nested

            test_nested.case("borrowed-unstarted", False)
            test_nested.case("borrowed-started", True)

            @test
            async def test_owner_keeps_both_coroutines():
                unstarted, started = pending
                assert_eq(getcoroutinestate(unstarted), "CORO_CREATED")
                assert_eq(getcoroutinestate(started), "CORO_SUSPENDED")
                await unstarted
                started.close()

            async def forwarded():
                await checkpoint()
                print("forwarded coroutine ran")

            @test
            def test_sync_forwarding():
                return forwarded()

            @test
            def test_sync_none():
                return None
        """),
    )
    # (name, terminal returned type or None for a valid test, exact body output)
    expected: tuple[tuple[str, str | None, str], ...] = (
        ("test_sync_value", "bool", "sync body ran"),
        ("test_async_value[false]", "bool", "async body ran"),
        ("test_async_value[none]", None, "async body ran"),
        ("test_generator", "generator", ""),
        ("test_async_generator[value]", "async_generator", ""),
        ("test_wrapped_generator", "generator", "wrapper ran"),
        ("test_spoof", "HostileAwaitable", ""),
        ("test_nested[borrowed-unstarted]", "coroutine", ""),
        ("test_nested[borrowed-started]", "coroutine", ""),
        (
            "test_owner_keeps_both_coroutines",
            None,
            "inner resumed\ninner finalized\ninner finalized",
        ),
        ("test_sync_forwarding", None, "forwarded coroutine ran"),
        ("test_sync_none", None, ""),
    )
    selectors = [f"{path.name}::{name}" for name, _, _ in expected]
    collected = _run(directory, 0, *options, "--collect-only", path.name)
    assert_eq(collected["kind"], "collection")
    assert_eq([entry["name"] for entry in collected["tests"]], selectors)

    report = _run(directory, 1, *options, *selectors)
    assert_eq([entry["name"] for entry in report["tests"]], selectors)
    for entry, (name, returned, output) in zip(report["tests"], expected, strict=True):
        assert_eq(entry["captured_output"].strip(), output, msg=name)
        assert_eq(entry["status"], "passed" if returned is None else "error", msg=name)
        if returned is not None:
            exception = entry["exception"]
            assert_eq(exception["type"], "TypeError", msg=name)
            message = exception["message"]
            assert_in(f"Tests must return None, got {returned}.", message)
            assert_in("Use assert instead of return", message)
            if returned in {"generator", "async_generator"}:
                assert_in("did not run the generator body", message)
            if returned == "coroutine":
                assert_in("did you forget an await?", message)


test_terminal_returns_are_checked_at_execution.case("asyncio", ())
test_terminal_returns_are_checked_at_execution.case("no-timeout", ("--no-timeout",))
test_terminal_returns_are_checked_at_execution.case("worker", ("--workers", "1"))
test_terminal_returns_are_checked_at_execution.case(
    "trio-worker", ("--backend", "trio", "--workers", "1")
)
