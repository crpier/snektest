"""Meta tests for sync fixtures and parameterization."""

from textwrap import dedent

from snektest import test
from snektest.assertions import assert_eq
from testutils.fixtures import tmp_dir_fixture
from testutils.helpers import create_test_file, run_test_subprocess


@test()
def test_sync_session_fixture() -> None:
    """Test sync session fixture works and is reused across tests."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import Generator

            from snektest import fixture, test, assert_eq

            @fixture(scope="session")
            def fixture_for_session() -> Generator[int]:
                print("session fixture started")
                yield 10
                print("session fixture ended")

            @test()
            async def test_with_session_fixture() -> None:
                session_fixture_result = fixture_for_session()
                assert_eq(session_fixture_result, 10)

            @test()
            def another_test_with_session_fixture() -> None:
                session_fixture_result = fixture_for_session()
                assert_eq(session_fixture_result, 10)
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 2)
    assert_eq(result["failed"], 0)


@test()
def test_sync_session_fixture_rejects_parameters() -> None:
    """Sync session fixtures must be zero-argument."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import Generator

            from snektest import fixture, test

            @fixture(scope="session")
            def fixture_for_session(value: int) -> Generator[int]:
                yield value

            @test()
            def test_with_session_fixture() -> None:
                _ = fixture_for_session(10)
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
def test_sync_function_fixture() -> None:
    """Test sync function fixture works."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import Generator
            from snektest import fixture, test, assert_eq

            @fixture
            def simple_fixture() -> Generator[str]:
                print("simple sync fixture started")
                yield "some fixture"
                print("simple sync fixture ended")

            @test()
            def test_with_simple_fixture() -> None:
                fixture = simple_fixture()
                assert_eq(fixture, "some fixture")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 1)
    assert_eq(result["failed"], 0)


@test()
def test_parameterized_sync_test() -> None:
    """Test parameterized sync tests work."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from snektest import assert_eq, cases

            @cases
            def test_strip(value: str) -> None:
                assert_eq(value.strip(), "bab")

            test_strip.case("spaces both sides", " bab ")
            test_strip.case("space left side", " bab")
            test_strip.case("space right side", "bab ")
            test_strip.case("no spaces", "bab")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 4)
    assert_eq(result["failed"], 0)


@test()
def test_multi_param_sync_test() -> None:
    """Register a product of positional and keyword-only arguments explicitly."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from snektest import assert_eq, assert_in, cases

            @cases
            def test_two_args(value: str, /, *, name: int) -> None:
                assert_eq(value.strip(), "bab")
                assert_in(name, [5, 10])

            for spacing, value in (("padded", " bab "), ("plain", "bab")):
                for attempt, number in (("attempt-1", 5), ("attempt-2", 10)):
                    test_two_args.case(f"{spacing}-{attempt}", value, name=number)
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 4)
    assert_eq(result["failed"], 0)


@test()
def test_sync_fixture_with_params() -> None:
    """Test sync fixture that accepts parameters."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import Generator
            from snektest import assert_eq, cases, fixture

            @fixture
            def fixture_with_param(value: str) -> Generator[str]:
                yield value

            @cases
            def test_with_param_fixture(value: str) -> None:
                result = fixture_with_param(value)
                assert_eq(result, value)

            test_with_param_fixture.case("param1", "value1")
            test_with_param_fixture.case("param2", "value2")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 2)
    assert_eq(result["failed"], 0)


@test()
def test_sync_fixture_teardown() -> None:
    """Test sync fixture teardown is executed."""
    tmp_dir = tmp_dir_fixture()

    test_file = create_test_file(
        tmp_dir,
        dedent("""
            from collections.abc import Generator
            from snektest import assert_eq, cases, fixture

            @fixture
            def fixture_with_teardown_and_param(param: str) -> Generator[str]:
                print(f"setup: {param}")
                yield param
                print(f"teardown: {param}")

            @cases
            def test_with_param_and_teardown_fixture(param1: str) -> None:
                fixture_result = fixture_with_teardown_and_param(param1)
                assert_eq(fixture_result, "the number")

            test_with_param_and_teardown_fixture.case("single-param", "the number")
        """),
    )

    result = run_test_subprocess(test_file)
    assert_eq(result["passed"], 1)
    assert_eq(result["failed"], 0)
