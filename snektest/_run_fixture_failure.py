"""Bounded, process-neutral details for a rejected run fixture publication."""

from __future__ import annotations

lazy from dataclasses import dataclass
lazy from traceback import clear_frames
lazy from types import TracebackType
lazy from typing import cast

lazy from snektest._exception_notes import plain_note_text, stored_exception_notes
lazy from snektest._type_names import type_name
lazy from snektest.diagnostics import _safe_string, _snapshot_frames
lazy from snektest.models import FixtureError

_MAX_NOTES = 8
_MAX_NOTE_LENGTH = 1024


def _shorten(text: str, limit: int) -> str:
    text = str.__str__(text)
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


def _original_notes(error: BaseException) -> tuple[str, ...]:
    # Only retain real notes. A full snapshot also synthesizes fixture setup
    # paths, which can include unrelated scopes or other attempts.
    return tuple(
        _shorten(text, _MAX_NOTE_LENGTH)
        for note in stored_exception_notes(error)[:_MAX_NOTES]
        if (text := plain_note_text(note)) is not None
    )


def _visible_cause_note(error: BaseException) -> str | None:
    cause = cast(
        "BaseException | None", BaseException.__dict__["__cause__"].__get__(error)
    )
    label = "cause"
    if cause is None and not BaseException.__dict__["__suppress_context__"].__get__(
        error
    ):
        cause = cast(
            "BaseException | None", BaseException.__dict__["__context__"].__get__(error)
        )
        label = "context"
    if cause is None or cause is error:
        return None
    name = type_name(type(cause))
    message = str.__str__(_safe_string(cause))
    return _shorten(f"Original {label}: {name}: {message}", _MAX_NOTE_LENGTH)


@dataclass(frozen=True, slots=True)
class RunFixtureFailure:
    message: str
    notes: tuple[str, ...] = ()

    @classmethod
    def capture(
        cls,
        name: str,
        error: BaseException,
        *,
        fallback_site: tuple[str, int, str] | None = None,
    ) -> RunFixtureFailure:
        # Reuse the normal safe text and user frame snapshots, but don't build a
        # whole exception graph or format suppressed context for a short note.
        detail = str.__str__(_safe_string(error))
        message = (
            f"Run fixture {name} publication failed: {type_name(type(error))}: {detail}"
        )
        traceback = cast(
            "TracebackType | None",
            BaseException.__dict__["__traceback__"].__get__(error),
        )
        frames = _snapshot_frames(traceback)
        site = fallback_site
        if frames:
            frame = frames[-1]
            site = frame.filename, frame.lineno, frame.function_name
        notes = _original_notes(error)
        if site is not None:
            filename, lineno, function = site
            # Bound each component so even a long path retains the line number.
            location = _shorten(filename, 768)
            function = _shorten(function, 128)
            notes = (
                f"Run fixture failure at {location}:{lineno} in {function}",
                *notes,
            )
        if (cause := _visible_cause_note(error)) is not None:
            notes = (*notes, cause)
        if traceback is not None:
            clear_frames(traceback)
        return cls(message, notes)

    def to_error(self) -> FixtureError:
        error = FixtureError(self.message)
        for note in self.notes:
            error.add_note(note)
        return error
