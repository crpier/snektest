"""Bounded membership explanations for exact sets and frozensets."""

lazy from hashlib import sha256
lazy from itertools import islice
lazy from typing import cast

_MAX_ITEMS = 50
_MAX_NESTED_ITEMS = 100
_MAX_PREVIEW_ITEMS = 6
_MAX_SCALAR_PREVIEW = 160
_MAX_BUNDLE_PREVIEW = 384
# Match the dictionary-key safety limits in equality.py.
_MAX_KEY_TEXT = 256
_MAX_INT_BITS = 2_048


def _safe_scalar(value: object) -> bool:
    if type(value) is str or type(value) is bytes:
        return len(value) <= _MAX_KEY_TEXT
    if type(value) is int:
        return value.bit_length() <= _MAX_INT_BITS
    return type(value) is float or type(value) is bool or value is None


def _snapshot(values: set[object] | frozenset[object]) -> tuple[object, ...] | None:
    if len(values) > _MAX_ITEMS:
        return None
    try:
        items = tuple(islice(values, _MAX_ITEMS + 1))
    except RuntimeError:  # The source set changed size during iteration.
        return None
    if len(items) > _MAX_ITEMS:
        return None

    nested_left = _MAX_NESTED_ITEMS
    for item in items:
        if type(item) is frozenset:
            count = len(item)
            if count > min(_MAX_ITEMS, nested_left) or not all(
                _safe_scalar(member) for member in item
            ):
                return None
            nested_left -= count
        elif not _safe_scalar(item):
            return None
    return items


def _clip_preview(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    # Distinguish values whose only difference is in the omitted middle.
    digest = sha256(text.encode()).hexdigest()[:12]
    marker = f" [preview truncated; sha256:{digest}]"
    edge = (limit - len(marker) - 3) // 2
    return f"{text[:edge]}...{text[-edge:]}{marker}"


def _preview_items(items: list[str]) -> str:
    items.sort()
    shown = items[:_MAX_PREVIEW_ITEMS]
    if len(items) > _MAX_PREVIEW_ITEMS:
        shown.append(f"... [preview truncated; {len(items) - _MAX_PREVIEW_ITEMS} more]")
    return ", ".join(shown)


def _preview(item: object) -> str:
    # Snapshots validate all leaves before we get here. Never repr a container.
    if type(item) is frozenset:
        if not item:
            return "frozenset()"
        members = _preview_items(
            [_clip_preview(repr(member), _MAX_SCALAR_PREVIEW) for member in item]
        )
        return _clip_preview(f"frozenset({{{members}}})", _MAX_BUNDLE_PREVIEW)
    return _clip_preview(repr(item), _MAX_SCALAR_PREVIEW)


def set_details(actual: object, expected: object, path: str) -> list[str] | None:
    """Explain exact set/frozenset differences, or decline unsafe inspection."""
    actual_items = _snapshot(cast("set[object] | frozenset[object]", actual))
    expected_items = _snapshot(cast("set[object] | frozenset[object]", expected))
    if actual_items is None or expected_items is None:
        return None

    # Even safe lookup keys could collide with custom members. Do not query
    # the original sets, and do not hash anything until both snapshots pass.
    actual_set, expected_set = set(actual_items), set(expected_items)
    location = "" if path == "$" else f" at {path}"
    lines: list[str] = []
    for label, difference in (
        ("Missing items (expected only)", expected_set - actual_set),
        ("Extra items (actual only)", actual_set - expected_set),
    ):
        if difference:
            contents = _preview_items([_preview(item) for item in difference])
            lines.append(f"{label}{location}: [{contents}]")
    return lines
