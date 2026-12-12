# pytest consumer guide

Import `pytest` and use `pytest.fixture`, `pytest.mark.parametrize`, and
`pytest.raises` as needed. Ordinary `def test_name() -> None` tests need no
decorator. Use `async def` for asyncio tests; pytest-asyncio auto mode is already
configured, with session loops for async tests and fixtures. Use plain Python
`assert` for behavior checks.

Use `@pytest.mark.parametrize` on a typed, parameterized function. For example:

```python
@pytest.mark.parametrize(
    "word,expected",
    [pytest.param("a", 1, id="short"), pytest.param("abc", 3, id="long")],
)
def test_size(word: str, expected: int) -> None:
    assert len(word) == expected
```

Build the rows before or inside the decorator. You can use a loop to build a
table or grid. Use distinct stable IDs. Register data, not resources.

For shared setup, use `@pytest.fixture(scope="session")` on a generator. For
per-test setup, use `@pytest.fixture` on another generator. Annotate generators
as `Generator[T]` or `AsyncGenerator[T]` from `collections.abc`. Request a fixture
by adding a typed argument with its name to a dependent fixture or test; pytest
injects the yielded value, including from async fixtures. Yield once and put
cleanup in `finally` around the yield. A session fixture is reused; a function
fixture is fresh per test.

For exceptions use `with pytest.raises(ValueError) as caught:` around the
operation. Use `caught.value` with native assertions for exact type and exact
message (`str(caught.value)`).
