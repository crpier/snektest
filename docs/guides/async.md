# Async Support

Write `async def` tests and await application operations directly. **Assert
what must already be true before waiting for what should happen next.** If a
publication call has returned its assigned revision, check that revision before
waiting for its notification. Use a real progress signal with a bounded wait,
then check the delivered result. Readiness or yielding control does not prove
completion. Print `snektest --example async` for a runnable example.

Async tests fail if they finish with tasks they created still pending. Snektest
tears down function fixtures first, then cancels test-owned tasks. A task created
during fixture setup belongs to that fixture and remains alive through its
teardown; the fixture must stop it before returning. Session-owned tasks may stay
alive between tests. Snektest reports tasks abandoned by fixture teardown against
the responsible fixture. Tasks created by an embedding host application are not
touched. Await tasks or use a task group to retrieve errors before the owning
scope ends. For asyncio cleanup deadlines and errors from forced finalizers,
see [cancellation and fail-stop boundaries](https://github.com/crpier/snektest/blob/main/docs/async-backends.md#cancellation-and-fail-stop-boundaries).
If a tracked native asyncio task's failure is still marked
unretrieved, Snektest reports it as an `ERROR` on an otherwise non-actionable
test, a background diagnostic on an existing failure or error, or a fixture
teardown failure. See the [asyncio observation limits](https://github.com/crpier/snektest/blob/main/docs/async-backends.md#unretrieved-asyncio-task-exceptions).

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
Unfinished function setup counts as abandoned work unless it is already
unwinding after its waiter was cancelled. Snektest waits for that cleanup
before the next test. If dependent setups are still waiting on one another
at shutdown, Snektest reaps the dependent's tasks first. This doesn't order
concurrent `finally` blocks inside setup. Use `try`/`finally` around background-task setup as well as the
fixture's `yield` to stop tasks yourself on either path.

## AnyIO and native async backends

For AnyIO APIs or libraries that use them, install the optional integration:

```bash
uv add --dev 'snektest[anyio]'
```

Snektest defaults to **asyncio**. For native Trio, install
`uv add --dev 'snektest[anyio,trio]'` and select `snektest --backend trio tests/`.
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
load inline, but teardown can run in a different context. A `ContextVar` token
created before a synchronous fixture's `yield` can therefore raise `ValueError`
on reset. Bind test-local values inside the test; use an async fixture for
fixture-local scopes that must span `yield`.

Dependency teardown order, shared cached setup, and cleanup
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

Embedding applications [await `collect` or `run`](embedding.md#embedding-snektest) with
`backend="trio"` in a matching native Trio or AnyIO-with-Trio runtime. Omission
means asyncio, not autodetection; Snektest does not replace its caller's runtime.
Trio cleanup is cooperative: owned work surviving the cleanup budget aborts
before another selected case, without unsafe cross-task coroutine closure.
Shielding can postpone body timeouts and native shutdown can still need an outer
process deadline. Trio's daemon thread cache follows the existing daemon
exemption; cancelling an offload does not stop its thread. Asyncio retains its
existing cleanup behavior. See [backend policy and limitations](https://github.com/crpier/snektest/blob/main/docs/async-backends.md).

## Blocking and threaded work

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
`background_failures` field, even when an exception's message formatter fails.

Unraisable exceptions are attributed when the hook fires, not when the object
was allocated. If a finalizer runs during a later test, check earlier tests
for resources that outlived their owners. Prefer explicit fixture cleanup.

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
