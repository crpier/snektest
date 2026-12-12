# Snektest consumer guide (classic API)

Import `test`, `Param`, `fixture`, `load_fixture`, and assertion helpers from
`snektest` as needed. Use `@test()` on ordinary `def test_name() -> None` tests,
or on `async def` for asyncio tests. Async tests and async fixtures use the same
event loop in this run. Use helpers such as `assert_eq(actual, expected)`,
`assert_true(condition)`, or `assert_in(member, container)` for behavior checks.
Plain Python `assert` is not a classified test failure on this API.

Pass a list of named `Param` values to `@test(...)` for one typed parameter.
Use a tuple value to group related fields into one case. For example:

```python
lazy from snektest import Param, assert_eq, test


@test([Param(value=("a", 1), name="short"), Param(value=("abc", 3), name="long")])
def test_size(row: tuple[str, int]) -> None:
    word, expected = row
    assert_eq(len(word), expected)
```

Build the rows before or inside the decorator. You can use a loop to build a
table or grid. Use distinct stable IDs. Register data, not resources.

For shared setup, use `@fixture(scope="session")` on a zero-argument generator.
For per-test setup, use `@fixture` on another generator. Annotate generators as
`Generator[T]` or `AsyncGenerator[T]` from `collections.abc`. Calling a decorated
fixture returns a handle. Use `load_fixture(my_fixture())` inside tests and
fixtures to acquire its value; use `await load_fixture(my_fixture())` if the
fixture is async. Yield once and put cleanup in `finally` around the yield.
A session fixture is reused; a function fixture is fresh per load.

For exceptions use `with assert_raises(ValueError) as caught:` around the
operation. Use `assert_eq(type(caught.exception), ValueError)` for the exact type
and `assert_eq(str(caught.exception), "expected message")` for exact text.
