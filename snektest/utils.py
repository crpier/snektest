"""Metadata helpers for test functions and named case declarations."""

lazy from collections.abc import Callable
lazy from typing import Any, cast

lazy from snektest.models import Param

TEST_ATTR_NAME = "__is_snektest__test__"
TEST_ATTR_VALUE = object()

PARAMS_ATTR_NAME = "__snektest_params__"
MARKERS_ATTR_NAME = "__snektest_markers__"
MUTEX_ATTR_NAME = "__snektest_mutex__"
XFAIL_ATTR_NAME = "__snektest_xfail__"


def mark_test_function(
    func: Callable[..., Any],
    params: tuple[list[Param[Any]], ...],
    markers: tuple[str, ...],
    mutex: str | None = None,
    expected_failure_reason: str | None = None,
) -> None:
    """Mark a function as a test and store internal positional parameters."""
    setattr(func, PARAMS_ATTR_NAME, Param.to_dict(params))
    mark_test_declaration(func, markers, mutex, expected_failure_reason)


def mark_test_declaration(
    declaration: object,
    markers: tuple[str, ...],
    mutex: str | None,
    expected_failure_reason: str | None,
) -> None:
    """Record options on the declaration, not on its underlying case function."""
    setattr(declaration, TEST_ATTR_NAME, TEST_ATTR_VALUE)
    setattr(declaration, MARKERS_ATTR_NAME, markers)
    setattr(declaration, MUTEX_ATTR_NAME, mutex)
    setattr(declaration, XFAIL_ATTR_NAME, expected_failure_reason)


def is_test_function(func: object) -> bool:
    """Check if a function or registrar is marked as a test declaration."""
    return getattr(func, TEST_ATTR_NAME, None) is TEST_ATTR_VALUE


def get_test_function_params(
    func: Callable[..., Any],
) -> dict[str, tuple[Param[Any], ...]]:
    """Get the parameters dict for a test function."""
    return getattr(func, PARAMS_ATTR_NAME)


def get_test_function_markers(func: object) -> tuple[str, ...]:
    """Get the markers tuple for a test function."""
    return cast("tuple[str, ...]", getattr(func, MARKERS_ATTR_NAME, ()))


def get_test_function_mutex(func: object) -> str | None:
    """Return the validated command-local mutex attached to a test function."""
    return cast("str | None", getattr(func, MUTEX_ATTR_NAME, None))


def get_test_function_xfail(func: object) -> str | None:
    """Return the expected-failure reason attached to a test function."""
    return cast("str | None", getattr(func, XFAIL_ATTR_NAME, None))
