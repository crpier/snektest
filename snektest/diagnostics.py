"""Snapshot live exceptions into immutable process-neutral diagnostics."""

from __future__ import annotations

lazy import linecache
lazy import traceback as traceback_module
lazy from collections.abc import Generator
lazy from contextlib import contextmanager
lazy from contextvars import ContextVar
lazy from dataclasses import dataclass, field, replace
lazy from opcode import opmap
lazy from pathlib import Path
lazy from subprocess import CalledProcessError, TimeoutExpired
lazy from types import TracebackType
lazy from typing import cast

lazy from snektest._exception_groups import group_children
lazy from snektest._exception_notes import plain_note_text, stored_exception_notes
lazy from snektest.models import (
    AssertionDiagnostic,
    AssertionFailure,
    DiagnosticDict,
    DiagnosticFrame,
    DiagnosticList,
    DiagnosticRepr,
    DiagnosticValue,
    ExceptionDiagnostic,
)

_MAX_ASSERTION_COLLECTION_ITEMS = 100
"""Most collection items retained for one assertion operand."""

_MAX_ASSERTION_DEPTH = 8
"""Deepest nested assertion value retained structurally."""

_MAX_DIAGNOSTIC_TEXT = 100_000
"""Most characters retained from one user-controlled string or representation."""

_MAX_EXCEPTION_DEPTH = 20
"""Deepest exception chain or group retained."""

_MAX_EXCEPTION_GROUP_MEMBERS = 100
"""Most direct members retained from one exception group."""

_MAX_EXCEPTION_NODES = 1_000
"""Most unique exceptions retained across one complete diagnostic graph."""

_MAX_TRACEBACK_FRAMES = 200
"""Most user-code frames retained from one traceback."""

_MAX_SUBPROCESS_STDERR = 512
"""Most bytes or characters copied from a standard subprocess exception."""

_PACKAGE_PATH = Path(__file__).resolve().parent
_MAX_FIXTURE_SETUP_STEPS = 12
_MAX_FIXTURE_NAME = 64
_RAISE_VARARGS = opmap["RAISE_VARARGS"]


@dataclass(frozen=True, slots=True)
class FixtureSetupStep:
    """Setup provenance carried by framework traceback frames, not exceptions."""

    name: str
    scope: str

    def label(self) -> str:
        name = (
            str.__getitem__(self.name, slice(_MAX_FIXTURE_NAME))
            .replace("\r", r"\r")
            .replace("\n", r"\n")
        )
        if str.__len__(self.name) > _MAX_FIXTURE_NAME:
            name += "…"
        return f"{name} ({self.scope})"


def _bounded_text(text: str) -> str:
    if len(text) <= _MAX_DIAGNOSTIC_TEXT:
        return text
    return f"{text[: _MAX_DIAGNOSTIC_TEXT - 3]}..."


def _safe_string(value: object) -> str:
    try:
        return _bounded_text(str(value))
    except BaseException as exc:
        return f"<str failed: {type(exc).__name__}>"


def _safe_repr(value: object) -> str:
    try:
        return _bounded_text(repr(value))
    except BaseException as exc:
        return f"<repr failed: {type(exc).__name__}>"


def _snapshot_value(  # noqa: C901, PLR0911
    value: object,
    *,
    depth: int = 0,
    seen: frozenset[int] = frozenset(),
) -> DiagnosticValue:
    """Retain safe collection structure without retaining arbitrary objects."""
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        if len(value) <= _MAX_DIAGNOSTIC_TEXT:
            return value
        return DiagnosticRepr(_safe_repr(value))
    if isinstance(value, bytes):
        if len(value) <= _MAX_DIAGNOSTIC_TEXT:
            return value
        return DiagnosticRepr(_safe_repr(value))
    if depth >= _MAX_ASSERTION_DEPTH or id(value) in seen:
        return DiagnosticRepr(_safe_repr(value))

    nested_seen = seen | {id(value)}
    if isinstance(value, list):
        if len(value) > _MAX_ASSERTION_COLLECTION_ITEMS:
            return DiagnosticRepr(_safe_repr(value))
        return DiagnosticList(
            tuple(
                _snapshot_value(item, depth=depth + 1, seen=nested_seen)
                for item in value
            )
        )
    if isinstance(value, dict):
        if len(value) > _MAX_ASSERTION_COLLECTION_ITEMS:
            return DiagnosticRepr(_safe_repr(value))
        return DiagnosticDict(
            tuple(
                (
                    _snapshot_value(key, depth=depth + 1, seen=nested_seen),
                    _snapshot_value(item, depth=depth + 1, seen=nested_seen),
                )
                for key, item in value.items()
            )
        )
    return DiagnosticRepr(_safe_repr(value))


def snapshot_assertion_failure(exception: AssertionFailure) -> AssertionDiagnostic:
    """Capture only the operands needed by the selected assertion renderer."""
    actual = exception.actual
    expected = exception.expected
    message = _safe_string(exception)
    if exception.operator == "==":
        # Equality already has a bounded, safe explanation. Re-inspecting the
        # operands here could invoke hostile hooks or duplicate diagnostic work.
        return AssertionDiagnostic(
            actual=None, expected=None, kind="plain", message=message
        )
    if (
        isinstance(actual, list)
        and isinstance(expected, list)
        and len(actual) <= _MAX_ASSERTION_COLLECTION_ITEMS
        and len(expected) <= _MAX_ASSERTION_COLLECTION_ITEMS
    ):
        return AssertionDiagnostic(
            actual=_snapshot_value(actual),
            expected=_snapshot_value(expected),
            kind="list",
            message=message,
        )
    if (
        isinstance(actual, dict)
        and isinstance(expected, dict)
        and len(actual) <= _MAX_ASSERTION_COLLECTION_ITEMS
        and len(expected) <= _MAX_ASSERTION_COLLECTION_ITEMS
    ):
        return AssertionDiagnostic(
            actual=_snapshot_value(actual),
            expected=_snapshot_value(expected),
            kind="dict",
            message=message,
        )
    if (
        isinstance(actual, str)
        and isinstance(expected, str)
        and ("\n" in actual or "\n" in expected)
    ):
        return AssertionDiagnostic(
            actual=_bounded_text(actual),
            expected=_bounded_text(expected),
            kind="multiline_string",
            message=message,
        )
    return AssertionDiagnostic(
        actual=None,
        expected=None,
        kind="plain",
        message=message,
    )


def _is_internal_frame(filename: str) -> bool:
    try:
        return Path(filename).resolve().is_relative_to(_PACKAGE_PATH)
    except OSError:
        return False


def _snapshot_frames(traceback: TracebackType | None) -> tuple[DiagnosticFrame, ...]:
    frames: list[DiagnosticFrame] = []
    current = traceback
    while current is not None and len(frames) < _MAX_TRACEBACK_FRAMES:
        filename = current.tb_frame.f_code.co_filename
        if not _is_internal_frame(filename):
            source_line = linecache.getline(filename, current.tb_lineno).rstrip()
            frames.append(
                DiagnosticFrame(
                    filename=filename,
                    function_name=current.tb_frame.f_code.co_name,
                    lineno=current.tb_lineno,
                    source_line=source_line or None,
                )
            )
        current = current.tb_next
    return tuple(frames)


def _qualified_type_name(exception_type: type[BaseException]) -> str:
    if exception_type.__module__ == "builtins":
        return exception_type.__qualname__
    return f"{exception_type.__module__}.{exception_type.__qualname__}"


def _fixture_setup_note(traceback: TracebackType | None) -> str | None:
    steps: list[FixtureSetupStep] = []
    current = traceback
    for _ in range(_MAX_TRACEBACK_FRAMES):
        if current is None:
            break
        frame = current.tb_frame
        module: object = frame.f_globals.get("__name__")
        if type(module) is str and module == "snektest.fixtures":
            step: object = frame.f_locals.get("_fixture_setup_step")
            if isinstance(step, FixtureSetupStep):
                steps.append(step)
        elif (
            type(module) is str
            and module == "snektest.async_fixtures"
            and frame.f_code.co_name == "wait_setup"
        ):
            origin: object = frame.f_locals.get("_fixture_setup_origin")
            if isinstance(origin, TracebackType):
                current = origin
                continue
        # An explicit raise prepends new frames to a reused exception's old
        # traceback. Do not recover setup metadata from that previous raise.
        # Bare `raise` preserves the active propagation and needs no barrier.
        offset = current.tb_lasti
        code = frame.f_code.co_code
        if (
            0 <= offset < len(code) - 1
            and code[offset] == _RAISE_VARARGS
            and code[offset + 1]
        ):
            break
        current = current.tb_next
    if not steps:
        return None
    if len(steps) > _MAX_FIXTURE_SETUP_STEPS:
        labels = [step.label() for step in steps[: _MAX_FIXTURE_SETUP_STEPS - 1]]
        labels.extend(("…", steps[-1].label()))
    else:
        labels = [step.label() for step in steps]
    return f"Fixture setup: {' -> '.join(labels)}"


def _render_original_note(note: object) -> str:
    if (text := plain_note_text(note)) is not None:
        return _bounded_text(text)
    # Preserve the text of inert scalars, without invoking arbitrary __str__ or
    # rendering containers that may hold objects with user-defined hooks.
    if note is None or any(
        type(note) is scalar for scalar in (bool, int, float, complex, bytes, bytearray)
    ):
        return _safe_string(note)
    return "<non-string exception note>"


def _exception_notes(
    exception: BaseException, traceback: TracebackType | None
) -> tuple[str, ...]:
    notes = tuple(
        _render_original_note(note) for note in stored_exception_notes(exception)
    )
    if (
        issubclass(type(exception), Exception)
        and (setup_note := _fixture_setup_note(traceback)) is not None
        and setup_note not in notes
    ):
        notes = (*notes, setup_note)
    if (
        type(exception) is not CalledProcessError
        and type(exception) is not TimeoutExpired
    ):
        return notes
    stderr: object = exception.stderr
    if (type(stderr) is not str and type(stderr) is not bytes) or len(stderr) == 0:
        return notes
    unit = "characters" if type(stderr) is str else "bytes"
    suffix = (
        f" (last {_MAX_SUBPROCESS_STDERR} {unit}; truncated)"
        if len(stderr) > _MAX_SUBPROCESS_STDERR
        else ""
    )
    return (
        *notes,
        f"Captured subprocess stderr{suffix}: {stderr[-_MAX_SUBPROCESS_STDERR:]!r}",
    )


def _snapshot_exception(
    exception_type: type[BaseException],
    exception: BaseException,
    traceback: TracebackType | None,
    *,
    depth: int,
    seen: set[int],
) -> ExceptionDiagnostic:
    if (
        depth >= _MAX_EXCEPTION_DEPTH
        or id(exception) in seen
        or len(seen) >= _MAX_EXCEPTION_NODES
    ):
        return ExceptionDiagnostic(
            frames=(),
            message=_safe_string(exception),
            qualified_type_name=_qualified_type_name(exception_type),
            type_name=exception_type.__name__,
        )

    seen.add(id(exception))
    # Read the stored links rather than a subclass's view of the exception graph.
    cause = cast(
        "BaseException | None", BaseException.__dict__["__cause__"].__get__(exception)
    )
    context = cast(
        "BaseException | None", BaseException.__dict__["__context__"].__get__(exception)
    )
    suppress_context = cast(
        "bool", BaseException.__dict__["__suppress_context__"].__get__(exception)
    )
    grouped = (
        group_children(cast("BaseExceptionGroup[BaseException]", exception))
        if issubclass(type(exception), BaseExceptionGroup)
        else ()
    )

    def snapshot_related(related: BaseException) -> ExceptionDiagnostic:
        related_traceback = cast(
            "TracebackType | None",
            BaseException.__dict__["__traceback__"].__get__(related),
        )
        return _snapshot_exception(
            type(related), related, related_traceback, depth=depth + 1, seen=seen
        )

    # The same exception may be both a group member and the suppressed context.
    # Give visible branches first access to the full snapshot, not just its stub.
    cause_snapshot = snapshot_related(cause) if cause is not None else None
    context_is_visible = cause is None and not suppress_context
    context_snapshot = (
        snapshot_related(context)
        if context is not None and context_is_visible
        else None
    )
    member_snapshots = tuple(
        snapshot_related(member) for member in grouped[:_MAX_EXCEPTION_GROUP_MEMBERS]
    )
    if context is not None and not context_is_visible:
        context_snapshot = snapshot_related(context)

    return ExceptionDiagnostic(
        frames=_snapshot_frames(traceback),
        message=_safe_string(exception),
        qualified_type_name=_qualified_type_name(exception_type),
        type_name=exception_type.__name__,
        assertion=(
            snapshot_assertion_failure(cast("AssertionFailure", exception))
            if issubclass(type(exception), AssertionFailure)
            else None
        ),
        cause=cause_snapshot,
        context=context_snapshot,
        exceptions=member_snapshots,
        notes=_exception_notes(exception, traceback),
        suppress_context=suppress_context,
    )


def snapshot_exception(
    exception_type: type[BaseException],
    exception: BaseException,
    traceback: TracebackType | None,
) -> ExceptionDiagnostic:
    """Snapshot one exception and register its traceback for local debugging."""
    diagnostic = _snapshot_exception(
        exception_type,
        exception,
        traceback,
        depth=0,
        seen=set(),
    )
    if traceback is not None:
        if (store := _live_diagnostic_store.get()) is not None:
            store.tracebacks[id(diagnostic)] = traceback
        else:
            traceback_module.clear_frames(traceback)
    return diagnostic


def append_diagnostic_notes(
    diagnostic: ExceptionDiagnostic, notes: tuple[str, ...]
) -> ExceptionDiagnostic:
    """Add framework notes without mutating the exception or losing its PDB frame."""
    updated = replace(diagnostic, notes=(*diagnostic.notes, *notes))
    if (store := _live_diagnostic_store.get()) is not None and (
        traceback := store.tracebacks.pop(id(diagnostic), None)
    ) is not None:
        store.tracebacks[id(updated)] = traceback
    return updated


@dataclass
class LiveDiagnosticStore:
    """Private run-local live state retained only until local PDB completes."""

    tracebacks: dict[int, TracebackType] = field(default_factory=dict)

    def traceback_for(self, diagnostic: ExceptionDiagnostic) -> TracebackType | None:
        return self.tracebacks.get(id(diagnostic))


_live_diagnostic_store: ContextVar[LiveDiagnosticStore | None] = ContextVar(
    "snektest_live_diagnostic_store", default=None
)


@contextmanager
def use_live_diagnostic_store(
    store: LiveDiagnosticStore,
) -> Generator[LiveDiagnosticStore]:
    """Retain live traceback state privately for one local execution run."""
    token = _live_diagnostic_store.set(store)
    try:
        yield store
    finally:
        _live_diagnostic_store.reset(token)
