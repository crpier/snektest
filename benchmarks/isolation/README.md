# Downstream isolation replay

This no-model replay preserves a synthetic consumer study: when does one case
change the next case's result, and what does Snektest actually diagnose or clean
up? It uses real CLI processes, native asyncio, files, logging, a self-directed
signal, `flock`, SQLite, a thread, and a tiny child process. There are no mocks,
settlement imports, services, optional integrations, or dependencies beyond an
installed Snektest. The intentionally red test modules are `.py.txt` files here;
only the replay materializes them as Python tests outside the checkout.

## Run the matrix

Use Linux with `/proc`, GIL-enabled CPython 3.15, a filesystem supporting `flock`
and SQLite locking, and an isolated environment with the **wheel to evaluate**
already installed (not an editable checkout). Use a short scratch path. From
the checkout, set `WHEEL_PYTHON` to the absolute path of that environment's
interpreter, then run:

```sh
export UV_CACHE_DIR="$(uv cache dir)"  # Before redirecting any cache paths.
replay="$PWD/benchmarks/isolation/replay.py"
scratch=$(mktemp -d /tmp/snek-iso.XXXXXXXX)
(cd "$scratch" && "$WHEEL_PYTHON" -I -B "$replay" --scratch "$scratch" --expect fixed)
```

Use `--expect original` for the unfixed build. This choice is required: the
unfixed baseline wheel and the integrated fix can both identify as
`0.17.1.dev0`. The replay does not infer which was installed or accept either
outcome. Add `--only cancellation` to run only the independent cancellation
reproducer and its controls; repeat `--only` to select more slices (see
`--help`). The complete matrix checks 79 selector sequences, plus the real
console `Replay order:` round-trip.

Read `runtime.txt` and `summary.json` in the printed evidence directory, then
inspect each scenario's `collect.json`, `run.json`, stderr and `.argv` files.
The replay checks exact JSON collection before running each sequence, including
repeated and reversed selectors. The console round-trip reuses the already
previewed sequence; it validates the printed command's entire argument list,
then launches those Snektest arguments with the same absolute Python and
`-I -B`, without evaluating any shell text. `.argv` files record the command
and working directory, not the private environment; use the replay itself to
provision that environment. The interrupted cancellation result has no case
list; `work/cancellation.trace` records which bodies actually ran. Traces record
synthetic observations only, not task frames or locals. The scratch evidence
still contains machine-specific paths, PIDs, and diagnostics; do not commit it.

**A successful replay is not a green run of the consumer suite.** Exit 0 means
all observations matched the selected matrix. Expected `failed`/`error` results
are the red half of the controls; check the failing assertion, setup error, or
runner diagnostic in `run.json`. For example, `child-local` passes the producer
then fails the victim that observes a reply from the producer's child;
`child-fixed-local` fails the producer's deliberately wrong readiness assertion
then passes the victim after the child's verified exit and reap. `fixed` in
those *resource control names* means the ownership boundary was corrected, not
that the deliberate assertion should pass. It is separate from `--expect fixed`.

Each scenario shares a private workspace between preview and execution. The
fresh-process controls intentionally reuse an earlier scenario's workspace.
The child environment is allowlisted with private `HOME`, `XDG_CACHE_HOME`
and `TMPDIR`; Python and service overrides aren't inherited. The replay starts
each CLI invocation in a
new process group, waits at most 15 seconds, and allows a short bounded period
for adopted Python tracker processes to exit. If needed, it signals and reaps
only its still-owned process group and fails the replay; a forced cleanup is
not evidence of Snektest cleanup. The echo child has its own eight-second limit
and the raw thread waits at most seven seconds. The SIGUSR1 probe raises the
signal in its own private CLI process only, with a non-terminating disposition.
No host process IDs, service discovery, system settings, or host data are used.

## What the original study observed

The full matrix was run with the unfixed installed `0.17.1.dev0` wheel on
CPython 3.15.0, Linux and asyncio. Ordinary victims passed alone. Both local
execution and one persistent worker showed the following ordered pairs in the
same execution process:

| Slice | Producer then victim without per-case ownership | Explicit control or interpretation |
| --- | --- | --- |
| `env` | `PASS → FAIL`: read `redacted` instead of `full`. | Pre-yield validation errors still restore the environment when it is scoped explicitly. |
| `cwd` | `PASS → FAIL`: the same relative path reads `archived` instead of `current`. | Restore the starting directory even on a failed body. |
| `cache` | `PASS → FAIL`: an unknown record returns an obsolete cached value. | Restore the cache at function scope, including on failure. |
| `logging` | `PASS → FAIL`: the victim's message reaches the producer's file handler even with `capture_logs`. | Remove and close the handler and restore the logger level. Capture is additive, not exclusive. |
| `signal` | `PASS → FAIL`: a prior no-op disposition consumes the self-directed signal. | Restore the disposition on a failed body; this is not a test of runner interrupt policy. |
| `fd` | `PASS → FAIL`: a separate open cannot acquire the exclusive lock. | A function-owned descriptor closes on failure, releasing the lock. |
| `db` | `PASS → FAIL`: a separate connection sees no uncommitted row but an insert gets `SQLITE_BUSY`. | Roll back and close even on pre-yield error. A later commit is visible to an independent reader. |
| `child` | `PASS → FAIL`: the producer's child still responds to a victim request after reporting readiness. | At function scope a failed body still stops and reaps it; the deliberate long-lived variant is only reaped at session teardown. |
| `task` | `FAIL → PASS`: the runner names one abandoned task; the victim sees the marker written by its cancellation finalizer. | The cancel-and-await fixture also settles on both normal and failed bodies with no leak diagnostic. |
| `thread` | `FAIL → FAIL`: the runner diagnoses a live non-daemon thread; the victim still sees it alive. | Stop and join at function scope, including on failure. The long-lived control joins at session teardown. Detection is not containment. |
| `context` | `PASS → FAIL`: an unreset binding in a test task is visible to a later body. | Reset the token. The control also checks that a child task and an async fixture have their own bindings, including the fixture at teardown. |
| `temp` | Default function directories disappear before the next test after a failed body or a pre-yield error; a raw directory and an `on-failure` root survive. | Session directory survives into the next test and is gone after the command. The replay verifies the retained path and removes only the intentionally surviving private roots. |

**False green:** The synthetic lookup has a deliberately broken cold path.
`test_cache_masks_defective_lookup` expects `Q4 summary` and fails alone. After
the cache producer it passes twice in the same process, giving a real exit 0
locally and with one worker. Reverse order, a fresh process in the same working
directory, or restoring the cache at function scope exposes the defect. This is
a masked consumer bug, not failed assertion rewriting. Environment controls
also run `victim → producer → victim` (`PASS → PASS → FAIL`) and exercise
`--reverse` plus the printed order replay command.

**Two workers:** A producer holds a private SQLite write transaction until the
observer acknowledges. Their recorded process IDs must differ. The observer
sees its own environment and no uncommitted rows, but gets `SQLITE_BUSY` trying
to write. After the producer releases the transaction, a fresh command can
commit in the same database. This proves separate address spaces, not a
process-per-case guarantee or isolation of shared files.

## Cancellation: original defect vs. fix

In the poisoned sequence, the producer requests its own asyncio cancellation,
catches the delivered exception, and returns with `Task.cancelling() == 1`.
The next case **explicitly raises** `CancelledError`; no caller cancels it and
no signal is sent. The final body is a sentinel for execution after failure.

| Selected expectation | Local CLI | CLI `--workers 1` |
| --- | --- | --- |
| `original` | Exit 2, interrupted `CancelledError` document; sentinel never ran. | `PASS → ERROR → PASS`, exit 1. The error is `RunInfrastructureError` for unexpected worker exit; the sentinel runs in a replacement process. |
| `fixed` | `PASS → FAIL → PASS`, exit 1; the failure is the explicit case exception, not an interruption. | `PASS → FAIL → PASS`, exit 1; sentinel runs in the **same worker** as both preceding bodies. |

The original behavior was observed on released **0.17.0** as well as the
unfixed **0.17.1.dev0** baseline. The 0.17.0 observation was a focused
cancellation comparison, not a full release matrix and not evidence for the
first affected version. On both baseline modes the producer and explicit
raiser see count `1` in the same task and process. The fixed expectation
requires **all three** bodies to see count `1` in that same task and process:
the stale count isn't mistaken for a new cancellation or erased to make the
result pass. Both expectations require an explicit failure and passing
sentinel when there is no producer or when the producer deliberately clears
its own request as a control.

These CLI cases distinguish a stale count from an explicit case exception;
they do not test a real caller request during embedding or teardown. In the
separate implementation experiment, a count-delta-only candidate passed the
poisoned CLI sequence but swallowed a genuine caller request already pending
between cases. The fix must preserve genuine requests and host-owned counts;
that contract is tested separately by the framework's embedding regressions.
The producer is a deliberate misuse control, not a recommendation to suppress
cancellation or call `uncancel()` on someone else's request.

## Limits

This matrix exercises serial execution, one persistent worker, and one gated
two-worker overlap. It is not a benchmark of scheduling, Trio, other OSes,
nonstandard signal masks, abrupt worker or supervisor death, arbitrary child
process trees, or real services. The synthetic children do not detach from
their owned process group. Neither a passing case nor a leak diagnostic proves
general interpreter rollback, termination of raw threads, or process cleanup.
Session backstops make the intentionally leaky controls safe to run here; they
are not claims of implicit reclamation by Snektest.
