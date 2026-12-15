# What a green Snektest run does not prove

This audit replays deliberately weak tests and paired controls against the
installed **v0.17.0 wheel** (release commit `4643400`), using Linux, GIL-enabled
CPython 3.15.0, asyncio and ty 1.4.0. It runs both in-process and with
`--workers 1`. It does not test Trio, arbitrary embedding loops, or isolation
from untrusted code. The `.py.txt` probes are inert under normal discovery.

## Findings

Both modes completed the weak-probe batch with **exit 0, nine `passed` rows,
zero teardown failures**, and the healthy/retrieved controls with exit 0. The
separate red controls exited 1. The checks below use actual completion signals,
returned or raised outcomes, and captured diagnostics, not sleeps or mocks.

| Probe | What the green row missed | Paired control / classification |
| --- | --- | --- |
| `task[drop-shield]`, `task[drop-gather]` | Delivery ran and raised `DeliveryError`; the wrapper logged an unretrieved Future exception in `captured_output`. Waiting for completion did not retrieve the outcome. | Awaiting either wrapper surfaces the same `DeliveryError`. The bare failed task is detected without retrieval and has a `task_cleanup` diagnostic. Wrapper transfer is a [documented task-tracking limit](../../docs/async-backends.md#unretrieved-asyncio-task-exceptions). |
| `task[cancel-after-failure]` | Delivery ran and raised; `cancel()` on the completed task returned `False`, yet cleared asyncio's would-log flag. No exception reached the test. | A plain unretrieved failure is red; intentionally retrieving and checking the same error is green. This CPython flag behavior is documented, not evidence that cancellation stopped the work. |
| `task[ignore-gather-result]`, `rejection[broad-broken]` | The application or test took possession of a `DeliveryError`, as the captured output confirms, and treated it as acceptable. | Check gathered outcomes rather than just awaiting the aggregate. Require the actual rejection type and text: `exact-broken` fails with the underlying `DeliveryError` in its exception context; `exact-healthy` passes. These are oracle defects, not lost runtime exceptions. |
| `callback[readiness-only]` | An ordinary `call_soon` callback raised `DeliveryError` before the body returned. Both modes captured asyncio's `Exception in callback` output with no structured background failure. | Check the delivered item after the progress signal: broken delivery fails, healthy delivery passes. This is a concrete attribution gap for loop callbacks, distinct from a task's would-log flag; it is not a promise that Snektest checks every log line. |
| `body_deadline[swallow]`, `teardown_deadline[swallow]` | The body or managed fixture hit `--timeout 1`: output shows the wait started and received cancellation, but never completed. The helper swallowed cancellation and returned; the CLI did not classify the already-fired deadline. | Letting cancellation propagate yields `TestTimeoutError` or an attributed `FixtureTeardownTimeoutError`. `body_deadline[verify]` independently fails on the missing completion even when cancellation is swallowed; healthy drain passes. A propagated teardown timeout still leaves a `passed` **body** row, but has one teardown failure and exit 1. |
| `test_forgotten` | The bare async call emitted `RuntimeWarning` but never entered the helper, and the test still passed. | The awaited sibling records `revision read` and checks `7`. Real strict ty (all rules errors, strict equality and generic narrowing) passes the main probe file and rejects just `unused-coroutine` in the separate file. Runtime warnings are not a replacement for this static check; typing does not catch the typed oracle failures above. |

### Two targeted follow-ups

- **Expired deadline on normal return.** Fixed after 0.17.0. Against the
  0.17.1.dev0 wheel, running `-k deadline --timeout 1 --json-output` on a copy
  of `test_audit.py.txt` named `test_audit.py` exited 1 locally and with one
  worker. The `swallow` rows now match `propagate`: `TestTimeoutError` for
  the body, or a passing body with an attributed `FixtureTeardownTimeoutError`.
  The independent `verify` assertion still fails as an assertion. The
  [regression tests](../../tests/meta/test_swallowed_deadlines.py) also exercise
  Trio, application timeouts during unwind, independent cancellation and later
  cleanup. The runner checks its own deadline, not elapsed time; it can't stop
  blocking code or force a coroutine to return. The replay below intentionally
  retains the **released** behavior.
- **Asyncio callback reports.** The [embedded loop experiment](callbacks/README.md)
  reproduced a real failure, a replay of the same notification and a caught
  exception reported manually with a real handle. A live test context and
  traceback don't prove an unhandled callback failure. Chaining a handler also
  needs care not to disturb application handlers or traceback locals. Keep the
  existing policy: don't turn loop notifications into test errors by default.
  Await the operation's outcome or check what it delivered.

### Exit code is not completion

In both modes, SKIP and XFAIL produced exit 0 but `skipped` and
`expected_failure` rows, not passes. XPASS produced exit 1 and `unexpected_pass`.
A keyword that intentionally narrowed to nothing with `--allow-empty` produced
exit 0 and zero rows. A missing explicit case produced collection exit 2 even
with `--allow-empty`. `--collect-only` checked exact selectors without executing
any body.

With a prior failed assertion, then `SystemExit(0)`, then a later case, local
exit was **0** with `kind: error`, `category: interrupted`, and no completed-run
rows. Progress independently records the earlier failure; the later body did
not run. In worker mode the child exit was unexpected, so the coordinator
reported exit **1**, kept the earlier failure, and ran the later case after
replacing the worker. A file marker proves the function fixture cleaned up in
this particular probe in both modes; it does not certify cleanup for other
interruptions. `SystemExit(0)` preserves the local process contract; a gate that
requires a completed run should also check report kind, the intended selectors
and counts, actionable statuses, and teardown results.

## Replay without a model

From the repository root in Bash, with CPython 3.15 installed and `wheel` set to
an absolute path to the v0.17.0 wheel built from the release (recorded SHA-256
`8482e774f68cea44fb7aad9378ef551220c40081e7d3b4d512983672a5881ab6`):

```bash
lab=$(mktemp -d)
export UV_CACHE_DIR="$(uv cache dir)"
export XDG_CACHE_HOME="$lab/cache"
export UV_PROJECT_ENVIRONMENT="$lab/dev"
uv sync --locked --group dev --python 3.15
uv export --locked --no-dev --no-emit-project -o "$lab/production.txt" >/dev/null
uv venv --python 3.15 "$lab/release"
uv pip install --python "$lab/release/bin/python" -c "$lab/production.txt" "$wheel"
"$lab/release/bin/python" -I benchmarks/green_runs/replay.py \
    --ty "$lab/dev/bin/ty" "$lab/evidence"
```

The dev environment supplies only the checker to replay; both execution and
checker imports target the release environment. The script runs fresh commands
with private caches and a 30-second process-group deadline. It exits 0 only if
all recorded green **and** red expectations match. Inspect `collection.txt`,
`ty-*.txt`, `{local,worker}-{green,controls,red}.json`,
`{local,worker}-{nonpasses,xpass,empty,missing-case}.json`, and
`{local,worker}-exit.{json,jsonl}` under `evidence/`. These are raw command
artifacts, intentionally not checked in.
