"""Collection must not borrow fixtures from a live caller."""

lazy from collections.abc import AsyncGenerator, Generator
lazy from pathlib import Path
lazy from textwrap import dedent

lazy from snektest import (
    CollectionError,
    FixtureError,
    assert_eq,
    assert_in,
    assert_is,
    assert_isinstance,
    assert_raises,
    fixture,
    temporary_directory,
    test,
)
lazy from snektest.annotations import validate_PyFilePath
lazy from snektest.cli import run_tests_programmatic
lazy from snektest.collection import collect_tests_from_file
lazy from snektest.models import FilterItem
lazy from testutils.helpers import create_test_file

_EAGER_CASE = dedent("""
    from collections.abc import Generator

    from snektest import assert_eq, cases, fixture

    @fixture
    def inner_value() -> Generator[int]:
        yield 7

    @cases
    def test_value(value: int) -> None:
        assert_eq(value, 7)

    test_value.case("eager", inner_value())
""")

_DEFERRED_FIXTURE = dedent("""
    from collections.abc import Generator

    from snektest import assert_eq, fixture, test

    @fixture
    def inner_value() -> Generator[int]:
        yield 7

    @test
    def test_value() -> None:
        assert_eq(inner_value(), 7)
""")


@fixture(scope="session")
def _outer_resource() -> Generator[object]:
    yield object()


def _assert_inactive_fixture(error: FixtureError, fixture_name: str) -> None:
    assert_in(f"Fixture {fixture_name} requires an active Snektest test", str(error))
    assert_in("pass the fixture function instead of calling it", str(error))


async def _check_nested_run(path: Path, fixture_name: str) -> None:
    outer = _outer_resource()
    with assert_raises(CollectionError) as caught:
        _ = await run_tests_programmatic([FilterItem(str(path))])

    cause = assert_isinstance(caught.exception.__cause__, FixtureError)
    _assert_inactive_fixture(cause, fixture_name)
    assert_is(_outer_resource(), outer)

    fixed = create_test_file(path.parent, _DEFERRED_FIXTURE, name="test_deferred")
    completed = await run_tests_programmatic([FilterItem(str(fixed))])
    assert_eq(completed.passed, 1)
    assert_eq(completed.exit_code, 0)
    assert_is(_outer_resource(), outer)


@test(mark="medium")
async def test_nested_run_rejects_eager_fixture_call_during_case_registration() -> None:
    path = create_test_file(temporary_directory(), _EAGER_CASE, name="test_nested")

    await _check_nested_run(path, "inner_value")


@fixture
async def _run_from_fixture_setup(root: Path) -> AsyncGenerator[None]:
    package = root / "consumer"
    package.mkdir()
    _ = (package / "__init__.py").write_text("", encoding="utf-8")
    _ = (package / "support.py").write_text(
        dedent("""
            from snektest import temporary_directory

            ROOT = temporary_directory()
        """),
        encoding="utf-8",
    )
    path = create_test_file(
        package,
        dedent("""
            from snektest import assert_eq, test

            lazy from .support import ROOT

            @test
            def test_value() -> None:
                assert_eq(ROOT.is_dir(), True)
        """),
        name="test_nested",
    )

    await _check_nested_run(path, "temporary_directory")
    yield


@test(mark="medium")
async def test_nested_run_from_async_fixture_rejects_temporary_directory_in_sibling() -> (
    None
):
    await _run_from_fixture_setup(temporary_directory())


@test(mark="medium")
def test_direct_collection_restores_fixture_access_on_failure_and_success() -> None:
    outer = _outer_resource()
    path = validate_PyFilePath(
        create_test_file(temporary_directory(), _EAGER_CASE, name="test_direct")
    )
    selected = FilterItem(str(path))

    with assert_raises(FixtureError) as caught:
        _ = collect_tests_from_file(path, selected)

    _assert_inactive_fixture(caught.exception, "inner_value")
    assert_is(_outer_resource(), outer)

    _ = path.write_text(_DEFERRED_FIXTURE, encoding="utf-8")
    collected = collect_tests_from_file(path, selected)
    assert_eq([case.name.func_name for case in collected.cases], ["test_value"])
    assert_is(_outer_resource(), outer)
