Use the Context interface. Import test, cases, fixture, Case, Session from context. Decorate sync or async test_* functions with @test (bare); required first argument ctx: Case. Use bare @fixture on generators with first argument ctx: Session for session scope or ctx: Case for per-test. Only per-test fixtures may take further arguments. Call resource(ctx) to load its yielded value, await resource(ctx) for async fixtures. Do the same inside another fixture. No name injection or load_fixture.

@cases
def test_length(ctx: Case, item: str, count: int) -> None:
    assert_eq(len(item), count)

test_length.case("short", "hi", 2)
test_length.case("long", "bye", 3)

Register at module level after defining the function using .case(name, *args, **kwargs), one call per row. Do NOT pass ctx to .case. Loops are fine for products. Use stable unique names without brackets or commas.
