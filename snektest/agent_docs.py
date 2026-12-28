"""Embedded documentation and examples for coding agents."""

lazy from importlib.resources import files

lazy from snektest.models import BadRequestError

# Each entry pairs an index cue with a complete, independently readable guide.
_TOPIC_GUIDES: dict[str, tuple[str, str]] = {
    "philosophy": (
        "behavior, recovery, isolation, and shared checks",
        """## Testing philosophy

Name the behavior and test it through the smallest boundary that can prove it.
Check the returned result, durable effects, or required absence of effects.
For rejection, check the documented error and what happens next: a rejected
reservation leaves stock unchanged and a valid retry can still consume it.
A call that merely returns or raises does not establish those guarantees.

Keep expected outcomes visible in the body or a typed case row. Fixtures own
resource setup and cleanup; use fresh mutable state per test or case. Share
typed observations (such as a receipt or a balance) before sharing assertions.
Extract a domain comparison when the same stable invariant really recurs;
make its expected inputs explicit and keep scenario-specific checks in the test.
Don't compute the oracle with the production logic you're testing.

Assert what must already be true before waiting for what should happen next.
Only check facts established by the contract or synchronization, and keep the
final result check. See `snektest --agent-docs async` for a publication example.

Start with ordinary tests; add cases for named boundaries, Hypothesis for
invariants across inputs, or schema checks for protocol contracts. None
substitutes for checking an application-specific effect. These are authoring
choices, not runtime rules.

Print `snektest --example basic` and run the rejected reservation selector to
see an error, a preserved effect, and a successful follow-up checked together.
""",
    ),
    "cases": (
        "named rows and selectors",
        """## Named cases and typed registration

Use `@cases` (or configure `mark`, `mutex`, or `xfail`) and register each row
during import, in the declaring module:

```python
from snektest import cases


@cases(mark="fast")
def test_price(name: str, amount: int, *, expected: str, currency: str = "USD") -> None:
    assert f"{name}: {amount} {currency}" == expected


test_price.case("small", name="notebook", amount=2, expected="notebook: 2 USD")
test_price.case("large", "shelf", 200, expected="shelf: 200 EUR", currency="EUR")
```

The first argument is the positional-only ID, so a test argument named `name`
is fine. Every other argument follows the full test signature, including
positional-only, keyword-only, default, and variadic arguments. `ty check`
validates calls against that signature; runtime binding checks the call shape
without evaluating deferred annotations. Register one row for each invocation you want; use a
Python loop for any Cartesian product. Pass immutable data, not fixture calls:
arguments evaluate at import time and aren't copied. Make mutable state in the
body or a function fixture.

Choose printable IDs so `Rerun:` can show a copyable command. `Case:` points
to the registration; a loop can share a line across rows.

Each declaration needs 1 to 10,000 rows, even with `--allow-empty`. IDs must be
explicit, unique, and nonempty, and cannot include `, `, `[`, or `]`. Collection
freezes rows in registration order. Do not call the declaration directly or
add rows after collection. Split larger matrices or sample with Hypothesis.

Print the complete example with `snektest --example parametrize > test_parametrize.py`,
then inspect selectors before running an exact case:

```bash
snektest test_parametrize.py --collect-only
snektest 'test_parametrize.py::test_price[small]'
snektest 'test_parametrize.py::test_cartesian_product[hello-world]'
```
""",
    ),
    "fixtures": (
        "setup, cleanup, and scopes",
        """## Fixtures

Decorate a generator with `@fixture`, yield the borrowed resource once, and
clean up in `finally`. Call it in a test or another fixture for the yielded
value; await an async fixture. Snektest owns teardown rather than injecting
parameters. `ty` tracks the yielded type from `Generator[T]` or
`AsyncGenerator[T]`:

```python
from collections.abc import Generator
from io import StringIO

from snektest import fixture, test


@fixture
def buffer(initial: str) -> Generator[StringIO]:
    stream = StringIO(initial)
    try:
        yield stream
    finally:
        stream.close()


@test
def test_read_buffer() -> None:
    stream = buffer("hello")
    assert stream.read() == "hello"
```

Choose a scope with `scope="function" | "session" | "run"` or the corresponding
`Scope` enum member:

- **Function** (default): fresh per call; can take arguments. Teardown runs
  after the test in reverse setup order.
- **Session**: cached per execution process; use a zero-argument fixture.
  A replacement worker starts a fresh session.
- **Run**: use a zero-argument module-level fixture. The fixture host sets up
  once per run; yield an inert descriptor that round-trips through stdlib pickle
  in at most 1 MiB. Local mode also uses a decoded copy; in worker mode each
  worker gets its own copy and sessions tear down before the host's run fixtures.

Cached fixtures must not declare parameters, even optional ones; this is
checked without evaluating deferred annotations. Call fixtures inside a managed
lifetime, not at import time. For standalone setup, extract an ordinary context
manager. Wrap the actual test work if the resource needs to see its exception.
For Hypothesis, a function fixture lasts through the whole property. Put
per-example transactions and cleanup in `with` or `async with` inside the body.

Load dependencies by calling them inside the dependent fixture. Function can
depend on function, session, or run; session on session or run; run on run only.
Dependencies outlive their dependents. A sync fixture cannot await an async one.
Cycles across concurrent cached setup tasks raise `FixtureError`.

Look for `Fixture setup:` notes for available function/session dependency paths
(names and scopes, not values). These notes leave the original exception alone
and do not cover cancellation or teardown. For run fixture publication
diagnostics, see `snektest --agent-docs workers`.

### Async fixture ownership

Await the fixture directly from an async test. The decorated call is typed as
`types.CoroutineType`; ty's `unused-coroutine` rule catches bare forgotten calls:

```python
from collections.abc import AsyncGenerator

from snektest import fixture, test


@fixture
async def provide_number() -> AsyncGenerator[int]:
    yield 2


@test
def test_greeting() -> None:
    assert "hello".upper() == "HELLO"


@test(mark="fast")
async def test_double() -> None:
    value = await provide_number()
    assert value * 2 == 4
```

Setup and teardown share a fixture-owned task in every scope. Async context
managers, AnyIO task groups, and cancel scopes may span the yield. Stop
forever-running children before leaving a task group. Protect background
setup and the yield in `try/finally` so setup failure also stops tasks.
The task inherits the loader's context, but its ContextVar changes and cancel
scopes do not govern the test. Yield resources or context values explicitly.
For a test-local binding, use `with var.set(value):` inside the test. A sync
fixture's teardown can run in a different context; a token created in setup
cannot be reset there.
Function fixture loads are rejected once function teardown starts, including
in task finalizers.

A task started in setup belongs to the fixture and can live through its
teardown; a session-owned task may live between tests. Failed setup retains
ownership before its first yield, and retries preserve each attempt's cleanup.
An abandoned task is cancelled at scope teardown with diagnostics separate from
the setup error. Shared async session setup survives cancellation of one
waiter and can be reused. Unfinished cached setup receives bounded cancellation
at scope teardown; resistance and cleanup errors are teardown diagnostics.
Unfinished function setup counts as abandoned work unless already unwinding
after waiter cancellation. Cleanup precedes the next test. For setups still
waiting on dependencies at shutdown, the dependent's tasks are reaped first;
setup finalizers themselves can run concurrently.

Print `snektest --example fixtures` for basic calls or
`snektest --example transactions` for shared SQLite connections, partial setup,
and rollback boundaries. See `snektest --agent-docs async` for cancellation
and deadlines.
""",
    ),
    "assertions": (
        "assert, comparisons, and exceptions",
        """## Assertions

Use Python `assert` in collected test modules: `assert actual == expected, "context"`.
Keep the observed value first and leave state changes outside the check.
The lazy message adds context to the bounded diagnostic. Use `assert flag is True`
for exact booleans and `assert value is not None` or `assert isinstance(value, str)`
to narrow. Use exported `assert_*` helpers in ordinary imported modules. False
rewritten statements and failing helpers raise `AssertionFailure` and honor
`xfail=`. Explicit `raise AssertionError` and application assertions remain
errors. For a blank `AssertionError:`, inspect the last traceback location:
move test expectations into a collected test or use a helper; investigate an
application invariant as an error. Use an unoptimized interpreter: `-O`, `-OO`, and nonzero
`PYTHONOPTIMIZE` are rejected before test imports.

Comparison chains show the failed link within eight comparisons. A top-level
`and` within an eight-check budget identifies the first false immediate clause,
with operand detail for comparisons (each link counts). Larger predicates and
top-level `or`/`not` show the expression only. Split independent checks, but
keep short-circuit guards. Use `assert await check()`: a native coroutine in a
supported direct truth check (including a reached, eligible immediate `and`
clause) raises `TypeError`. Comparisons, nested `or`/`not`, and other awaitables
aren't checked this way. Narrow exception handlers so they don't hide assertions.

Pass observed values first in helpers; follow names like `member` and
`container`. Native `assert actual == expected` and `assert_eq(actual, expected)`
share failure details without changing their comparisons: the helper fails on
`!=`, not negated `==`. A nonempty helper `msg=` replaces the explanation.

Exact built-ins can show key/index paths, the first missing or extra item after
a matching sequence prefix, and missing or extra set members (small primitives
or one level of `frozenset` bundles). Short hashes help distinguish clipped
key paths and bundles. Multiline diffs also work inside containers and expose
blank lines, moved line breaks, trailing whitespace and changed line endings.
Long strings use zero-based character offsets; bytes use byte offsets with escaped context.

Custom objects and built-in subclasses stay opaque; no custom repr or additional
equality hooks run for diagnostics. Mappings can still show safe sibling
differences. For precise dataclass diagnostics, compare relevant fields directly
rather than using `asdict`; this checks only the fields you name. Console and JSON
share the bounded explanation (up to 8,000 generated characters), without redaction.

### Narrowing helpers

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

### Exception text and original causes

Use `assert_raises(ValueError, match="pattern")` for exceptions and regex
search on `str(exception)` after type validation. A compiled `re.Pattern[str]`
keeps its flags; an empty regex matches any renderable message. Invalid
regexes and bytes patterns raise `BadRequestError` before the body.
Mismatches and unrenderable messages raise `AssertionFailure` with the
original exception as cause; fallback text never counts as a match.

The capture gives you the original typed `.exception`; assert its text for
exact equality. Matching does not inspect notes or causes. `msg=` only
overrides the assertion's failure diagnostic:

```python
from snektest import assert_eq, assert_in, assert_isinstance, assert_raises, test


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

The deliberately different `msg=` does not prevent this test from passing.
Print the single-exception examples with `snektest --example basic`.

### Exception groups

Use synchronous `with assert_raises_group(ValueError, KeyError) as caught:`
even in an async test. Use `assert_group_members(group, *expected)` on a group
you already have. Both take one or more positional `Exception` classes only;
invalid expectations raise `BadRequestError` before the body runs.

Match every immediate child once, in any order, including nominal subclasses.
Overlapping types pass if a complete pairing exists. The returned tuple (also
`caught.exceptions`) is in expected argument order, with precise types through
six slots and a variadic tuple of the inferred union beyond six.
Read the capture only after a successful exit; the context is single-use.
`caught.exception` is the original group. Match a subgroup with an explicit
`ExceptionGroup` class or subclass, then check inside it separately with
`assert_group_members`; nothing is flattened. Repeat a class to require
duplicates. Identical slots keep their matched children's original order; sort
attributes to check duplicate children without relying on arrival order.

```python
import asyncio

from snektest import assert_raises_group, temporary_directory, test


@test(mark="medium")
async def test_missing_settings() -> None:
    missing = temporary_directory() / "settings.toml"
    with assert_raises_group(FileNotFoundError) as caught:
        async with asyncio.TaskGroup() as tasks:
            _ = tasks.create_task(
                asyncio.to_thread(missing.read_text, encoding="utf-8")
            )

    (error,) = caught.exceptions
    assert error.filename == str(missing)
```

Do not assume all async siblings will raise: a failing task can cancel the
others first. Print the bundled example with `snektest --example async`.
Mismatches raise `AssertionFailure` with the original exception as cause, if
present. Non-`Exception` control flow (including groups containing cancellation,
interruption, skip, or xfail) propagates unchanged through the context.

Catch framework errors under `SnektestError`: `AssertionFailure`,
`BadRequestError`, `CollectionError`, `FixtureError`, `SchemaGenerationError`,
and `TestTimeoutError`. `AssertionFailure` is also an `AssertionError`.
Internal invariant errors are not public.
""",
    ),
    "async": (
        "backends, deadlines, and task or thread cleanup",
        """## Async tests and backends

Write an `async def` test and await operations directly; Snektest runs it on
the selected native backend. Asyncio is the default. Install `snektest[anyio]`
for AnyIO `>=4.16.0,<5`. For native Trio, install `snektest[trio]`
(`>=0.35,<0.36`) or `snektest[anyio,trio]` and select `--backend trio`.
Do not start a nested event loop or call `anyio.run()`:

```python
from anyio.to_thread import run_sync

from snektest import assert_eq, test


@test(mark="medium")
async def test_anyio_offload() -> None:
    assert_eq(await run_sync(lambda: 42), 42)
```

Use `--backend asyncio|trio` for a command-wide choice (fixture host, original
and replacement workers, tasks, deadlines). The project can set
`[tool.snektest] backend = "trio"`; `--backend asyncio` overrides it. Missing
or unknown engines fail before imports, with no fallback. Asyncio-specific
libraries still require asyncio. Save `snektest --example anyio` to a test
file and run it with either backend for a fixture-backed service.

Embed with `await collect(..., backend="trio")` or `await run(..., backend="trio")`
on matching native Trio or AnyIO-with-Trio. The caller owns its runtime and
startup policy; omission means asyncio, not autodetection.

Ordinary tests and cases must finish with `None` after at most one native
coroutine await. Other returns are `TypeError` (`ERROR`); Snektest does not
iterate generators. Use `ty check --error all` for `unused-coroutine` on bare
async helper or fixture calls. Runtime warnings alone don't reliably fail tests.

### Check what must already be true

Assert what must already be true before waiting for what should happen next.
After a publish call returns, check the assigned revision before waiting for a
notification routed by that revision. A wrong revision can send the notification
elsewhere; waiting first hides that failure behind a timeout. Still check the
delivered result after the wait.

Use the contract or a real progress signal to decide when a fact must hold.
Bound the wait for that signal; don't sleep to give work time to run.
Readiness or yielding control is not completion. Save the output of
`snektest --example async` as `test_async.py` and run the selector
`test_async.py::test_publish_delivers_to_next_revision` for both checks.

### Deadlines

Use `--timeout SECONDS` (finite, positive) or `--no-timeout`. The CLI default
is 60 seconds per async body, best effort at suspension points. The active
deadline yields `TestTimeoutError`, not an ordinary test-raised `TimeoutError`,
and includes the directly awaited cancellation traceback when available.
A normal return after swallowing the runner's deadline cancellation still
times out, in the body or async fixture teardown. Clean up in `finally` and
let cancellation propagate. Explicitly raising `asyncio.CancelledError` without
a new cancellation request fails the case, even after an earlier case caught
cancellation. Asyncio test bodies can share a task: use `with var.set(value):`
to scope a `ContextVar` change.
Local `--pdb` prefers an available test-file frame; separate tasks or threads
need not reveal their suspension site. Async fixture teardown and task
cancellation use the configured timeout, or 60 seconds even without a body
limit. Cancellation during cleanup, including repeated requests, waits for
bounded cleanup; later fixture scopes still get teardown attempts.
A `CancelledError` escaping fixture teardown is a teardown failure, not caller
cancellation. Don't call `skip()` or `xfail()` during teardown: both produce
fixture errors and cleanup continues.

Put an outer process or CI timeout around the run. Local imports and collection
are unbounded; workers bound child bootstrap, not individual imports. Sync
bodies, CPU-bound work, raw threads, and sync teardown cannot be interrupted.
Hard limits need process-per-case isolation and separately isolated collection,
which Snektest does not provide.

### Task and thread hygiene

Keep references to tasks you start and await them, or cancel and await them
before their owner ends. Function fixtures tear down before test-owned leak
checks. Snektest cancels owned leaks and leaves unrelated embedding tasks
alone. Await tasks or use a task group to retrieve errors on time. A tracked
native asyncio task still marked unretrieved at scope close causes an `ERROR`
or adds a background diagnostic to a failure; fixture-owned failures belong to
fixture teardown. This is a task-factory check, not a blanket asyncio warning rule.
Await the future returned by `shield` or `gather` too; inspect results when using
`return_exceptions=True`. A callback's event can be set even if its work failed.
Check the effect after the event.

Cleanup re-scans for cancellation-created descendants under one deadline.
Asyncio force-closes resistant suspended coroutines in their task context;
finalizer errors appear as `task_cleanup` diagnostics for tests or separate
fixture teardown failures. Cleanup continues to other tasks and tests unless
work survives the final close/reap attempt, in which case the run stops.
Trio cleanup is cooperative: owned work surviving the budget aborts before
the next case, without cross-task closure. Shielding can postpone body
deadlines, and native shutdown can still need an outer timeout.

Asyncio leak reports add up to eight best-effort notes with task/coroutine
names and locations. Origins are coroutine creation sites, not scheduling
sites. Standalone asyncio enables one origin frame if off; embedding keeps
host policy and may show a suspension line instead. Notes do not replace
existing errors, change status, or alter Trio creation info.

For blocking work, use `await asyncio.to_thread(...)` on asyncio and load
fixtures before offloading. It copies context; raw `threading.Thread` does
not inherit the fixture registry. Cancelling an await does not stop the
thread; abandoned work can delay shutdown. Snektest is not a threaded
test executor.

Join raw workers before returning. Unhandled thread and `sys.unraisablehook`
exceptions turn a pass into an error; new live non-daemon threads turn it
into a failure. Unraisable errors belong to the test active when the hook
fires; a delayed finalizer can originate in an earlier test. Daemon threads (including Trio's native idle thread cache),
the current loop's default-executor workers, and its registered idle AnyIO
workers are exempt. AnyIO recognition uses identity, not thread names; new
busy workers and raw lookalikes fail. Existing-thread work is not fully
tracked; core observation does not import AnyIO. Existing exception hooks
are chained/restored, extra failures remain in console and JSON, and a
broken message formatter gets a safe fallback.

See `docs/async-backends.md` for native backend and shutdown details; use
`snektest --agent-docs fixtures` for fixture task ownership.
""",
    ),
    "outcomes": (
        "skip, xfail, and strict XPASS",
        """## Skips and known defects

Use `skip(reason)` when the current environment cannot run a test. Use
`xfail(reason)` for a known defect discovered during the test. For a known
assertion defect covering the whole test, use `@test(xfail="reason")`. Snektest
reports that assertion as XFAIL. If it passes, XPASS fails the command so stale
expected-failure declarations cannot hide fixes. An `ExceptionGroup` from
concurrent tasks counts as one failure (or XFAIL) when every leaf is a
Snektest assertion failure. Mixed groups and other unexpected exceptions
remain errors. Pass the same static `xfail=` option to `@cases` for all rows. Reasons must be non-empty and already trimmed. Function fixtures still
tear down after either dynamic outcome, and teardown failures fail the command.

```python
import os

from snektest import assert_eq, skip, test


@test(mark="fast")
def test_optional_payment_service() -> None:
    if os.environ.get("PAYMENTS_URL") is None:
        skip("PAYMENTS_URL is not configured")


@test(mark="fast", xfail="comparison normalization is not fixed yet")
def test_known_comparison_defect() -> None:
    assert_eq("snektest", "SNEKTEST")
```

SKIP and XFAIL alone exit 0. XPASS, failure, error, and function teardown
failure are actionable; abandoned async tasks and background failures also
make the command fail. `--fail-fast` stops on actionable case outcomes, not
SKIP or XFAIL. See `snektest --example outcomes` for more examples.
""",
    ),
    "properties": (
        "Hypothesis strategies and async examples",
        """## Property tests

Use `@test_hypothesis` for generated inputs: one selector runs a sync or async
property, including its generated and explicit examples. Use native
`@example` to pin a regression for that property, even outside the generated
domain. Use `@cases` if each row needs its own ID and rerun selector.
Use assertions and return `None`; Hypothesis checks return values for both
sync and async examples.

```python
from hypothesis import example, settings, strategies as st

from snektest import test_hypothesis


@settings(max_examples=20, derandomize=True)
@test_hypothesis(
    suffix=st.text(min_size=1, max_size=5), raw=st.text(max_size=20), mark="fast"
)
@example(raw="keep me", suffix="")  # The generated suffix is never empty.
def test_remove_suffix(raw: str, *, suffix: str) -> None:
    assert (raw + suffix).removesuffix(suffix) == raw
```

Pass one or more Hypothesis `SearchStrategy` objects, all positional or all
named. Positional fills from the left (including `*args`); named fills by name
(including keyword-only parameters and names accepted by `**kwargs`). Omitted
optional parameters keep their defaults. `mark` and `mutex` are reserved options.
Snektest binds the strategies to the signature without evaluating annotations;
invalid values or bindings are errors even with `--collect-only`.

Native `@example`, `@seed`, and `@settings` work above or below
`@test_hypothesis`. Pass concrete example values for the same inputs as the
strategies. With `Phase.explicit` enabled, examples run top to bottom before
generation and don't shrink; use `@settings(phases=[Phase.explicit])` for explicit
examples only. Keep one `@settings`; place `@seed` above it if using both so
Hypothesis disables its example database for that seed.

The checker matches strategy output types to parameters for one to six positional
strategies. For seven or more, or for named strategies, it checks strategy
objects but not their correspondence to parameters. The resulting callable takes
no arguments and preserves sync or async return typing.

### Async examples and cancellation

Print `snektest --example async` for async properties, including
`st.data().draw()`. Hypothesis runs in one native worker thread while async
examples run on the test loop. The sending thread's current ContextVars are
copied for each example. `note`, `event`, `target` and `st.data().draw()`
work in the example task and directly awaited helpers on either backend,
including after suspension. Example/settings/reporter bindings only apply
during coroutine steps, not to separate tasks, threads, or async fixture
tasks. Sync properties and synchronous schema callbacks keep their native
Hypothesis context. Shrunk notes retain property and generated argument
names in console and JSON.

The async test timeout covers the whole property, not each example. Use
Hypothesis `deadline` and `max_examples` for per-example time and example
count, and `--no-timeout` if the whole async run must be unbounded. Sync
properties and blocking or CPU-bound thread work need an outer timeout.
Cancellation stops new examples and relays the outcome of suspended examples
to the worker, keeping the worker context through bounded example cleanup.
Asyncio force-closes resistant suspended examples and reports finalizer
errors as `task_cleanup`; Trio aborts before another case if cleanup
cannot finish.

A fixture call can start fresh setup without releasing previous resources.
Enter per-example cleanup contexts inside the property, even for discarded
examples. For generated action sequences or controlled delivery orders, read
`snektest --agent-docs stateful`.
""",
    ),
    "stateful": (
        "generated action sequences and controlled async delivery",
        """## Stateful properties and controlled async delivery

Print `snektest --example stateful` for both patterns:

- **Fixed actions:** Use `@test_hypothesis(st.permutations(actions))` when each
  example attempts the same actions once, regardless of earlier steps. The
  synchronous publication example starts with a rendered but unpublished preview
  and reorders cleanup, replacement, and delivery of the original publication.
  Check visibility after each action and verify the replacement can finish.
  Generation need not cover every order; shrinking does not shorten a permutation.
- **Changing choices:** Use `@test_hypothesis(st.data())` and draw from the
  currently legal actions with stable labels (e.g. `delivery 1`). Draw in the
  example task or a directly awaited helper, not in delivery tasks. The asyncio
  replica draws a delivery count and chooses among the remaining deliveries.

Use pending values when only application order matters. Park real tasks at an
explicit application seam when work must already be in flight. Wait for readiness,
release just the chosen operation, and wait for evidence of completion before
checking its effect. Opening a gate does not mean work finished, and enqueuing a
child job does not mean that job ran. Wait for an observation boundary, not the
expected result: assert the observed value so a wrong value fails as an assertion
rather than a timeout.

Allocate fresh state and own cleanup inside each example, including shrinking
and replay attempts. Snektest fixture teardown is property-level, not per
example. Use a task group to cancel and join still-parked work on failure; on
success, finish or explicitly cancel and join it.

Hypothesis shrinks generated inputs, not global event-loop scheduling or
uncontrolled I/O. The `Rerun:` selector runs the property again, not a chosen
delivery trace. Optionally set `print_blob=True` in Hypothesis settings to get
a version-specific `@reproduce_failure(...)` decorator. Pin an important
sequence as a plain `@test` with its own selector, as in `test_stale_delivery`.
Use `hypothesis.note()` in the example task for a short account of completed
effects, not an entire event log. When reading JSON, check exception notes,
nested group members and `captured_output` (especially for blob replay).
Draw labels and notes can expose data; use safe IDs.
""",
    ),
    "cli": (
        "discovery, filters, run order, config, and failure history",
        """## CLI selection and reruns

Pass a file, directory, or exact selector. Use `--collect-only` to verify
the selection without executing bodies:

```bash
snektest tests/test_math.py --collect-only -v
snektest tests/test_math.py::test_addition
snektest tests/ -k "fixture and not teardown" --collect-only
snektest --mark fast
snektest --fail-fast
snektest --durations 10
```

Add `-v` / `--verbose` to a console listing for available `Test:` declaration
and `Case:` registration locations and mark/mutex/xfail labels. Copy the selector,
not a location. Keep `./` before dash-prefixed paths.
Verbose navigation does not change plain or JSON listings.
`Fixture references (static):` shows possible references, their scope and source;
`via` names the fixture containing an indirect reference. Conditional references
can appear; bounded analysis can miss lazy or dynamic lookups, ordinary helpers,
and framework adapters. These are navigation hints, not runtime fixture usage
or a filter.

`--durations N` prints the slowest completed cases with direct selectors.
For help/version use `--help` and `--version`. List bundled examples with
`--examples` (including schema prerequisites) and print Python with `--example NAME` (also
`examples` / `example NAME`). For a directory named `examples`, pass
`./examples`; the bare word prints the index without running tests.

### Discovery and filters

All selected modules import before any test body runs. Directory candidates
sort by normalized path; declarations, case rows, and filters retain their
order. Absolute/relative paths share canonical identity. Package-relative
imports work; imported decorated functions are not local tests. Overlapping
filters import a module once per run but keep repeated selections; a later run
imports fresh. Captured import output/warnings are collection diagnostics.
When a test file and package share a stem, relative imports select the package;
both can be collected. Use named functions, not lambdas: each test's `__name__`
must be a Python identifier for exact selection.

Recursive discovery checks `test_*.py` and skips Git-ignored discovery paths
(including symlink names, not targets). Explicit files bypass ignores.
Unexpected Git filtering failures inside a worktree are collection errors.
Test discovery paths cannot contain `::`; exact selectors use it to separate
the file and function.

Use `mark="fast"` for in-memory tests (no IO, threads, or subprocesses),
`mark="medium"` for local IO or threads, and `mark="slow"` for network IO,
subprocesses, or expensive external resources. `--mark` matches only markers.

Use `-k EXPR` / `--keyword EXPR` to match case-insensitive substrings of
function names (with bracketed case IDs), markers, and project-relative
components of the resolved path. The root is the nearest `pyproject.toml`
or cwd before imports. External files expose only their basename, not names
of parent directories.
Lowercase `not`, `and`, `or` have that precedence; group with parentheses.
Bare terms allow Unicode word characters, `: + - . [ ] /`, and backslash.
Quote phrases inside the expression, e.g.
`snektest -k '"Alice reconnects first" and slow'`. Inside a phrase, backslash
escapes the matching quote or another backslash. No regex, globs, or marker
arguments. Empty expressions match all; repeated keyword flags fail. Invalid
syntax fails before imports; valid expressions still need imports and schema
generation. There is no persistent keyword default.

Validate positional filters first, then intersect keyword and marker selection
globally (individual files can lack marker or keyword matches). Empty directories,
files, individual filters, and final selections require `--allow-empty` when
intentional. Missing explicit functions/cases still fail, and `test_cases[]`
is always invalid, locally, with workers, and in collect-only mode. An empty
final selection with both keyword and marker filters reports both.

### Project defaults

Set only the defaults you want to change in the nearest `pyproject.toml`.
Paths are relative to that file. Positional filters replace `test_paths`;
`--failed` ignores configured paths and marks.

| Setting | Override for one command |
| --- | --- |
| `test_paths` | Positional filters |
| `mark` | `--mark MARK` or `--no-mark` |
| `backend` | `--backend asyncio` or `--backend trio` |
| `timeout` (finite positive seconds or `false`) | `--timeout SECONDS` or `--no-timeout` |
| `capture_output` | `--capture-output` or `-s` |
| `json_output` | `--json-output` or `--no-json-output` |
| `junit_output` | `--junit-output PATH` or `--no-junit-output` |

For example, `snektest --no-mark --no-json-output` keeps the configured paths
but includes unmarked tests and prints to the console. The last JSON/console
flag wins even on usage errors; a valid configured JSON default also applies
to progress-file creation errors when neither flag is provided. Informational
commands bypass configuration; invalid UTF-8, unknown keys and invalid values
are configuration errors (exit 2).

### Collection failures

Default console diagnostics identify the selected file/filter, original exception,
and user source rather than framework plumbing. Syntax locations and carets
appear when available; check the selected file even if Python supplies no line.
A missing test name or case ID in an explicit
file can include a `Did you mean:`, `List tests:`, or `List cases:` note. Append
the suggested arguments to your Snektest launcher; nothing is selected for you.
For a missing module, check the import name
and install the project or dependency in the environment running Snektest.
Rerun the same command with
`--full-traceback` to include framework/dependency frames, including with
`--collect-only` or workers. Both modes are bounded and mark truncation; full
detail is not a locals dump. The flag does not change JSON schema version 1 or
captured collection output/warnings; use `--json-output` for those structured
diagnostics. Collection still exits 2 and finishes before any body runs; fix the
import/declaration instead of weakening validation or adding `--allow-empty`.

### Troubleshoot run order

Compare the same selection in normal order and with `--reverse` or
`--shuffle 42`, using `--no-cache` on both runs to preserve failure history.
Add `--collect-only` to the same selection and order flags to preview the
plan without running bodies. Reordering happens after collection and filtering
and keeps duplicate occurrences. Choose one order flag once, locally only:
no `--workers` (even `1` or `auto`), `--failed`, or informational commands.
`--shuffle SEED` requires ASCII decimal digits for a value from `0` to
`4294967295` inclusive. The algorithm is private, does not seed the global
RNG, and can produce the same order. No extra executions or state resets;
a changed outcome is a clue, not proof of an order dependency.

On an actionable reordered console failure, `Replay order:` reruns the whole
selection with `--no-cache`; if it gives advice instead, rerun the original
invocation with `--no-cache`. Keep the same launcher, Python and Snektest
versions, working directory, environment, project, and ordered inputs.
`Rerun:` selects one exact case; `--failed` selects cached actionable occurrences.

### Last-run failures

Preview the last completed CLI run's actionable selectors with
`snektest --failed --collect-only`; run them with `snektest --failed`.
History keeps failures, errors, XPASS, and function fixture teardown failures
in result order with duplicates. It excludes cases not reached by fail-fast
and does not attribute session/run teardown failures to a case.
There are no automatic retries.

History is replaced, not merged, even after a passing subset or a `--failed`
rerun. Collect-only, info actions, usage/collection/infrastructure errors,
interruption, report/baseline write errors, and programmatic calls leave it
unchanged. `--no-cache` bypasses reads and writes. Cache write failures do not
change results or pollute stdout JSON. On POSIX a cwd containing `::` works
if the relative test path excludes `::` both when saving and replaying.

`--failed` ignores configured `test_paths` and `mark`. Explicit `--mark` or
`-k` narrows only after all saved selectors validate. Missing, invalid, or
stale history exits 2 before any body, even with `--allow-empty`; replace it
with a normal cached run. An empty snapshot succeeds with zero tests, including
collect-only/JSON. Narrowing a nonempty snapshot to nothing still requires
`--allow-empty`. Do not repeat `--failed` or combine it with positionals, info
actions, order flags, `--update-benchmark-baseline`, or `--no-cache`.

The bounded private `snektest/last-failed/<digest>.json` saves selectors only,
not output/settings. Its key hashes the resolved nearest project directory (or
cwd) with SHA-256. The base is absolute `XDG_CACHE_HOME` when set or otherwise
Windows `LOCALAPPDATA`, macOS `~/Library/Caches`, or `~/.cache`. Do not put
secrets in paths or test/case names. For a single error, see the `Rerun:`
command in `snektest --agent-docs reports`.
""",
    ),
    "reports": (
        "console reruns, JSON, and JUnit",
        """## Reports and diagnostics

Use the console for failures and `--json-output` or `--junit-output PATH`
for consumers. Routine passing lines are hidden in terminals and redirected
output; add `-v` / `--verbose` to list them. A lone routine pass appears at
finish. Both modes show results in plan order, with failure and function
fixture teardown details under each status line, even if the body passed.
Run-wide diagnostics and counts come at the end. A short problem index appears
for multiple actionable problems (counting individual teardown failures) or
an exception group. Group summaries show up to two distinct member types and
the first member's message detail; follow nested numbers (like `2.1`) or read
the bounded exception tree in JSON. Structured diff markers wrap with the
changed text. Summary details are shortened by terminal cells, not by cutting
selectors.

Copy `Rerun:` for one exact failure, error, XPASS, or function fixture teardown
failure, in the same cwd, Python environment, and unchanged project. Module
launches suggest `python -m snektest`; the installed script and default
programmatic reporter suggest `snektest`. Commands preserve the effective
backend, timeout, capture, workers, typing config, and baseline comparison
settings. They drop suite filters and clear an overridden project marker.
They do not reconstruct suite state, launch a debugger, replay arbitrary
Python startup options, or write reports, progress sidecars, or baseline updates.
If a project launcher creates disposable resources, reuse it with the selector.
For nonprintable arguments `Rerun:` gives advice rather than an unreliable
command. Pass the original selector as one argument; a displayed tab may
look like spaces but select a different row.

Console-only runs discard clean-pass captured output even for hidden lines.
JSON, JUnit, and embedded `run` retain passing output by default. `RunResult`
is the normalized completion used by adapters; body statuses and individual
fixture teardown counts stay separate. Ordinary runs keep bounded traceback
snapshots and clear ended frames. Local `--pdb` keeps live frames and stops
at the first failure; it cannot be combined with workers or `--json-output`.

`--json-output` writes one version-1 document for a completed run or CLI error,
including version, exit code, duration, counts, collection diagnostics,
captured output, warnings, markers, benchmarks/measurements, exception
tracebacks, and function/session/run teardown details. `-s --json-output`
quarantines uncaptured stdout/stderr, inherited child output, and descriptor
writes as `uncaptured_output`. The standalone CLI discards coordinator stdout
at interpreter shutdown. Use fixture teardown instead of `atexit` for reported
output. Collect-only emits a versioned `collection`
document. Copy `tests[].name` as the exact selector from either JSON v1
collection or run documents; embedded collection uses `CollectedTest.selector`.
List supported versions with `--output-schema-versions`.

When `SystemExit` reaches the CLI, console and JSON retain integer codes
(including 0). No argument, `None`, or other non-integers mean exit 2.
An interruption is an error document even for exit 0; check `kind` before
using counts. For required tests, verify the expected selectors and `passed`
statuses as well as overall success: SKIP and XFAIL can exit 0; a passed body
doesn't guarantee teardown succeeded.
Use a lazy assertion message for simple, already-known facts. For an escaping
error, catch the specific exception, use `error.add_note(...)` with a short,
stable, non-sensitive phase label, then bare `raise`. Skip fallible log reads
that could mask the failure; omit raw logs and secrets. See
`snektest --example transactions` for two calls to the same fixture.

`--junit-output PATH` retains captured passing output even with benchmark
baseline flags. It emits one synthetic error case per fixture teardown failure.
Repeated teardown names within a scope get occurrence suffixes (` #2`, ` #3`,
not worker IDs). XML text preserves carriage returns after parsing.
Group members, causes, and unsuppressed contexts are bounded summaries
within their case. XML 1.0-forbidden characters (including NUL and lone
surrogates) are replaced with U+FFFD in text and attributes. JSON and
programmatic results keep the original strings.

Standard unhandled `subprocess.CalledProcessError` and
`subprocess.TimeoutExpired` include an escaped captured-stderr tail (up to 512
characters/bytes) in console, JSON, and JUnit, not the captured stdout.
This is not redaction: avoid capturing sensitive stderr or handle the exception.
Warning message formatters that raise use a safe fallback; capture always
restores streams and debugger hooks even if exit-time rendering fails.

For live observation alongside final reports, see `snektest --agent-docs progress`.
""",
    ),
    "workers": (
        "spawn, mutexes, and run fixture publication",
        """## Process workers

Omit `--workers` for in-process, sequential execution on one loop, using
the completed collection plan directly. Use `-n COUNT` / `--workers COUNT`
for a positive count or `auto` (the lesser of process CPUs, defaulting to one
if unknown, and selected cases). Explicit workers, even `--workers 1`,
use persistent spawn processes plus one collector/run-fixture host. Each
worker owns an event loop and session fixtures. Results stay in manifest order;
active plus completed-but-unreported cases are capped at twice the worker
count. `--fail-fast` dispatches just one case at a time so a later body
cannot start. Use `snektest --agent-docs async` for bootstrap/body limits.

Pass `mutex="name"` to `@test`, `@cases`, or `@test_hypothesis` to prevent
overlap among cases with the same exact, nonempty, trimmed, case-sensitive
name. Other eligible cases can still run. This is a command-local constraint,
not a cross-command or OS lock.

### Run fixture publication

Use pickle round-trippable run fixture descriptors (see
`snektest --agent-docs fixtures`). Concurrent async loads share one in-flight
request per identity. Worker connection reads are serialized, and cancelling a
waiter does not abandon a reader: loads drain before the worker returns a
result or receives another command. Cross-loading during a batch release
preserves existing worker-local copies. Async descriptors work for both direct
test loads and indirect run fixture dependencies in worker runs.

An unsent case can be requeued once; a started case is never retried.
Worker loss during publication errors the active case; loss while idle or
shutting down counts as a session teardown failure. The host still attempts
run teardown. Don't rely on cleanup in a dead child. `SystemExit` or
`KeyboardInterrupt` escaping child session/run teardown is a teardown failure.
An uncaught test `BadRequestError` stops dispatch, drains assigned cases and
reports a configuration error after cleanup (exit 2).

Replacement workers get fresh copies of published descriptors and cached
publication failures before taking new work, without repeating host setup.
Each descriptor restoration uses `--timeout`; `--no-timeout` disables that
limit. Failed or timed-out restoration aborts with an infrastructure error.
If initial decoding fails, local and worker runs cache the failure even if
its message formatter raises. Later loads raise `FixtureError` without
retrying the decoder.

Setup and serialization failures stay `FixtureError` on fresh and cached loads.
Look for bounded notes with the original failure site, exception notes, and any
visible cause or context in console, JUnit, or JSON v1 exception `notes`. JSON
keeps worker-host setup output and warnings in `run_teardown_output`. Failing
console runs show captured failed host setup output once at the end (or the full
lifecycle output if run teardown failed).

Run fixture setup propagates interruption instead of reporting a publication
failure. Established dependencies still tear down. Workers stop dispatch,
drain active work, and tear down worker sessions and host fixtures before
propagating setup interruption. A signal to just the coordinator does not
guarantee that sequence; see `snektest --agent-docs startup`.
""",
    ),
    "progress": (
        "live lifecycle JSONL",
        """## Live lifecycle progress

Use `--progress-output PATH` with a new path for a version-1 JSONL sidecar, separate
from final stdout JSON and captured output:

```bash
snektest --json-output --progress-output progress-001.jsonl tests/ >results.json
# In another terminal:
tail -f progress-001.jsonl
```

`--progress-interval SECONDS` sets still-running snapshots (default 5 seconds,
finite and at least 0.05). Records cover collection/current file, test start/finish,
managed fixture setup/teardown, and worker incarnation. Canonical selectors retain
occurrence ordinals and a reserved attempt identity. `run_finished` terminates an
ordinary stream; absence means incomplete observation. Worker crashes/coordinator
interruption may leave unmatched child phases even with a terminal event; neither
terminal events nor interruption JSON prove fixture cleanup.

The writer protects existing files and uses a companion `.lock` file. Metadata is
bounded and explicitly marks clipped selectors. Active snapshots are bounded;
16 MiB of events triggers an explicit truncation marker, reserving terminal space.
No locals, captured user output, exception messages, or stacks are published.
Names/paths can still contain sensitive user metadata. Still-running snapshots use
an observer thread, not a hard deadline or deadlock detector. An event-loop
heartbeat cannot run while its loop is blocked synchronously; the observer thread
can also lose GIL/CPU access or stall on filesystem IO. Keep an outer timeout.
SIGKILL can prevent final events or cleanup. See `docs/progress.md` for the record
contract and failure, privacy, and platform limits.
The existing completion reporter interface and JSON result schema version 1 remain
unchanged. No persistent progress configuration is added.
""",
    ),
    "runner": (
        "embed collect/run and replay selectors",
        """## Embedding Snektest

Use top-level `await collect(targets)` for a picker, `await run(targets)` for
execution. Pass one string path/selector, a filesystem `Path`, or a nonempty
sequence of either; order and repeats matter. Use a string for an exact case
selector, and `"."` for explicit directory discovery. `::` is reserved in
discovery paths, not case IDs or the resolved targets of clean symlink aliases.
Invalid input (including missing paths) raises `BadRequestError`. After Git-ignore
filtering, CLI and embedding discovery raise `CollectionError` for a test file
whose discovery path contains `::`, before importing it. Import failures, missing
explicit functions/cases, and unintended empty selections also raise
`CollectionError` with collection diagnostics. `allow_empty=True` relaxes empty
matching only; it does not bypass path or explicit function/case checks.

`CollectionResult.tests` is a tuple of frozen `CollectedTest` rows, with
`.selectors` as a shortcut and import `.output` and `.warnings` alongside.
Navigate using canonical absolute `.path` and optional 1-based `.line` or
`.registration_line`. Pass the absolute discovery `.selector` back unchanged
to run, preserving any symlink alias. Run against the same project and
environment. Navigation lines and zero-based `.ordinal` are not persistent IDs.
No live plan is retained; `run` collects again. `collect` imports project code
off-loop in-process, not in a sandbox, and does not reload arbitrary dependencies.
Local calls remove their own synthetic test packages from `sys.modules` after
collection or execution, including on failure. A cancelled import can finish
and clean up after the caller resumes.

Call serially in the matching native runtime (asyncio by default); capture and
runtime hooks use process-global state. No CLI settings, reporter, or report
writes. Pass `keyword`, `mark`, `allow_empty`, `capture_output`, and `backend`
explicitly as needed; `run` also accepts `workers`, `timeout`, `typing_config`,
and `fail_fast`. Omit workers for local mode and timeout for no async body limit.

If discovery isn't needed, run directly. Save `snektest --example parametrize`
as `test_parametrize.py`; save this consumer separately as `run_price.py` and
run `python run_price.py` in the same environment:

<!-- snektest-doc: skip-run -->
```python
import asyncio

from snektest import run


async def check(*, rerun: bool = False) -> int:
    result = await run("test_parametrize.py::test_price[small]", timeout=5.0)
    for case in result.test_results:
        diagnostic = case.exception
        if diagnostic is not None:
            print(case.selector, diagnostic.type_name, diagnostic.message)
    if rerun and result.rerun_selectors:
        repeated = await run(result.rerun_selectors, timeout=5.0)
        print("Rerun exit:", repeated.exit_code)
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(check()))
```

`RunResult.rerun_selectors` includes completed failures, errors, XPASS, and
function teardown failures, preserving order and repeats. It does not attribute
session/run teardown failures to a case or include cases skipped by fail-fast.
It can be empty on a failed run. These are selectors, not shell commands or
saved settings: guard an empty list and opt in to rerunning. `TestResult.exception`
is an immutable `ExceptionDiagnostic` for the failed/errored outcome or an
assertion-backed XFAIL, not a live exception or separate teardown diagnostic.
""",
    ),
    "typing": (
        "static acceptance and expected diagnostics",
        """## Python-native type contracts

Install `snektest[typing]` for the pinned ty checker. Use a single bare
`@test_typing` on a module-level sync or async function; stacked decorators
are rejected. Snektest analyzes the body without running it. Parameters are
symbolic inputs, not runtime fixtures. Static tests receive the `slow` marker.

```python
from typing import assert_type

from snektest import assert_type_error, test_typing


def takes_int(value: int) -> int:
    return value


@test_typing
def test_argument_types(symbolic: int) -> None:
    assert_type(takes_int(symbolic), int)
    with assert_type_error("invalid-argument-type"):
        takes_int("wrong")
```

Each assertion block requires exactly one diagnostic with the literal rule name.
Missing, different, or additional diagnostics fail; nested blocks own their
innermost diagnostics. Only diagnostics inside the block body count, not errors
in its `with` header. Unexpected errors in the selected function or shared
module helpers fail too. Failures include original source locations. Broken
imports and checker setup are errors, not proof of a successful rejection. The
marker is not supported in ordinary runtime tests.

Use direct Snektest imports for assertion markers: imported aliases and qualified
module imports work, including imports inside static bodies. Repeated imports
must bind the same name to the same marker. Snektest resolves markers from
source bindings, not mutable runtime globals. Copied, re-exported,
and dynamically looked-up marker values are unsupported; known escapes are
rejected. Only the literal `with assert_type_error("rule")` form (or its imported
alias/qualified spelling) declares an expected error. Other context managers are
ordinary type checks.

Run and select these functions through the usual Snektest commands, locally or
with workers. Ordinary `ty check` deliberately skips their bodies through both
package and implementation-module stubs; **run Snektest to validate the contracts**,
including positive `assert_type` assertions. The static run checks the original
source with a temporary partial stub, preserving imports and locations. Ordinary
runtime tests and
`--collect-only` do not launch ty.

Use `--typing-config FILE` for an explicit native ty configuration, or pass
`typing_config=Path(...)` to `run`. Otherwise Snektest uses
isolated strict rules, not ambient project configuration or `TY_CONFIG_FILE`.
The checker defaults to the current interpreter; native `environment.python`
selects another interpreter/environment and `environment.extra-paths` selects
additional import roots. These are explicit native ty settings, not new Python
contract declarations. The current interpreter's installed packages are visible
by default. When you select another environment, Snektest stages its own package,
not its host's entire package directory. Non-standard runtime `sys.path` additions need
matching native `extra-paths`; they are not implicitly inherited.

Use a separate ty configuration without `baseline` if your project tracks
existing diagnostics. Snektest rejects that setting because ty can filter out
wrong `assert_type` checks and broken imports even when they are errors.
`deprecated`, `type-assertion-failure`, and
`import-not-found` remain errors even when the file relaxes other rules.
Every per-file override must preserve these three rules at `error`; overrides
that lower them directly or through `all` are configuration errors, even if their
patterns do not match the selected file. Restore the three rules explicitly when
using a per-file `all = "ignore"`. Ignored expected diagnostics still cause
missing-expectation failures. Config parse/startup failures are errors, not successful type rejections. This option is
run-local, not a persistent `[tool.snektest]` setting.

Each execution process retains at most the most recent validated file report,
reusing it for same-source contracts in the same run. Later runs and replacement
workers start fresh; switching files can require another invocation. Keep all
source/dependency files unchanged during a run. Detected source edits are errors,
not atomic protection against concurrent writers. Explicit config edits invalidate
reuse. This preserves selection and fail-fast without running bodies.

Checker output and process waits are bounded; cleanup
kills/reaps the child and drains its pipes. Collection/imports still require an
external command timeout. See `snektest --example typing` for sync/async examples.
""",
    ),
    "temporary": (
        "owned paths and retention",
        """## Managed temporary directories

Call the sync fixture
`temporary_directory(base=..., retention="never" | "on-failure" | "always")`
inside a test or fixture setup to get a `Path` directly, even in an async test.
Default "never" cleans even failed tests. "on-failure" uses final
outcomes including teardown/task/background failures, not exceptions consumed by
`assert_raises`, SKIP or XFAIL. "always" retains successful evidence too.

```python
from snektest import assert_eq, temporary_directory, test


@test(mark="medium")
def test_owned_file() -> None:
    root = temporary_directory(retention="on-failure")
    target = root / "payload.txt"
    _ = target.write_text("payload", encoding="utf-8")
    assert_eq(target.read_text(encoding="utf-8"), "payload")
```

Ordinary resource teardown and task cleanup precede directory policy. Session setup
infers session ownership: roots survive between cases; retention considers any
failure in that execution process and its session teardown, not other workers or
later run-fixture errors. Every call is fresh; use a cached session fixture to
share one path. Run fixtures/standalone context-manager use are unsupported.

Supply an existing short private `base` to avoid tmpfs quotas/socket limits; pass
paths or child environments explicitly and stop/reap consumers first. Never infer
ownership of library-created paths. Global TMPDIR and reusable data are unchanged.
Completed console/JSON results expose retained paths, not contents. Console
reports group multiple paths from a test after failure details. The run's
`retained_directories` aggregates individual-test and session records. Removal
errors are fixture errors without replacing the test's failure. Large removal
runs in a thread and waits through caller cancellation, but threads cannot be
interrupted: a filesystem hang needs an outer timeout. Crashes/SIGKILL can orphan
roots, interruptions may prevent the final path report, and intentional retention
still accumulates. No automatic pruning is offered. Print `--example temporary`.
""",
    ),
    "logging": (
        "stdlib log records and thresholds",
        """## Explicit log capture

Use `with capture_logs(logger, level=logging.DEBUG) as logs` inside either sync
or async tests. Import `capture_logs` and `LogCapture` from `snektest`; pass a
logger name or `logging.Logger` explicitly (`""` selects root). `logs.records` is
an immutable tuple snapshot of original mutable `logging.LogRecord` objects,
including structured attributes; `logs.messages` renders a fresh tuple snapshot
on access. Rendering errors become `<log message unavailable>` without exception
text/arguments; real interruptions propagate.

Capture includes matching emissions from all threads in the current process,
not task-local or cross-process records. Nested/overlapping scopes preserve
independent thresholds and restore temporary levels even when exiting out of
order. Unchanged levels are not reconfigured. If an application setter fails
restoration, propagate the error but retire capture ownership and refresh other
active scopes. Existing handlers remain active; lowering a logger threshold can enable
additional application-handler output. Respect descendant levels, filters,
propagation, disabled source loggers, and global logging disable. `NOTSET` captures
already-enabled emissions without lowering the threshold. Levels are non-negative
integers, excluding bool. Contexts are single-use. Coordinate external logger
reconfiguration while captures are active.

Place capture inside a fixture around its `yield` to include teardown; a body
context exits before function fixtures tear down. Records may contain secrets;
there is no automatic result attachment or redaction. Application-handler output
still follows normal stdout/stderr capture. See `snektest --example logging`.
""",
    ),
    "memory": (
        "allocation peaks and growth budgets",
        """## Memory budgets

Assert peak allocation and leak-free growth with `assert_memory`:

```python
from snektest import assert_memory, test


@test(mark="fast")
def test_peak_budget() -> None:
    with assert_memory(peak_below=8 * 1024 * 1024):
        payload = bytearray(1024 * 1024)
        del payload


@test(mark="fast")
def test_no_leak() -> None:
    scratch: list[bytearray] = []
    with assert_memory(slope_below=64 * 1024, rounds=20) as m:
        for _ in m.rounds:
            scratch.clear()
            scratch.append(bytearray(32 * 1024))
    _ = m.peak_bytes
```

Set at least one budget in bytes as `int`; a budgetless call is a type error.
Use a whole-block peak with `rounds=1` without touching `m.rounds` (no warmup),
or put the work in `m.rounds` and consume every iteration. The peak is the
maximum single-round allocation peak; growth is a Theil-Sen slope in retained
bytes per round. `rounds` must be 1 through 1,000 (bounding the quadratic fit),
`warmup` nonnegative, and `slope_below` needs at least 10 rounds.
Read `m.peak_bytes` and `m.growth_slope` after exit. Passing measurements
appear on the console result line and under `memory_measurements` in JSON.

Use a fresh context each time, including after failed entry or exit.
Access or advance `.rounds` only while active. Process-global tracing prevents
nesting and overlap across tasks and threads. The async region must not
suspend. A task created inside the region can measure after the region exits.
Collection ends before the baseline. A borrowed tracemalloc session
keeps the caller's depth, traces, peak history, and ownership; prior peaks
are included conservatively.

Print `snektest --example memory` for runnable patterns.
""",
    ),
    "benchmark": (
        "latency budgets and baseline snapshots",
        """## Benchmarks

Time a sync or async region with `assert_benchmark`. Provide at least one
absolute budget (`median_below` or `p95_below`, in seconds). Set up before the
context; loop timed work over `timing.rounds`. A median or nearest-rank p95
must be strictly below its budget. Results include min, median, p95, mean,
and population standard deviation. GC is suspended during measured rounds
unless `disable_gc=False`; contexts cannot overlap. Name multiple regions
with `name=`. Use a fresh context even after failed entry/exit, and access
or advance `.rounds` only inside it.

```python
import asyncio

from snektest import assert_benchmark, test


@test(mark="fast")
async def test_async_checkpoint_latency() -> None:
    with assert_benchmark(
        name="async checkpoint",
        median_below=0.01,
        median_regression_below=0.10,
        regression_noise_floor=0.000001,
        rounds=20,
        warmup=3,
    ) as timing:
        for _ in timing.rounds:
            await asyncio.sleep(0)
```

### Stored median comparisons

Use a named region with `median_regression_below=0.10` and optional
`regression_noise_floor=` in seconds. Absolute budgets still apply first.
The observed median must be strictly below the baseline plus the larger
of the fractional allowance and noise floor. The console shows the computed
`baseline limit=<…>`. Completed measurements remain visible in console and
JSON on pass, failure, and error.

Update or check the machine-bound snapshot:

```bash
snektest --update-benchmark-baseline .snektest-benchmarks.json tests/performance
snektest --benchmark-baseline .snektest-benchmarks.json tests/performance
```

A snapshot must match Python implementation/version, OS, architecture, CPU
model and logical CPU count. On shared hosted CI, create the base-branch
snapshot and compare the candidate on the same job machine rather than
committing hosted-runner timings. A missing current identity fails comparison;
stale unselected entries are ignored until an update covers their scope.
Identity uses project-relative file, function, case ID and unique region name;
rounds, warmup and GC policy must match. A path/name change is a new identity.

Updates validate an existing snapshot before test imports. Select each case
once: repeated measurements of the same identity cannot be stored together.
Updates require a successful run. Filtered updates preserve unobserved tests;
matching updates prune stale entries. Writes use atomic replacement and a
sidecar lock to prevent lost updates. If a killed writer leaves a stale lock,
remove it explicitly. The async test timeout covers the whole body, not an
individual round, and cannot interrupt sync or CPU-bound work.

Print `snektest --example benchmark` for a runnable example.
""",
    ),
    "schema": (
        "OpenAPI operations, negatives, and workflows",
        """## OpenAPI contracts

Install `snektest[schema]` and use `@test_schema` with a local OpenAPI JSON/YAML
file for positive contract cases per operation. The declaration is metadata only;
Snektest does not call the body. `base_url` and optional `headers` accept literals
(`str` and `dict[str, str]`) or zero-argument sync/async providers for operation
and workflow tests. Snektest resolves the URL and then the headers once per
case on the test loop, not per draw or workflow step. Providers return values;
use a fixture to own the service lifetime. Pass its function, not a call:

<!-- snektest-doc: skip-run -->
```python
from collections.abc import AsyncGenerator

from hypothesis import settings

from snektest import fixture, test_schema


@fixture(scope="session")
async def api_url() -> AsyncGenerator[str]:
    yield "http://127.0.0.1:8123"


@settings(max_examples=50, deadline=None)
@test_schema("openapi.json", base_url=api_url, mark="slow")
async def test_api_contract() -> None:
    ...
```

Each operation is independently selectable, for example
`test_api_contract[GET /users/{user_id}]`. Custom checks run in addition to the
server-error and response-schema checks. Positive mode does not require the
status code itself to be documented. In native Schemathesis `checks=`, raise
`AssertionError` to fail a check; returning `False` does not fail it. Pass a
native auth provider class through `auth=` for login and refresh flows.
Transport/configuration errors remain errors. Redirected output preserves
reproduction commands on their original lines; rerun the selector if the
fixture endpoint has already stopped.

Use `@test_schema_workflow` to generate sequences from explicit OpenAPI links and
inferred producer-consumer relationships:

<!-- snektest-doc: skip-run -->
```python
from hypothesis import settings

from snektest import test_schema_workflow


@settings(max_examples=50, stateful_step_count=8, deadline=None)
@test_schema_workflow(
    "openapi.json",
    base_url="http://127.0.0.1:8123",
    mark="slow",
)
async def test_api_workflows() -> None:
    ...
```

A workflow is one Snektest result so Hypothesis can shrink the whole operation
sequence. It accepts the same auth, checks, fixtures, timeout, marker, and
Hypothesis settings as `@test_schema`. Linkless schemas and malformed links fail
during collection with guidance. A workflow failure includes its minimized
method/path/status sequence in console and JSON output without credentials,
query values, or request bodies.

Use `generation="negative"` on `@test_schema` to generate requests that violate
the spec. A response passes only if it uses an allowed, documented 4xx status.
Set `expected_statuses` only with negative generation. Supply a non-empty
collection of 4xx integers or omit it to allow all documented 4xx statuses.
Positive mode with a status restriction or an unknown mode fails collection. Accepted 2xx responses and
all 5xx responses fail. Negative workflows are not supported. Negative operation
cases are named like `test_invalid_requests[negative POST /users]`. Auth, checks, filters, fixtures,
response validation, and Hypothesis settings still apply. An operation with no
negatable request constraints reports an error and should be excluded with
`SchemaFilter`.

Filter operations before case or workflow generation with
`operations=SchemaFilter(...)`. A `SchemaOperationSelector` matches exact path,
method, tag, and operation-ID fields with AND semantics; selector tuples are OR
alternatives, excludes win, and `exclude_deprecated=True` removes deprecated
operations. Workflow filters must retain both ends of at least one link.

Print `snektest --example schema` for the bundled contract test.
""",
    ),
    "graphql": (
        "SDL, introspection, and root-field filters",
        """## GraphQL contracts

Install `snektest[schema]` and pass local SDL or introspection JSON to
`@test_graphql`. It collects one case per query root field, such as
`test_graphql_contract[Query.greeting]`. Collection does not contact the endpoint.
Use a disposable service: even queries can have application-specific side effects.

For introspection, pass the saved JSON path instead of the SDL path, for example
`test_graphql("introspection.json", url="http://127.0.0.1:8000/graphql")`.
Both raw `{"__schema": ...}` exports and full `{"data": {"__schema": ...}}`
responses are accepted, including UTF-8 files with a BOM. JSON is recognized by
content; a `.json` suffix requires valid JSON. Responses containing non-empty
`errors` are rejected even when they also contain schema data. Export a successful
introspection response first; Snektest does not perform live introspection.

<!-- snektest-doc: skip-run -->
```python
from hypothesis import settings

from snektest import test_graphql


@settings(max_examples=50, deadline=None)
@test_graphql(
    "schema.graphql",
    url="http://127.0.0.1:8000/graphql",
    request_timeout=5.0,
    mark="slow",
)
async def test_graphql_contract() -> None:
    ...
```

The body is metadata-only and is not called. `url` is the complete HTTP endpoint,
including its path. Supply a URL string and optional header dictionary, or pass
zero-argument sync or async providers. Pass fixture functions without calling
them. Snektest resolves `url` then `headers` once per case on the test loop,
before generation starts. Pass a native Schemathesis auth provider class through
`auth=` for cached login or token refresh. `checks=` accepts native Schemathesis
checks in addition to the built-in checks; raise `AssertionError` for a contract
violation. Returning `False` does not fail a check. Other check exceptions
remain errors. Auth providers and checks run
in the Hypothesis worker thread, so resolve async resources through fixtures first.
Hypothesis generates positive operations and shrinks failures. HTTP server errors,
malformed JSON, and non-object responses fail. GraphQL `errors` may be absent,
null, or an empty list. A non-empty list or any other value fails, even with
HTTP 200, partial data, or malformed error details. Transport and configuration
exceptions remain errors. Failure messages include the root field, HTTP server-error status when applicable,
and generated query. Generated values and server error messages may contain sensitive data;
review diagnostics before sharing them.

Queries are selected by default. Mutations require `allow_mutations=True`,
which permits both kinds before filtering. A mutation filter alone never enables
writes. Generated mutations may delete or modify data, and Hypothesis can repeat
requests while shrinking a failure.

Pass `operations=GraphQLFilter(...)` to select exact root fields and kinds.
Each `GraphQLOperationSelector` combines `kind` and `field` with AND; the include
and exclude tuples are OR sets, and excludes win. An empty include tuple means
all eligible fields. Names are case-sensitive GraphQL field names, not dotted
labels or patterns. Kinds refer to query/mutation semantics even with custom
root type names. Selection preserves schema order and rejects empty results.

For example, opt into one mutation explicitly:

<!-- snektest-doc: skip-run -->
```python
from snektest import GraphQLFilter, GraphQLOperationSelector, test_graphql


@test_graphql(
    "schema.graphql",
    url="http://127.0.0.1:8000/graphql",
    allow_mutations=True,
    operations=GraphQLFilter(
        include=(GraphQLOperationSelector(kind="mutation", field="createWidget"),),
    ),
    mark="slow",
)
async def test_create_widget_contract() -> None:
    ...
```

With a default root type, this collects
`test_create_widget_contract[Mutation.createWidget]`, independently selectable
on the CLI. Subscriptions and stateful sequences remain unsupported. A pass
does not guarantee a 2xx status, the presence of `data`, or field types matching
the SDL. Use explicit checks or ordinary tests for those requirements.
Local and worker execution use the existing console, JSON, and JUnit reporters.

Print `snektest --example graphql` for the bundled contract test.
""",
    ),
    "startup": (
        "warning policy, imports, and signals",
        """## CLI startup

Use the installed executable or `python -m snektest` for standalone startup.
These entry points and `python -m snektest.cli` enable context-aware warnings
before collection and worker startup, without an environment variable.
Explicit Python startup choices win:
`python -X context_aware_warnings=0 -m snektest ...` or
`PYTHON_CONTEXT_AWARE_WARNINGS=0` opts out; `-X` beats the environment, while
`-E`/`-I` ignore the environment and still apply the default. Already-enabled
interpreters and explicit opt-outs do not restart.

Otherwise the CLI relaunches the same interpreter/venv with its options,
arguments, cwd and streams preserved. POSIX replaces the process without resetting
inherited ignored signals; Windows waits for the child and propagates its exit
status. Interpreter/site startup hooks may repeat, before collection. Importing
Snektest, programmatic runners, and direct `snektest.cli.main` calls keep the host
policy unchanged. This is startup policy, not hard interruption or cleanup.

### POSIX signals and background jobs

The CLI preserves inherited ignored SIGINT, SIGQUIT and SIGHUP; it does not
normalize background-job signals. Noninteractive shell `&` jobs commonly ignore
SIGINT/SIGQUIT; `nohup` concerns SIGHUP, not a SIGINT reset. Normal SIGINT requests
interruption (exit 2, an `interrupted` JSON error when shutdown completes).
Caught custom handlers cannot survive exec or worker spawn; an in-process custom
handler is preserved when no bootstrap relaunch is needed. Application signal
tests should explicitly establish their child's signal state before exec instead
of changing runner-global handlers. This applies locally and with workers.

A SIGINT sent only to the worker coordinator may terminate children without
fixture teardown. Local cooperative cleanup is bounded for async work, not hard
interruption of arbitrary sync code. SIGKILL/hard interruption may prevent cleanup
and final JSON; Snektest does not contain arbitrary subprocess trees.
See [CLI startup policy](docs/cli-startup.md#posix-signal-policy-108) for the tested
SIGINT-only background reset recipe and foreground/background/custom-handler
semantics. There is no signal-normalization flag; use an explicit launcher when
interruptible background execution is desired.

### Import behavior

The runtime and bundled examples use explicit lazy imports. Importing the package,
ordinary test decorators, and CLI help/version defer property/schema engines.
Ordinary CLI collection and runs don't load Pydantic for Snektest itself;
benchmark baselines, typing contracts, and test dependencies can still load it.
Definitions may still immediately resolve individual imports. One-time loading
costs move to first use; memory regressions separately bound cold and warmed runs.
The release gate also runs `python -X lazy_imports=all -m snektest tests`.
Collection eagerly completes top-level imports in selected test modules and
in their synthetic package namespace, including explicitly lazy imports, so
failures/output/warnings stay collection diagnostics. Function-local imports
remain execution-time work.
Engine registration uses a scoped filter that preserves unrelated import policy
and restores the caller's filter on exit; the interpreter mode is unchanged.
Unrelated third-party lazy-import compatibility remains application-owned.

The verified release matrix is GIL-enabled CPython 3.15 on Linux, macOS, and
Windows. Free-threaded CPython and other implementations are unsupported;
newer CPython versions are not yet verified.
""",
    ),
    "migration": (
        "0.16 to 0.17 upgrade",
        """## Migrating from 0.16 to 0.17

Recreate existing virtual environments with Python 3.15 before upgrading.
Python 3.15 or newer is required; Python 3.14 is no longer supported.
Run without Python optimization. False assertions in collected tests now
report failures instead of unexpected errors.

Import public errors, `Scope`, decorators, assertions, and fixtures from the
`snektest` package. Exported errors now share `SnektestError`, `Scope` is the
canonical scope type, and internal invariant errors are no longer public.
SKIP and XFAIL now exit successfully, while strict XPASS exits 1. Static xfail
converts only Snektest assertion failures. Programmatic results add
`SkippedResult`, `ExpectedFailureResult`, and `UnexpectedPassResult`, with JSON
statuses `skipped`, `expected_failure`, and `unexpected_pass`. Programmatic
runs now return `RunResult`. JSON consumers must handle the version-1 envelope
and canonical status names; JUnit is available through `--junit-output`.
Function teardown counts now count each failed fixture teardown.

Replace `@test([...])` and `Param` with `@cases` and one
`.case("id", ...)` call per row. Use explicit loops for products, and
update rerun selectors and stored benchmark entries with old multi-axis IDs
(for example, change `hello, world` to `hello-world`). Replace
`load_fixture(user())` with `user()` and `await load_fixture(client())` with
`await client()`. Fixture handle types and standalone handle contexts are
gone. Audit old `with fixture() as ...` calls: if the result is itself a
context manager, the code might still run but enter a different lifetime.
Use an ordinary context manager for standalone setup. Pass schema URL and
header providers by function name, not by calling them during import.

Review existing `@example` and `@seed` on `@test_hypothesis` tests: they were
silently ignored and now take effect. Invalid strategy bindings now fail in
collection, including with `--collect-only`.
""",
    ),
}

TOPICS: dict[str, str] = {name: guide for name, (_, guide) in _TOPIC_GUIDES.items()}

_QUICK_START = (
    """# Snektest quick start

Start with `@test` and `assert` in `test_*.py`. Add a fixture for cleanup or
`@cases` for named rows. Save this example as `test_price.py`; in a project,
import the implementation under test.

```python
from collections.abc import AsyncGenerator

from snektest import assert_raises, cases, fixture, test


def checkout(stock: dict[str, int], sku: str, quantity: int, unit_price: int) -> int:
    if not 0 < quantity <= stock[sku]:
        raise ValueError("invalid order quantity")
    stock[sku] -= quantity
    return quantity * unit_price


@fixture
async def inventory() -> AsyncGenerator[dict[str, int]]:
    yield {"notebook": 3}


@test
async def test_rejected_order_leaves_stock_available() -> None:
    stock = await inventory()

    with assert_raises(ValueError, match="invalid order quantity"):
        _ = checkout(stock, "notebook", 4, unit_price=3)

    assert stock["notebook"] == 3
    total = checkout(stock, "notebook", 3, unit_price=3)
    assert total == 9
    assert stock["notebook"] == 0


@cases
async def test_price(quantity: int, *, total_due: int, remaining: int) -> None:
    stock = await inventory()
    total = checkout(stock, "notebook", quantity, unit_price=3)
    assert total == total_due
    assert stock["notebook"] == remaining


test_price.case("small", 1, total_due=3, remaining=2)
test_price.case("large", 3, total_due=9, remaining=0)
```

Name the behavior; check effects and recovery with expectations visible in the
body or case row. Use `@test` for a function callable without arguments.
Assert and return `None`. Call fixtures in the body and await async fixtures;
Snektest owns cleanup. Register cases with unique IDs and immutable data.

From the project directory, use your existing `ty` and Snektest. With uv:

```bash
uv run ty check --error all
uv run snektest --collect-only test_price.py
uv run snektest test_price.py
uv run snektest 'test_price.py::test_price[small]'
```

Otherwise omit `uv run`. On failure, use a `Rerun:` command in the same
directory and environment.

## Topics

Read `snektest --agent-docs TOPIC` (`--llms TOPIC` is an alias); use `all` for
the full reference. Use `snektest --examples` to list names and
`snektest --example NAME` to print Python. For the `schema` and `graphql` templates,
check the prerequisites in `--examples` first.

"""
    + "\n".join(f"- `{name}`: {cue}" for name, (cue, _) in _TOPIC_GUIDES.items())
    + "\n"
)

AGENT_DOCS = _QUICK_START + "\n" + "\n".join(TOPICS.values())

EXAMPLE_FILES: dict[str, str] = {
    "anyio": "anyio_tests.py",
    "async": "async_tests.py",
    "basic": "basic_test.py",
    "benchmark": "benchmark.py",
    "fixtures": "fixtures.py",
    "temporary": "temporary.py",
    "graphql": "graphql.py",
    "logging": "log_capture.py",
    "memory": "memory.py",
    "outcomes": "outcomes.py",
    "parametrize": "parametrize.py",
    "schema": "schema.py",
    "stateful": "stateful.py",
    "transactions": "transactions.py",
    "typing": "type_contracts.py",
}


def get_agent_docs(topic: str | None = None) -> str:
    """Return the authoring quick start, a focused topic, or the full guide."""
    if topic is None:
        return _QUICK_START
    if topic == "all":
        return AGENT_DOCS
    if topic not in TOPICS:
        available = ", ".join(TOPICS)
        msg = (
            f"Unknown agent docs topic `{topic}`. Use one of: {available}, all. "
            "Run `snektest --agent-docs` for the topic index."
        )
        raise BadRequestError(msg)
    return TOPICS[topic]


def get_examples_listing() -> str:
    """Return a human-readable list of bundled examples."""
    lines = [
        "Bundled snektest examples:",
        *[f"  {name:<12} snektest --example {name}" for name in sorted(EXAMPLE_FILES)],
        "",
        "The schema and graphql templates need snektest[schema] and a disposable service.",
        "Before collection, supply openapi.json (schema) or schema.graphql (graphql).",
    ]
    return "\n".join(lines) + "\n"


def get_example_source(example_name: str) -> str:
    """Return the source code for a bundled example."""
    normalized_name = example_name.removesuffix(".py")
    file_name = EXAMPLE_FILES.get(normalized_name)
    if file_name is None:
        file_name = next(
            (
                candidate
                for candidate in EXAMPLE_FILES.values()
                if candidate.removesuffix(".py") == normalized_name
            ),
            None,
        )
    if file_name is None:
        available = ", ".join(sorted(EXAMPLE_FILES))
        msg = f"Unknown example `{example_name}`. Use one of: {available}"
        raise BadRequestError(msg)

    resource = files("snektest.examples").joinpath(file_name)
    return resource.read_text(encoding="utf-8")
