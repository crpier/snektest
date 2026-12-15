# Resource ownership: what to isolate

Start with the [isolation replay](../benchmarks/isolation/README.md) for a
repeatable check of **what survives a case**. The [settlement benchmark](../benchmarks/settlement/README.md)
asks a different question: **what does it cost to own real services?** Both
use synthetic consumers, not instrumentation inside an application. The design
experiments below used disposable copies on Linux, GIL-enabled CPython 3.15.0
and asyncio. They are not new Snektest interfaces or portability guarantees.

## Keep test-local context changes in the test

An asyncio body can share a task with later cases and, in an embedded local
run, with its caller. A binding can survive either a return or an exception.
Use `with var.set(value):` around the work that needs it. For a test that
needs to see its caller's binding but must not change it, an embedding host
can also run the suite in its own task. That protects the host's bindings,
not cases from one another. A copied context still points to the same mutable
objects: replace a value rather than mutating a shared list in place.

We tried two case-isolation designs against local, single-worker, and embedded
consumers. Both isolated writes, but their differences were visible to users:

- A native task per case changed `asyncio.current_task()` and added a scheduling
  point. It also happened to isolate cancellation counts. If we deliberately
  revisit task affinity, this is the simpler starting point.
- Running each coroutine step in a copied context preserved task identity but
  broke a public asyncio observation. A callback scheduled by `call_soon`
  inherited the body binding, while one explicitly given the current task's
  `get_context()` saw the old value. This design also left cancellation counts
  shared.

Neither is necessary to distinguish an explicit `CancelledError` from a new
caller cancellation. [Cancellation handling](async-backends.md#cancellation-and-fail-stop-boundaries)
uses a checkpoint only when a positive entry count needs disambiguation.

**Synchronous fixtures are a separate question.** A token must be reset in the
exact context that created it. On both the original and corrected runners,
setting a token in a synchronous function or session fixture and resetting it
after `yield` produced `ValueError` during teardown. The same test with a
managed async fixture reset the token successfully, without binding the test.
Giving a sync session fixture its own private context also made reset work,
but removed a binding previously visible to its first consumer. Before changing
this behavior, decide whether sync fixture setup should affect its caller at
all. For now, yield the value and bind it where it is needed.

## A resource change is a clue, not a verdict

An opt-in Linux prototype compared bounded snapshots before each case and
after function cleanup. It reported counts by category, not environment keys,
values, paths, command lines or PIDs. An incomplete scan was unknown, not
clean. It never reset state, stopped children or changed case results.

Of 12 deliberately harmful scenarios, it flagged 10 locally and the same 10
in one worker. It distinguished a live child, an exited but unreaped child,
and pipes still open after reaping. But replacing the same descriptor with a
new open of the same inode left a lock held without changing the sampled
metadata. `os.putenv()` bypassed the Python environment mapping. Neither was
reported. The application cache in the isolation replay was outside the probe's
scope entirely.

The reverse problem matters just as much. A session fixture's first use, a
multiprocessing resource tracker and a change made by an unrelated embedding
task all produced real differences. With SQLite, a blocked writer's handle
remained open after its connection closed, until the *other* connection rolled
back. Failing the case that observed the change would blame the wrong code.

In seven paired runs of 400 mixed cases, two samples and comparison took a
median 166 µs per case locally and 181 µs in one worker. These hand-picked
controls measure neither typical leak rates nor the cost on arbitrary hosts.
Keep this diagnostic experimental. Prefer verifying recovery directly: reopen
and acquire the lock, inspect the child's exit and close its pipes, or check a
fresh transaction from another connection. Prefer child-specific `cwd=` and
`env=` over changing the embedding process.

## Keep process ownership with the launcher

Register shutdown as soon as a child starts, before checking readiness. For
independent children an ordinary context manager and `ExitStack` can handle
partial startup. For dependent services, first stop intake, then workers,
then the broker. Where peers wait for each other, signal the whole tier before
waiting for any one peer. Bound waits and reap owned children even on failure.

We tried three implementations on the same eight settlement scenarios, nine
process controls per variant, and a broken ledger cursor. All three ran the
healthy scenarios, exhibited the expected control behavior, and showed the
same cursor assertion (`101 != 100`). The counts below exclude the common
one-line initializer and the research supervisor.

| Variant | Support and scenarios | Separate ownership code | Total Python lines |
| --- | ---: | ---: | ---: |
| Original launcher | 1,028 | — | 1,028 |
| Ordinary context managers and `ExitStack` | 1,014 | — | 1,014 |
| Explicit process-group scope | 979 | 126 | 1,105 |

The line counts hide real differences. Serial LIFO shutdown escalated to a
kill for a peer waiting for its sibling to receive TERM. The original and the
scope signalled both peers first, so both exited gracefully. The prototype
also kept the group leader waitable until group signalling finished, avoiding
use of a potentially recycled process-group ID. This is a reason to harden
launchers, not to promise that killing a group reaps its entire tree. A child
that started its own session survived in all three variants; the experiment
retained a separate handle to clean it up.

The consumer still owned readiness, log interpretation, grace periods,
restart policy, and the proof that a report was correctly published. These
synchronous experiments don't settle async cancellation or cross-platform
process supervision. Revisit a framework helper if another independent
application needs the same ownership and shutdown policy.
