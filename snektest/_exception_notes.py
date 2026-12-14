"""Read stored exception notes without evaluating user-defined metadata hooks."""

lazy from typing import cast


def stored_exception_notes(error: BaseException) -> list[object] | tuple[object, ...]:
    """Return only exact built-in containers; each caller owns its display policy."""
    attributes = cast(
        "dict[object, object]", BaseException.__dict__["__dict__"].__get__(error)
    )
    try:
        # Bypass dict subclasses and avoid keyed lookup: an unrelated key with
        # the same hash can otherwise run its own equality hook.
        for key, notes in dict.items(attributes):
            if issubclass(type(key), str) and str.__eq__(key, "__notes__") is True:
                if type(notes) is list or type(notes) is tuple:
                    return cast("list[object] | tuple[object, ...]", notes)
                break
    except RuntimeError:
        # A concurrent change to the attribute dict makes its notes unavailable.
        pass
    return ()


def plain_note_text(note: object) -> str | None:
    """Copy the underlying text of a real string without invoking overrides."""
    return str.__str__(cast("str", note)) if issubclass(type(note), str) else None
