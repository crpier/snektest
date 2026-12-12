"""Bounded asyncio leak notes, without preserving tasks, frames, or locals."""

lazy import asyncio
lazy from contextlib import suppress
lazy from types import CoroutineType
lazy from typing import cast

MAX_TASK_NOTES = 8


def _safe_text(value: str, limit: int, *, keep_end: bool = False) -> str:
    # Code objects can carry str subclasses with custom sequence methods.
    if type(value) is not str:
        return "<unavailable>"
    if len(value) > limit:
        value = "…" + value[-limit:] if keep_end else value[:limit] + "…"
    return "".join(
        char if char.isprintable() else f"\\u{ord(char):04x}" for char in value
    )


def asyncio_task_note(task: object) -> str | None:
    """Read native metadata only; never call task overrides or inspect awaitables."""
    if not issubclass(type(task), asyncio.Task):
        return None
    # Narrow statically without consulting a possible user-defined __class__.
    native_task = cast("asyncio.Task[object]", task)
    note = "Leaked asyncio task <unnamed>"
    # Audit hooks can veto frame/code access. This synchronous, best-effort
    # metadata read must not stop reaping the task, even if a hook raises.
    with suppress(BaseException):
        name = asyncio.Task.get_name(native_task)
        if type(name) is str and name:
            note = f"Leaked asyncio task {_safe_text(name, 80)}"
        coroutine = asyncio.Task.get_coro(native_task)
        if type(coroutine) is not CoroutineType:
            return note

        note += f" ({_safe_text(coroutine.cr_code.co_qualname, 120)})"
        origin = coroutine.cr_origin
        if origin is not None and origin:
            filename, lineno, _ = origin[0]
            return f"{note}; coroutine created at {_safe_text(filename, 300, keep_end=True)}:{lineno}"
        if coroutine.cr_suspended and (frame := coroutine.cr_frame) is not None:
            filename = _safe_text(frame.f_code.co_filename, 300, keep_end=True)
            return f"{note}; coroutine suspended at {filename}:{frame.f_lineno}"
    return note
