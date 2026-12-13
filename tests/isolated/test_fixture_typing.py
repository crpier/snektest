"""Direct fixture calls preserve the declared arguments and resource types."""

lazy from collections.abc import AsyncGenerator, Generator
lazy from types import CoroutineType
lazy from typing import assert_type

lazy from snektest import assert_eq, fixture, test


@fixture
def provide_number(value: int, /, *, offset: int) -> Generator[int]:
    yield value + offset


@fixture
async def provide_word() -> AsyncGenerator[str]:
    yield "word"


@fixture(scope="session")
def provide_session_number() -> Generator[int]:
    yield 2


@fixture(scope="session")
async def provide_async_session_word() -> AsyncGenerator[str]:
    yield "session word"


@test(mark="fast")
async def test_fixture_call_types() -> None:
    number = provide_number(1, offset=2)
    word = provide_word()
    session_number = provide_session_number()
    session_word = provide_async_session_word()

    _ = assert_type(number, int)
    _ = assert_type(word, CoroutineType[None, None, str])
    _ = assert_type(session_number, int)
    _ = assert_type(session_word, CoroutineType[None, None, str])

    assert_eq(number, 3)
    assert_eq(assert_type(await word, str), "word")
    assert_eq(session_number, 2)
    assert_eq(assert_type(await session_word, str), "session word")
