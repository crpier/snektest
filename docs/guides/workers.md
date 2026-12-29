# Execution Model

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

Console-only runs release captured output from clean passes whether or not a
progress line is printed. JSON and JUnit runs retain it in their documents. The embedding `run` API
returns the same normalized `RunResult` used by reporting adapters and retains
passing output by default. Exception results contain bounded immutable snapshots;
normal runs clear ended traceback frames promptly, while `--pdb` keeps live
frames only until it stops on the first failure. See
[large-suite memory policy](https://github.com/crpier/snektest/blob/main/docs/large-suite-memory.md) for budgets and measured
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
error. If initial decoding fails, local and worker runs cache the publication
failure. Later loads raise `FixtureError` without retrying the decoder, even
if the original error's message formatter raises.
Async run descriptors work in worker runs whether
awaited directly by a test or loaded as a dependency of another run fixture.
See `snektest --agent-docs workers` for cancellation, interruption, and
shared descriptor loads.

If an execution worker dies while loading a run fixture, its active case
reports an error. Loss of an idle worker or one shutting down counts as a
session teardown failure, not a failure of its last completed test. Pending
work can continue on replacement workers unless fail-fast stops dispatch.
If sending a case fails, Snektest retries delivery at most once. It never
retries a body that might already have run.
The host still attempts run teardown; cleanup inside a dead child is not
guaranteed. `SystemExit` or `KeyboardInterrupt` escaping a child's session or
run teardown counts as a teardown failure, not a coordinator interrupt.

An uncaught `BadRequestError` in a worker test stops new dispatch. Already
assigned cases can finish before session and host teardown, then the command
reports a configuration error (exit 2), as in local mode.

A run fixture that raises before yielding or fails descriptor serialization
reports `FixtureError: Run fixture {name} publication failed: {original type}: {message}`.
Fresh and cached failures in local and worker runs carry bounded text notes
with the original site (file, line, and function) when available, original
exception notes, and a short summary of a visible cause or context. These
appear in console and JUnit details and the existing JSON v1 exception
`notes`; no new schema or live exception transport is involved.

Worker-host setup output and warnings stay in JSON's `run_teardown_output`.
On a failing console run, captured output from failed host setup appears once
at the end. If run teardown also fails, the existing full run fixture output
is shown instead. Successful runs stay compact. Local setup output is
already per-test; uncaptured output (`-s`) is not printed a second time.

## Execution controls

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
values must be finite and positive. If an async body or fixture teardown
catches cancellation from a fired Snektest deadline and returns normally, it
still times out. This reports the timeout once control returns; it cannot force
the coroutine to stop.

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

An explicit `raise asyncio.CancelledError(...)` in a test fails that case.
A cancellation already caught by an earlier case does not turn the failure
into a run interruption. Let real caller cancellation propagate; use `finally`
for cleanup. Test bodies can share the caller's task and its context. Scope
`ContextVar` changes with `with var.set(value):` or reset the token in
`finally`; workers are not fresh interpreters per case.

Cleanup has a separate guarantee. Snektest tears down every established fixture
in reverse setup order, even after test failure, interruption, or parent
cancellation. It then propagates parent cancellation. Cancellation arriving during cleanup, including repeated requests, waits for the bounded cleanup phase to finish. Later fixture scopes still receive teardown attempts. Each async fixture teardown
and task-cancellation attempt uses the configured `--timeout`; without one,
including under `--no-timeout`, cleanup keeps a 60-second ceiling. A timeout or
abandoned fixture task is attributed to its fixture, and one teardown failure
does not skip the remaining fixtures. A `CancelledError` escaping a fixture's
teardown (for example, from awaiting an already cancelled task) is a teardown
failure, not caller cancellation. `skip()` and `xfail()` cannot change a test's
outcome during teardown; they produce a fixture error instead.
Synchronous teardown cannot be interrupted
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
