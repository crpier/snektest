Use stock Snektest. Import test, fixture, load_fixture, Param from snektest. Decorate zero-argument sync or async test_* functions with @test() (parentheses required). Use @fixture or @fixture(scope="session") on zero-argument generator fixtures; per-test fixtures may take explicit args. Call load_fixture(resource()) to get a sync fixture value or await load_fixture(resource()) for an async fixture. Do the same inside other fixtures. No name injection.

@test([Param(value=("hi", 2), name="short"), Param(value=("bye", 3), name="long")])
def test_length(row: tuple[str, int]) -> None:
    assert_eq(len(row[0]), row[1])

Each list is ONE argument; multiple lists mean Cartesian product. Dynamic lists are fine. Use list[Param[Role]] etc. or Param[Role](...) to preserve Literal unions. Use stable unique names without brackets or commas.
