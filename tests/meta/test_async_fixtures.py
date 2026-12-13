"""Meta tests for async fixtures and parameterization."""

from textwrap import dedent

from snektest import test
from snektest.assertions import assert_eq
from testutils.fixtures import tmp_dir_fixture
from testutils.helpers import create_test_file, run_test_subprocess


@test()
def test_async_session_fixture() -> None:
    """Test async session fixture works and is reused across tests."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import AsyncGenerator

            from snektest import fixture, test, assert_eq

            @fixture(scope="session")
            async def fixture_for_session() -> AsyncGenerator[int]:
                print("session fixture started")
                yield 10
                print("session fixture ended")

            @test()
            async def test_with_session_fixture() -> None:
                session_fixture_result = await fixture_for_session()
                assert_eq(session_fixture_result, 10)

            @test()
            async def another_test_with_session_fixture() -> None:
                session_fixture_result = await fixture_for_session()
                assert_eq(session_fixture_result, 10)
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 2)
    assert_eq(result["failed"], 0)


@test()
def test_async_session_fixture_rejects_parameters() -> None:
    """Async session fixtures must be zero-argument."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import AsyncGenerator

            from snektest import fixture, test

            @fixture(scope="session")
            async def fixture_for_session(value: int) -> AsyncGenerator[int]:
                yield value

            @test()
            async def test_with_session_fixture() -> None:
                _ = await fixture_for_session(10)
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 0)
    assert_eq(result["errors"], 1)
    assert_eq(
        "Session fixture fixture_for_session cannot accept parameters"
        in result["tests"][0]["exception"]["message"],
        True,
    )


@test()
def test_async_session_fixture_reused_by_three_tests() -> None:
    """Async session fixture setup is cached without reusing coroutine objects."""
    tmp_dir = tmp_dir_fixture()
    events_file = tmp_dir / "events.txt"

    test_file = create_test_file(
        tmp_dir,
        dedent(f"""
            from collections.abc import AsyncGenerator
            from pathlib import Path

            from snektest import assert_eq, fixture, test

            EVENTS_FILE = Path({str(events_file)!r})

            def record(event: str) -> None:
                existing = EVENTS_FILE.read_text() if EVENTS_FILE.exists() else ""
                EVENTS_FILE.write_text(existing + event + "\\n")

            @fixture(scope="session")
            async def fixture_for_session() -> AsyncGenerator[int]:
                record("setup")
                yield 10
                record("teardown")

            @test()
            async def first() -> None:
                session_fixture_result = await fixture_for_session()
                assert_eq(session_fixture_result, 10)

            @test()
            async def second() -> None:
                session_fixture_result = await fixture_for_session()
                assert_eq(session_fixture_result, 10)

            @test()
            async def third() -> None:
                session_fixture_result = await fixture_for_session()
                assert_eq(session_fixture_result, 10)
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 3)
    assert_eq(result["failed"], 0)
    assert_eq(result["errors"], 0)
    assert_eq(result["session_teardown_failed"], 0)
    assert_eq(result["stderr"], "")
    assert_eq(events_file.read_text().splitlines(), ["setup", "teardown"])


@test()
def test_async_function_fixture() -> None:
    """Test async function fixture works."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import AsyncGenerator
            from snektest import fixture, test, assert_eq

            @fixture
            async def simple_fixture() -> AsyncGenerator[str]:
                print("simple async fixture started")
                yield "some fixture"
                print("simple async fixture ended")

            @test()
            async def test_with_simple_fixture() -> None:
                fixture = await simple_fixture()
                assert_eq(fixture, "some fixture")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 1)
    assert_eq(result["failed"], 0)


@test()
def test_parameterized_async_test() -> None:
    """Test parameterized async tests work."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from snektest import assert_eq, cases

            @cases
            async def test_1_params(param1: str) -> None:
                assert_eq(param1.strip(), "bab")

            test_1_params.case("spaces both sides", " bab ")
            test_1_params.case("space left side", " bab")
            test_1_params.case("space right side", "bab ")
            test_1_params.case("no spaces", "bab")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 4)
    assert_eq(result["failed"], 0)


@test()
def test_multi_param_async_test() -> None:
    """Test async cases registered from a Cartesian product."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from itertools import product

            from snektest import assert_eq, assert_in, cases

            @cases
            async def test_2_params(param1: str, param2: int) -> None:
                assert_eq(param1.strip(), "bab")
                assert_in(param2, [5, 10])

            for (spaces, text), (attempt, count) in product(
                (("spaces both sides", " bab "), ("no spaces", "bab")),
                (("attempt 1", 5), ("attempt 2", 10)),
            ):
                test_2_params.case(f"{spaces}-{attempt}", text, count)
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 4)
    assert_eq(result["failed"], 0)


@test()
def test_async_fixture_with_params() -> None:
    """Test async fixture that accepts parameters."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import AsyncGenerator
            from snektest import assert_eq, cases, fixture

            @fixture
            async def fixture_with_param(param1: str) -> AsyncGenerator[str]:
                yield param1

            @cases
            async def test_with_param_fixture(param1: str) -> None:
                result = await fixture_with_param(param1)
                assert_eq(result, param1)

            test_with_param_fixture.case("param1", "value1")
            test_with_param_fixture.case("param2", "value2")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 2)
    assert_eq(result["failed"], 0)


@test()
def test_async_fixture_teardown() -> None:
    """Test async fixture teardown is executed."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import AsyncGenerator
            from snektest import assert_eq, cases, fixture

            @fixture
            async def fixture_with_teardown_and_param(param: str) -> AsyncGenerator[str]:
                print(f"setup: {param}")
                yield param
                print(f"teardown: {param}")

            @cases
            async def test_with_param_and_teardown_fixture(param1: str) -> None:
                fixture_result = await fixture_with_teardown_and_param(param1)
                assert_eq(fixture_result, "the number")

            test_with_param_and_teardown_fixture.case("single-param", "the number")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 1)
    assert_eq(result["failed"], 0)
    assert_eq(result["tests"][0]["captured_output"], "setup: the number\n")
    assert_eq(result["tests"][0]["fixture_teardown_output"], "teardown: the number\n")
