"""Bounded, failure-only explanations for equality helpers and test statements.

Only exact builtins are inspected: diagnostics never invoke user repr, equality,
iteration, or indexing hooks. Callers own the original comparison.
"""

lazy import re
lazy from dataclasses import dataclass, field
lazy from itertools import islice
lazy from typing import cast

lazy from snektest._set_diff import clip_preview, set_details
lazy from snektest._text_diff import MAX_STRING_SCAN, multiline_diff, string_details

_MAX_TEXT = 8_000
_MAX_ITEMS = 50
_MAX_DEPTH = 8
_MAX_NODES = 1_000
_MAX_PREVIEW_DEPTH = 5
_MAX_PREVIEW_NODES = 100
_MAX_PREVIEW_ITEMS = 6
_MAX_PREVIEW_TEXT = 160
_MAX_INT_BITS = 2_048
_MAX_KEY_TEXT = 256
_MAX_KEY_PREVIEW = 96
_BYTE_CONTEXT = 40
_MAX_NOTICES = 6
_SCALARS = (str, bytes, int, float, bool, type(None))
# The separators recognized by str.splitlines(), including bare CR.
_LINE_BREAK = re.compile(r"[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]")


class _PrefixLimitError(Exception):
    """A text prefix comparison did not reach a proven mismatch or equality."""


@dataclass
class _PreviewBudget:
    nodes: int = _MAX_PREVIEW_NODES


@dataclass
class _Budget:
    nodes: int = _MAX_NODES
    preview: _PreviewBudget = field(default_factory=_PreviewBudget)
    prefix_units: int = field(default_factory=lambda: 4 * MAX_STRING_SCAN)
    multiline_units: int = field(default_factory=lambda: 2 * MAX_STRING_SCAN)
    multiline_calls: int = 4
    prefer_heading: bool = False
    compare_fields: bool = False


@dataclass
class _Details:
    # Notices alone don't establish a difference. Prioritize proven facts when
    # both kinds of information would not fit in the final message.
    facts: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


def _clip(text: str, limit: int = _MAX_TEXT) -> str:
    marker = "... [diagnostic truncated]"
    return text if len(text) <= limit else text[: limit - len(marker)] + marker


def _is_scalar(value: object) -> bool:
    return any(type(value) is kind for kind in _SCALARS)


def _is_set(value: object) -> bool:
    return type(value) is set or type(value) is frozenset


def _container_heading(value: object) -> str | None:
    if type(value) is dict:
        return "Dictionaries differ"
    if type(value) is list:
        return "Lists differ"
    if type(value) is tuple:
        return "Tuples differ"
    if _is_set(value):
        return "Sets differ"
    return None


def _opaque(value: object) -> str:
    kind = type(value)
    # A custom metaclass may override even class-name access.
    name = kind.__name__ if type(kind) is type else "object"
    return f"<{name[:80]}>" if type(name) is str else "<object>"


def _preview(  # noqa: C901, PLR0911
    value: object,
    budget: _PreviewBudget,
    depth: int = 0,
    seen: frozenset[int] = frozenset(),
) -> str:
    budget.nodes -= 1
    if budget.nodes < 0 or depth >= _MAX_PREVIEW_DEPTH:
        return "..."
    if type(value) is str or type(value) is bytes:
        text = value
        rendered = repr(text[:_MAX_PREVIEW_TEXT])
        return rendered + ("..." if len(text) > _MAX_PREVIEW_TEXT else "")
    if type(value) is int and value.bit_length() > _MAX_INT_BITS:
        return f"<int: {value.bit_length()} bits>"
    if _is_scalar(value):
        return repr(value)
    if id(value) in seen:
        return "<cycle>"
    nested_seen = seen | {id(value)}
    if type(value) is list or type(value) is tuple:
        sequence = cast("list[object] | tuple[object, ...]", value)
        parts = [
            _preview(item, budget, depth + 1, nested_seen)
            for item in islice(sequence, _MAX_PREVIEW_ITEMS)
        ]
        if len(sequence) > _MAX_PREVIEW_ITEMS:
            parts.append("...")
        if type(value) is tuple:
            return "(" + ", ".join(parts) + ("," if len(sequence) == 1 else "") + ")"
        return "[" + ", ".join(parts) + "]"
    if type(value) is dict:
        mapping = cast("dict[object, object]", value)
        parts = [
            f"{_preview(key, budget, depth + 1, nested_seen)}: {_preview(item, budget, depth + 1, nested_seen)}"
            for key, item in islice(mapping.items(), _MAX_PREVIEW_ITEMS)
        ]
        if len(mapping) > _MAX_PREVIEW_ITEMS:
            parts.append("...")
        return "{" + ", ".join(parts) + "}"
    return _opaque(value)


def _value_preview(value: object, budget: _PreviewBudget | None = None) -> str:
    # Preserve bounded scalar leaves even if a different branch needed a preview.
    if budget is None or _is_scalar(value):
        budget = _PreviewBudget()
    return _clip(_preview(value, budget), 640)


def _prefix_index[T: (str, bytes)](
    actual: T, expected: T, path: str, budget: _Budget
) -> int | None:
    shorter = min(len(actual), len(expected))
    # The node budget already bounds short comparisons. A few very long
    # siblings should not exhaust the scan for a later small scalar.
    shared_scan = shorter > _MAX_PREVIEW_TEXT
    limit = (
        min(shorter, MAX_STRING_SCAN, budget.prefix_units) if shared_scan else shorter
    )
    index = 0
    while index < limit and actual[index] == expected[index]:
        index += 1
    if shared_scan:
        budget.prefix_units -= index + (index < limit)
    if index < limit:
        return index
    if shorter > limit:
        unit = "characters" if type(actual) is str else "bytes"
        location = "" if path == "$" else f" at {path}"
        suffix = " (shared text scan limit reached)" if limit < MAX_STRING_SCAN else ""
        msg = f"Comparison truncated{location} after {limit} {unit}{suffix}."
        raise _PrefixLimitError(msg)
    return None if len(actual) == len(expected) else index


def _byte_details(actual: bytes, expected: bytes, index: int) -> str:
    left = f"0x{actual[index]:02x}" if index < len(actual) else "<end>"
    right = f"0x{expected[index]:02x}" if index < len(expected) else "<end>"
    start = max(index - _BYTE_CONTEXT, 0)
    end = index + _BYTE_CONTEXT + 1
    return (
        f"First difference at byte offset {index} (0-based): {left} != {right}\n"
        f"  actual[{start}:{end}]: {actual[start:end]!r}\n"
        f"  expected[{start}:{end}]: {expected[start:end]!r}"
    )


def _string_comparison(
    actual: str, expected: str, index: int, path: str, budget: _Budget
) -> list[str]:
    # Charge for bounded input scanning as well as diff invocations (even many
    # short lines can be expensive). Fall back to the proven character offset.
    units = min(len(actual), MAX_STRING_SCAN) + min(len(expected), MAX_STRING_SCAN)
    scanned = units <= budget.multiline_units
    multiline = False
    diff = None
    if scanned:
        budget.multiline_units -= units
        multiline = (
            _LINE_BREAK.search(actual, 0, MAX_STRING_SCAN) is not None
            or _LINE_BREAK.search(expected, 0, MAX_STRING_SCAN) is not None
        )
        if multiline and budget.multiline_calls:
            budget.multiline_calls -= 1
            diff = multiline_diff(actual, expected, index)
            budget.prefer_heading |= diff is not None
    if multiline or not scanned or max(len(actual), len(expected)) > _MAX_PREVIEW_TEXT:
        heading = f"At {path}:"
        if path == "$":
            heading = (
                "Multiline strings differ"
                if multiline
                else f"Strings differ (actual length {len(actual)}, expected length {len(expected)})"
            )
        return [
            heading,
            string_details(actual, expected, index) if diff is None else diff,
        ]
    if path == "$":
        return []
    return [f"At {path}: {actual!r} != {expected!r}"]


def _text_details[T: (str, bytes)](
    actual: T, expected: T, path: str, budget: _Budget
) -> _Details:
    try:
        index = _prefix_index(actual, expected, path, budget)
    except _PrefixLimitError as stopped:
        return _Details(notices=[str(stopped)])
    if index is None:
        return _Details()
    if type(actual) is bytes and type(expected) is bytes:
        heading = (
            f"Bytes differ (actual length {len(actual)}, expected length {len(expected)})"
            if path == "$"
            else f"At {path}:"
        )
        return _Details([heading, _byte_details(actual, expected, index)])
    return _Details(
        _string_comparison(
            cast("str", actual), cast("str", expected), index, path, budget
        )
    )


def _key_is_safe(key: object) -> bool:
    if not _is_scalar(key):
        return False
    if type(key) is int:
        return key.bit_length() <= _MAX_INT_BITS
    if type(key) is str or type(key) is bytes:
        return len(key) <= _MAX_KEY_TEXT
    return True


def _key_preview(key: object, budget: _Budget) -> str:
    # Only for validated keys: repr is bounded and cannot invoke user code.
    text = repr(key)
    # The generic container preview would show ambiguous prefix-only keys.
    budget.prefer_heading |= len(text) > _MAX_KEY_PREVIEW
    return clip_preview(text, _MAX_KEY_PREVIEW)


def _key_list(keys: list[object], budget: _Budget) -> str:
    shown = [_key_preview(key, budget) for key in keys[:_MAX_PREVIEW_ITEMS]]
    if len(keys) > _MAX_PREVIEW_ITEMS:
        shown.append("...")
    return "[" + ", ".join(shown) + "]"


def _dict_details(
    actual: dict[object, object],
    expected: dict[object, object],
    path: str,
    depth: int,
    budget: _Budget,
) -> _Details:
    # Inspect all keys before any lookup: a colliding custom key could invoke
    # equality even when the requested key itself is a safe builtin.
    if max(len(actual), len(expected)) > _MAX_ITEMS:
        return _Details(
            notices=[f"Comparison truncated at {path}: dictionary exceeds 50 items."]
        )
    if not all(_key_is_safe(key) for key in actual) or not all(
        _key_is_safe(key) for key in expected
    ):
        return _Details(
            notices=[
                f"Details unavailable at {path}: custom or oversized dictionary keys are not inspected."
            ]
        )
    missing = [key for key in expected if key not in actual]
    extra = [key for key in actual if key not in expected]
    differing: list[object] = []
    children = _Details()
    for key, expected_value in expected.items():
        if key in actual:
            key_text = _key_preview(key, budget)
            nested = _details(
                actual[key], expected_value, f"{path}[{key_text}]", depth + 1, budget
            )
            if nested.facts:
                differing.append(key)
                children.facts.extend(nested.facts)
            children.notices.extend(nested.notices)
            if budget.nodes < 0:
                break
    lines: list[str] = []
    location = "" if path == "$" else f" at {path}"
    for label, keys in (
        ("Missing keys (expected only)", missing),
        ("Extra keys (actual only)", extra),
    ):
        if keys:
            lines.append(f"{label}{location}: {_key_list(keys, budget)}")
    # Child facts already give the path when only one nested key differs.
    if differing and (path == "$" or len(differing) > 1):
        lines.append(f"Differing keys{location}: {_key_list(differing, budget)}")
    return _Details(lines + children.facts, children.notices)


def _sequence_details(
    actual: list[object] | tuple[object, ...],
    expected: list[object] | tuple[object, ...],
    path: str,
    depth: int,
    budget: _Budget,
) -> _Details:
    for index, (left, right) in enumerate(
        islice(zip(actual, expected, strict=False), _MAX_ITEMS)
    ):
        nested = _details(left, right, f"{path}[{index}]", depth + 1, budget)
        if nested.facts:
            nested.facts.insert(0, f"First differing index at {path}: {index}")
        if nested.facts or nested.notices:
            return nested
    index = min(len(actual), len(expected))
    if index > _MAX_ITEMS:
        return _Details(
            notices=[f"Comparison truncated at {path}: sequence scan exceeds 50 items."]
        )
    if len(actual) != len(expected):
        longer = expected if len(actual) < len(expected) else actual
        side = (
            "Missing item (expected only)"
            if longer is expected
            else "Extra item (actual only)"
        )
        return _Details(
            [
                f"First differing index at {path}: {index} (length mismatch: actual {len(actual)}, expected {len(expected)})",
                f"{side} at {path}[{index}]: {_value_preview(longer[index], budget.preview)}",
            ]
        )
    return _Details()


def _leaf_details(
    actual: object, expected: object, path: str, budget: _Budget
) -> _Details:
    suffix = ""
    actual_scalar, expected_scalar = _is_scalar(actual), _is_scalar(expected)
    actual_known = actual_scalar or _container_heading(actual) is not None
    expected_known = expected_scalar or _container_heading(expected) is not None
    if actual_scalar and expected_scalar:
        if (type(actual) is int and actual.bit_length() > _MAX_INT_BITS) or (
            type(expected) is int and expected.bit_length() > _MAX_INT_BITS
        ):
            return _Details(
                notices=[f"Details unavailable at {path}: oversized integer."]
            )
        if actual == expected:
            return _Details()
    elif actual_known and expected_known and type(actual) is not type(expected):
        suffix = " (types differ)"
    else:
        if (
            not actual_known
            and not expected_known
            and _opaque(actual) == _opaque(expected)
        ):
            budget.compare_fields = True
        return _Details(
            notices=[f"Details unavailable at {path}: custom values are not inspected."]
        )
    return _Details(
        [
            f"At {path}: {_value_preview(actual, budget.preview)} != {_value_preview(expected, budget.preview)}{suffix}"
        ]
    )


def _details(  # noqa: PLR0911
    actual: object, expected: object, path: str, depth: int, budget: _Budget
) -> _Details:
    budget.nodes -= 1
    if budget.nodes < 0 or depth > _MAX_DEPTH:
        return _Details(
            notices=[f"Comparison truncated at {path}: node or depth limit reached."]
        )
    if actual is expected:
        return _Details()
    if type(actual) is dict and type(expected) is dict:
        return _dict_details(
            cast("dict[object, object]", actual),
            cast("dict[object, object]", expected),
            path,
            depth,
            budget,
        )
    if (type(actual) is list and type(expected) is list) or (
        type(actual) is tuple and type(expected) is tuple
    ):
        return _sequence_details(
            cast("list[object] | tuple[object, ...]", actual),
            cast("list[object] | tuple[object, ...]", expected),
            path,
            depth,
            budget,
        )
    if _is_set(actual) and _is_set(expected):
        facts = set_details(actual, expected, path)
        if facts is None:
            return _Details(
                notices=[
                    f"Comparison truncated at {path}: set size or member inspection limits reached."
                ]
            )
        return _Details(facts)
    if type(actual) is str and type(expected) is str:
        return _text_details(actual, expected, path, budget)
    if type(actual) is bytes and type(expected) is bytes:
        return _text_details(actual, expected, path, budget)
    return _leaf_details(actual, expected, path, budget)


def _describe_inequality(actual: object, expected: object) -> str:
    """Explain an already-established mismatch without invoking user hooks."""
    budget = _Budget()
    heading = _container_heading(actual)
    other_heading = _container_heading(expected)
    same_text_type = (type(actual) is str and type(expected) is str) or (
        type(actual) is bytes and type(expected) is bytes
    )
    details = _Details()
    if heading is not None or other_heading is not None or same_text_type:
        details = _details(actual, expected, "$", 0, budget)
    if same_text_type and details.facts:
        return _clip("\n".join(details.facts))

    if heading is not None and budget.prefer_heading:
        summary = heading
    else:
        left = _value_preview(actual)
        right = _value_preview(expected)
        summary = f"{left} != {right}"
        if left == right:
            if heading is not None and heading == other_heading:
                summary = heading
            elif (
                heading is None and not _is_scalar(actual) and not _is_scalar(expected)
            ):
                budget.compare_fields = True
    notices = details.notices[:_MAX_NOTICES]
    if len(details.notices) > _MAX_NOTICES:
        notices.append("Additional comparison details truncated.")
    if budget.compare_fields and not details.facts:
        notices.append("Compare the relevant fields directly for more detail.")
    return _clip("\n".join([summary, *details.facts, *notices]))


def describe_statement(
    expression: str,
    operator: str,
    left: object,
    right: object,
    *context: object,
    clause: str | None = None,
) -> str:
    """Explain a false assertion without retaining or re-evaluating its operands."""
    headline = f"assert {expression}" if clause is None else f"Failed clause: {clause}"
    lines: list[str] = []
    try:
        if context:
            value = context[0]
            lines.append(
                _clip(
                    value if type(value) is str else _preview(value, _PreviewBudget()),
                    1000,
                )
            )
        lines.append(headline)
        if operator == "==":
            lines.append(describe_inequality(left, right))
        elif operator:
            budget = _PreviewBudget()
            lines.append(
                f"Comparison failed: {_clip(_preview(left, budget), 2000)} {operator} {_clip(_preview(right, budget), 2000)}"
            )
        if clause is not None:
            lines.append(f"In assertion: assert {expression}")
    except Exception:
        return f"{headline} (diagnostics unavailable)"
    return _clip("\n".join(lines))


def describe_inequality(actual: object, expected: object) -> str:
    """Keep unexpected diagnostic errors from replacing an established failure."""
    try:
        return _describe_inequality(actual, expected)
    except Exception:
        return "Equality mismatch (diagnostics unavailable)."
