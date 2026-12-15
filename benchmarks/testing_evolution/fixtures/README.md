# Fixture ownership study: a branch settlement consumer

A synthetic branch settles debits using a migrated SQLite template, a per-branch
copy, a tariff CSV, an asyncio queue/receipt exchange, and file-backed intake
and report leases. Tests check the committed ledger from an independent
connection, reject an overdraw then retry with the same key, and check a replay
and a conflicting key reuse. No HTTP, Redis, or other service is needed. This is
a topology and diagnosis study, not a claim about a production settlement app.

## Replay (Linux, GIL-enabled CPython 3.15)

Use a prepared virtual environment with the installed `0.17.1.dev0` wheel and
that exact wheel file. No install or dependency resolution is performed. This
run used CPython 3.15.0; wheel SHA-256:
`2e571ee75607d87d5642ec16718dbf2705cd9db549706c27a780d6aeb85c9ad3`.

Set `PYTHON`, `WHEEL`, `ARCHIVE`, and `SETTLEMENT` to absolute paths for the
prepared interpreter, wheel, this archive, and `benchmarks/settlement` in the
source checkout, respectively. If available, set `TY` to an absolute path for
an existing ty executable (1.4.0 was used; omit `--ty "$TY"` without it).

```sh
umask 077
SCRATCH=$(mktemp -d "${TMPDIR:-/tmp}/fixture-study.XXXXXX")
export UV_CACHE_DIR="$(uv cache dir)"
export XDG_CACHE_HOME="$SCRATCH/cache"
# Materialize only the drivers; replay stages the inert consumer separately.
cp -R "$ARCHIVE" "$SCRATCH/drivers"
ARCHIVE="$SCRATCH/drivers"
cp "$ARCHIVE/replay.py.txt" "$ARCHIVE/replay.py"
cp "$ARCHIVE/check_evidence.py.txt" "$ARCHIVE/check_evidence.py"
"$PYTHON" -IB "$ARCHIVE/replay.py" --wheel "$WHEEL" --settlement "$SETTLEMENT" \
  --scratch "$SCRATCH" --logs "$SCRATCH/logs" --ty "$TY"
"$PYTHON" -EsB "$ARCHIVE/check_evidence.py" "$SCRATCH/logs"
```

`replay.py` reuses settlement's inert-file staging/private environment and
Linux subreaper/pidfd supervisor. It stages **only** the new fixture consumer;
it never runs frozen settlement sources or the unpatched support code. It
compares the installed package against the wheel, creates a fresh private suite
and temp directory per command, strips inherited settings from child processes,
and uses `--no-cache`, a five-second runner timeout and a 16-second command
deadline (30 seconds for the optional type check). SQLite connections have a
0.25-second lock wait. Async readiness, submit completion and stop/wakeup waits
have a one-second bound; synchronous work still needs the outer deadline. The
supervisor reaps only its own descendants and checks that input digests did not
change and that nothing remains in the consumer temp directory before deleting
the private run tree. A healthy replay needed no signal-based cleanup. Logs and
audit files can contain absolute paths or process metadata; keep them local and
remove the scratch root when no longer needed. `evidence.json` is the portable
output of the checker, not a raw log. To repeat just the exact missing-catalog
rerun, use `--only collect-exact --only exact-rerun` or select corresponding
names in `replay.py`; the evidence checker expects the complete matrix.

## What was exercised

39 fixtures: 21 function (4 async), 11 session (9 async), and 7 run (1 async).
The 20 test declarations expand to 22 selectors. One healthy path crosses at
least five fixture-to-fixture edges (`terminal → branch → workspace →
session_dir → policy → source_root`) in addition to nested ordinary acquisitions.
The healthy plan has ten selectors. It passed locally in forward/reversed plans,
with one worker, and with two workers. Two-worker traces observed two session
instances and one source root. The public embedding runner collected absolute
selectors and then ran them unchanged, including a repeated registered case.
`ty check --error all` and collect-only also passed; collect-only opened no
fixture resources.

- **Acquisition and retry:** two concurrent `dispatch()` loads shared the same
  session object; setup waited for real queue readiness. A route's first async
  session setup failed reading a missing marker; its lease was already closed
  when the caller caught the error. After creating the marker, the second setup
  acquired the lease and returned a route; after removing the marker a third
  load still returned the cached route. Teardown closed the successful lease.
  A function reader failed twice, released its ordinary nested lease each time,
  then acquired and read the newly created CSV; its successful lease lasted
  until teardown. In contrast, two selected run-publication errors reused one
  cached failure; there was just one host attempt with lease acquisition and
  release. `fresh`/`cached` are selector labels, not a guarantee of which worker
  asked first.
- **Relative teardown timing:** function borrowers could still query SQLite in
  their finalizer; the trace put ledger close before workspace close. Templates
  and pumps closed before their owning session directories. All worker sessions
  closed before the run lease's release attempt, and the run root closed last.
  Two loads of `report_lease` failed in reverse order (`second-report`, then
  `first-report`), and the unrelated ledger and workspace still closed. These
  are event orders, not timing comparisons or scheduler guarantees.
- **Shorter lifetimes:** a lexical `with` acquired/released the same path three
  times within one body. The equivalent direct fixture call held the lock until
  the case ended, so the second direct acquisition of that path failed. An
  `ExitStack` closed the first resource on failure of the second, allowing
  same-body reacquisition. Wrapping a SQLite unit of work in the body let it see
  the `Reject` exception and roll back; a separate reader saw no writes, and a
  subsequent valid order committed. Wrapping the same **commit-on-normal-exit**
  context manager in a managed fixture did not deliver the body's `Reject` into
  that context manager. Its finalizer committed one order, as independently
  read after close. This does not indict rollback-only fixtures or say that all
  context managers commit; it is a counterexample to treating managed `yield`
  as interchangeable with lexical `with` around application work.
- **Context variables:** raw synchronous function and session `set/reset`
  fixtures both let the body and next case see the new binding locally and with
  one worker. Both resets raised `ValueError` even though the reset task could
  read that same value. An equal binding is not the identical `Context` that
  issued the token. Managed async function and session fixtures instead reset
  after `yield` in their own task without changing the caller; both trace events
  showed restoration to the inherited `caller` value. The compatible consumer
  alternative was to lend a value from the sync fixture and bind it lexically in
  the consumer using `with var.set(...)` (here behind `bound_branch()`). It
  preserved the promised value **during** the work and restored a non-default
  previous value on both success and exception. It is not a drop-in replacement
  for an implicit ambient mutation relied on by another consumer. No task-per-
  case experiment or change to fixture execution is involved.

## What diagnostics could (and could not) tell us

The red CLI plan completed nine bodies: two passed, seven errored, with two
additional function teardown failures and one each at session and run scope.
These exact counts held locally and with one/two workers. Console, JSON v1 and
the public embedded runner agreed on attribution for the compared plans.

| Scenario | What the report told us |
| --- | --- |
| Missing tariff via an async entry or a sync call | Original `FileNotFoundError`, failing application frames and the managed path (longest: `terminal → intake → readable_intake → tariff_reader`). It did not enumerate successful earlier acquisitions or ordinary nested leases. |
| Missing async session readiness file | `FileNotFoundError` and `recoverable_route (session)`, not a function teardown failure. |
| Missing handoff certificate, then a lease release also fails before first `yield` | The escaping `LeaseReleaseError` is attributed to **setup**, not counted in teardown. Its cause records the failed unlink and that cause's context retains the original missing certificate. Inspect the chain, not just the headline. |
| Two failed releases from `report_lease` | One passing body, two function diagnostics with the same fixture name, and one exact `Rerun:`. They were distinguishable by the nested OS cause's file name, not a fixture occurrence ID or acquisition call site. |
| Session and run release failures | Passing body, one diagnostic at each broader scope, and no rerun selector when selected alone. |
| Missing run publication manifest | The outer `FixtureError` named the publisher and original failure; the bounded location breadcrumb was `pathlib.open`, **not** the consumer acquisition line. The first and cached diagnostic were identical in this consumer. |

`--collect-only -v` navigated the declaration decorator and case registration
line and gave useful static fixture hints. They are intentionally approximate:
for the async missing-catalog test, the listing included the `inputs` session
fixture, whose branch was not taken; a direct sync selection showed the leaf
`tariff_reader` where the capped async listing did not. The runtime note showed
the actual failing dependency chain in both. Neither listing is an acquisition
ledger. No actual editor UI/plugin was exercised; the location lines and public
collection metadata were checked against the staged source.

### Disposable diagnostic contrast

The annotated variant toggles one constant in a **copy**. It adds plain
Python exception notes at the failing acquisition/release boundary, with stable
consumer-owned labels only. The same failure types, counts, and teardown order
remained. Function setup notes included `Acquisition: tariff CSV` and
`Acquisition: intake tariff`; the two otherwise identically named function
teardown diagnostics gained `Release: second-report lease` and `Release:
first-report lease`. The cached run error carried `Acquisition: publication
manifest` on both loads, despite the unhelpful stdlib location. The pre-yield
release and its earlier acquisition error had distinct notes in the chain.
Observed in console where selected and in JSON v1 locally and with two workers.
This adds no API, does not remove existing path-bearing OS text, and does not
redact application errors. It cannot automatically name nested acquisitions or
make early unwind failures count as managed teardown.

### Recommendation and limits

Use direct fixtures for truly case/session/run-long loans, pass the handle
explicitly, and use ordinary `with`/`ExitStack` for per-operation resources,
rollback based on body exceptions, and caller-local bindings. Add stable,
non-sensitive phase or resource labels via exception notes where the otherwise
correct fixture name is ambiguous. A possible focused framework follow-up is to
prefer a useful consumer frame when selecting the run-publication breadcrumb;
validate cases with application helpers, stdlib-only errors and installed user
libraries before defining that heuristic. This study does not justify a new
fixture syntax or automatic tracking of every ordinary acquisition.

This was one Python version, one Linux host, asyncio, small files/SQLite and
one synthetic graph. There was no benchmark of attribution time, heavy
blocking I/O, cancellation resistance, package/platform portability beyond the
stated replay preconditions, worker replacement, or abrupt application death.
The first strict type pass correctly rejected an `Any`-typed queue future and a
possibly unbound `ExitStack` local; both were fixed before the recorded matrix.
Initial and deliberate-red raw runs are kept separately in private logs.
