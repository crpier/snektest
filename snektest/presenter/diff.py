lazy import difflib
lazy import pprint
lazy from collections.abc import Callable
lazy from typing import Any, cast

lazy from rich.console import Console

lazy from snektest._terminal_rows import terminal_rows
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


def _headline(console: Console, message: str) -> None:
    for line in message.split("\n"):
        for row, _ in terminal_rows(line, "", console.width - 8):
            console.out(f"E       {row}", style="red", highlight=False)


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
        _headline(console, str(message))
        # I'm just casting list[Unknown] to list[Any] here to please our strict type check rules
        actual = cast("list[Any]", actual)
        expected = cast("list[Any]", expected)
        render_list_diff(console, actual, expected, ndiff_func=ndiff_func)
    elif isinstance(actual, dict) and isinstance(expected, dict):
        _headline(console, str(message))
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
        _headline(console, str(message))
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
        return f"Left contains {actual_len - expected_len} more items"
    return f"Right contains {expected_len - actual_len} more items"


def _print_ndiff(
    console: Console,
    expected_lines: list[str],
    actual_lines: list[str],
    *,
    ndiff_func: Callable[[list[str], list[str]], Any] = difflib.ndiff,
) -> None:
    # ndiff emits an optional marker line immediately after its content.
    # Consume it before folding so even a change spanning rows stays attached.
    diff = iter(ndiff_func(expected_lines, actual_lines))
    line = next(diff, None)
    while line is not None:
        prefix, content = line[:2], line[2:]
        line = next(diff, None)
        if prefix not in ("- ", "+ ", "  "):
            continue
        marks = ""
        if line is not None and line.startswith("? "):
            marks = line[2:].rstrip("\n")
            line = next(diff, None)
        style = "green" if prefix == "+ " else "red"
        for row, marker in terminal_rows(content, marks, console.width - 10):
            console.out(f"E       {prefix}{row}", style=style, highlight=False)
            if marker:
                console.out(f"E       ? {marker}", style="yellow", highlight=False)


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
        _headline(
            console,
            f"At index {diff_idx} diff: {actual[diff_idx]!r} != {expected[diff_idx]!r}",
        )
    else:
        msg = _length_mismatch_message(len(actual), len(expected))
        if msg is not None:
            _headline(console, msg)

    console.print("E       ", style="red", markup=False)

    # Reserve both prefixes for pprint. The row renderer handles any
    # remaining overflow (wide characters and indivisible values).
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

    _print_ndiff(console, expected_lines, actual_lines, ndiff_func=ndiff_func)


def render_multiline_string_diff(
    console: Console,
    actual: str,
    expected: str,
    *,
    ndiff_func: Callable[[list[str], list[str]], Any] = difflib.ndiff,
) -> None:
    """Colored diff output for multiline strings using difflib."""
    console.print()

    _print_ndiff(
        console, expected.splitlines(), actual.splitlines(), ndiff_func=ndiff_func
    )
