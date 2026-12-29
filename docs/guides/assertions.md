# Assertions Reference

All assertion functions are importable from `snektest`. Where supported, `msg=`
sets a custom failure message.

Assertion argument order is intentional. Pass the observed/computed value first
and the expected/reference value second, following the parameter names in each
signature: `assert_eq(actual, expected)`, `assert_in(member, container)`,
`assert_isinstance(obj, classinfo)`, and `assert_len(obj, expected_length)`.

## Value and Comparison Assertions

- `assert_eq(actual, expected)` — fail if `actual != expected`
- `assert_ne(actual, expected)` — assert that `actual != expected`
- `assert_true(value)` — assert that `value is True`
- `assert_false(value)` — assert that `value is False`
- `assert_is_none(value)` — assert that `value is None`
- `assert_is_not_none(value)` — assert that `value is not None`; returns `value` narrowed to its non-`None` type
- `assert_is(actual, expected)` — assert that `actual is expected`
- `assert_is_not(actual, expected)` — assert that `actual is not expected`
- `assert_lt(actual, expected)` — assert that `actual < expected`
- `assert_gt(actual, expected)` — assert that `actual > expected`
- `assert_le(actual, expected)` — assert that `actual <= expected`
- `assert_ge(actual, expected)` — assert that `actual >= expected`
- `assert_in(member, container)` — assert that `member in container`
- `assert_not_in(member, container)` — assert that `member not in container`
- `assert_isinstance(obj, classinfo)` — assert that `isinstance(obj, classinfo)` is true; `classinfo` may be a tuple of types. When `classinfo` is a single type, returns `obj` narrowed to that type (bind it to narrow for later use; discard with `_ =` for a pure assertion)
- `assert_not_isinstance(obj, classinfo)` — assert that `isinstance(obj, classinfo)` is false
- `assert_len(obj, expected_length)` — assert that `len(obj) == expected_length`

Bind narrowing helpers' return values when using the checked value later. This
both asserts and gives the checker a non-`None` or instance-specific value;
calling a helper without binding its result is not the recommended narrowing
pattern. Discard with `_ = assert_isinstance(value, SomeType)` for a pure check.
Keep the observed/computed value first in subsequent comparisons:

```python
from snektest import assert_eq, assert_is_not_none, assert_isinstance, test


@test(mark="fast")
def test_bound_narrowing_helpers() -> None:
    settings: dict[str, object] = {"suite": "SNEKTEST"}
    configured = assert_is_not_none(settings.get("suite"))
    name = assert_isinstance(configured, str)
    assert_eq(name.lower(), "snektest")
```

## Exception Assertions

**`assert_raises(*expected_exceptions, msg=None, match=None)`** - Assert that code raises an expected exception, optionally matching its message

`match=` accepts a string regex or a compiled `re.Pattern[str]` and uses regex
**search** against `str(exception)`, after checking the exception type. Compiled
flags are preserved; an empty pattern matches any successfully rendered message.
Use anchors for a whole-message regex, `re.escape(...)` for literal text, or
capture the exception and use `assert_eq(str(exc_info.exception), expected)` for
exact equality. Exception notes, causes, and type names are not searched.

`msg=` overrides the assertion's failure message; it does **not** match the raised
exception's text. A message mismatch raises `AssertionFailure` and retains the
original exception as its cause. If `str(exception)` raises, matching also fails
with a safe diagnostic and the original cause; fallback diagnostic text is never
searched. Invalid regexes and bytes patterns raise `BadRequestError` when the
context is constructed, before entering its body.

Use as a context manager; `.exception` remains the original, statically typed
exception after exit:

```python
import re

from snektest import assert_eq, assert_in, assert_isinstance, assert_raises, test


@test(mark="fast")
def test_division_by_zero() -> None:
    with assert_raises(ZeroDivisionError):
        _ = 1 / 0  # ty: ignore[division-by-zero]


@test(mark="fast")
def test_multiple_exception_types() -> None:
    # Can accept multiple exception types
    with assert_raises(ValueError, TypeError):
        _ = int("not a number")


@test(mark="fast")
def test_access_exception() -> None:
    with assert_raises(ValueError, match=r"custom \w+") as exc_info:
        raise ValueError("custom message")

    assert_eq(str(exc_info.exception), "custom message")


@test(mark="fast")
def test_compiled_message_pattern() -> None:
    pattern = re.compile(r"^invalid field: name$", re.IGNORECASE)
    with assert_raises(ValueError, match=pattern, msg="expected a field error"):
        raise ValueError("INVALID FIELD: NAME")


def _parse_port(value: str) -> int:
    try:
        return int(value)
    except ValueError as error:
        message = "invalid port"
        raise RuntimeError(message) from error


@test(mark="fast")
def test_exception_cause() -> None:
    with assert_raises(RuntimeError, msg="port conversion should fail") as caught:
        _ = _parse_port("not-a-number")

    assert_eq(str(caught.exception), "invalid port")
    cause = assert_isinstance(caught.exception.__cause__, ValueError)
    assert_in("not-a-number", str(cause))
```

The cause is a separate exception object: message matching does not search it.
Inspect `.exception.__cause__` explicitly, binding the value returned by
`assert_isinstance` before using it. In the example, `msg="port conversion should
fail"` is only a diagnostic override, not a requirement on the exception text.
Print these patterns with `snektest --example basic`.

## Exception Group Assertions

Use `with assert_raises_group(*expected) as caught:` around code that raises
an `ExceptionGroup`, including around an `async with asyncio.TaskGroup()` block.
For an existing `ExceptionGroup`, use `assert_group_members(group, *expected)`.
Both helpers are available from `snektest` and `snektest.assertions`. They accept
one or more positional `Exception` classes, with no keyword options or
predicates. Invalid expectations such as no classes, `BaseException`,
`asyncio.CancelledError`, or exception instances raise `BadRequestError` before
the context body runs.

Pair every immediate child with a distinct expected slot and fill every slot,
regardless of group order. Nominal subclasses count, and overlapping classes
succeed whenever a complete pairing exists. Repeat a class to require multiple children of that
type. A nested group counts as one child and requires an explicit
`ExceptionGroup` class or subclass; `Exception` cannot match it. To check inside
a nested group, pass that group to `assert_group_members`.

Read `caught.exceptions` and `caught.exception` only after a successful exit
from the single-use context. The former, like the direct helper's return value,
is a tuple of original children in expected argument order. Repeated identical
slots keep their matched children's order from the group; for overlapping
classes, rely only on a valid pairing. `caught.exception` is the original group
with its order and structure unchanged. The tuple has precise positional types
through six classes and a variadic tuple of their inferred union for longer lists.

```python
from snektest import assert_group_members, assert_raises_group, test


class InvalidPort(ValueError):
    def __init__(self, field: str, port: int) -> None:
        super().__init__(f"{field}: invalid port {port}")
        self.field = field


def validate_config(host: str | None, ports: dict[str, int]) -> None:
    problems: list[Exception] = []
    bad_ports = [
        InvalidPort(field, port)
        for field, port in ports.items()
        if not 1 <= port <= 65535
    ]
    if bad_ports:
        problems.append(ExceptionGroup("invalid ports", bad_ports))
    if host is None:
        problems.append(KeyError("host"))
    if problems:
        raise ExceptionGroup("invalid configuration", problems)


@test(mark="fast")
def test_invalid_config() -> None:
    with assert_raises_group(KeyError, ExceptionGroup) as caught:
        validate_config(None, {"public_port": 0, "admin_port": 70000})

    missing_host, port_errors = caught.exceptions
    assert missing_host.args == ("host",)
    assert caught.exception.exceptions[0] is port_errors
    first, second = assert_group_members(port_errors, InvalidPort, InvalidPort)
    assert sorted([first.field, second.field]) == ["admin_port", "public_port"]
```

For duplicates, compare the relevant attributes as a sorted list if their
arrival order does not matter. With async task groups, one task's failure can
cancel its siblings before they raise; assert only the failures the scenario
guarantees. See `snektest --example async` for a single failing child.

No exception in the context, an ordinary exception instead of an `ExceptionGroup`,
or a membership mismatch raises `AssertionFailure`, chained from the original
exception when present. The bounded `Missing` and `Unexpected` lists show types,
with one-based positions for unexpected children and guidance when a subgroup
needs an explicit slot. The matcher does not render exception instances.
Cancellation, interruption, `skip()`, and `xfail()` pass through the context
unchanged, whether raised directly or as part of a group.

## Memory Assertions

**`assert_memory(*, peak_below=None, slope_below=None, rounds=1, warmup=1, backend="tracemalloc")`**
— Assert on a region's memory behavior. Budgets are bytes-as-`int` (no size
strings). At least one of `peak_below` (max transient allocation) or
`slope_below` (per-round leak growth) is required; a budgetless call is a type
error. Budgets are checked on exit, raising `AssertionFailure`. Create a fresh
context for each region, even after a failed entry or exit. Consume `.rounds`
only while the context is active.

For a whole-block peak budget, wrap the region directly. For leak detection,
loop your work over `m.rounds` — a stateful iterator running `warmup + rounds`
iterations. `rounds` must be between 1 and 1000, `warmup` must be non-negative,
and a `slope_below` budget needs `rounds >= 10`. The upper bound limits the
quadratic memory used by the Theil–Sen fit of retained bytes per round
(resistant to a single-round GC spike). `peak_bytes` is the max single-round
peak. `m.peak_bytes` and `m.growth_slope` stay readable after the block for
custom assertions. On a pass, the measured numbers are shown on the result line
(e.g. `peak=1.0MB (<8.0MB)`).

Because tracemalloc is process-global and thread-inclusive, `assert_memory`
measurements cannot nest or overlap across sibling tasks or threads; a competing
entry raises `BadRequestError`. A region in an async test must not `await` or
otherwise yield to the event loop, because unrelated sibling allocations could
contaminate it. A task created inside the region can start a fresh measurement
after the region exits. Collection and imports finish before the measurement baseline.
If tracing is already active, snektest leaves the caller's
tracing depth, live traces, historical peak, and ownership intact. Prior peak
history is then included conservatively in the measured peak rather than reset.

```python
from snektest import assert_memory, test


@test(mark="fast")
def test_peak_allocation_budget() -> None:
    with assert_memory(peak_below=8 * 1024 * 1024):
        payload = bytearray(1024 * 1024)
        del payload


@test(mark="fast")
def test_no_leak_across_rounds() -> None:
    scratch: list[bytearray] = []
    with assert_memory(slope_below=64 * 1024, rounds=20) as m:
        for _ in m.rounds:
            scratch.clear()
            scratch.append(bytearray(32 * 1024))
    _ = m.peak_bytes
    _ = m.growth_slope
```

A budgetless call is rejected by the type checker:

<!-- snektest-doc: expect-type-error=no-matching-overload, skip-run -->
```python
from snektest import assert_memory, test


@test(mark="fast")
def test_needs_a_budget() -> None:
    # Type error: no overload matches a call with neither budget set.
    with assert_memory():
        pass
```

## Unconditional Failure

**`fail(msg=None)`** - Raise an AssertionFailure unconditionally

<!-- snektest-doc: expect-fail -->
```python
from snektest import fail, test


@test(mark="fast")
def test_unreachable() -> None:
    if False:
        pass
    else:
        fail("This code path should never execute")
```
