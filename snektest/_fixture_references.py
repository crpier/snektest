"""Best-effort navigation from collected Python bodies to fixture declarations."""

from __future__ import annotations

lazy from collections.abc import Iterator
lazy from dataclasses import dataclass
lazy from dis import Instruction, get_instructions
lazy from pathlib import Path
lazy from types import CodeType, FunctionType, ModuleType
lazy from weakref import ReferenceType

lazy from snektest.decorators import _FIXTURE_REGISTRATION, _FixtureRegistration

_MAX_HINTS = 16
_MAX_ATTRIBUTES = 4
_MAX_FUNCTION_WORK = 16_384
_MAX_NAMESPACE_SIZE = 8_192
_MAX_REFERENCE_TEXT = 4_096
_MAX_COLLECTION_WORK = 1_048_576
_MODULE_SPECIAL = frozenset(vars(ModuleType)) | frozenset(vars(object))
_ADAPTER_MODULES = {"snektest.decorators", "snektest.schema", "snektest.type_contracts"}

type _Registered = tuple[FunctionType, _FixtureRegistration]


@dataclass(frozen=True, slots=True)
class FixtureReference:
    name: str
    scope: str
    path: Path
    line: int
    via: str | None


class FixtureReferences:
    """Share bounded reference and namespace snapshots within one collection."""

    def __init__(self) -> None:
        self._remaining = _MAX_COLLECTION_WORK
        self._namespaces: dict[int, tuple[dict[str, object], dict[str, object]]] = {}
        self._direct_cache: dict[FunctionType, tuple[_Registered, ...]] = {}
        self._test_cache: dict[FunctionType, tuple[FixtureReference, ...]] = {}

    def _namespace(self, source: dict[str, object]) -> dict[str, object]:
        if type(source) is not dict:
            return {}
        key = id(source)
        cached = self._namespaces.get(key)
        if cached is not None:
            return cached[1]
        if len(source) > _MAX_NAMESPACE_SIZE or not self._spend(len(source) + 1):
            return {}
        # Never subscript the source: in CPython 3.15 that can realize a lazy
        # import. Copy only exact string keys so lookup cannot call user equality.
        try:
            values = {
                name: value for name, value in source.items() if type(name) is str
            }
        except RuntimeError:  # A background thread may have changed the dict.
            return {}
        self._namespaces[key] = (source, values)  # Keep the id alive.
        return values

    def _spend(self, amount: int) -> bool:
        if amount > self._remaining:
            return False
        self._remaining -= amount
        return True

    def _instructions(self, code: CodeType) -> tuple[Instruction, ...]:
        size = len(code.co_code) + len(code.co_consts)
        if size > _MAX_FUNCTION_WORK or code.co_nlocals > _MAX_FUNCTION_WORK:
            return ()
        groups = (code.co_names, code.co_varnames, code.co_cellvars, code.co_freevars)
        size += sum(map(len, groups))
        if size > _MAX_FUNCTION_WORK or not self._spend(size):
            return ()
        text_size = 0
        for names in groups:
            for name in names:
                if (
                    type(name) is not str
                    or len(name) > _MAX_FUNCTION_WORK - size - text_size
                ):
                    return ()
                text_size += len(name)
        if not self._spend(text_size):
            return ()
        try:
            # dis formats operands even when only argval is needed. A manufactured
            # code object can contain arbitrary constants with repr hooks.
            clean = code.replace(
                co_consts=(None,) * len(code.co_consts), co_linetable=b""
            )
            return tuple(get_instructions(clean, adaptive=False))
        except Exception:
            # Unsupported or manufactured bytecode need not yield navigation hints.
            return ()

    def _registration(self, function: FunctionType) -> _Registered | None:
        entry = self._namespace(function.__dict__).get(_FIXTURE_REGISTRATION)
        if (
            type(entry) is _FixtureRegistration
            and type(entry.wrapper) is ReferenceType
            and entry.wrapper() is function
            and type(entry.name) is str
            and type(entry.scope) is str
            and type(entry.filename) is str
            and len(entry.filename) + len(entry.name) <= _MAX_REFERENCE_TEXT
            and type(entry.line) is int
            and entry.line > 0
        ):
            return function, entry
        return None

    def _resolve(
        self, namespace: dict[str, object], parts: tuple[str, ...]
    ) -> _Registered | None:
        value = namespace.get(parts[0])
        for name in parts[1:]:
            if type(value) is not ModuleType or name in _MODULE_SPECIAL:
                break
            # An exact module's __dict__ is a built-in descriptor. Do not look
            # up the consumer attribute on that module (PEP 562 or lazy import).
            value = self._namespace(value.__dict__).get(name)
        if type(value) is FunctionType:
            return self._registration(value)
        return None

    def _direct(self, function: FunctionType) -> tuple[_Registered, ...]:
        cached = self._direct_cache.get(function)
        if cached is not None:
            return cached
        if not self._spend(1):
            return ()
        namespace = self._namespace(function.__globals__)
        module = namespace.get("__name__")
        # Never descend through property, schema, or typing adapters.
        if not namespace or (type(module) is str and module in _ADAPTER_MODULES):
            self._direct_cache[function] = ()
            return ()
        found: dict[FunctionType, _Registered] = {}
        for parts in _reference_paths(self._instructions(function.__code__)):
            reference = self._resolve(namespace, parts)
            if reference is not None:
                found.setdefault(reference[0], reference)
            if len(found) == _MAX_HINTS:
                break
        result = tuple(found.values())
        self._direct_cache[function] = result
        return result

    def for_test(self, function: object) -> tuple[FixtureReference, ...]:
        if type(function) is not FunctionType:
            return ()
        cached = self._test_cache.get(function)
        if cached is not None:
            return cached
        roots = self._direct(function)
        if not roots:
            return ()
        seen = {wrapper for wrapper, _ in roots}
        # Expanding the queue in place gives breadth-first order, with all
        # direct roots first and the first discovered immediate parent as via.
        pending: list[tuple[_FixtureRegistration, str | None]] = [
            (entry, None) for _, entry in roots
        ]
        for parent, _ in pending:
            if len(pending) == _MAX_HINTS:
                break
            if type(parent.body) is not FunctionType:
                continue
            for wrapper, child in self._direct(parent.body):
                if wrapper in seen:
                    continue
                seen.add(wrapper)
                pending.append((child, parent.name))
                if len(pending) == _MAX_HINTS:
                    break
        result = tuple(
            FixtureReference(
                entry.name, entry.scope, Path(entry.filename), entry.line, via
            )
            for entry, via in pending
        )
        self._test_cache[function] = result
        return result


def _reference_paths(
    instructions: tuple[Instruction, ...],
) -> Iterator[tuple[str, ...]]:
    written_globals = {
        step.argval
        for step in instructions
        if step.opname in {"STORE_GLOBAL", "DELETE_GLOBAL"}
    }
    written_attrs = {
        step.argval
        for step in instructions
        if step.opname in {"STORE_ATTR", "DELETE_ATTR"}
    }
    for index, step in enumerate(instructions):
        name = step.argval
        if (
            step.opname != "LOAD_GLOBAL"
            or type(name) is not str
            or name in written_globals
        ):
            continue
        parts = [name]
        for attribute in instructions[index + 1 : index + 1 + _MAX_ATTRIBUTES]:
            name = attribute.argval
            if (
                attribute.opname != "LOAD_ATTR"
                or attribute.is_jump_target
                or type(name) is not str
                or name in written_attrs
            ):
                break
            parts.append(name)
        yield tuple(parts)
