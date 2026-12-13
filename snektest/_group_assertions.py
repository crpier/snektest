"""Assertions on the immediate members of an exception group."""

lazy from collections.abc import Iterator
lazy from types import TracebackType
lazy from typing import Self, cast, overload

lazy from snektest._exception_groups import group_children, walk_group_members
lazy from snektest.models import AssertionFailure, BadRequestError

type _Expected = tuple[type[Exception], ...]


def _validate_expected(expected: _Expected) -> None:
    if not expected or any(
        not issubclass(type(cls), type) or not issubclass(cls, Exception)
        for cls in expected
    ):
        msg = "Expected one or more Exception classes"
        raise BadRequestError(msg)


class _Slots:
    """Interchangeable expected slots, tracking occupants by actual type identity."""

    def __init__(self) -> None:
        self.remaining = 0
        self.members: dict[int, list[int]] = {}


class _Matching:
    def __init__(
        self, expected: _Expected, children: tuple[BaseException, ...]
    ) -> None:
        self.slots: dict[int, _Slots] = {}
        for cls in expected:
            key = id(cls)
            if key not in self.slots:
                self.slots[key] = _Slots()
            self.slots[key].remaining += 1

        self.types = [type(child) for child in children]
        self.assigned: list[int | None] = [None] * len(children)

    def _choices(self, cls: type[BaseException]) -> Iterator[tuple[int, _Slots]]:
        # Walk the real MRO on demand rather than building a compatibility matrix
        # or consulting subclass hooks, equality, or metaclass overrides.
        mro = cast("tuple[type[object], ...]", type.__dict__["__mro__"].__get__(cls))
        nested = issubclass(cls, BaseExceptionGroup)
        for base in mro:
            key = id(base)
            slot = self.slots.get(key)
            if slot is not None and (not nested or issubclass(base, ExceptionGroup)):
                yield key, slot

    def match(self) -> None:
        blocked: set[int] = set()
        for child, cls in enumerate(self.types):
            kind = id(cls)
            if kind in blocked:
                continue
            for key, slot in self._choices(cls):
                if slot.remaining:
                    slot.remaining -= 1
                    slot.members.setdefault(kind, []).append(child)
                    self.assigned[child] = key
                    break
            else:
                if not self._augment(child, kind):
                    # No path out of this saturated component. Later successful
                    # augmentations cannot end here or change its assignments.
                    blocked.add(kind)

    def _augment(self, start: int, kind: int) -> bool:
        # Search the alternating graph by actual type and expected slot type.
        # One occupant per actual type suffices: they have identical edges.
        queue = [start]
        seen = {kind}
        parents: dict[int, int] = {}
        for child in queue:
            for key, slot in self._choices(self.types[child]):
                if key in parents:
                    continue
                parents[key] = child
                if slot.remaining:
                    self._move_along_path(key, parents)
                    return True
                for occupant_kind, members in slot.members.items():
                    if occupant_kind not in seen:
                        seen.add(occupant_kind)
                        queue.append(members[-1])
        return False

    def _move_along_path(self, key: int, parents: dict[int, int]) -> None:
        self.slots[key].remaining -= 1
        while True:
            child = parents[key]
            kind = id(self.types[child])
            self.slots[key].members.setdefault(kind, []).append(child)
            previous = self.assigned[child]
            self.assigned[child] = key
            if previous is None:
                return
            members = self.slots[previous].members[kind]
            members.pop()
            if not members:
                del self.slots[previous].members[kind]
            key = previous


_PREVIEW_LIMIT = 6
_NAME_LIMIT = 80


def _name(cls: type[object]) -> str:
    name = type.__dict__["__name__"].__get__(cls)
    # A class name can be a str subclass; use the built-in slice directly.
    prefix = cast("str", str.__getitem__(name, slice(_NAME_LIMIT + 1)))
    return prefix if len(prefix) <= _NAME_LIMIT else prefix[:_NAME_LIMIT] + "…"


def _preview(items: list[str], total: int) -> str:
    text = ", ".join(items)
    return f"{text}, … (+{total - len(items)} more)" if total > len(items) else text


def _membership_failure(
    expected: _Expected, children: tuple[BaseException, ...], matching: _Matching
) -> AssertionFailure:
    parts = []
    missing_count = sum(slot.remaining for slot in matching.slots.values())
    if missing_count:
        remaining = {key: slot.remaining for key, slot in matching.slots.items()}
        missing = []
        for cls in expected:
            key = id(cls)
            if remaining[key]:
                missing.append(_name(cls))
                remaining[key] -= 1
                if len(missing) == _PREVIEW_LIMIT:
                    break
        parts.append(f"Missing: {_preview(missing, missing_count)}")

    unexpected = []
    unexpected_count = 0
    nested = False
    for position, (child, key) in enumerate(
        zip(children, matching.assigned, strict=True), start=1
    ):
        if key is None:
            unexpected_count += 1
            cls = type(child)
            if len(unexpected) < _PREVIEW_LIMIT:
                unexpected.append(f"#{position} {_name(cls)}")
            nested = nested or issubclass(cls, BaseExceptionGroup)
    if unexpected_count:
        parts.append(f"Unexpected: {_preview(unexpected, unexpected_count)}")
    if nested:
        parts.append(
            "Nested groups require an explicit ExceptionGroup class or subclass"
        )
    return AssertionFailure("; ".join(parts))


def _check_members(group: object, expected: _Expected) -> tuple[Exception, ...]:
    if not issubclass(type(group), ExceptionGroup):
        actual = "no exception" if group is None else _name(type(group))
        cause = (
            cast("BaseException", group)
            if issubclass(type(group), BaseException)
            else None
        )
        msg = f"Expected an ExceptionGroup, got {actual}"
        raise AssertionFailure(msg) from cause

    original = cast("BaseExceptionGroup[BaseException]", group)
    children = group_children(original)
    matching = _Matching(expected, children)
    matching.match()
    if len(children) != len(expected) or any(key is None for key in matching.assigned):
        raise _membership_failure(expected, children, matching) from original

    # Fill identical expected slots in the order their members arrived.
    ordered: dict[int, list[Exception]] = {}
    for child, key in zip(children, matching.assigned, strict=True):
        # Every matched child is a nominal subclass of its Exception slot.
        ordered.setdefault(cast("int", key), []).append(cast("Exception", child))
    members = {key: iter(items) for key, items in ordered.items()}
    return tuple(next(members[id(cls)]) for cls in expected)


class _GroupCapture[Members: tuple[Exception, ...]]:
    def __init__(self, expected: _Expected) -> None:
        self._expected = expected
        self._entered = False
        self._exceptions: tuple[Exception, ...] | None = None
        self._exception: ExceptionGroup[Exception] | None = None

    def __enter__(self) -> Self:
        if self._entered:
            msg = "assert_raises_group contexts are single-use"
            raise BadRequestError(msg)
        self._entered = True
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        exc: BaseException | None,
        _traceback: TracebackType | None,
    ) -> bool:
        if exc is not None:
            if not issubclass(type(exc), Exception):
                return False
            # The constructor can accept a child whose __class__ pretends to be
            # an Exception. Do not mask control flow, even in a matched subgroup.
            if issubclass(type(exc), BaseExceptionGroup) and any(
                not issubclass(type(member), Exception)
                for member in walk_group_members(
                    cast("BaseExceptionGroup[BaseException]", exc)
                )
            ):
                return False
        self._exceptions = _check_members(exc, self._expected)
        self._exception = cast("ExceptionGroup[Exception]", exc)
        return True

    @property
    def exceptions(self) -> Members:
        """The original immediate members, in expected argument order."""
        if self._exceptions is None:
            msg = "Access exceptions only after a successful match"
            raise BadRequestError(msg)
        return cast("Members", self._exceptions)

    @property
    def exception(self) -> ExceptionGroup[Exception]:
        """The original, unmodified exception group."""
        if self._exception is None:
            msg = "Access exception only after a successful match"
            raise BadRequestError(msg)
        return self._exception


@overload
def assert_raises_group[E1: Exception](e1: type[E1], /) -> _GroupCapture[tuple[E1]]: ...


@overload
def assert_raises_group[E1: Exception, E2: Exception](
    e1: type[E1], e2: type[E2], /
) -> _GroupCapture[tuple[E1, E2]]: ...


@overload
def assert_raises_group[E1: Exception, E2: Exception, E3: Exception](
    e1: type[E1], e2: type[E2], e3: type[E3], /
) -> _GroupCapture[tuple[E1, E2, E3]]: ...


@overload
def assert_raises_group[E1: Exception, E2: Exception, E3: Exception, E4: Exception](
    e1: type[E1], e2: type[E2], e3: type[E3], e4: type[E4], /
) -> _GroupCapture[tuple[E1, E2, E3, E4]]: ...


@overload
def assert_raises_group[
    E1: Exception,
    E2: Exception,
    E3: Exception,
    E4: Exception,
    E5: Exception,
](
    e1: type[E1], e2: type[E2], e3: type[E3], e4: type[E4], e5: type[E5], /
) -> _GroupCapture[tuple[E1, E2, E3, E4, E5]]: ...


@overload
def assert_raises_group[
    E1: Exception,
    E2: Exception,
    E3: Exception,
    E4: Exception,
    E5: Exception,
    E6: Exception,
](
    e1: type[E1],
    e2: type[E2],
    e3: type[E3],
    e4: type[E4],
    e5: type[E5],
    e6: type[E6],
    /,
) -> _GroupCapture[tuple[E1, E2, E3, E4, E5, E6]]: ...


@overload
def assert_raises_group[E: Exception](
    first: type[E], /, *rest: type[E]
) -> _GroupCapture[tuple[E, ...]]: ...


def assert_raises_group(
    *expected: type[Exception],
) -> _GroupCapture[tuple[Exception, ...]]:
    """Capture an ExceptionGroup whose immediate members match the expected types."""
    _validate_expected(expected)
    return _GroupCapture(expected)


@overload
def assert_group_members[E1: Exception](
    group: ExceptionGroup[Exception], e1: type[E1], /
) -> tuple[E1]: ...


@overload
def assert_group_members[E1: Exception, E2: Exception](
    group: ExceptionGroup[Exception], e1: type[E1], e2: type[E2], /
) -> tuple[E1, E2]: ...


@overload
def assert_group_members[E1: Exception, E2: Exception, E3: Exception](
    group: ExceptionGroup[Exception], e1: type[E1], e2: type[E2], e3: type[E3], /
) -> tuple[E1, E2, E3]: ...


@overload
def assert_group_members[E1: Exception, E2: Exception, E3: Exception, E4: Exception](
    group: ExceptionGroup[Exception],
    e1: type[E1],
    e2: type[E2],
    e3: type[E3],
    e4: type[E4],
    /,
) -> tuple[E1, E2, E3, E4]: ...


@overload
def assert_group_members[
    E1: Exception,
    E2: Exception,
    E3: Exception,
    E4: Exception,
    E5: Exception,
](
    group: ExceptionGroup[Exception],
    e1: type[E1],
    e2: type[E2],
    e3: type[E3],
    e4: type[E4],
    e5: type[E5],
    /,
) -> tuple[E1, E2, E3, E4, E5]: ...


@overload
def assert_group_members[
    E1: Exception,
    E2: Exception,
    E3: Exception,
    E4: Exception,
    E5: Exception,
    E6: Exception,
](
    group: ExceptionGroup[Exception],
    e1: type[E1],
    e2: type[E2],
    e3: type[E3],
    e4: type[E4],
    e5: type[E5],
    e6: type[E6],
    /,
) -> tuple[E1, E2, E3, E4, E5, E6]: ...


@overload
def assert_group_members[E: Exception](
    group: ExceptionGroup[Exception], first: type[E], /, *rest: type[E]
) -> tuple[E, ...]: ...


def assert_group_members(
    group: ExceptionGroup[Exception], /, *expected: type[Exception]
) -> tuple[Exception, ...]:
    """Match every immediate member, returning them in expected argument order."""
    _validate_expected(expected)
    return _check_members(group, expected)
