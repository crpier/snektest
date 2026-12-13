"""Behavioral and typing contracts for the public exception-group assertions."""

lazy from abc import ABCMeta
lazy from asyncio import CancelledError
lazy from collections.abc import Callable
lazy from contextlib import AbstractContextManager
lazy from typing import Never, assert_type, cast, override

lazy from snektest import (
    AssertionFailure,
    BadRequestError,
    assert_eq,
    assert_false,
    assert_group_members,
    assert_in,
    assert_is,
    assert_lt,
    assert_raises,
    assert_raises_group,
    cases,
    skip,
    test,
    xfail,
)


@test(mark="fast")
def test_original_group_and_matched_members_have_distinct_order() -> None:
    value = ValueError("bad value")
    key = KeyError("missing key")
    original = ExceptionGroup("original", [key, value])

    with assert_raises_group(ValueError, KeyError) as caught:
        raise original

    matched = assert_type(caught.exceptions, tuple[ValueError, KeyError])
    assert_is(matched[0], value)
    assert_is(matched[1], key)
    captured: ExceptionGroup[Exception] = caught.exception
    assert_is(captured, original)
    assert_eq(captured.exceptions, (key, value))
    assert_eq(
        assert_type(
            assert_group_members(original, ValueError, KeyError),
            tuple[ValueError, KeyError],
        ),
        matched,
    )


@test(mark="fast")
def test_complete_matching_across_multiple_inheritance_and_broad_slots() -> None:
    class AError(Exception): ...

    class BError(Exception): ...

    class CError(Exception): ...

    class ABError(AError, BError): ...

    class BCError(BError, CError): ...

    ab, bc, a = ABError(), BCError(), AError()
    extra = OSError()
    original = ExceptionGroup("overlap", [ab, bc, a, extra])

    assert_eq(
        assert_group_members(original, Exception, AError, BError, CError),
        (extra, a, ab, bc),
    )
    with assert_raises_group(Exception, AError, BError, CError) as caught:
        raise original
    assert_eq(caught.exceptions, (extra, a, ab, bc))


@test(mark="fast")
def test_matching_uses_nominal_not_virtual_subclasses() -> None:
    class VirtualError(Exception, metaclass=ABCMeta): ...

    VirtualError.register(ValueError)
    original = ExceptionGroup("virtual only", [ValueError()])
    with assert_raises(AssertionFailure) as failure:
        _ = assert_group_members(original, VirtualError)
    assert_is(failure.exception.__cause__, original)


@test(mark="fast")
def test_duplicate_slots_keep_arrival_order_and_count_repeated_objects() -> None:
    first, second = ValueError("first"), ValueError("second")
    key = KeyError()
    original = ExceptionGroup("repeated", [first, key, second, first])
    with assert_raises_group(ValueError, ValueError, KeyError, ValueError) as caught:
        raise original
    assert_eq(caught.exceptions, (first, second, key, first))

    duplicate = ExceptionGroup("same object twice", [first, first])
    with assert_raises(AssertionFailure, match="Unexpected"):
        _ = assert_group_members(duplicate, ValueError)
    with assert_raises(AssertionFailure, match="Missing"):
        _ = assert_group_members(duplicate, ValueError, ValueError, ValueError)


@test(mark="fast")
def test_nested_group_is_one_member_requiring_an_explicit_group_slot() -> None:
    class InnerGroup(ExceptionGroup[Exception]): ...

    value = ValueError()
    inner = InnerGroup("inner", [value])
    key = KeyError()
    original = ExceptionGroup("outer", [key, inner])

    assert_eq(assert_group_members(original, InnerGroup, KeyError), (inner, key))
    with assert_raises_group(ExceptionGroup, Exception) as caught:
        raise original
    assert_is(caught.exceptions[0], inner)
    assert_eq(caught.exceptions[0].exceptions, (value,))
    assert_is(caught.exceptions[1], key)

    with assert_raises(AssertionFailure, match=r"\b2\b") as failure:
        _ = assert_group_members(original, Exception, KeyError)
    message = str(failure.exception)
    assert_in("Missing", message)
    assert_in("Unexpected", message)
    assert_in("InnerGroup", message)
    assert_in("ExceptionGroup", message)
    assert_is(failure.exception.__cause__, original)


@test(mark="fast")
def test_matching_ignores_overridden_member_view_and_exception_formatters() -> None:
    formatter_calls: list[str] = []

    class HostileError(ValueError):
        @override
        def __str__(self) -> str:
            formatter_calls.append("str")
            msg = "do not stringify the child"
            raise RuntimeError(msg)

        @override
        def __repr__(self) -> str:
            formatter_calls.append("repr")
            msg = "do not repr the child"
            raise RuntimeError(msg)

    class MisleadingGroup(ExceptionGroup[Exception]):
        @property
        @override
        def exceptions(self) -> tuple[Exception, ...]:
            return (KeyError("not an actual member"),)

        @override
        def __str__(self) -> str:
            formatter_calls.append("group str")
            msg = "do not stringify the group"
            raise RuntimeError(msg)

        @override
        def __repr__(self) -> str:
            formatter_calls.append("group repr")
            msg = "do not repr the group"
            raise RuntimeError(msg)

    child = HostileError()
    original = MisleadingGroup("original", [child])
    assert_is(assert_group_members(original, ValueError)[0], child)
    with assert_raises(AssertionFailure) as failure, assert_raises_group(KeyError):
        raise original

    message = str(failure.exception)
    assert_in("Missing", message)
    assert_in("KeyError", message)
    assert_in("Unexpected", message)
    assert_in("HostileError", message)
    assert_is(failure.exception.__cause__, original)
    assert_eq(formatter_calls, [])


@cases(mark="fast")
def test_invalid_expected_classes_are_request_errors(
    expected: tuple[object, ...],
) -> None:
    # Exercise runtime validation of calls the public annotations reject.
    context = cast("Callable[..., AbstractContextManager[object]]", assert_raises_group)
    members = cast("Callable[..., object]", assert_group_members)
    original = ExceptionGroup("original", [ValueError()])

    body_ran = False
    with assert_raises(BadRequestError), context(*expected):
        body_ran = True
    assert_false(body_ran)
    with assert_raises(BadRequestError):
        _ = members(original, *expected)


test_invalid_expected_classes_are_request_errors.case("empty", ())
test_invalid_expected_classes_are_request_errors.case("base", (BaseException,))
test_invalid_expected_classes_are_request_errors.case(
    "cancelled", (ValueError, CancelledError)
)
test_invalid_expected_classes_are_request_errors.case("instance", (ValueError(),))
test_invalid_expected_classes_are_request_errors.case("other-class", (str,))


@test(mark="fast")
def test_keywords_are_not_accepted() -> None:
    context = cast("Callable[..., AbstractContextManager[object]]", assert_raises_group)
    members = cast("Callable[..., object]", assert_group_members)
    original = ExceptionGroup("original", [ValueError()])
    with assert_raises(TypeError):
        _ = context(ValueError, match="pattern")
    with assert_raises(TypeError):
        _ = members(original, ValueError, match="pattern")


@test(mark="fast")
def test_wrong_outer_exception_is_an_assertion_with_the_original_cause() -> None:
    original = ValueError("not wrapped")
    with (
        assert_raises(AssertionFailure, match="ExceptionGroup") as contextual,
        assert_raises_group(ValueError),
    ):
        raise original

    members = cast("Callable[..., object]", assert_group_members)
    with assert_raises(AssertionFailure, match="ExceptionGroup") as direct:
        _ = members(original, ValueError)

    assert_is(contextual.exception.__cause__, original)
    assert_is(direct.exception.__cause__, original)


@test(mark="fast")
def test_capture_is_readable_only_after_success_and_cannot_be_reused() -> None:
    original = ExceptionGroup("original", [ValueError()])
    context = assert_raises_group(ValueError)
    with context as caught:
        with assert_raises(BadRequestError):
            _ = caught.exception
        with assert_raises(BadRequestError):
            _ = caught.exceptions
        raise original
    assert_is(caught.exception, original)
    with assert_raises(BadRequestError), context:
        raise original

    failed = assert_raises_group(ValueError)
    with assert_raises(AssertionFailure, match="no exception") as failure, failed:
        pass
    assert_is(failure.exception.__cause__, None)
    with assert_raises(BadRequestError):
        _ = failed.exception
    with assert_raises(BadRequestError):
        _ = failed.exceptions
    with assert_raises(BadRequestError), failed:
        raise original


@cases(mark="fast")
def test_context_propagates_control_flow_unmodified(original: BaseException) -> None:
    with assert_raises(BaseException) as direct, assert_raises_group(ValueError):
        raise original
    assert_is(direct.exception, original)

    grouped = BaseExceptionGroup("mixed control flow", [ValueError(), original])
    with assert_raises(BaseException) as wrapped, assert_raises_group(ValueError):
        raise grouped
    assert_is(wrapped.exception, grouped)


test_context_propagates_control_flow_unmodified.case("cancelled", CancelledError())
test_context_propagates_control_flow_unmodified.case("interrupt", KeyboardInterrupt())


@test(mark="fast")
def test_context_propagates_nested_cancellation_with_spoofed_class() -> None:
    class ProjectedCancellationError(CancelledError):
        @property
        @override
        def __class__(self) -> type[Exception]:
            return ValueError

    # CPython accepts the spoofed class when constructing an ExceptionGroup.
    disguised = cast("Exception", ProjectedCancellationError())
    inner = ExceptionGroup("hidden cancellation", [disguised])
    original = ExceptionGroup("outer", [inner])
    with assert_raises(ExceptionGroup) as caught, assert_raises_group(ExceptionGroup):
        raise original
    assert_is(caught.exception, original)


@cases(mark="fast")
def test_context_propagates_intentional_outcomes(
    outcome: Callable[[str], Never],
) -> None:
    with assert_raises(BaseException) as signal:
        outcome("intentional test outcome")
    original = signal.exception
    grouped = BaseExceptionGroup("mixed outcome", [ValueError(), original])
    for observed in (original, grouped):
        with assert_raises(type(observed)) as caught, assert_raises_group(ValueError):
            raise observed
        assert_is(caught.exception, observed)


test_context_propagates_intentional_outcomes.case("skip", skip)
test_context_propagates_intentional_outcomes.case("xfail", xfail)


@test(mark="fast")
def test_tuple_typing_has_precise_six_slot_and_generic_seven_slot_forms() -> None:
    value, key = ValueError(), KeyError()
    six = (value, key, value, key, value, key)
    slots = (ValueError, KeyError, ValueError, KeyError, ValueError, KeyError)
    result = assert_group_members(ExceptionGroup("six", six), *slots)
    assert_eq(
        assert_type(
            result,
            tuple[ValueError, KeyError, ValueError, KeyError, ValueError, KeyError],
        ),
        six,
    )

    seven = (*six, value)
    original = ExceptionGroup("seven", seven)
    direct = assert_group_members(original, *slots, ValueError)
    with assert_raises_group(*slots, ValueError) as caught:
        raise original
    assert_eq(assert_type(direct, tuple[ValueError | KeyError, ...]), seven)
    assert_eq(assert_type(caught.exceptions, tuple[ValueError | KeyError, ...]), seven)


@test(mark="fast")
def test_large_group_matches_all_occurrences_and_bounds_mismatch_output() -> None:
    count = 2048
    values = tuple(ValueError(i) for i in range(count))
    original = ExceptionGroup("large", values)
    result = assert_group_members(original, ValueError, *((ValueError,) * (count - 1)))
    assert_eq(result, values)

    with assert_raises(AssertionFailure) as failure:
        _ = assert_group_members(original, TypeError, *((TypeError,) * (count - 1)))
    message = str(failure.exception)
    assert_in("Missing", message)
    assert_in("Unexpected", message)
    assert_lt(len(message), 2000)
    assert_is(failure.exception.__cause__, original)
