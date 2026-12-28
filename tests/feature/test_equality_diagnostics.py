"""Public equality diagnostics for SQL strings and structured reports."""

lazy from dataclasses import dataclass
lazy from typing import override

lazy from snektest import (
    AssertionFailure,
    assert_eq,
    assert_in,
    assert_is,
    assert_lt,
    assert_ne,
    assert_not_in,
    assert_raises,
    cases,
    test,
)


@test(mark="fast")
def test_long_sql_mismatch_identifies_character_and_local_context() -> None:
    actual = "SELECT " + "column, " * 49 + "id FROM users"
    expected = "SELECT " + "column, " * 49 + "key FROM users"
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)

    message = str(caught.exception)
    assert_in("First difference at character 399 (0-based)", message)
    assert_in("id FROM users", message)
    assert_in("key FROM users", message)
    assert_lt(len(message), 2000)


@test(mark="fast")
def test_binary_eof_mismatch_identifies_which_side_ended() -> None:
    prefix = b"binary" * 50
    with assert_raises(AssertionFailure) as caught:
        assert_eq({"stdout": prefix}, {"stdout": prefix + b"\x00"})

    message = str(caught.exception)
    assert_in("At $['stdout']:", message)
    assert_in("First difference at byte offset 300 (0-based): <end> != 0x00", message)
    assert_in("\\x00", message)


@test(mark="fast")
def test_binary_scan_stops_before_claiming_an_unexamined_offset() -> None:
    prefix = b"x" * 100_001
    with assert_raises(AssertionFailure) as caught:
        assert_eq(prefix + b"a", prefix + b"b")

    message = str(caught.exception)
    assert_in("Comparison truncated after 100000 bytes", message)
    assert_not_in("First difference", message)
    assert_lt(len(message), 2000)


@test(mark="fast")
def test_multiline_sql_has_expected_to_actual_unified_diff() -> None:
    with assert_raises(AssertionFailure) as caught:
        assert_eq(
            "SELECT id\nFROM users\nWHERE active = 0",
            "SELECT id\nFROM users\nWHERE active = 1",
        )

    assert_in(
        "--- expected\n+++ actual\n@@ -1,3 +1,3 @@\n SELECT id\n FROM users\n-WHERE active = 1\n+WHERE active = 0",
        str(caught.exception),
    )


@test(mark="fast")
def test_dictionary_reports_missing_extra_and_differing_keys() -> None:
    with assert_raises(AssertionFailure) as caught:
        assert_eq({"name": "alice", "extra": 7}, {"name": "bob", "missing": 8})

    message = str(caught.exception)
    assert_in("Missing keys (expected only): ['missing']", message)
    assert_in("Extra keys (actual only): ['extra']", message)
    assert_in("Differing keys: ['name']", message)
    assert_in("At $['name']: 'alice' != 'bob'", message)


@test(mark="fast")
def test_nested_typing_report_identifies_first_differing_sequence_index() -> None:
    with assert_raises(AssertionFailure) as caught:
        assert_eq(
            {"types": [{"name": "int"}, {"name": "str"}]},
            {"types": [{"name": "int"}, {"name": "bytes"}]},
        )

    message = str(caught.exception)
    assert_in("First differing index at $['types']: 1", message)
    assert_in("At $['types'][1]['name']: 'str' != 'bytes'", message)


@test(mark="fast")
def test_hostile_representation_cannot_replace_the_equality_failure() -> None:
    calls: list[str] = []

    class Hostile:
        @override
        def __ne__(self, other: object) -> bool:
            _ = other
            calls.append("ne")
            return True

        @override
        def __repr__(self) -> str:
            calls.append("repr")
            msg = "broken representation"
            raise RuntimeError(msg)

    with assert_raises(AssertionFailure) as caught:
        assert_eq(Hostile(), Hostile())

    message = str(caught.exception)
    assert_in("<Hostile>", message)
    assert_in("Compare the relevant fields directly", message)
    assert_eq(calls, ["ne"])


@test(mark="fast")
def test_diagnostics_do_not_repeat_or_guess_custom_nested_equality() -> None:
    calls: list[object] = []

    class EqualToAnything:
        __hash__ = None

        @override
        def __eq__(self, other: object) -> bool:
            calls.append(other)
            return True

    for expected in ([0, 2], [0]):
        with assert_raises(AssertionFailure) as caught:
            assert_eq([EqualToAnything(), 1], expected)

        message = str(caught.exception)
        assert_in(
            "Details unavailable at $[0]: custom values are not inspected.", message
        )
        assert_not_in("First differing index", message)
        assert_not_in("length mismatch", message)
    # Python can already decide inequality on length alone in the second case.
    assert_eq(calls, [0])


@test(mark="fast")
def test_cyclic_values_have_a_bounded_preview() -> None:
    actual: list[object] = [0]
    expected: list[object] = [1]
    actual.append(actual)
    expected.append(expected)
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)

    message = str(caught.exception)
    assert_in("<cycle>", message)
    assert_in("First differing index at $: 0", message)
    assert_lt(len(message), 8001)


@test(mark="fast")
def test_large_values_bound_output_and_explain_scan_limits() -> None:
    actual = list(range(10_000))
    expected = [*actual, -1]
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)

    message = str(caught.exception)
    assert_in("Comparison truncated", message)
    assert_lt(len(message), 8001)


@test(mark="fast")
def test_unknown_dictionary_keys_do_not_run_more_user_code() -> None:
    calls: list[str] = []

    class Key:
        @override
        def __hash__(self) -> int:
            return 0

        @override
        def __eq__(self, other: object) -> bool:
            _ = other
            calls.append("eq")
            return False

        @override
        def __repr__(self) -> str:
            calls.append("repr")
            return "unexpected"

    key = Key()
    with assert_raises(AssertionFailure) as caught:
        assert_eq({key: 1}, {key: 2})

    assert_eq(calls, [])
    assert_in(
        "custom or oversized dictionary keys are not inspected", str(caught.exception)
    )


@cases(mark="fast")
def test_explanation_limits_are_explicit_and_bounded(kind: str) -> None:
    actual: object
    expected: object
    if kind == "long-string":
        actual = "x" * 100_001 + "a"
        expected = "x" * 100_001 + "b"
    elif kind == "multiline":
        actual = "actual\n" * 1000
        expected = "expected\n" * 1000
    elif kind == "deep":
        actual = 0
        expected = 1
        for _ in range(12):
            actual = [actual]
            expected = [expected]
    elif kind == "wide":
        actual = [[0] * 50 for _ in range(50)]
        expected_rows = [[0] * 50 for _ in range(50)]
        expected_rows[-1][-1] = 1
        expected = expected_rows
    else:
        actual = dict.fromkeys(range(100), 0)
        expected = dict.fromkeys(range(100), 1)
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)

    assert_in("truncated", str(caught.exception))
    assert_lt(len(str(caught.exception)), 8001)


test_explanation_limits_are_explicit_and_bounded.case("long-string", "long-string")
test_explanation_limits_are_explicit_and_bounded.case("multiline", "multiline")
test_explanation_limits_are_explicit_and_bounded.case("deep", "deep")
test_explanation_limits_are_explicit_and_bounded.case("wide", "wide")
test_explanation_limits_are_explicit_and_bounded.case("mapping", "mapping")


@test(mark="fast")
def test_tuple_and_list_length_mismatches_identify_the_missing_index() -> None:
    for actual, expected in (([1], [1, 2]), ((1, 2), (1,))):
        with assert_raises(AssertionFailure) as caught:
            assert_eq(actual, expected)
        assert_in(
            "First differing index at $: 1 (length mismatch", str(caught.exception)
        )


@test(mark="fast")
def test_newline_only_difference_is_not_lost_in_line_splitting() -> None:
    with assert_raises(AssertionFailure) as caught:
        assert_eq("value", "value\n")
    assert_in("First difference at character 5 (0-based)", str(caught.exception))


@test(mark="fast")
def test_passing_comparisons_do_not_inspect_values_and_custom_messages_stay_exact() -> (
    None
):
    calls: list[str] = []

    class Equal:
        @override
        def __ne__(self, other: object) -> bool:
            _ = other
            calls.append("ne")
            return False

        @override
        def __repr__(self) -> str:
            calls.append("repr")
            return "must not render"

    assert_eq(Equal(), Equal())
    assert_eq(calls, ["ne"])
    assert_eq(1, True)
    assert_eq([1], [1.0])
    actual = [1]
    expected = [2]
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected, msg="Keep my message\nexactly.")
    assert_eq(str(caught.exception), "Keep my message\nexactly.")
    assert_is(caught.exception.actual, actual)
    assert_is(caught.exception.expected, expected)
    assert_eq(caught.exception.operator, "==")
    with assert_raises(AssertionFailure) as empty_message:
        assert_eq(1, 2, msg="")
    assert_eq(str(empty_message.exception), "1 != 2")


@cases(mark="fast")
def test_original_comparison_errors_and_interruptions_propagate(
    error_type: type[BaseException],
) -> None:
    error = error_type()

    class BrokenComparison:
        @override
        def __ne__(self, other: object) -> bool:
            _ = other
            raise error

    with assert_raises(error_type) as caught:
        assert_eq(BrokenComparison(), None)
    assert_is(caught.exception, error)


test_original_comparison_errors_and_interruptions_propagate.case("error", ValueError)
test_original_comparison_errors_and_interruptions_propagate.case(
    "interrupt", KeyboardInterrupt
)


@test(mark="fast")
def test_deep_order_payload_identifies_postal_code_after_equivalent_records() -> None:
    def payload(postal_code: str) -> dict[str, object]:
        orders = [{"order": [i, "shipped", "WEST"]} for i in range(10)]
        # Distinct but equivalent sibling records shouldn't spend leaf previews.
        address = {"location": {"domestic": {"zip": {"postal_code": postal_code}}}}
        return {
            "orders": [*orders, {"shipping": {"address": address}}],
        }

    with assert_raises(AssertionFailure) as caught:
        assert_eq(payload("02139"), payload("02138"))

    assert_eq(
        str(caught.exception).splitlines(),
        [
            "Dictionaries differ",
            "Differing keys: ['orders']",
            "First differing index at $['orders']: 10",
            "At $['orders'][10]['shipping']['address']['location']['domestic']['zip']['postal_code']: '02139' != '02138'",
        ],
    )


@test(mark="fast")
def test_nested_mapping_keeps_multi_key_missing_and_extra_summaries() -> None:
    with assert_raises(AssertionFailure) as caught:
        assert_eq(
            {"order": {"name": "alice", "count": 1, "extra": 7}},
            {"order": {"name": "bob", "count": 2, "missing": 8}},
        )

    message = str(caught.exception)
    assert_in("Missing keys (expected only) at $['order']: ['missing']", message)
    assert_in("Extra keys (actual only) at $['order']: ['extra']", message)
    assert_in("Differing keys at $['order']: ['name', 'count']", message)


@test(mark="fast")
def test_manifest_end_mismatch_identifies_first_missing_or_extra_item() -> None:
    actual = [{"id": f"BOX-{201 + i}", "dock": "WEST"} for i in range(10)]
    expected = [*actual, {"id": "BOX-211", "dock": "WEST"}]
    for left, right, side in (
        (actual, expected, "Missing item (expected only)"),
        (expected, actual, "Extra item (actual only)"),
    ):
        with assert_raises(AssertionFailure) as caught:
            assert_eq(left, right)

        message = str(caught.exception)
        assert_eq(message.splitlines()[0], "Lists differ")
        assert_in("First differing index at $: 10 (length mismatch:", message)
        assert_in(f"{side} at $[10]: {{'id': 'BOX-211', 'dock': 'WEST'}}", message)


@test(mark="fast")
def test_mapping_keeps_proven_facts_on_both_sides_of_unavailable_details() -> None:
    class Opaque:
        pass

    key = Opaque()
    prefix = "x" * 100_001
    with assert_raises(AssertionFailure) as caught:
        assert_eq(
            {
                "before": 3,
                "opaque": [Opaque(), 1],
                "keys": {key: 1},
                **{f"long-{i}": prefix + "a" for i in range(5)},
                "after": "sent",
                "extra": 7,
            },
            {
                "before": 4,
                "opaque": [Opaque(), 2],
                "keys": {key: 2},
                **{f"long-{i}": prefix + "b" for i in range(5)},
                "after": "pending",
                "missing": 8,
            },
        )

    message = str(caught.exception)
    assert_in("Missing keys (expected only): ['missing']", message)
    assert_in("Extra keys (actual only): ['extra']", message)
    assert_in("Differing keys: ['before', 'after']", message)
    assert_in("At $['before']: 3 != 4", message)
    assert_in("At $['after']: 'sent' != 'pending'", message)
    assert_in("Details unavailable at $['opaque'][0]", message)
    assert_in("Details unavailable at $['keys']", message)
    assert_in("Comparison truncated at $['long-0']", message)
    assert_not_in("First differing index", message)
    assert_not_in("Compare the relevant fields directly", message)


@test(mark="fast")
def test_permission_set_and_nested_alternative_grant_groups_report_members() -> None:
    actual = {1, "refund:approve"}
    expected = frozenset({True, "refund:review"})
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)

    message = str(caught.exception)
    assert_in("Missing items (expected only): ['refund:review']", message)
    assert_in("Extra items (actual only): ['refund:approve']", message)
    assert_not_in("types differ", message)

    with assert_raises(AssertionFailure) as nested:
        assert_eq(
            {"alternatives": [{frozenset({"customer:read", "refund:approve"})}]},
            {"alternatives": [{frozenset({"customer:read", "refund:review"})}]},
        )

    message = str(nested.exception)
    assert_in("First differing index at $['alternatives']: 0", message)
    assert_in("Missing items (expected only) at $['alternatives'][0]", message)
    assert_in("frozenset({'customer:read', 'refund:approve'})", message)


@test(mark="fast")
def test_set_vs_sequence_reports_types_differ() -> None:
    with assert_raises(AssertionFailure) as caught:
        assert_eq({"permissions": {"read"}}, {"permissions": ["read"]})
    assert_in(
        "At $['permissions']: <set> != ['read'] (types differ)", str(caught.exception)
    )


@test(mark="fast")
def test_unsupported_set_member_does_not_repeat_hooks_or_hide_sibling_difference() -> (
    None
):
    calls: list[str] = []

    class Collision:
        @override
        def __hash__(self) -> int:
            calls.append("hash")
            return 0

        @override
        def __eq__(self, other: object) -> bool:
            calls.append("eq")
            return False

        @override
        def __repr__(self) -> str:
            calls.append("repr")
            return "unexpected"

    actual = {"permissions": {0}, "count": 1}
    expected = {"permissions": frozenset({Collision()}), "count": 2}
    calls.clear()
    different = actual != expected
    assert_eq(different, True)
    original_calls = calls.copy()
    assert_in("eq", original_calls)
    calls.clear()

    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)
    assert_eq(calls, original_calls)
    message = str(caught.exception)
    assert_in("Comparison truncated at $['permissions']", message)
    assert_in("Differing keys: ['count']", message)
    assert_in("At $['count']: 1 != 2", message)


@test(mark="fast")
def test_oversized_set_is_unavailable_not_equal_or_different_at_index() -> None:
    with assert_raises(AssertionFailure) as caught:
        assert_eq([set(range(100)), 1], [set(range(101)), 2])
    message = str(caught.exception)
    assert_in("Comparison truncated at $[0]", message)
    assert_not_in("First differing index", message)


@cases(mark="fast")
def test_splitlines_separators_allow_root_and_nested_unified_diffs(
    separator: str,
) -> None:
    actual = f"invoice=INV-413{separator}tax=1.20 USD"
    expected = f"invoice=INV-413{separator}tax=1.25 USD"
    for nested in (False, True):
        with assert_raises(AssertionFailure) as caught:
            assert_eq(
                {"export": {"body": actual}} if nested else actual,
                {"export": {"body": expected}} if nested else expected,
            )
        message = str(caught.exception)
        if nested:
            assert_eq(
                message.splitlines()[:3],
                [
                    "Dictionaries differ",
                    "Differing keys: ['export']",
                    "At $['export']['body']:",
                ],
            )
        else:
            assert_eq(message.splitlines()[0], "Multiline strings differ")
        assert_in("--- expected\n+++ actual", message)
        assert_in("tax=1.25 USD", message)
        assert_in("tax=1.20 USD", message)


test_splitlines_separators_allow_root_and_nested_unified_diffs.case("lf", "\n")
test_splitlines_separators_allow_root_and_nested_unified_diffs.case("cr", "\r")
test_splitlines_separators_allow_root_and_nested_unified_diffs.case("unicode", "\u2028")


@test(mark="fast")
def test_many_multiline_branches_share_diff_budget_and_keep_character_context() -> None:
    actual = {f"body-{i}": f"head\nactual-{i}" for i in range(12)}
    expected = {f"body-{i}": f"head\nexpected-{i}" for i in range(12)}
    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)

    message = str(caught.exception)
    assert_in("At $['body-0']:\n--- expected", message)
    assert_lt(message.count("--- expected"), 12)
    assert_in("At $['body-11']:\nFirst difference at character 5", message)
    assert_lt(len(message), 8001)


@test(mark="fast")
def test_opaque_dataclass_hint_does_not_read_fields_or_metaclass_attributes() -> None:
    calls: list[str] = []

    class Meta(type):
        @override
        def __getattribute__(cls, name: str) -> object:
            calls.append(f"class:{name}")
            return super().__getattribute__(name)

        @override
        def __eq__(cls, other: object) -> bool:
            calls.append("class:eq")
            return cls is other

        __hash__ = type.__hash__

    @dataclass
    class InvoiceSummary(metaclass=Meta):
        tax_cents: int

        @override
        def __getattribute__(self, name: str) -> object:
            calls.append(f"instance:{name}")
            return super().__getattribute__(name)

    actual = InvoiceSummary(120)
    expected = InvoiceSummary(125)
    calls.clear()
    different = actual != expected
    assert_eq(different, True)
    original_calls = calls.copy()
    calls.clear()

    with assert_raises(AssertionFailure) as caught:
        assert_eq(actual, expected)
    assert_eq(calls, original_calls)
    message = str(caught.exception)
    assert_in("Compare the relevant fields directly", message)
    assert_not_in("tax_cents", message)


@test(mark="fast")
def test_long_key_paths_match_distinct_key_previews_even_for_middle_changes() -> None:
    a = b"x" * 120 + b"A" + b"y" * 120
    b = b"x" * 120 + b"B" + b"y" * 120
    with assert_raises(AssertionFailure) as caught:
        assert_eq({a: 1, b: 2}, {a: 9, b: 8})

    message = str(caught.exception)
    first, second = [
        line.removeprefix("At $[").split("]: ")[0]
        for line in message.splitlines()
        if line.startswith("At $")
    ]
    assert_ne(first, second)
    assert_in(f"Differing keys: [{first}, {second}]", message)
    assert_not_in("x" * 120, message)
    with assert_raises(AssertionFailure) as absent:
        assert_eq({a: 1}, {b: 2})
    assert_in(f"Missing keys (expected only): [{second}]", str(absent.exception))
    assert_in(f"Extra keys (actual only): [{first}]", str(absent.exception))
