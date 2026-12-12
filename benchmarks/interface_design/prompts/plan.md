Use the Plan interface. Import using, each, rows, fixture, load, test from plan. Calling a generator fixture decorated @fixture or @fixture(scope="session") returns a source. Inside a fixture load a dependency via load(resource()) or await load(resource()) for async. In tests inject sources positionally:

@using(resource()).and_(rows(short=("hi", 2), long=("bye", 3))).test
def test_length(res: Resource, row: tuple[str, int]) -> None:
    assert_eq(len(row[0]), row[1])

@using(src).and_(src2).and_(src3).test takes any positive number of sources, one argument each, in order. Works on sync or async test_* functions, fixture sources resolve automatically. each(on=True, off=False) and rows(**named_dict) are named alternatives; tuples passed as ONE argument. Multiple sources give a Cartesian product. Use stable unique names without brackets or commas. Use @test (bare) only if no inputs.
