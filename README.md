# snektest

A type-safe, async-native Python testing framework.

## Installation

Snektest requires Python 3.15 or newer.

```bash
uv add snektest
```

Inspect the installed version with `snektest --version` or
`snektest.__version__`.

### Compatibility

The release gate defines supported environments. `requires-python = ">=3.15"`
allows installation on newer Python versions, but the tested support guarantee
is narrower:

| Runtime | Linux | macOS | Windows |
| --- | --- | --- | --- |
| CPython 3.15 (GIL-enabled) | Supported | Supported | Supported |
| CPython 3.15 (free-threaded) | Not supported | Not supported | Not supported |
| CPython 3.16+ | Not yet verified | Not yet verified | Not yet verified |
| Other Python implementations | Not supported | Not supported | Not supported |

Every supported cell runs the same release-health command on GitHub's current
Ubuntu, macOS, and Windows images. Free-threaded CPython remains unsupported
until the complete suite and dependency graph pass on that build.

OpenAPI contract testing is optional:

```bash
uv add 'snektest[schema]'
```

### Lazy imports

Snektest's runtime and bundled examples use Python 3.15's explicit lazy imports.
Importing `snektest`, decorating an ordinary test, and requesting CLI help or
version information do not initialize Hypothesis or the optional schema engines.
Module-level definitions can still resolve individual imports immediately.
One-time initialization moves to first use; [memory budgets](docs/large-suite-memory.md)
distinguish cold-start costs from warmed-run output retention.

Forced-lazy execution is also checked by the release gate:

```bash
uv run python -X lazy_imports=all -m snektest tests
```

Collection eagerly completes top-level imports in selected test modules and their
synthetic package namespace, even explicitly lazy imports. Import errors, output,
and warnings therefore remain collection diagnostics, not deferred test-body
failures. Function-local imports still happen when their function executes.
Snektest temporarily scopes eager registration to its supported property/schema
engines during initialization, restores the caller's import filter on every exit,
and never changes the interpreter's lazy-import mode. Unrelated dependency
compatibility under forced-lazy mode remains the application's responsibility;
see [import policy and validation](docs/lazy-imports.md).

## Type checking is part of the contract

snektest expects your test code to pass the strict `ty` type checker before
tests run, typically continuously through your editor. Install it as a
development dependency and run it through `uv`:

```sh
uv add --dev ty
uv run ty check
```

Contributors can install every locked development dependency with
`uv sync --locked --group dev`. The checker validates case registration against
the full test signature and tracks the values returned by fixture calls.
Collection also checks call shape, case IDs, and that each case table is
nonempty. It does not check types against annotations at runtime.

## Quick Start

Create a `test_*.py` file. Use `@test` when no configuration is needed
(`@test()` also works). Use `@test(mark=...)` to label the resources a test
may use so you can select a marker group:

```python
from collections.abc import AsyncGenerator

from snektest import fixture, test


@fixture
async def provide_number() -> AsyncGenerator[int]:
    yield 2


@test(mark="fast")
async def test_basic_math() -> None:
    given_number = await provide_number()

    result = given_number * 2
    assert result == 4


@test
def test_strings() -> None:
    assert "hello".upper() == "HELLO"
```

Run your tests:

```bash
snektest
```

Run one marker group when you want focused feedback:

```bash
snektest --mark fast
```

## Project information

Snektest is distributed under the [MIT License](LICENSE). See
[CHANGELOG.md](CHANGELOG.md) for release notes. Report vulnerabilities privately
using the instructions in [SECURITY.md](SECURITY.md).

## Migrating from 0.16 to 0.17

Version 0.17 requires Python 3.15 or newer; Python 3.14 is no longer supported.
Recreate existing virtual environments with Python 3.15 before upgrading.

Run without Python optimization. False `assert` statements in collected
test bodies now report failures rather than unexpected errors, including
for static expected failures. Existing assertion helpers remain available.

Version 0.17 made the runtime and typed interfaces match. Import public errors,
`Scope`, decorators, assertions, and fixtures from `snektest`, not implementation
modules. Exported framework errors now derive from `SnektestError`; `Scope` is the
single runtime and static fixture-scope type. Internal invariant failures are no
longer public.

SKIP, XFAIL, and XPASS are distinct results. Use `skip(reason)`, `xfail(reason)`,
or `@test(xfail="reason")`. SKIP and XFAIL exit successfully. XPASS is strict and
exits 1. Static xfail converts only Snektest assertion failures, so unrelated
exceptions remain errors. Programmatic `TestResult.result` values may now be
`SkippedResult`, `ExpectedFailureResult`, or `UnexpectedPassResult`, and JSON
uses `skipped`, `expected_failure`, and `unexpected_pass`.

`run_tests_programmatic` now returns `RunResult`, the normalized result used by
all reporters. JSON output is schema version 1 and always occupies stdout as one
document, including argument and collection errors. Consumers must read
`schema_version`, `kind`, `exit_code`, canonical status counts, and the `tests`
array instead of relying on the old unversioned summary object. JUnit output is
available through `--junit-output PATH`. Function fixture teardown counts now
count each failed teardown rather than each affected test.

### Migrating test declarations and fixture calls

- Replace `@test([...])` and `Param` with `@cases` and one
  `.case("id", ...)` registration per invocation. For old parameter axes,
  use explicit nested loops and choose a new ID such as `hello-world`
  instead of `hello, world`. Update exact rerun selectors and stored
  benchmark baseline entries that use those old multi-axis IDs.
- Review existing Hypothesis `@example` and `@seed` decorators on
  `@test_hypothesis` tests: they were silently ignored and now take effect.
  Strategy arguments that cannot bind to the test now fail during collection,
  including with `--collect-only`.
- Replace `load_fixture(user())` with `user()` and
  `await load_fixture(client())` with `await client()`. The public
  `load_fixture`, `Fixture`, and `AsyncFixture` APIs are removed. Helpers
  should take a resource directly or accept a zero-argument callable
  for deferred acquisition.
- Audit old `with resource() as value` and `async with resource() as value`
  calls, including module globals and fixture factories. If the returned
  resource is itself a context manager, the old syntax may still work but
  enter a different lifetime (for example, open a transaction on a
  borrowed connection). Use an ordinary context manager for standalone
  setup and teardown.
- For schema decorators, pass a fixture function, not a fixture call:
  `base_url=server`, not `base_url=server()`. The same applies to
  `url=` for GraphQL and to `headers=`.

## Features

### Fixtures

Define fixtures as generator functions decorated with `@fixture`, annotated
`Generator[T]` or `AsyncGenerator[T]`. Yield the resource once. Call a sync
fixture to get the resource, or await an async fixture call. The runner owns
teardown.

- A **function** fixture (`@fixture`) creates a fresh resource per call. Pass
  arguments at the call site, e.g. `make_user("Ada")`.
- A **session** fixture (`@fixture(scope="session")`) takes no arguments and
  caches its resource once per execution process.
- A **run** fixture (`@fixture(scope="run")`) is a zero-argument, module-level
  fixture set up lazily once by the command. Yield an inert stdlib-pickle
  descriptor of at most 1 MiB. Each worker receives an independent decoded
  copy, not a shared live resource such as a database connection.

`scope=` also accepts the corresponding `Scope` enum members. For
parameter-dependent setup, use a function fixture or have a cached fixture
return a factory.

```python
from collections.abc import AsyncGenerator

from snektest import fixture, test


@fixture(scope="session")
async def connection_pool() -> AsyncGenerator[dict[str, str]]:
    # One setup per execution process that calls the fixture.
    pool = {"host": "localhost", "status": "connected"}
    yield pool
    pool["status"] = "disconnected"


@test(mark="fast")
async def test_connection() -> None:
    pool = await connection_pool()
    assert pool["status"] == "connected"
```

Call fixtures in a running test or another fixture with an active lifetime.
Acquisition outside that lifetime raises `FixtureError`. For standalone setup,
use `contextlib.contextmanager` or `asynccontextmanager` to define a context
manager you can use both around the fixture's `yield` and in a script. A fixture
call does not manage a standalone lifetime.

#### Fixtures depending on fixtures

A fixture can depend on another by calling it in its own body. The rules:

- A **function** fixture may depend on a function, session, or run fixture.
- A **session** fixture may depend on another session or run fixture.
- A **run** fixture may depend on another run fixture.
- A **session** fixture may **not** depend on a function fixture: the session
  fixture is cached for that process's session and would outlive the per-test
  dependency, so snektest raises `FixtureError`.
- A function fixture depending on a session fixture reuses the cached session
  instance, exactly like a test would.
- An **async** fixture may depend on a sync or async fixture (await the async
  ones). A **sync** fixture can only depend on sync fixtures, since its body
  cannot await an async dependency.
- **Teardown is depending-fixture-first**: a fixture is torn down before the
  fixtures it loaded, so it may safely use them during its own teardown. This
  holds across function, session, and run scope.

If function or session setup raises, look for a `Fixture setup:` note alongside
the original traceback. It lists the available dependency path by fixture name
and scope, without argument or resource values. Snektest adds the note to the
report, not the exception itself. Treat it as a hint, not a complete trace of
run-fixture setup across processes, cancellation, or teardown.

```python
from collections.abc import Generator

from snektest import assert_eq, fixture, test


@fixture(scope="session")
def base_config() -> Generator[dict[str, str]]:
    yield {"region": "us-east-1"}


@fixture
def client() -> Generator[dict[str, str]]:
    # Function fixture reusing the cached session fixture above.
    config = base_config()
    yield {"region": config["region"], "session": "open"}


@fixture
def request_scope() -> Generator[dict[str, str]]:
    conn = client()
    yield dict(conn)
    # `client` is still alive here: a depending fixture tears down before its
    # dependency, so teardown may use it.
    assert_eq(conn["session"], "open")


@test(mark="fast")
def test_layered_fixtures() -> None:
    scope = request_scope()
    assert_eq(scope["region"], "us-east-1")
```

A session fixture that tries to load a function fixture is rejected:

<!-- snektest-doc: expect-fail -->
```python
from collections.abc import Generator

from snektest import fixture, test


@fixture
def temp_file() -> Generator[str]:
    yield "/tmp/scratch"


@fixture(scope="session")
def cache() -> Generator[dict[str, str]]:
    # FixtureError: a session fixture cannot depend on a function fixture.
    path = temp_file()
    yield {"path": path}


@test(mark="fast")
def test_session_cannot_use_function_fixture() -> None:
    _ = cache()
```

Prefer acquiring fixtures before actions and assertions so setup is not hidden
behind an earlier failure or branch.

### Managed temporary directories

`temporary_directory(*, base=None, retention="never") -> Path` is a sync fixture
that you can call directly in sync or async tests and fixture setup. Each call returns a
unique private absolute path; ordinary resource teardown and test-task/background
classification finish before directory policy runs.

```python
from snektest import assert_eq, temporary_directory, test


@test(mark="medium")
def test_owned_file() -> None:
    root = temporary_directory(retention="on-failure")
    target = root / "payload.txt"
    _ = target.write_text("payload", encoding="utf-8")
    assert_eq(target.read_text(encoding="utf-8"), "payload")
```

Default `"never"` attempts cleanup even on failure. `"on-failure"` retains FAIL,
ERROR, XPASS, setup/teardown and background failures, but not consumed exceptions
or SKIP/XFAIL. `"always"` keeps successful artifacts too. Completed console runs
report paths only; JSON schema version 1 adds optional `retained_directories`
arrays on individual tests and the run aggregate. Cleanup errors remain fixture
errors alongside the original test failure; no artifact contents are attached.

Use `base=` with an **existing**, short, private directory to avoid a small tmpfs
or long socket paths. Pass the allocated path explicitly to dependencies/children;
Snektest never changes global `TMPDIR`, sweeps unrelated data, or stops processes.
Stop/reap consumers before deletion. Roots allocated during session-fixture setup
survive that process's session teardown; session retain-on-failure considers any
failure observed by that process, not other workers or later run-fixture errors.
Run-fixture and standalone context-manager ownership are unsupported. Console
reports list retained paths after failure details, grouped by the test that
retained them when it has multiple paths.

Recursive removal runs off the shared event loop and waits through caller
cancellation. Filesystem threads cannot be interrupted, so a stalled removal can
exceed `--timeout` and still needs an outer process/CI deadline. Crashes/SIGKILL
can orphan roots, and interrupted runs may lack a completed path report. Retained
or orphaned roots require deliberate owner-checked cleanup; there is no automatic
historical pruning. Print `snektest --example temporary` and read
[temporary-directory policy](docs/temporary-directories.md) for ordering and limits.

### Rich Assertions

Use Python `assert` for ordinary checks in `test_*.py`. Put the observed
value on the left of `==`. Add a message after a comma for context; it's
evaluated only on failure and does **not** replace the comparison.

<!-- snektest-doc: expect-fail -->
```python
from snektest import test


@test(mark="fast")
def test_delivery() -> None:
    stored = {"ids": [5, 37]}
    assert stored == {"ids": [5, 63]}, "stored deliveries"
```

```text
E       stored deliveries
E       assert stored == {"ids": [5, 63]}
E       {'ids': [5, 37]} != {'ids': [5, 63]}
E       Differing keys: ['ids']
E       First differing index at $['ids']: 1
E       At $['ids'][1]: 37 != 63
```

Write `assert item is not None` or `assert isinstance(item, str)` to
narrow the existing variable. Use `assert flag is True` for an exact
boolean; `assert flag` tests truthiness. A chain like
`assert 0 < await usage() < limit` evaluates the middle expression once
and short-circuits. A top-level `and` points to the first false immediate
clause, with operand details if it is a comparison. The combined limit is eight
checks, counting each comparison link separately. Longer chains and conjunctions,
and predicates such as top-level `or` and `not`, show only the expression. Split
complex checks into separate assertions when each can stand on its own; keep any
short-circuit guards that protect later expressions. See
[assertion behavior and limits](docs/native-assertions.md).

A false statement in a collected test is an `AssertionFailure` and honors
`xfail=`. An application `AssertionError` or an explicit `raise AssertionError`
is still an error. Rewriting is scoped to test modules during collection;
use explicit helpers for reusable checks in ordinary imported modules.
Use `assert_raises` for expected exceptions. Collection refuses optimized
Python (`-O`, `-OO`, nonzero `PYTHONOPTIMIZE`) because it can silently
remove assertions from imports. Keep setup and other actions outside checks.

**Explicit helpers remain supported.** `assert_eq(actual, expected)`
keeps its existing `actual != expected` failure test. Custom classes can
define this differently from `not (actual == expected)`. Failures explain long strings with a zero-based
character position and nearby context, multiline strings with an expected-to-actual
unified diff, and byte strings with a zero-based byte offset and escaped context.
Exact built-in dictionaries/lists/tuples report missing/extra keys or the first
differing index and nested path.

Passing comparisons do not load the failure formatter. A non-empty `msg=` remains
the complete custom message; an empty message retains the default explanation.
Diagnostics never invoke custom representation or additional custom equality
hooks: unsupported objects and built-in subclasses use opaque previews. Work and
output are capped (8,000 generated characters); limit notices distinguish omitted
details from equality. These explanations appear in console details and existing
JSON exception messages without changing schema version 1. See
[diagnostic limits and safety](docs/equality-diagnostics.md).

For example:

<!-- snektest-doc: expect-fail -->
```python
from snektest import assert_eq, test


@test(mark="fast")
def test_show_dict_diff() -> None:
    assert_eq({"name": "alice", "age": 30}, {"name": "bob", "age": 30})
```

```text
E       {'name': 'alice', 'age': 30} != {'name': 'bob', 'age': 30}
E       Differing keys: ['name']
E       At $['name']: 'alice' != 'bob'
```

<!-- snektest-doc: expect-fail -->
```python
from snektest import assert_in, test


@test(mark="fast")
def test_show_in_assertion() -> None:
    assert_in("qux", ["foo", "bar", "baz"])
```

```text
E       'qux' not found in ['foo', 'bar', 'baz']
```

### Explicit log capture

`capture_logs(logger, *, level=logging.DEBUG)` captures a named stdlib logger
hierarchy. Pass an explicit logger name or `logging.Logger` (`""` selects root).
Use ordinary `with` in both sync and async tests:

```python
import logging

from snektest import assert_eq, capture_logs, test


@test(mark="fast")
def test_structured_logging() -> None:
    logger = logging.getLogger("example.service")
    with capture_logs(logger, level=logging.INFO) as logs:
        logger.info("opened %s", "sqlite", extra={"backend": "sqlite"})
    assert_eq(logs.messages, ("opened sqlite",))
    assert_eq(vars(logs.records[0])["backend"], "sqlite")
```

The returned `LogCapture` exposes `.records: tuple[logging.LogRecord, ...]` and
`.messages: tuple[str, ...]` snapshots, readable during and after capture. Records
are the original mutable objects, not deep copies; messages render a fresh
snapshot with `LogRecord.getMessage()` on each access. Rendering exceptions use
`<log message unavailable>` without exposing exception text or arguments;
interruptions still propagate.

Capture is process-local and includes records from all threads, not just the
current async task. Nested and overlapping scopes have independent thresholds,
including out-of-order exit. Application handlers stay attached; temporary logger
level changes are restored; unchanged levels are not reconfigured. If an
application-defined setter rejects restoration, its error propagates while
capture ownership is retired and other active scopes are refreshed. Lowering a
logger threshold can also enable messages
for existing application handlers. Descendant levels/filters/propagation,
disabled source loggers, and global `logging.disable()` still apply. `NOTSET`
captures currently enabled emissions without lowering the logger threshold.
Levels must be non-negative integers (not booleans); contexts are single-use.

To include fixture teardown, put the capture **inside the fixture** around its
`yield`; a context in the test body exits before function-fixture teardown.
See `snektest --example logging`. Captured records may contain secrets and are
retained only by callers, not automatically attached to results or redacted.
Existing handlers may still print logs into normal output capture. Coordinate
external logging reconfiguration rather than changing the same logger's settings
while captures are active. See [lifetime and concurrency details](docs/log-capture.md).

### Async Support

Write async tests as naturally as sync ones:

```python
import asyncio
import time

from snektest import assert_eq, test


@test(mark="fast")
def test_sync_operation() -> None:
    time.sleep(0.1)
    result = "completed"
    assert_eq(result, "completed")


@test(mark="fast")
async def test_async_operation() -> None:
    await asyncio.sleep(0.1)
    result = "completed"
    assert_eq(result, "completed")
```

Async tests fail if they finish with tasks they created still pending. Snektest
tears down function fixtures first, then cancels test-owned tasks. A task created
during fixture setup belongs to that fixture and remains alive through its
teardown; the fixture must stop it before returning. Session-owned tasks may stay
alive between tests. Snektest reports tasks abandoned by fixture teardown against
the responsible fixture. Tasks created by an embedding host application are not
touched. Keep references to tasks you start, and await them or cancel and await
them before their owning test or fixture ends.

For asyncio leaks, look for up to eight exception notes with task names and,
where available, coroutine names and locations. Name your tasks to make them
recognizable. During the run, Snektest chains the asyncio loop's task factory to
retain pending native tasks it owns, so garbage collection cannot hide those
leaks. The creation location is where
Python made the coroutine, not necessarily where the task was scheduled. The
standalone asyncio runner enables one frame of origin tracking if it was off;
embedded runs leave the host's setting alone and may show a suspension line
instead. The notes do not change result classification or replace an existing
error. Trio creation information is unchanged.

Failed setup retains fixture task ownership even if it never yields. At that
fixture's scope teardown, Snektest cancels its abandoned tasks and reports any
cleanup failures separately from the original setup error. Retrying a failed
session fixture does not discard the earlier attempt's cleanup. Shared async
session setup remains fixture-owned when a test cancels its waiter, so a later
test can finish loading it. At scope teardown, cancellation of unfinished setup
is bounded too; resistance and cleanup errors become fixture teardown diagnostics.
Function setup left pending when its test returns counts as abandoned fixture
work and is cleaned before the next test. Use `try`/`finally` around background-task setup as well as the
fixture's `yield` to stop tasks yourself on either path.

#### AnyIO and native async backends

For AnyIO APIs or libraries that use them, install the optional integration:

```bash
uv add 'snektest[anyio]'
```

Snektest defaults to **asyncio**. For native Trio, install
`uv add 'snektest[anyio,trio]'` and select `snektest --backend trio tests/`.
Await AnyIO operations directly on either backend; do not call `anyio.run()`
inside a test or start another event loop:

```python
from anyio.to_thread import run_sync

from snektest import assert_eq, test


@test(mark="medium")
async def test_anyio_offload() -> None:
    assert_eq(await run_sync(lambda: 42), 42)
```

Each managed **async fixture** keeps setup, `yield`, and teardown in one
fixture-owned task, for function, session, and run scopes. AnyIO task groups,
cancel scopes, and library async context managers can span its `yield`. Protect
the yield with `try`/`finally` and stop background services during teardown;
a task group does not automatically stop a forever-running child on normal exit.
Print `snektest --example anyio` for a fixture-backed service.

The fixture initially inherits its loader's context, but its `ContextVar`
changes stay in the fixture task; they do not bind the test's context. Return
resources/context explicitly through yielded values. Its cancel scopes govern
the fixture and its children, not the test body. Synchronous generator fixtures
retain synchronous loading; task-local runtime scopes spanning `yield` require
an async fixture. Dependency teardown order, shared cached setup, and cleanup
budgets remain unchanged. Function loads after function teardown starts are
rejected, including from abandoned-task finalizers.

Idle AnyIO asyncio pool workers registered with the current loop are not thread leaks.
This is identity-based, not a thread-name exemption. New busy/abandoned workers
and raw lookalike threads still fail the ordinary thread check. Existing-thread
work is not comprehensively tracked, and no thread can be forcibly stopped.
AnyIO remains optional and is not imported by core execution merely to inspect
threads. The extra selects AnyIO `>=4.16.0,<5`.

`--backend asyncio|trio` is explicit and command-wide: local execution, the
fixture host, original/replacement workers, and fixture/task lifetimes all use
that engine. Trio requires the optional `snektest[trio]` extra (`>=0.35,<0.36`);
unknown or unavailable engines fail before test imports, without fallback.
Asyncio-specific libraries still require asyncio. Save `snektest --example anyio`
to a file and run it with either backend.

Embedding applications call `snektest.cli.run_tests_programmatic(...,
backend="trio")` from a matching native Trio or AnyIO-with-Trio runtime. Omission
means asyncio, not autodetection; Snektest does not replace its caller's runtime.
Trio cleanup is cooperative: owned work surviving the cleanup budget aborts
before another selected case, without unsafe cross-task coroutine closure.
Shielding can postpone body timeouts and native shutdown can still need an outer
process deadline. Trio's daemon thread cache follows the existing daemon
exemption; cancelling an offload does not stop its thread. Asyncio retains its
existing cleanup behavior. See [backend policy and limitations](docs/async-backends.md).

### Skips and known defects

Call `skip(reason)` when the current environment cannot run a test. Call
`xfail(reason)` when the test reaches a known defect dynamically. Every reason
must be a non-empty, already-trimmed string.

Use `xfail=` on `@test` when the whole test tracks a known assertion defect. A
Snektest assertion failure then reports XFAIL. If the assertion starts passing,
the test reports XPASS and the command exits with status 1 until you remove the
stale declaration. Unexpected exceptions remain errors rather than being hidden
as expected failures.

The same rule applies to concurrent work. If an `asyncio.TaskGroup` raises
an `ExceptionGroup` containing only Snektest assertion failures, the test
reports one failure (or XFAIL). A nested group containing even one unexpected
exception, including an application `AssertionError`, reports an error.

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

SKIP and XFAIL do not fail the command. XPASS is strict and does. Function
fixtures established before a dynamic outcome still tear down; any teardown
failure is reported and makes the command fail. Console output, JSON output, and
`run_tests_programmatic` retain each state and reason.

| Test outcome | JSON status | Summary count | Exit status by itself |
| --- | --- | --- | --- |
| Pass | `passed` | `passed` | 0 |
| Skip | `skipped` | `skipped` | 0 |
| Expected failure | `expected_failure` | `expected_failures` | 0 |
| Unexpected pass | `unexpected_pass` | `unexpected_passes` | 1 |
| Assertion failure | `failed` | `failed` | 1 |
| Unexpected exception | `error` | `errors` | 1 |

Fixture teardown does not replace the test outcome. Function teardown increments
`fixture_teardown_failed` once for each failed teardown, with every record in the
test's `fixture_teardown_failures`. Session and run teardown failures have
separate counts. Any teardown failure makes the command exit 1. Console progress
flags function teardown failures and distinguishes a passed body from a clean
pass. Mixed runs exit 1 if any row or teardown condition says 1.

### Performance Benchmarks

Use `assert_benchmark(median_below=..., p95_below=...)` to assert the typical
and/or tail latency of a sync or async operation. At least one budget is
required. Put one-time setup before the context, then loop the timed operation
over `timing.rounds`. Snektest discards warmups and reports min, median,
nearest-rank p95, mean, and population standard deviation. Durations and budgets
are seconds. GC is suspended during measured rounds by default; pass
`disable_gc=False` to retain normal GC behavior. Benchmark contexts cannot
overlap because concurrent regions would distort both timings and process-wide
GC state.

Pass `name=` when a test contains multiple timed regions. Names appear in the
console and JSON output and give each region a stable identity for external
result tracking.

```python
import asyncio

from snektest import assert_benchmark, test


@test(mark="fast")
def test_list_copy_latency() -> None:
    with assert_benchmark(
        name="list copy",
        median_below=0.01,
        median_regression_below=0.10,
        regression_noise_floor=0.000001,
        rounds=20,
        warmup=3,
    ) as timing:
        for _ in timing.rounds:
            _ = list(range(100))


@test(mark="fast")
async def test_async_checkpoint_latency() -> None:
    with assert_benchmark(
        name="async checkpoint", median_below=0.01, rounds=20, warmup=3
    ) as timing:
        for _ in timing.rounds:
            await asyncio.sleep(0)
```

Set only the statistic that should gate the test, or set both. Budgets are
checked with strict `<` on context exit, raising `AssertionFailure`.
Statistics remain readable afterwards as `timing.min_seconds`,
`timing.median_seconds`, `timing.p95_seconds`, `timing.mean_seconds`, and
`timing.stddev_seconds`. `--timeout` bounds a complete async test, not an
individual benchmark round; it cannot interrupt synchronous or CPU-bound work.

To catch changes relative to a stored median, set
`median_regression_below=` to the maximum fractional increase. For example,
`0.10` allows an increase below 10%. `regression_noise_floor=` adds an absolute
allowance in seconds for timings where a small fixed change would look like a
large percentage. The allowed increase is
`max(baseline median * median_regression_below, regression_noise_floor)`.

The observed median must be strictly below the baseline plus that allowance.
The console shows this effective threshold as `baseline limit=<…>` alongside the
separate absolute budget, if configured.
Regression-gated regions require a unique `name=`. The relative gate is active
only in baseline comparison mode; ordinary runs still enforce the existing
absolute `median_below` and `p95_below` budgets.

Create or update a machine-bound snapshot after a passing run, then compare:

```bash
snektest --update-benchmark-baseline .snektest-benchmarks.json tests/performance
snektest --benchmark-baseline .snektest-benchmarks.json tests/performance
```

Only regions with `median_regression_below=` are stored. The identity combines
the path relative to the nearest `pyproject.toml`, test function, parameter case,
and region name. Changing rounds, warmup, or `disable_gc` requires an update.
A filtered update replaces matching entries and preserves unselected entries;
a `--mark` or `-k` update conservatively replaces only tests it observed. Snektest never
writes a baseline when the run, fixture teardown, or collection fails.
Comparison ignores stored entries outside the current run. A renamed opted-in
region therefore fails as a missing current baseline; an update over the old and
new scope removes the stale identity and records the new one.
Updates use a sidecar lock and atomic replacement. Concurrent writers fail
instead of overwriting one another; if a process is killed during an update,
remove the reported stale `.lock` file before retrying.

The JSON file records the Python implementation/version, operating system,
architecture, CPU model, and logical CPU count. Comparison and update refuse a
machine mismatch. This metadata detects incompatible environments; it does not
normalize timings. On a shared hosted CI pool, generate the baseline from the
base branch and compare the proposed change earlier and later in the same job,
using a file outside the checkout so it survives the branch switch. Commit raw
snapshots only when a dedicated runner keeps the machine class fixed. Stored
p95 regression gates, history, statistical significance tests, and cross-machine
normalization remain out of scope.

For example, a pull-request job can use a second worktree while keeping both runs
on one allocated machine:

```bash
git fetch origin "$GITHUB_BASE_REF"
git worktree add "$RUNNER_TEMP/snektest-base" "origin/$GITHUB_BASE_REF"
(cd "$RUNNER_TEMP/snektest-base" && uv run snektest \
  --update-benchmark-baseline "$RUNNER_TEMP/snektest-benchmarks.json" \
  tests/performance)
uv run snektest \
  --benchmark-baseline "$RUNNER_TEMP/snektest-benchmarks.json" \
  tests/performance
```

A budgetless call is rejected by the type checker:

<!-- snektest-doc: expect-type-error=no-matching-overload, skip-run -->
```python
from snektest import assert_benchmark, test


@test(mark="fast")
def test_needs_a_timing_budget() -> None:
    with assert_benchmark():
        pass
```

### Parameterized Tests

Use `@cases` for example-based tests that run with multiple inputs. At module
level, register one invocation per `.case("id", ...)` call. The ID is
positional-only; the remaining arguments follow the test's signature, including
keywords and defaults. Use `@test` instead for a single invocation that needs no
arguments. Both decorators accept `mark`, `mutex`, and `xfail`.

```python
from snektest import cases


@cases(mark="fast")
def test_price(name: str, amount: int, *, expected: str, currency: str = "USD") -> None:
    result = f"{name}: {amount} {currency}"
    assert result == expected


test_price.case("small", name="notebook", amount=2, expected="notebook: 2 USD")
test_price.case("large", "shelf", 200, expected="shelf: 200 EUR", currency="EUR")


@cases(mark="fast")
def test_cartesian_product(greeting: str, target: str) -> None:
    assert f"{greeting} {target}".split() == [greeting, target]


for greeting in ("hello", "hi"):
    for target in ("world", "there"):
        test_cartesian_product.case(f"{greeting}-{target}", greeting, target)
```

Use a row per specific example or an explicit loop for every combination; there
is no implicit product. Register during import in the declaring module. Python
evaluates case arguments then, so register inputs as data and acquire fixtures
inside the body. The declaration is a registrar, not a function to call.
Collection freezes cases in registration order. Each `@cases` declaration needs
1 to 10,000 registrations, even with `--allow-empty`. Invalid, duplicate, or late
registrations are errors. IDs must be nonempty and cannot contain `, `, `[`, or `]`.
Choose stable IDs without relying on value representations.

When a case fails, the console shows the assertion traceback, a `Case:`
location for the registration and a `Rerun:` command. A loop can register
many cases at one line. The selector identifies the invocation, so it still
works if you move the registration.

Save the block as `test_parametrize.py`. List the selectors before running
one exact case; quote selectors containing brackets or spaces in a shell:

```bash
snektest test_parametrize.py --collect-only
snektest 'test_parametrize.py::test_price[small]'
snektest 'test_parametrize.py::test_cartesian_product[hello-world]'
```

Run `snektest --example parametrize` for the bundled example, including a test
whose argument is typed as a `Literal` union.

### Static Type Checking

`@cases` preserves the full test signature for the checker. For example, the
checker rejects a string in the fourth argument of an invocation that expects
an integer there:

<!-- snektest-doc: expect-type-error=invalid-argument-type@9, skip-run -->
```python
from snektest import cases


@cases
def test_sum(a: int, b: int, c: int, *, expected: int) -> None:
    assert a + b + c == expected


test_sum.case("wrong-type", 1, 2, 3, expected="6")
```

Fixture decorators preserve input parameters and expose the yielded value type
(awaited for async fixtures). The checker does not verify ambient fixture
lifetimes. See [property testing](#property-based-testing-with-hypothesis) for
`@test_hypothesis` typing limits.

### Python-native type contracts

Install `snektest[typing]` to check consumer typing behavior with the pinned ty
checker. Use bare `@test_typing` on a module-level sync or
async function. Its body is analyzed, never executed; parameters are symbolic
inputs, not runtime fixtures. Static tests receive the `slow` marker.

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
module imports work, including imports inside static bodies. Marker resolution
uses source bindings rather than mutable runtime globals. Copied, re-exported,
and dynamically looked-up marker values are unsupported. Keep source files
unchanged during a run; detected edits are errors. Source checks are not atomic
filesystem protection against concurrent writers.

Run and select these functions through the usual Snektest commands, locally or
with workers. Ordinary `ty check` deliberately skips their bodies through both
package and implementation-module stubs; **run Snektest to validate the contracts**,
including positive `assert_type` assertions. The
static run checks the original source with a temporary partial stub, preserving
imports and source locations, using the current interpreter and isolated strict
rules rather than ambient ty configuration. Ordinary runtime tests and
`--collect-only` do not launch ty.

Use `--typing-config FILE` for an explicit native ty configuration, or pass
`typing_config=Path(...)` to `run_tests_programmatic`. Otherwise Snektest uses
isolated strict rules, not ambient project configuration or `TY_CONFIG_FILE`.
The checker defaults to the current interpreter; native `environment.python`
selects another interpreter/environment and `environment.extra-paths` selects
additional import roots. These are explicit native ty settings, not new Python
contract declarations. Only Snektest's package is exposed to the checker, not its
host's entire package directory. Non-standard runtime `sys.path` additions need
matching native `extra-paths`; they are not implicitly inherited.
`deprecated`, `type-assertion-failure`, and
`import-not-found` remain errors even when the file relaxes other rules.
Every per-file override must preserve these three rules at `error`; overrides
that lower them directly or through `all` are configuration errors, even if their
patterns do not match the selected file. Restore the three rules explicitly when
using a per-file `all = "ignore"`. Ignored expected diagnostics still cause
missing-expectation failures. Config
parse/startup failures are errors, not successful type rejections. This option is
run-local, not a persistent `[tool.snektest]` setting.

Each execution process retains at most the most recent validated file report,
reusing it for same-source contracts in the same run. Later runs and replacement
workers start fresh; switching files can require another invocation. Keep all
source/dependency files unchanged during a run. Explicit configuration edits
invalidate reuse. This preserves selection and fail-fast without running bodies.

Use a single bare decorator; stacked decorators can disable analysis and are
rejected. Only the documented literal `with assert_type_error("rule")` form
(or its imported alias/qualified spelling) declares an expected error. Other
Python context managers are ordinary type checks, not rejection assertions.
Known marker escapes through copied/re-exported bindings and direct dynamic
lookups are rejected. Checker output and process waits are bounded; cleanup
kills/reaps the child and drains its pipes. Collection/imports still require an
external command timeout. See `snektest --example typing` for sync/async examples.

### Public Errors

Catch user-facing framework failures with `SnektestError`. Its exported
subclasses are `AssertionFailure`, `BadRequestError`, `CollectionError`,
`FixtureError`, `SchemaGenerationError`, and `TestTimeoutError`. All are also
ordinary `Exception` subclasses. `AssertionFailure` remains an `AssertionError`.
Internal invariant failures are not exported from the top-level package.

## Running Tests

Standalone CLI commands enable **context-aware warnings** before collection,
including in workers. Explicit Python settings win: use
`python -X context_aware_warnings=0 -m snektest ...` or set
`PYTHON_CONTEXT_AWARE_WARNINGS=0` to opt out. `-X` takes precedence over the
environment; `-E`/`-I` ignore the environment, not the CLI default. Already-enabled
interpreters and explicit opt-outs do not restart.

Otherwise the CLI relaunches the same interpreter, preserving its venv, options,
arguments and streams. POSIX keeps the PID and inherited ignored signals; Windows
uses a waiting parent and propagates the child exit status. Interpreter/site
startup hooks may repeat; collection starts only after the policy is established.
Library imports, programmatic runners, and direct `snektest.cli.main` calls leave
the embedding application's startup policy untouched. See
[CLI startup policy](docs/cli-startup.md) for process, signal, and startup-hook
limits. There is no new Snektest configuration key or flag.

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

### Live lifecycle progress

Use a **new sidecar path** to see activity before a result is available, including
with JSON stdout and process workers:

```bash
snektest --json-output --progress-output progress-001.jsonl tests/ >results.json
# In another terminal:
tail -f progress-001.jsonl
```

`--progress-interval SECONDS` sets still-running snapshots (default 5 seconds,
finite and at least 0.05). Version-1 JSONL records identify collection/current
file, test start/finish, managed fixture setup/teardown, and worker incarnation.
Canonical selectors have occurrence ordinals and a reserved attempt identity.
The final `run_finished` records completion/interruption; its absence means an
incomplete stream. Worker crashes or coordinator interruption can leave unmatched
child phases even with a terminal event—this is not proof of fixture cleanup.

Progress never interleaves with stdout JSON or includes captured user output,
exception messages, locals, or stacks. Metadata text, active snapshots, and output
are bounded (16 MiB plus truncation/terminal markers). Oversized selectors are
explicitly clipped; use ordinals and final results to recover their full spelling.
Existing paths are protected; a companion `.lock` file is used while writing.
Still-running snapshots come from an observer thread, not a hard deadline or proof
of deadlock. An event-loop heartbeat cannot run on a synchronously blocked loop;
the observer thread can also be stalled by GIL/native/IO work. SIGKILL/hard
interruption need not emit final events/JSON or clean up subprocess trees.
See [lifecycle progress](docs/progress.md) for record semantics, failure handling,
privacy, resource limits, and platform validation boundaries. Print `--example basic`
for the bundled command recipe. The existing completion reporter interface and
JSON result schema version 1 are unchanged; no persistent progress config is added.

### Collection errors

A collection failure exits 2 and shows the selected file/filter, original error,
and useful user-code source context instead of a framework traceback. Syntax
source/carets, meaningful causes, notes, and exception-group members remain
visible. Common parameter-construction errors include corrective guidance.
For a missing module, check the import name and make sure your project and its
dependencies are installed in the same Python environment as Snektest.

Rerun with `--full-traceback` for framework and dependency frames:

```sh
snektest --full-traceback tests/test_example.py
snektest --full-traceback --collect-only tests/test_example.py
snektest --full-traceback --workers 2 tests/test_example.py
```

Both displays are bounded and explicitly mark truncation; full detail does not
dump locals or mean unlimited output. `--full-traceback` does not change JSON
schema version 1, captured collection diagnostics, selection, or execution.
Use `--json-output` to retain structured exceptions and captured import
output/warnings. See [collection error diagnostics](docs/collection-errors.md)
for frame selection, display limits, and worker behavior.

### Release health

Run the complete release gate before opening a pull request:

```sh
uv run --locked python scripts/release_check.py
```

GitHub Actions runs this exact command on Python 3.15 under Linux, macOS, and
Windows with a 15-minute job timeout. It checks the lock, formatting, lint, ty,
production dependency advisories, all tests in normal and forced-lazy modes,
90% core-package coverage, release artifact manifests, and independent wheel and source-archive installations.

A release tag must exactly match `v` plus `snektest.__version__` and point to a
pull request merged into `main`. Repository rules prevent updates or deletion of
`v*` tags. After the same gate passes, the tag workflow publishes from the
`pypi` environment through trusted publishing and emits PyPI attestations.

Collection completes before execution. Directory files are ordered by normalized
path, test cases retain source definition order, and filters retain command-line
order. Absolute and relative paths resolve to the same module identity;
package-relative imports work. A module imports once when overlapping filters
select it in one run and imports fresh in a later run. Decorated functions
imported from another module are not collected as local tests. With output
capture enabled, JSON records import output and warnings separately from test
output. They cannot prefix or otherwise corrupt the JSON document.

```sh
# Run all tests (context-aware warnings enabled by default)
snektest

# Explicitly test Python's legacy warnings behavior instead
python -X context_aware_warnings=0 -m snektest tests/test_example.py

# Run specific file
snektest tests/test_myfeature.py

# Run specific test
snektest tests/test_myfeature.py::test_something
# If an explicit test name or parameter case is not found, snektest exits with an error.

# List deterministic selectors without executing test bodies
snektest --collect-only

# Stop after the first failure, error, XPASS, or function teardown failure
snektest --fail-fast

# Show the ten slowest completed tests and direct rerun selectors
snektest --durations 10

# Run tests with a marker
snektest --mark fast

# Search names, parameter cases, and markers with pytest-style expressions
snektest -k "fixture and not teardown"
snektest tests/ -k "graphql or openapi" --collect-only

# Empty files, directories, filters, and marker selections fail by default.
# Opt in only when a zero-test command is intentional.
snektest --allow-empty --mark fast

# Run in four persistent execution workers (plus one fixture host)
snektest --workers 4

# Choose the lesser of available process CPUs and selected cases
snektest -n auto

# Override the default 60-second async-test timeout
snektest --timeout 5

# Disable the async-test body timeout; cleanup remains bounded
snektest --no-timeout

# Disable stdout/stderr capture
snektest -s

# Print one versioned JSON document
snektest --json-output

# Print structured-output schema versions supported by this installation
snektest --output-schema-versions

# Keep test output uncaptured inside the JSON document
snektest -s --json-output

# Write a JUnit XML report while retaining normal console output
snektest --junit-output reports/snektest.xml

# Before authoring tests, read the guide and copy the relevant example
snektest --agent-docs
python -m snektest --agent-docs

# List or print bundled examples
snektest --examples
snektest --example async
snektest --example parametrize > test_parametrize.py
snektest --example basic > test_basic.py

# Inspect exact case names before running one quoted selector
snektest test_parametrize.py --collect-only
snektest 'test_parametrize.py::test_price[small]'

# Drop into post-mortem debugging on first failure
snektest --pdb

# Run with coverage.py
coverage run -m snektest
```

### Project defaults

The nearest `pyproject.toml` may define daily defaults. Paths are relative to the
project file.

```toml
[tool.snektest]
test_paths = ["tests"]
backend = "asyncio" # Or "trio", with the optional engine installed.
timeout = 30 # Use false to disable the async test-body timeout.
mark = "fast"
capture_output = true
json_output = false
junit_output = "reports/snektest.xml"
```

Explicit test filters replace `test_paths`. `--backend`, `--timeout`, `--no-timeout`,
`--mark`, `--no-mark`, `-s`, `--capture-output`, `--json-output`,
`--no-json-output`, `--junit-output`, and `--no-junit-output` override matching
project values. Unknown keys and invalid values are configuration errors.

Empty parameter-case brackets such as `test_cases[]` are invalid, even with `--allow-empty`, in local, worker, and collect-only modes.

Recursive directory discovery excludes files ignored by Git, including generated
test-shaped files under ignored output directories. An explicitly named test file
still runs. Outside a Git worktree, snektest checks every matching `test_*.py` file.
Git ignore checks use each symlink's discovery pathname, not its target. Unexpected Git filtering failures inside a worktree are collection errors.

On asyncio, errors raised while force-closing abandoned tasks are retained as `task_cleanup` background diagnostics for tests, or individual fixture teardown failures. Cleanup continues to other tasks and later tests.

Broken exception message formatters cannot hide thread or unraisable failures; diagnostics use a safe fallback and still chain the previous hooks.

Run-fixture setup preserves interruption instead of converting it to a publication error. Established dependencies still tear down. Worker mode stops further dispatch, drains active work, tears down worker sessions and host fixtures, then propagates the interruption.

Concurrent async run-fixture loads share one in-flight request per identity. Worker connection reads are serialized, and cancelled waiters do not abandon readers: outstanding loads drain before the worker resumes command receipt.

JUnit replaces XML 1.0-forbidden characters, including NUL and lone surrogates, with U+FFFD in text and attributes. JSON and programmatic results retain the original strings.

Warning message formatters that raise use a safe text fallback. Capture always restores standard streams and debugger hooks even if exit-time warning rendering fails.

Measurement contexts are single-use, including after failed entry or exit. Create a fresh `assert_memory` or `assert_benchmark` context for each region. Access and advance `.rounds` only while that context is active; saved iterators cannot resume after exit.

Owned-task cleanup re-scans cancellation-created descendants under one deadline. Forced finalizers run in their original task context so descendants retain ownership. If tasks survive the final close/reap attempt, the command stops rather than starting another test. Unrelated embedding tasks are left alone.

Human-readable summary lines are compact: exception details keep only the first
message line and may be truncated. For a group, the summary shows up to two
distinct member types and the first member's message detail. Read the failure
details above it for member tracebacks, numbered by nesting (for example, `2.1`
is the first member inside member `2`).

### Keyword selection

`-k EXPR` / `--keyword EXPR` applies pytest-style, case-insensitive substring
matching to function names, parameter-case IDs, marker names, and file/directory
names relative to the nearest project `pyproject.toml`, or the working directory
if none exists. Each path component is searched separately. The checkout's name
and absolute parent directories are excluded; files outside the project expose
only their basename. Function names include their bracketed parameter-case ID.

Use lowercase `not`, `and`, `or`, in that precedence order, and parentheses.
Quote the whole expression in your shell. Bare terms support Unicode word
characters and `: + - . [ ] / \`. Inside the expression, single or double quotes
make a nonempty phrase one literal term, including spaces, punctuation, and
operator words. Backslash escapes the matching quote or another backslash;
other backslashes remain literal. For example, `snektest -k '"Alice reconnects first" and slow'`
selects that phrase on slow tests. This is substring matching, not regex, glob,
or marker argument matching. Unlike pytest, arbitrary
function attributes and extra keyword metadata are not searched. An empty expression
matches everything. Repeating `-k` or `--keyword` is a usage error.

`-k slow` matches both a `slow` marker and a name like `test_slow_connection`;
`--mark slow` matches only the marker. Keyword selection intersects with `--mark`
and positional selectors. Positional selectors are validated first, then keyword
and marker filtering apply to their combined cases. A positional file may have
no keyword matches if another contributes matches. Empty positional files and
missing explicit functions/cases still fail under the usual selection rules.
An empty final selection fails unless `--allow-empty` is set.

Keyword selection preserves order and repeated selectors, works with workers
and `--collect-only`, and validates syntax before imports. It does not avoid
collection imports or schema generation; narrow positional paths to reduce that
cost. There is no `pyproject.toml` keyword default. Programmatic runners accept
`keyword=`. Use exact selectors for reruns and `-k` for discovery.

`--collect-only` imports and lists the canonical test and parameter-case
selectors without calling test bodies. Source and filter order remain stable.
With `--json-output`, it emits a versioned `collection` document with selectors,
markers, import diagnostics, and raw uncaptured output.

`--json-output` writes exactly one document to stdout for successful runs, test
failures, argument errors, collection errors, and interruptions. Schema version
`1` declares `schema_version`, `framework_version`, `kind`, `exit_code`, selected
and executed counts, early-stop state, total duration, status counts, collection
diagnostics, aggregate warnings, and per-test results. Each test includes its duration, markers, captured output,
warnings, measurements, background failures, and complete bounded exception
traceback where applicable. Function, session, and run teardown records include
fixture names, output, warnings, and exceptions. With `-s`, Python output, raw
descriptor writes, and inherited child-process stdout move to
`uncaptured_output`; invalid UTF-8 bytes use the replacement character.

`--junit-output PATH` writes the same normalized run as JUnit XML. SKIP and XFAIL
map to skipped cases, assertion failures and XPASS map to failures, and unexpected
exceptions map to errors. Every fixture teardown failure gets a separate error
case so JUnit counts use the same unit as JSON and console output. A grouped or
chained exception keeps one error case: its details include bounded summaries
of group members, causes, and unsuppressed contexts. Use JSON for the fuller
structured exception tree.

`-x` / `--fail-fast` stops after the first failed assertion, unexpected error,
XPASS, or function fixture teardown failure. SKIP and XFAIL do not stop it. To
preserve that exact ordering with explicit workers, Snektest dispatches one case
at a time. The summary states how many selected tests ran. `--durations N` lists
up to N completed tests from slowest to fastest; each line includes the exact
selector accepted by the CLI.

Copy the `Rerun:` command from the console details for a test failure, error, or
function-fixture teardown failure. It selects the exact test or case; the `Case:`
line, when present, points to its registration. Run from the same directory and
Python environment, and add back any options needed to reproduce the failure
such as `--workers` or `--backend`.

When `--pdb` is set, snektest enters a post-mortem debugger on the first test
failure or fixture error (setup/teardown), and stops executing further tests.
`--pdb` cannot be combined with explicit worker mode or `--json-output`; rerun
without those options to debug locally.

Pass `mutex="name"` to `@test`, `@cases`, or `@test_hypothesis` when selected cases use
the same command-local resource. Mutex names are exact, non-empty, trimmed, and
case-sensitive. Same-name tests never overlap, while the scheduler can skip a
blocked case and run unrelated work. A mutex is not an OS lock and does not
coordinate other snektest commands or leaked subprocesses.

The CLI applies a 60-second timeout to every async test by default. Use
`--timeout SECONDS` to override it or `--no-timeout` to disable the test-body
limit. The timeout is best-effort: it only fires while a test is suspended on an
`await`, so a hung `await` is reported as an error and the run continues, but a
test stuck in synchronous or CPU-bound work cannot be interrupted. Timeout
values must be finite and positive.

| Layer | Guarantee |
| --- | --- |
| Async test body | `--timeout` bounds the complete body while it is suspended on an `await`. The default is 60 seconds. |
| Async cleanup | Each async fixture teardown and task-cancellation attempt uses `--timeout`, or 60 seconds when the body limit is disabled. |
| Collection and imports | Local mode has no limit. Explicit worker mode bounds child bootstrap with `--timeout`, but this is not a per-import guarantee. |
| Sync and CPU-bound work | No Snektest timeout can interrupt it, including in explicit worker mode. |
| Async Hypothesis | The limit covers the complete property run. It cannot stop synchronous work already running in the Hypothesis thread. |
| Outer command | Snektest has no hard command deadline. This project's release jobs provide a 15-minute outer limit. Set one in your own CI. |

A hard limit for imports or synchronous bodies needs process-per-case isolation
and separately isolated collection. `--workers` uses persistent processes and
does not provide that guarantee. Keep an external supervisor around the complete
command.

Cleanup has a separate guarantee. Snektest tears down every established fixture
in reverse setup order, even after test failure, interruption, or parent
cancellation. It then propagates parent cancellation. Cancellation arriving during cleanup, including repeated requests, waits for the bounded cleanup phase to finish. Later fixture scopes still receive teardown attempts. Each async fixture teardown
and task-cancellation attempt uses the configured `--timeout`; without one,
including under `--no-timeout`, cleanup keeps a 60-second ceiling. A timeout or
abandoned fixture task is attributed to its fixture, and one teardown failure
does not skip the remaining fixtures. Synchronous teardown cannot be interrupted
in-process, so CI still needs an outer job timeout.

Interactions to know about:

- **`@test_hypothesis`.** For an async property test, the whole Hypothesis run
  (every example) executes inside one `await asyncio.to_thread(...)`, so the
  timeout bounds the *entire* property run, not each example. When it fires while
  an example is suspended, snektest cancels that example and relays the outcome
  to the Hypothesis worker so the CLI can exit promptly. Cancellation stops new property examples and completes their cross-thread handoffs before bounded cleanup. On asyncio, resistant suspended examples are force-closed under the run cleanup budget, and finalizer errors remain attributed task_cleanup diagnostics. Trio instead aborts before another case if owned work survives that budget. Blocking thread work still needs an outer timeout. It still cannot interrupt
  synchronous or CPU-bound work, including work running in the Hypothesis thread.
  Sync property tests are not bounded. For per-example limits, use Hypothesis's
  own `deadline`/`max_examples`; use `--no-timeout` if the complete property run
  legitimately needs to remain unbounded.
- **Timeout tracebacks and `--pdb`.** On asyncio and Trio, a body deadline
  reports `TestTimeoutError` with the available cancellation traceback from the
  directly awaited test and its helpers. Local `--pdb` prefers a frame in the
  test file when present. Work running in a separate task or thread may show
  only the caller's wait, and a timeout without a usable cancellation traceback
  may still land in framework code.

### Blocking and threaded work

Keep async tests responsive by offloading blocking calls with
`await asyncio.to_thread(...)`. Load fixtures before offloading application work.
`asyncio.to_thread` copies the current context, while a raw `threading.Thread`
does not inherit Snektest's fixture registry and must not call fixtures.

An unhandled exception from a thread during a test, or an exception reported by
`sys.unraisablehook`, makes an otherwise passing test an error. A new non-daemon
thread still alive after function-fixture teardown makes an otherwise passing
test fail; joined threads pass, daemon threads are ignored, and persistent
workers owned by the event loop's default executor and registered idle AnyIO
workers on that loop are exempt. Existing process
hooks are called and restored. When the body already failed or errored,
additional background failures remain visible in console output and the JSON
`background_failures` field.

Snektest reports a live raw thread but cannot cancel or join it. Such a thread may
still delay interpreter shutdown. Timing out an `await asyncio.to_thread(...)`
stops awaiting the result but cannot stop the underlying function, which may
continue consuming resources or delay event-loop shutdown. Deadlocked raw
threads, synchronous tests, CPU-bound code, imports, and synchronous teardown
still require an outer process or CI timeout. Snektest does not move sync tests to
a worker thread or provide a parallel threaded executor.

When `subprocess.run(..., capture_output=True, check=True)` raises an unhandled
`CalledProcessError`, or a captured subprocess raises `TimeoutExpired`, the
console failure details, JSON exception notes, and JUnit error details include
up to the last 512 bytes or characters of stderr, escaped as a literal. Snektest does not copy the exception's
captured stdout. Diagnostic excerpts are not redacted: catch the exception or
avoid capturing sensitive stderr if it should stay out of reports.

## Execution Model

Snektest completes deterministic collection before any test starts. Local mode
passes that complete plan directly to the serial runner without a callback queue.
Omit `--workers` for in-process sequential execution on one event loop. Explicit
worker mode starts the requested number of persistent spawn workers, capped by
the selected case count, plus one canonical collector/run-fixture host;
`--workers 1` still uses real child processes. Each worker executes one test at
a time on its own event loop and owns its session fixtures. Results are presented
in canonical manifest order even when workers finish out of order. Active and
completed-but-unreported cases are capped at twice the worker count, so a slow
early case cannot build an unbounded result backlog. Fail-fast mode lowers that
cap to one, which prevents later test bodies from starting. Repeated filters
remain repeated invocations with distinct ordinals.

Console runs release captured output from clean passing tests after printing
them. JSON and JUnit runs retain it in their documents. `run_tests_programmatic`
returns the same normalized `RunResult` passed to reporting adapters and retains
passing output by default. Exception results contain bounded immutable snapshots;
normal runs clear ended traceback frames promptly, while `--pdb` keeps live
frames only until it stops on the first failure. See
[large-suite memory policy](docs/large-suite-memory.md) for budgets and measured
1,000-case and 10,000-case scenarios.

Teardown is dependency-first-in-reverse: function fixtures after each test,
session fixtures when each worker exits, then run fixtures in the host. A worker
replacement after a crash is a new process incarnation and may set up session
fixtures again. It receives fresh copies of published run-fixture descriptors and
cached publication failures before receiving work, without repeating host setup.
Cross-loading descriptors while a publication batch is released preserves each
worker's existing copies, including local mutations.
Restoring each descriptor is bounded by `--timeout`; `--no-timeout` disables this
limit too. Failed or timed-out restoration aborts the run with an infrastructure
error. Decoder exceptions remain fixture publication failures even when their
message formatter raises.

## Marking Tests

Use `@test(mark=...)` or `@cases(mark=...)` to attach built-in marker metadata
for filtering. Marking tests as `"fast"`, `"medium"`, or `"slow"` lets you run a
group with a predictable resource profile.

`Marker` is a type alias for those three literal strings. Markers must be passed as a single marker literal.

Markers describe the resources a test may use, not how long it is expected to
take:

`fast` means the test runs entirely in memory, without IO, threads, or
subprocesses.

`medium` means the test may use local IO or threads, but not network IO or
subprocesses.

`slow` means the test may use network IO, subprocesses, or other expensive
external resources.

```python
from snektest import test


@test(mark="slow")
def test_integration() -> None:
    pass


@test(mark="fast")
def test_unit() -> None:
    pass
```

Use `--mark fast`, `--mark medium`, or `--mark slow` to run one marker group.

## Property-Based Testing with Hypothesis

Use `@test_hypothesis` to check a property across inputs generated by
[Hypothesis](https://hypothesis.readthedocs.io/). A sync or async property has
one Snektest selector for all its generated and explicit examples. Use native
`@example` to pin a regression for the same property, even outside the strategy's
range. Use `@cases` when each row needs its own ID and rerun selector.
Use assertions and return `None`; Hypothesis applies its native return-value
health check to both sync and async examples.

Async examples run on the selected native backend while generation/shrinking
runs in a worker thread. Each handoff copies the sender's current ContextVars.
`note()`, `event()`, `target()`, and `st.data().draw()` work inside the async
example task and directly awaited helpers on either backend, including after an
`await`. Snektest binds Hypothesis's example, settings, and reporter only while
that coroutine executes, restoring the loop thread's prior state before every
suspension. Final notes and dynamic draws appear after the assertion details in
the console and in the exception notes in JSON. Minimized examples use the
property name and its generated argument names. Cancellation retains the
worker context through the bounded example-finalization attempt. This binding does not
propagate into independently spawned tasks/threads or async fixture tasks.
Sync properties and synchronous schema callbacks keep their native Hypothesis context.

### Strategies and explicit examples

Pass at least one Hypothesis `SearchStrategy`: either all positional or all
named. Positional strategies fill arguments from the left and support `*args`.
Named strategies fill arguments by name, including keyword-only parameters and
names accepted by `**kwargs`. Unspecified optional parameters keep their Python
defaults. `mark` and `mutex` are reserved Snektest options, not strategy names.
Snektest checks strategy objects and binds them to the original signature at
decoration without evaluating annotations. Missing, unexpected, or wrong-kind
arguments are collection errors even with `--collect-only`.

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

Native `@example`, `@seed`, and `@settings` can go above or below
`@test_hypothesis`. Pass concrete values to `@example` for the same inputs
supplied by the strategies. Hypothesis runs explicit examples top to bottom
before generation when `Phase.explicit` is enabled. Explicit examples don't
shrink; `@settings(phases=[Phase.explicit])` runs only explicit examples.
Keep one `@settings`; when also using `@seed`, put the seed above settings to
retain the seed decorator's native disabling of the example database.
See `snektest --example async` for an async property and `st.data().draw()`.

### Type Safety

For one to six positional strategies, the checker matches the strategy output
types against the function's parameters. For seven or more positional strategies,
or for named strategies, it checks that the inputs are `SearchStrategy` objects
but cannot match their output types to function parameters. The decorated test
has a zero-argument callable type and stays sync or async.

<!-- snektest-doc: expect-type-error=invalid-argument-type@12, skip-run -->
```python
from hypothesis import strategies as st
from snektest import test_hypothesis


# ✓ This type-checks correctly
@test_hypothesis(st.integers(), st.text(), mark="fast")
async def test_correct_types(x: int, s: str) -> None:
    pass


# ✗ This will fail type checking - int strategy doesn't match str parameter
@test_hypothesis(st.integers(), mark="fast")
async def test_wrong_type(x: str) -> None:  # Type error!
    pass
```

## GraphQL contracts

Install `snektest[schema]` and pass local SDL or introspection JSON to
`@test_graphql`.
It collects one case per query root field, such as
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
async def test_graphql_contract() -> None: ...
```

The body is metadata-only and is not called. `url` is the complete HTTP endpoint,
including its path. Supply a URL string and optional header dictionary, or
pass zero-argument sync or async providers for either value. Pass fixture
functions without calling them. Snektest resolves `url` then `headers` once per
case on the test loop, before generation starts. Pass a native Schemathesis auth provider class through
`auth=` for cached login or token refresh. `checks=` accepts native Schemathesis
checks in addition to the built-in checks; raise `AssertionError` for a contract
violation. Other check exceptions remain errors. Auth providers and checks run
in the Hypothesis worker thread, so resolve async resources through fixtures first.
Hypothesis generates positive operations and shrinks failures. HTTP server errors,
malformed JSON, non-object responses, and non-empty GraphQL `errors` fail,
including HTTP 200 and partial-data responses. Transport and configuration
exceptions remain errors. Failure messages include the root field, HTTP server-error status when applicable,
and generated query. Generated values and server error messages may contain sensitive data;
review diagnostics before sharing them.

Queries are selected by default. Mutations require `allow_mutations=True`,
which permits both kinds before filtering. A mutation filter alone never enables
writes. Use a disposable service: generated mutations may delete or modify data,
and Hypothesis can repeat requests while shrinking a failure.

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
async def test_create_widget_contract() -> None: ...
```

With a default root type, this collects
`test_create_widget_contract[Mutation.createWidget]`, independently selectable
on the CLI. Subscriptions and stateful sequences remain unsupported. The adapter
does not comprehensively validate returned field types against SDL; use ordinary
Snektest tests for application-specific response assertions.
Local and worker execution use the existing console, JSON, and JUnit reporters.

## OpenAPI Contract Testing

Install `snektest[schema]` to generate contract tests from an OpenAPI JSON or
YAML file. `@test_schema` collects one test per operation, generates
schema-compliant requests with Hypothesis, and checks that each response is not
a server error and conforms to its declared response schema. Redirected console
output keeps reproduction commands on their original lines. If the target was
an ephemeral fixture, rerun the failing selector to start a new target.

The decorated function is declarative: its body is not called. It supplies the
test name, marker, and any `@hypothesis.settings`. A literal target is enough for
an already-running service:

<!-- snektest-doc: skip-run -->
```python
from hypothesis import settings

from snektest import test_schema


@settings(max_examples=50, deadline=None)
@test_schema(
    "openapi.json",
    base_url="http://127.0.0.1:8000",
    headers={"Authorization": "Bearer test-token"},
    request_timeout=5.0,
    mark="slow",
)
async def test_api_contract() -> None: ...
```

For both operation and workflow tests, `base_url` and optional `headers` can be
literals (`str` and `dict[str, str]`) or zero-argument sync or async providers.
Snektest resolves the URL and then the headers once per case on the test loop,
not per Hypothesis draw or workflow step. Results are validated before HTTP
work, and provider exceptions surface at their source. A provider returns only
the URL or headers; a fixture can own service setup and cleanup. Pass the fixture
function, not a call, so acquisition happens during the case instead of at import:

<!-- snektest-doc: skip-run -->
```python
from collections.abc import AsyncGenerator

from snektest import fixture, test_schema


@fixture(scope="session")
async def api_url() -> AsyncGenerator[str]:
    # Start the service here and tear it down after yield.
    yield "http://127.0.0.1:8123"


@test_schema("openapi.json", base_url=api_url, mark="slow")
async def test_api_contract() -> None: ...
```

Operation names are regular parameter-case names, such as
`test_api_contract[GET /users/{user_id}]`, so they can be selected directly from
the CLI.

For login and token-refresh flows, pass a native Schemathesis auth provider.
Schemathesis calls `get` in the worker thread, caches its result for five minutes,
and uses `set` to modify generated cases. Return `None` from `get` to skip auth
for an operation. Static credentials should continue to use `headers`.

Custom checks are native Schemathesis check functions. They run in addition to
Snektest's server-error and response-schema checks and should raise
`AssertionError` when an invariant is violated:

<!-- snektest-doc: skip-run -->
```python
from collections.abc import Mapping
from typing import Protocol

from snektest import test_schema


class AuthCase(Protocol):
    headers: dict[str, str] | None


class ContractResponse(Protocol):
    headers: Mapping[str, object]


class TokenAuth:
    def get(self, case: AuthCase, context: object) -> str:
        # A real provider may log in or refresh a token here.
        return "test-token"

    def set(self, case: AuthCase, data: str, context: object) -> None:
        case.headers = case.headers or {}
        case.headers["Authorization"] = f"Bearer {data}"


def require_request_id(
    context: object,
    response: ContractResponse,
    case: object,
) -> None:
    if "x-request-id" not in response.headers:
        raise AssertionError("response is missing X-Request-ID")


@test_schema(
    "openapi.json",
    base_url="http://127.0.0.1:8000",
    auth=TokenAuth,
    checks=[require_request_id],
    mark="slow",
)
async def test_authenticated_contract() -> None: ...
```

Use `@test_schema_workflow` to exercise explicit OpenAPI links and inferred
producer-consumer relationships. A workflow is one Snektest result because
Hypothesis generates and shrinks the whole operation sequence together:

<!-- snektest-doc: skip-run -->
```python
from hypothesis import settings

from snektest import test_schema_workflow


@settings(max_examples=50, stateful_step_count=8, deadline=None)
@test_schema_workflow(
    "openapi.json",
    base_url="http://127.0.0.1:8000",
    mark="slow",
)
async def test_api_workflows() -> None: ...
```

Stateful workflows accept the same `headers`, `auth`, `checks`, timeout, fixture,
and Hypothesis settings as operation tests. Negative workflow generation and
GraphQL workflows remain outside this integration. A schema without usable links fails during
collection with guidance; malformed links identify the source operation,
response status, link name, and missing or invalid target. Workflow failures
include the minimized method, path, and response-status sequence in both console
and JSON output. Credentials, query values, and request bodies are omitted from
that sequence.

### Negative Requests

Set `generation="negative"` on `@test_schema` to generate requests that
deliberately violate request schemas. A response passes only when its status is
an allowed 4xx and that status is documented for the operation. A 2xx means the
API accepted invalid input; a 5xx remains a server-error failure.

<!-- snektest-doc: skip-run -->
```python
from hypothesis import settings

from snektest import SchemaFilter, SchemaOperationSelector, test_schema


@settings(max_examples=100, deadline=None)
@test_schema(
    "openapi.json",
    base_url="http://127.0.0.1:8000",
    generation="negative",
    expected_statuses={400, 422},
    operations=SchemaFilter(exclude=(SchemaOperationSelector(path="/health"),)),
    mark="slow",
)
async def test_invalid_requests() -> None: ...
```

`expected_statuses` defaults to every 4xx status and must be a non-empty
collection containing only 4xx integers. Response-schema checks, auth, custom
checks, operation filters, fixtures, and Hypothesis shrinking continue to apply.
Negative cases are named like
`test_invalid_requests[negative POST /users]`. Operations without request
constraints cannot produce negative cases and report an error suggesting that
they be removed with `SchemaFilter`.

### Operation Filtering

Use `SchemaFilter` to keep destructive, privileged, deprecated, or unsupported
operations out of a contract suite. Selector fields are exact matches combined
with AND; multiple selectors are OR alternatives. Excludes always win over
includes, and HTTP methods are case-insensitive:

<!-- snektest-doc: skip-run -->
```python
from snektest import SchemaFilter, SchemaOperationSelector, test_schema


public_operations = SchemaFilter(
    include=(
        SchemaOperationSelector(tag="public"),
        SchemaOperationSelector(path="/health", method="GET"),
    ),
    exclude=(SchemaOperationSelector(operation_id="deleteAllUsers"),),
    exclude_deprecated=True,
)


@test_schema(
    "openapi.json",
    base_url="http://127.0.0.1:8000",
    operations=public_operations,
    mark="slow",
)
async def test_public_contract() -> None: ...
```

The same `operations=` filter works with `@test_schema_workflow`. Both the
producer and consumer must remain selected for a link to be exercised. Selecting
no operations, or removing one end of every workflow link, fails collection with
an actionable error instead of running an empty suite.

## Assertions Reference

All assertion functions are importable from `snektest` and accept an optional
`msg` keyword argument for custom error messages.

Assertion argument order is intentional. Pass the observed/computed value first
and the expected/reference value second, following the parameter names in each
signature: `assert_eq(actual, expected)`, `assert_in(member, container)`,
`assert_isinstance(obj, classinfo)`, and `assert_len(obj, expected_length)`.

### Value and Comparison Assertions

- `assert_eq(actual, expected)` — assert that `actual == expected`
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

### Exception Assertions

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

### Memory Assertions

**`assert_memory(*, peak_below=None, slope_below=None, rounds=1, warmup=1, backend="tracemalloc")`**
— Assert on a region's memory behavior. Budgets are bytes-as-`int` (no size
strings). At least one of `peak_below` (max transient allocation) or
`slope_below` (per-round leak growth) is required; a budgetless call is a type
error. Budgets are checked on exit, raising `AssertionFailure`.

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
contaminate it. Collection and imports finish before the measurement baseline.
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

### Unconditional Failure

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
