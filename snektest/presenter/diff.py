lazy import difflib
lazy import pprint
lazy from collections.abc import Callable
lazy from typing import Any, cast

lazy from rich.console import Console

lazy from snektest.models import (
    AssertionDiagnostic,
    AssertionFailure,
    DiagnosticDict,
    DiagnosticList,
    DiagnosticValue,
)


def _display_value(value: DiagnosticValue) -> Any:
    """Restore immutable assertion snapshots as display-only collections."""
    if isinstance(value, DiagnosticList):
        return [_display_value(item) for item in value.items]
    if isinstance(value, DiagnosticDict):
        return {
            _display_value(key): _display_value(item) for key, item in value.entries
        }
    return value


def render_assertion_failure(
    console: Console,
    exc: AssertionFailure | AssertionDiagnostic,
    *,
    ndiff_func: Callable[[list[str], list[str]], Any] = difflib.ndiff,
) -> None:
    """Pretty-print an AssertionFailure using Rich, styled like pytest."""
    message = exc.args[0] if isinstance(exc, AssertionFailure) else exc.message
    if (isinstance(exc, AssertionFailure) and exc.operator == "==") or (
        isinstance(exc, AssertionDiagnostic) and exc.kind == "plain"
    ):
        for line in str(message).split("\n"):
            console.print(
                f"E       {line}",
                style="red",
                markup=False,
                highlight=False,
                soft_wrap=True,
            )
        return
    actual = exc.actual
    expected = exc.expected

    if isinstance(exc, AssertionDiagnostic):
        actual = _display_value(actual) if actual is not None else None
        expected = _display_value(expected) if expected is not None else None

    if isinstance(actual, list) and isinstance(expected, list):
        console.print(f"E       {message}", style="red", markup=False)
        # I'm just casting list[Unknown] to list[Any] here to please our strict type check rules
        actual = cast("list[Any]", actual)
        expected = cast("list[Any]", expected)
        render_list_diff(console, actual, expected, ndiff_func=ndiff_func)
    elif isinstance(actual, dict) and isinstance(expected, dict):
        console.print(f"E       {message}", style="red", markup=False)
        # I'm just casting dict[Unknown] to list[Any] here to please our strict type check rules
        actual = cast("dict[Any, Any]", actual)
        expected = cast("dict[Any, Any]", expected)
        render_dict_diff(console, actual, expected, ndiff_func=ndiff_func)
    elif (
        isinstance(actual, str)
        and isinstance(expected, str)
        and ("\n" in actual or "\n" in expected)
    ):
        render_multiline_string_diff(
            console,
            actual,
            expected,
            ndiff_func=ndiff_func,
        )
    else:
        console.print(f"E       {message}", style="red", markup=False)
        return


def _first_diff_index(actual: list[Any], expected: list[Any]) -> int | None:
    for index, (actual_item, expected_item) in enumerate(
        zip(actual, expected, strict=False)
    ):
        if actual_item != expected_item:
            return index
    return None


def _length_mismatch_message(actual_len: int, expected_len: int) -> str | None:
    if actual_len == expected_len:
        return None
    if actual_len > expected_len:
        return f"E       Left contains {actual_len - expected_len} more items"
    return f"E       Right contains {expected_len - actual_len} more items"


def _print_ndiff(
    console: Console,
    expected_lines: list[str],
    actual_lines: list[str],
    *,
    ndiff_func: Callable[[list[str], list[str]], Any] = difflib.ndiff,
) -> None:
    style_by_prefix: dict[str, str] = {
        "- ": "red",
        "+ ": "green",
        "? ": "dim red",
        "  ": "red",
    }

    for line in ndiff_func(expected_lines, actual_lines):
        prefix = line[:2]
        style = style_by_prefix.get(prefix)
        if style is None:
            continue
        console.print(f"E       {line}", style=style, markup=False)


def render_list_diff(
    console: Console,
    actual: list[Any],
    expected: list[Any],
    *,
    ndiff_func: Callable[[list[str], list[str]], Any] = difflib.ndiff,
) -> None:
    """Render a pytest-like diff for lists."""
    console.print()

    diff_idx = _first_diff_index(actual, expected)
    if diff_idx is not None:
        console.print(
            f"E       At index {diff_idx} diff: {actual[diff_idx]!r} != {expected[diff_idx]!r}",
            style="red",
            markup=False,
        )
    else:
        msg = _length_mismatch_message(len(actual), len(expected))
        if msg is not None:
            console.print(msg, style="red", markup=False)

    console.print("E       ", style="red", markup=False)

    # Budget the pformat width so the printed line -- the 8-char "E       "
    # prefix plus ndiff's own 2-char "- "/"+ "/"? " marker plus the content --
    # fits the terminal. Otherwise a boundary line wraps and detaches ndiff
    # caret ("? ^^^") lines from the content they annotate (finding 4).
    pformat_width = max(console.width - 10, 1)
    expected_lines = pprint.pformat(expected, width=pformat_width).splitlines()
    actual_lines = pprint.pformat(actual, width=pformat_width).splitlines()
    _print_ndiff(console, expected_lines, actual_lines, ndiff_func=ndiff_func)


def render_dict_diff(
    console: Console,
    actual: dict[Any, Any],
    expected: dict[Any, Any],
    *,
    ndiff_func: Callable[[list[str], list[str]], Any] = difflib.ndiff,
) -> None:
    """Render a pytest-like diff for dicts."""
    console.print()

    # See render_list_diff: -10 leaves room for the "E       " prefix and the
    # 2-char ndiff marker so boundary lines don't wrap and detach carets.
    pformat_width = max(console.width - 10, 1)
    expected_lines = pprint.pformat(expected, width=pformat_width).splitlines()
    actual_lines = pprint.pformat(actual, width=pformat_width).splitlines()

    diff = ndiff_func(expected_lines, actual_lines)

    for line in diff:
        match line[:2]:
            case "- ":
                console.print(f"E       {line}", style="red", markup=False)
            case "+ ":
                console.print(f"E       {line}", style="green", markup=False)
            case "? ":
                console.print(f"E       {line}", style="yellow", markup=False)
            case "  ":
                console.print(f"E       {line}", style="red", markup=False)
            case _:
                ...


def render_multiline_string_diff(
    console: Console,
    actual: str,
    expected: str,
    *,
    ndiff_func: Callable[[list[str], list[str]], Any] = difflib.ndiff,
) -> None:
    """Colored diff output for multiline strings using difflib."""
    console.print()

    diff_lines = ndiff_func(expected.splitlines(), actual.splitlines())

    for line in diff_lines:
        match line[:2]:
            case "+ ":
                console.print(f"E       {line}", style="green", markup=False)
            case "- ":
                console.print(f"E       {line}", style="red", markup=False)
            case "? ":
                console.print(f"E       {line}", style="yellow", markup=False)
            case _:
                console.print(f"E       {line}", markup=False)
