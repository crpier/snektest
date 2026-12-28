"""Set equality explanations through public assertions and real CLI reports."""

lazy from collections.abc import Iterator
lazy from textwrap import dedent
lazy from typing import override

lazy from snektest import (
    AssertionFailure,
    assert_eq,
    assert_in,
    assert_lt,
    assert_ne,
    assert_not_in,
    assert_raises,
    assert_true,
    test,
)
lazy from testutils.fixtures import tmp_dir_fixture
lazy from testutils.helpers import create_test_file, run_test_subprocess


def _mismatch(actual: object, expected: object) -> str:
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)
    return str(caught.exception)


@test(mark="fast")
def test_exact_mixed_sets_report_sorted_missing_and_extra_members() -> None:
    actual = {1, "zebra", "apple", b"extra", None}
    expected = frozenset({True, "yak", "aardvark", 2.5})
    message = _mismatch(actual, expected)

    assert_in("Missing items (expected only): ['aardvark', 'yak', 2.5]", message)
    assert_in("Extra items (actual only): ['apple', 'zebra', None, b'extra']", message)
    assert_eq({1}, frozenset({1.0}))


@test(mark="fast")
def test_set_details_preserve_shared_and_distinct_nan_membership() -> None:
    shared = float("nan")
    assert_eq({shared, 1}, frozenset({shared, True}))

    message = _mismatch({shared, "actual"}, frozenset({shared, "expected"}))
    assert_in("Missing items (expected only): ['expected']", message)
    assert_in("Extra items (actual only): ['actual']", message)

    message = _mismatch({shared}, frozenset({float("nan")}))
    assert_in("Missing items (expected only): [nan]", message)
    assert_in("Extra items (actual only): [nan]", message)


@test(mark="slow")
def test_native_grant_bundle_details_keep_paths_in_local_and_worker_json() -> None:
    path = create_test_file(
        tmp_dir_fixture(),
        dedent("""
        lazy from snektest import test

        @test
        def support_grants():
            actual = {"any_grant_group": {frozenset({1}), frozenset({"refund:approve", "customer:read"})}}
            expected = {"any_grant_group": frozenset({frozenset({True}), frozenset({"refund:review", "customer:read"})})}
            assert actual == expected
        """),
        name="test_grant_bundles",
    )
    messages: list[str] = []
    for workers in ((), ("-n", "1")):
        report = run_test_subprocess(path, "--no-cache", *workers, timeout=20)
        assert_eq(report["returncode"], 1, msg=report["stdout"])
        assert_eq(report["failed"], 1)
        messages.append(report["tests"][0]["exception"]["message"])

    assert_eq(messages[0], messages[1])
    assert_in(
        "Missing items (expected only) at $['any_grant_group']: [frozenset({'customer:read', 'refund:review'})]",
        messages[0],
    )
    assert_in(
        "Extra items (actual only) at $['any_grant_group']: [frozenset({'customer:read', 'refund:approve'})]",
        messages[0],
    )


@test(mark="fast")
def test_set_diagnostics_do_not_repeat_hooks_of_colliding_members_or_their_types() -> (
    None
):
    events: list[str] = []

    class HookedType(type):
        @override
        def __eq__(cls, other: object) -> bool:
            events.append("type equality")
            return super().__eq__(other)

        @override
        def __getattribute__(cls, name: str) -> object:
            events.append("type attribute")
            return super().__getattribute__(name)

        @override
        def __hash__(cls) -> int:
            events.append("type hash")
            return super().__hash__()

    class Collision(metaclass=HookedType):
        @override
        def __hash__(self) -> int:
            events.append("hash")
            return 0

        @override
        def __eq__(self, other: object) -> bool:
            events.append("eq")
            return False

        @override
        def __repr__(self) -> str:
            events.append("repr")
            msg = "must not represent custom set members"
            raise RuntimeError(msg)

    collision = Collision()
    for actual, expected in (
        ({0}, frozenset({collision})),
        ({frozenset({collision})}, frozenset({frozenset({0})})),
    ):
        events.clear()
        original = actual != expected
        assert_eq(original, True)
        assert_in("eq", events)
        original_events = events.copy()
        events.clear()

        message = _mismatch(actual, expected)
        assert_eq(events, original_events)
        assert_not_in("Missing items", message)
        assert_not_in("Extra items", message)


@test(mark="fast")
def test_frozenset_subclass_member_is_opaque() -> None:
    events: list[str] = []

    class Bundle(frozenset[object]):
        @override
        def __iter__(self) -> Iterator[object]:
            events.append("iter")
            return super().__iter__()

    message = _mismatch({Bundle({"actual"})}, {frozenset({"expected"})})
    assert_eq(events, [])
    assert_not_in("Missing items", message)
    assert_not_in("Extra items", message)


@test(mark="fast")
def test_oversized_and_deep_sets_do_not_make_partial_membership_claims() -> None:
    for opaque in (
        set(range(51)),
        {frozenset(range(51))},
        {frozenset(range(start, start + 34)) for start in range(3)},
        {frozenset({frozenset({1})})},
        {"x" * 257},
        {b"x" * 257},
        {1 << 2048},
    ):
        message = _mismatch({"field": [opaque]}, {"field": [{"safe"}]})
        assert_true(
            "Comparison truncated at $['field'][0]" in message
            or "Details unavailable at $['field'][0]" in message,
            msg=message,
        )
        assert_not_in("Missing items", message)
        assert_not_in("Extra items", message)
        assert_lt(len(message), 2000)


@test(mark="fast")
def test_set_preview_caps_counts_and_distinguishes_long_middle_changes() -> None:
    message = _mismatch(set(), frozenset(range(50)))
    assert_in("Missing items (expected only): [0, 1, 10, 11, 12, 13, ...", message)
    assert_in("preview truncated; 44 more", message)
    assert_not_in("Extra items", message)

    start, end = "s" * 127, "e" * 128
    message = _mismatch({start + "A" + end}, {start + "B" + end})
    previews = [
        line.split(": ", 1)[1] for line in message.splitlines() if " items (" in line
    ]
    assert_eq(len(previews), 2)
    assert_ne(previews[0], previews[1])
    for preview in previews:
        assert_in("preview truncated", preview)
        assert_lt(len(preview), 170)


@test(mark="fast")
def test_clipped_bundles_show_changed_members_before_shared_prefix() -> None:
    common = frozenset("abcdef")
    message = _mismatch({common | {"y"}}, {common | {"z"}})
    missing, extra = [line for line in message.splitlines() if " items (" in line]
    assert_in("'z'", missing)
    assert_in("'y'", extra)
    assert_in("preview truncated; 1 more", missing)


@test(mark="fast")
def test_clipped_bundles_distinguish_omitted_members_without_an_opposite_bundle() -> (
    None
):
    common = frozenset("abcdef")
    first = _mismatch(set(), {common | {"y"}})
    second = _mismatch(set(), {common | {"z"}})
    assert_ne(first, second)
