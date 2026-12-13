"""Run-local state for optional native typing contracts."""

lazy from collections.abc import Generator
lazy from contextlib import contextmanager
lazy from contextvars import ContextVar
lazy from pathlib import Path

_configuration: ContextVar[Path | None] = ContextVar(
    "typing_configuration", default=None
)


def current_typing_configuration() -> Path | None:
    return _configuration.get()


@contextmanager
def typing_configuration(path: Path | None) -> Generator[None]:
    """Scope one explicit native ty configuration to a run/worker incarnation."""
    token = _configuration.set(path.resolve() if path is not None else None)
    try:
        yield
    finally:
        _configuration.reset(token)
