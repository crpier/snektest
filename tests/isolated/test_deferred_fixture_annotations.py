"""Cached fixtures need only the call shape, not runtime annotation values."""

lazy from typing import TYPE_CHECKING, assert_type

lazy from snektest import assert_eq, fixture, test

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator


@fixture(scope="session")
async def session_word() -> AsyncGenerator[str]:
    yield "session word"


@test(mark="fast")
async def test_session_fixture_with_deferred_annotation() -> None:
    word = await session_word()
    _ = assert_type(word, str)
    assert_eq(word, "session word")


@fixture(scope="run")
def run_number() -> Generator[int]:
    yield 42


@test(mark="fast")
def test_run_fixture_with_deferred_annotation() -> None:
    number = run_number()
    _ = assert_type(number, int)
    assert_eq(number, 42)
