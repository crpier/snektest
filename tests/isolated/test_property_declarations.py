"""Exercise the identity used by the real Hypothesis example database."""

lazy from hypothesis import Phase, settings
lazy from hypothesis import strategies as st
lazy from hypothesis.database import InMemoryExampleDatabase

lazy from snektest import (
    AssertionFailure,
    assert_eq,
    assert_isinstance,
    assert_raises,
    assert_true,
    test,
    test_hypothesis,
)


@test(mark="medium")
def test_distinct_property_bodies_do_not_share_a_database_key() -> None:
    database = assert_isinstance(InMemoryExampleDatabase(), InMemoryExampleDatabase)
    configure = settings(
        max_examples=4,
        phases=[Phase.reuse, Phase.generate],
        database=database,
        deadline=None,
    )

    @configure
    @test_hypothesis(st.just(0))
    def first(value: int) -> None:
        assert_eq(value, 1)

    @test_hypothesis(st.just(0))
    @configure
    def second(value: int) -> None:
        assert_eq(value + 3, 5)

    with assert_raises(AssertionFailure):
        first()
    first_keys = set(database.data)
    assert_true(bool(first_keys))

    with assert_raises(AssertionFailure):
        second()
    both_keys = set(database.data)
    assert_true(first_keys < both_keys)

    # The first property must still resolve to its previous key on another run.
    with assert_raises(AssertionFailure):
        first()
    assert_eq(set(database.data), both_keys)
