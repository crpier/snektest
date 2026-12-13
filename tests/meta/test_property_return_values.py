"""Successful async examples give Hypothesis the original return value."""

lazy import json
lazy import subprocess
lazy import sys
lazy from textwrap import dedent
lazy from typing import Any, Literal, cast

lazy from snektest import assert_eq, assert_in, cases, temporary_directory


@cases(mark="slow")
def test_property_return_value_health_check(
    backend: Literal["asyncio", "trio"],
) -> None:
    directory = temporary_directory()
    path = directory / "test_returns.py"
    _ = path.write_text(
        dedent("""
        from anyio.lowlevel import checkpoint
        from hypothesis import HealthCheck, Phase, settings, strategies as st
        from snektest import assert_eq, test_hypothesis

        generate = settings(max_examples=1, phases=[Phase.generate], database=None)

        @generate
        @test_hypothesis(st.just(False))
        def test_sync_false(value: bool) -> bool:
            return value

        @generate
        @test_hypothesis(value=st.just(False))
        async def test_async_false(*, value: bool) -> bool:
            await checkpoint()
            return value

        @generate
        @test_hypothesis(st.just(0))
        async def test_async_zero(value: int) -> int:
            await checkpoint()
            return value

        @generate
        @test_hypothesis(st.just("ada"))
        async def test_async_none(value: str) -> None:
            await checkpoint()
            assert_eq(value.upper(), "ADA")

        # The locked Hypothesis still honors this deprecated suppression.
        @settings(generate, suppress_health_check=[HealthCheck.return_value])
        @test_hypothesis(st.just(False))
        async def test_async_suppressed(value: bool) -> bool:
            await checkpoint()
            print("suppressed example ran")
            return value
        """),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-X",
            f"lazy_imports={sys.get_lazy_imports()}",
            "-m",
            "snektest",
            "--backend",
            backend,
            "--json-output",
            path.name,
        ],
        cwd=directory,
        capture_output=True,
        encoding="utf-8",
        check=False,
        timeout=30,
    )
    assert_eq(completed.returncode, 1, msg=completed.stdout + completed.stderr)
    results = cast("dict[str, Any]", json.loads(completed.stdout))["tests"]
    expected = (
        ("test_sync_false", "error"),
        ("test_async_false", "error"),
        ("test_async_zero", "error"),
        ("test_async_none", "passed"),
        ("test_async_suppressed", "passed"),
    )
    assert_eq(
        [(result["name"], result["status"]) for result in results],
        [(f"{path.name}::{name}", status) for name, status in expected],
        msg=completed.stdout,
    )
    for result, value in zip(results[:3], (False, False, 0), strict=True):
        assert_eq(result["exception"]["type"], "FailedHealthCheck")
        assert_in(f"returned {value!r} instead.", result["exception"]["message"])
    assert_eq(results[-1]["captured_output"], "suppressed example ran\n")


test_property_return_value_health_check.case("asyncio", "asyncio")
test_property_return_value_health_check.case("trio", "trio")
