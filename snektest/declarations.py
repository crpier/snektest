"""Public declarations for individual tests and explicitly named test cases."""

lazy import sys
lazy from annotationlib import Format
lazy from collections.abc import Callable, Generator, Mapping
lazy from contextlib import contextmanager
lazy from contextvars import ContextVar
lazy from dataclasses import dataclass, field
lazy from inspect import Signature, isfunction, signature
lazy from types import FrameType, FunctionType, MappingProxyType, ModuleType
lazy from typing import Any, Protocol, overload

lazy from snektest.annotations import Coroutine
lazy from snektest.decorators import (
    Marker,
    _normalize_markers,
    _normalize_mutex,
    _normalize_outcome_reason,
)
lazy from snektest.models import (
    CASE_ID_DELIMITERS,
    MAX_PARAMETER_CASES,
    BadRequestError,
)
lazy from snektest.utils import mark_test_declaration, mark_test_function

type _PlainTest = Callable[[], Coroutine[None] | None]


class _TestDecorator(Protocol):
    def __call__[F: _PlainTest](self, function: F, /) -> F: ...


class _CasesDecorator(Protocol):
    def __call__[**P](
        self, function: Callable[P, Coroutine[None] | None], /
    ) -> CaseRegistrar[P]: ...


@dataclass(frozen=True, slots=True)
class CaseRegistration:
    """One validated invocation, preserving the original argument objects."""

    args: tuple[object, ...]
    kwargs: Mapping[str, object] | None
    line: int


@dataclass
class _ModuleRegistration:
    namespace: dict[str, Any]
    registrars: list[CaseRegistrar[...]] = field(default_factory=list)


_active_import = ContextVar[_ModuleRegistration | None](
    "snektest_case_import", default=None
)


@contextmanager
def registering_cases(module: ModuleType) -> Generator[None]:
    """Freeze this module's registrations on import exit, including early siblings."""
    registration = _ModuleRegistration(vars(module))
    token = _active_import.set(registration)
    try:
        yield
    finally:
        _active_import.reset(token)
        for registrar in registration.registrars:
            registrar._freeze()  # noqa: SLF001 -- loader lifecycle, not public API
    for registrar in registration.registrars:
        registrar._require_rows(module)  # noqa: SLF001 -- loader lifecycle


def _test_signature(function: FunctionType) -> Signature:
    try:
        # eval_str=False alone does not prevent PEP 649 annotations from being
        # evaluated: request their textual form even for non-string annotations.
        return signature(function, annotation_format=Format.STRING)
    except (TypeError, ValueError) as exc:
        msg = f"Cannot inspect the signature of `{function.__qualname__}`: {exc}"
        raise BadRequestError(msg) from exc


def _in_module_body(frame: FrameType, namespace: dict[str, Any]) -> bool:
    # Also permits a module-local registration helper invoked during import.
    current: FrameType | None = frame
    while current is not None:
        if current.f_globals is namespace and current.f_code.co_name == "<module>":
            return True
        current = current.f_back
    return False


class CaseRegistrar[**P]:
    """Named case registration API; the registrar itself is not callable."""

    def __init__(self, function: Callable[P, Coroutine[None] | None]) -> None:
        if not isfunction(function):
            msg = "@cases must decorate a Python function"
            raise BadRequestError(msg)
        self._function = function
        self._signature = _test_signature(function)
        self._name = function.__qualname__
        self._registrations: dict[str, CaseRegistration] = {}
        self._frozen = False
        module = sys.modules.get(function.__module__)
        self._namespace = function.__globals__ if module is None else vars(module)
        active = _active_import.get()
        if active is not None and self._namespace is active.namespace:
            active.registrars.append(self)

    def _freeze(self) -> None:
        self._frozen = True

    def _require_rows(self, module: ModuleType) -> None:
        if not self._registrations:
            filename = getattr(module, "__file__", None) or module.__name__
            msg = f"@cases test `{self._name}` in {filename} must register at least one case"
            raise BadRequestError(msg)

    def case(self, case_id: str, /, *args: P.args, **kwargs: P.kwargs) -> None:
        """Register one invocation using the original function's call signature."""
        if not isinstance(case_id, str):
            msg = f"Case IDs for `{self._name}` must be non-empty strings"
            raise BadRequestError(msg)
        case_id = str.__str__(case_id)
        label = f"Case {case_id!r} of `{self._name}`"
        caller = sys._getframe(1)  # noqa: SLF001 -- exact caller ownership and line
        if caller.f_globals is not self._namespace:
            msg = f"{label} must be registered in its declaring module"
            raise BadRequestError(msg)
        if self._frozen or not _in_module_body(caller, self._namespace):
            msg = f"{label} cannot be registered after module import"
            raise BadRequestError(msg)
        if not case_id:
            msg = f"{label} must have a non-empty string ID"
            raise BadRequestError(msg)
        if any(token in case_id for token in CASE_ID_DELIMITERS):
            msg = f"{label} has an ambiguous ID; IDs must not contain `, `, `[` or `]`"
            raise BadRequestError(msg)
        if case_id in self._registrations:
            msg = f"Duplicate case ID {case_id!r} for `{self._name}`"
            raise BadRequestError(msg)
        if len(self._registrations) >= MAX_PARAMETER_CASES:
            msg = f"{label} exceeds the maximum of {MAX_PARAMETER_CASES} cases per test"
            raise BadRequestError(msg)
        try:
            _ = self._signature.bind(*args, **kwargs)
        except TypeError as exc:
            msg = f"{label} does not match the test signature: {exc}"
            raise BadRequestError(msg) from exc
        # Store raw arguments: this preserves omitted defaults and Python call
        # semantics without copying, inspecting, or reordering arbitrary values.
        self._registrations[case_id] = CaseRegistration(
            args, MappingProxyType(kwargs) if kwargs else None, caller.f_lineno
        )


def unpack_case_registrar(
    value: object,
) -> tuple[FunctionType, Mapping[str, CaseRegistration]] | None:
    """Return collector-only data without exposing a callable on the case API."""
    if not isinstance(value, CaseRegistrar):
        return None
    return (
        value._function,  # noqa: SLF001 -- collector-only access
        MappingProxyType(value._registrations),  # noqa: SLF001 -- immutable view
    )


@overload
def test[F: _PlainTest](function: F, /) -> F: ...


@overload
def test(
    *, mark: Marker | None = None, mutex: str | None = None, xfail: str | None = None
) -> _TestDecorator: ...


def test[F: _PlainTest](
    function: F | None = None,
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
    xfail: str | None = None,
) -> F | _TestDecorator:
    """Declare a test that can be called without arguments."""
    markers = _normalize_markers(mark)
    normalized_mutex = _normalize_mutex(mutex)
    reason = None if xfail is None else _normalize_outcome_reason(xfail)

    def decorate[G: _PlainTest](func: G, /) -> G:
        if not isfunction(func):
            msg = "@test must decorate a Python function; use @cases for named cases"
            raise BadRequestError(msg)
        try:
            _ = _test_signature(func).bind()
        except TypeError as exc:
            msg = f"@test `{func.__qualname__}` must be callable without arguments: {exc}; use @cases to pass arguments"
            raise BadRequestError(msg) from exc
        mark_test_function(func, (), markers, normalized_mutex, reason)
        return func

    return decorate if function is None else decorate(function)


@overload
def cases[**P](
    function: Callable[P, Coroutine[None] | None], /
) -> CaseRegistrar[P]: ...


@overload
def cases(
    *, mark: Marker | None = None, mutex: str | None = None, xfail: str | None = None
) -> _CasesDecorator: ...


def cases[**P](
    function: Callable[P, Coroutine[None] | None] | None = None,
    /,
    *,
    mark: Marker | None = None,
    mutex: str | None = None,
    xfail: str | None = None,
) -> CaseRegistrar[P] | _CasesDecorator:
    """Declare a test whose invocations are registered with `.case(id, ...)`."""
    markers = _normalize_markers(mark)
    normalized_mutex = _normalize_mutex(mutex)
    reason = None if xfail is None else _normalize_outcome_reason(xfail)

    def decorate[**Q](func: Callable[Q, Coroutine[None] | None], /) -> CaseRegistrar[Q]:
        registrar = CaseRegistrar(func)
        mark_test_declaration(registrar, markers, normalized_mutex, reason)
        return registrar

    return decorate if function is None else decorate(function)
