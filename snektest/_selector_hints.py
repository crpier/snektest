"""Bounded, advisory corrections for misses in one already-imported test file."""

lazy from collections.abc import Iterable
lazy from itertools import islice
lazy from types import FunctionType, ModuleType

lazy from snektest._rerun import selector_command
lazy from snektest.declarations import CaseRegistrar
lazy from snektest.models import MAX_PARAMETER_CASES, FilterItem
lazy from snektest.utils import PARAMS_ATTR_NAME, is_test_function

_MAX_BINDINGS = 2_048
_MAX_TOKEN = 96
_TWO_EDIT_MIN_LENGTH = 8
_MAX_NOTE = 1_000  # Stay within the short console renderer's field limit.
_MAX_DISTANCE_WORK = 2_000_000
_MAX_MATCHES = 3


def _declarations(module: ModuleType | None) -> dict[str, object | None]:
    # Don't repeat ordinary discovery's isinstance checks on arbitrary module
    # values: a user object can implement __class__. Only inspect trusted types.
    if type(module) is not ModuleType:
        return {}
    namespace = vars(module)
    if len(namespace) > _MAX_BINDINGS:
        return {}
    owner = namespace.get("__name__")
    if type(owner) is not str:
        return {}
    result: dict[str, object | None] = {}
    for value in namespace.values():
        if type(value) is FunctionType:
            func = value
        elif type(value) is CaseRegistrar:
            func = getattr(value, "_function", None)
        else:
            continue
        if type(func) is not FunctionType or not is_test_function(value):
            continue
        if type(func.__module__) is not str or type(func.__name__) is not str:
            # Can't prove uniqueness if equality can be overridden.
            return {}
        name = func.__name__
        if len(name) <= _MAX_TOKEN and func.__module__ == owner:
            result[name] = None if name in result else value
    return result


def _case_keys(declaration: object) -> list[str] | None:
    # Inspect the underlying dictionaries, not an arbitrary mapping wrapped
    # by a proxy. Don't hash any user-supplied key or touch invocation values.
    invocations: object
    if type(declaration) is FunctionType:
        invocations = getattr(declaration, PARAMS_ATTR_NAME, None)
    elif type(declaration) is CaseRegistrar:
        invocations = getattr(declaration, "_registrations", None)
    else:
        return None
    if type(invocations) is not dict or len(invocations) > MAX_PARAMETER_CASES:
        return None
    keys: list[str] = []
    for key in invocations:
        if type(key) is not str:
            return None
        keys.append(key)
    return keys


def _distance(left: str, right: str) -> int:
    """Edit distance with one operation for swapping adjacent characters."""
    previous: list[int] = list(range(len(right) + 1))
    before_previous = previous
    for i, char in enumerate(left, 1):
        row: list[int] = [i]
        for j, other in enumerate(right, 1):
            cost = min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (char != other))
            if i > 1 and j > 1 and char == right[j - 2] and left[i - 2] == other:
                cost = min(cost, before_previous[j - 2] + 1)
            row.append(cost)
        before_previous, previous = previous, row
    return previous[-1]


def _closest(
    query: str,
    candidates: Iterable[tuple[str, object]],
    *,
    required_id: str | None,
) -> list[str]:
    if not query or len(query) > _MAX_TOKEN or not query.isprintable():
        return []
    cutoff = 1 if len(query) < _TWO_EDIT_MIN_LENGTH else 2
    work = _MAX_DISTANCE_WORK
    keys_left = MAX_PARAMETER_CASES
    best: list[tuple[int, str]] = []
    for candidate, declaration in candidates:
        if (
            not candidate
            or len(candidate) > _MAX_TOKEN
            or abs(len(query) - len(candidate)) > cutoff
            or not candidate.isprintable()
        ):
            continue
        work -= len(query) * len(candidate)
        if work < 0:
            return []  # Don't guess from a partial inventory.
        distance = _distance(query, candidate)
        if not 0 < distance <= cutoff:
            continue
        if required_id is not None:
            keys = _case_keys(declaration)
            if keys is None:
                continue
            keys_left -= len(keys)
            if keys_left < 0:
                return []
            if required_id not in keys:
                continue
        best.append((distance, candidate))
        best.sort()
        del best[_MAX_MATCHES:]
    return [candidate for _, candidate in best]


def _note(label: str, selector: str, prefix: tuple[str, ...] = ()) -> str | None:
    if len(selector) > _MAX_NOTE or not selector.isprintable():
        return None
    note = label + selector_command(prefix, selector)
    return note if len(note) <= _MAX_NOTE else None


def selector_notes(
    filter_item: FilterItem,
    path: str,
    module: ModuleType | None,
    indexed: Iterable[tuple[str, object | None]] | None,
    *,
    missing_function: bool,
) -> list[str]:
    """Suggest only selectors from the same file, without loading anything else."""
    function = filter_item.function_name
    if function is None or len(path) > _MAX_NOTE or not path.isprintable():
        return []
    declarations = (
        _declarations(module)
        if indexed is None
        else dict(islice(indexed, _MAX_BINDINGS + 1))
    )
    if len(declarations) > _MAX_BINDINGS:
        declarations.clear()
    params = filter_item.params
    if missing_function:
        names = (
            (name, declaration)
            for name, declaration in declarations.items()
            if declaration is not None
            and len(name) <= _MAX_TOKEN
            and name.isidentifier()
        )
        required_id = "" if filter_item.exact and params is None else params
        matched_names = (
            []
            if params is not None
            and (len(params) > _MAX_TOKEN or not params.isprintable())
            else _closest(function, names, required_id=required_id)
        )
        suffix = f"[{params}]" if matched_names and params is not None else ""
        matches = (f"{path}::{name}{suffix}" for name in matched_names)
        fallback = _note("List tests: ", path, ("--collect-only", "--no-mark"))
    else:
        if params is None or (
            function in declarations and declarations[function] is None
        ):
            return []  # The exact function is ambiguous; no runnable case hint.
        keys = _case_keys(declarations.get(function)) or ()
        base = f"{path}::{function}"
        matches = (
            f"{base}[{key}]"
            for key in _closest(params, ((key, None) for key in keys), required_id=None)
        )
        fallback = _note("List cases: ", base, ("--collect-only", "--no-mark"))
    notes = [
        note
        for match in matches
        if (note := _note("Did you mean: ", match)) is not None
    ]
    return notes or ([fallback] if fallback is not None else [])
