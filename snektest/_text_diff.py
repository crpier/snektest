"""Bounded text explanations for already-compared exact strings."""

lazy from difflib import unified_diff
lazy from itertools import islice

MAX_STRING_SCAN = 100_000
_STRING_CONTEXT = 40
_MAX_INPUT_LINES = 200
_MAX_LINE_LENGTH = 256
_MAX_DIFF_LINES = 80
_LINE_ENDINGS = "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
_TRUNCATED = "Comparison truncated: multiline diff limits reached."


def string_details(actual: str, expected: str, index: int) -> str:
    start = max(index - _STRING_CONTEXT, 0)
    end = index + _STRING_CONTEXT + 1
    return (
        f"First difference at character {index} (0-based):\n"
        f"  actual[{start}:{end}]: {actual[start:end]!r}\n"
        f"  expected[{start}:{end}]: {expected[start:end]!r}"
    )


def _bounded_lines(text: str) -> tuple[list[tuple[str, str]], bool]:
    lines = text[:MAX_STRING_SCAN].splitlines(keepends=True)
    truncated = len(text) > MAX_STRING_SCAN or len(lines) > _MAX_INPUT_LINES
    result: list[tuple[str, str]] = []
    for line in lines[:_MAX_INPUT_LINES]:
        body = line.rstrip(_LINE_ENDINGS)
        truncated |= len(body) > _MAX_LINE_LENGTH
        result.append((body[:_MAX_LINE_LENGTH], line[len(body) :]))
    return result, truncated


def _render_lines(
    lines: list[tuple[str, str]], *, quoted: bool, keep_endings: bool
) -> list[str]:
    if not quoted:
        return [body for body, _ in lines]
    return [repr(body + end if keep_endings else body) for body, end in lines]


def multiline_diff(actual: str, expected: str, index: int) -> str | None:
    """Return a unified diff, or None to fall back to character context."""
    actual_lines, actual_truncated = _bounded_lines(actual)
    expected_lines, expected_truncated = _bounded_lines(expected)
    truncated = actual_truncated or expected_truncated
    if "".join(body for body, _ in actual_lines) == "".join(
        body for body, _ in expected_lines
    ):
        # With no visible content change, character context identifies the
        # exact differing boundary (or content outside the bounded window).
        if truncated:
            return f"{string_details(actual, expected, index)}\n{_TRUNCATED}"
        return None

    input_lines = actual_lines + expected_lines
    keep_endings = any(end not in ("", "\n") for _, end in input_lines)
    quoted = keep_endings or any(
        body and (not body.isprintable() or body != body.rstrip())
        for body, _ in input_lines
    )
    lines = list(
        islice(
            unified_diff(
                _render_lines(expected_lines, quoted=quoted, keep_endings=keep_endings),
                _render_lines(actual_lines, quoted=quoted, keep_endings=keep_endings),
                fromfile="expected",
                tofile="actual",
                n=2,
                lineterm="",
            ),
            _MAX_DIFF_LINES + 1,
        )
    )
    parts: list[str] = []
    if truncated:
        # A visible later hunk need not include the first differing character.
        parts.append(string_details(actual, expected, index))
    elif not keep_endings and actual_lines and expected_lines:
        actual_end = actual_lines[-1][1]
        expected_end = expected_lines[-1][1]
        if actual_end != expected_end:
            # Report the EOF change separately. When appending a line, the
            # preceding line does not appear modified merely for gaining LF.
            parts.append(
                f"Final line ending: actual {actual_end or '<end>'!r}, "
                f"expected {expected_end or '<end>'!r}."
            )
    parts.extend(lines[:_MAX_DIFF_LINES])
    if truncated or len(lines) > _MAX_DIFF_LINES:
        parts.append(_TRUNCATED)
    return "\n".join(parts)
