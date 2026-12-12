# Snektest consumer guide

Import `test`, `cases`, `fixture`, and `assert_raises` from `snektest` as needed.
Use bare `@test` on ordinary `def test_name() -> None` tests, or on `async def`
for asyncio tests. Async tests and async fixtures use the same event loop in
this run. Use plain Python `assert` for behavior checks.

Use `@cases` instead of `@test` for a typed, parameterized function. For example:

```python
@cases
def test_size(word: str, expected: int) -> None:
    assert len(word) == expected


test_size.case("short", "a", 1)
test_size.case("long", "abc", 3)
```

Register rows at module level after the declaration. You can use a loop to
register a table or grid. Use distinct stable IDs. Register data, not resources.

For shared setup, use `@fixture(scope="session")` on a zero-argument generator.
For per-test setup, use `@fixture` on another generator. Annotate generators as
`Generator[T]` or `AsyncGenerator[T]` from `collections.abc`. Acquire a dependency
by calling it inside the fixture body, and acquire fixtures the same way inside
tests; await async fixture calls. Yield once and put cleanup in `finally` around
the yield. A session fixture is reused; a function fixture is fresh per call.

For exceptions use `with assert_raises(ValueError) as caught:` around the
operation. Use `caught.exception` with native assertions for exact type and
exact message (`str(caught.exception)`).
