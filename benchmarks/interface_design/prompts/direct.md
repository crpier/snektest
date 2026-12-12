Use the Direct interface. Import test, cases, fixture from direct. Decorate ordinary zero-argument sync or async test_* functions with @test (bare). Use @fixture or @fixture(scope="session") on zero-argument generator fixtures; per-test fixtures may take explicit args. Call resource() directly to load its yielded value, await resource() for async fixtures. Do the same inside another fixture. No name injection or load_fixture.

@cases
def test_length(item: str, count: int) -> None:
    assert_eq(len(item), count)

test_length.case("short", "hi", 2)
test_length.case("long", "bye", 3)

Register at module level after defining the function using .case(name, *args, **kwargs), one call per row, parameters match the test signature. Loops are fine for products. Use stable unique names without brackets or commas.
