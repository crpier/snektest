Use Hybrid. Import EVERYTHING below from hybrid. For plain sync or async test_* functions use bare @test. Use @fixture or @fixture(scope="session") on generator fixtures; call resource() for sync values or await resource() for async, inside tests or other fixtures. Function fixtures may take explicit args, session fixtures take none. No injection or load_fixture.

Correlated rows (use for address examples):

@cases
def test_length(item: str, count: int) -> None:
    assert_eq(len(item), count)

test_length.case("short", "hi", 2)
test_length.case("long", "bye", 3)

Register at module level, .case(name, *args, **kwargs) matches the test signature.

Independent combinations (use for authorization):

@using(each(small=1, large=5)).and_(each(on=True, off=False)).test
def test_options(size: int, enabled: bool) -> None:
    ...

Each each(**named_choices) supplies one argument, axes form a Cartesian product. Chain more .and_(...) for more axes. Stable unique names without brackets or commas. Never pass fixture calls to using or and_; call fixtures inside the test body instead.
