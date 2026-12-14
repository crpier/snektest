# Internal architecture review after the diagnosis pilots

## Implementation follow-up

The findings below describe the **pre-fix** runtime at `65052cf`. The six
selected changes now have regression coverage:

- [Stored notes](../snektest/_exception_notes.py) are read without invoking
  custom properties or iterators. [Consumer tests](../tests/meta/test_exception_notes.py)
  check the original diagnosis, worker continuity, import failures and host limits.
- [CLI reporting](../snektest/_cli_reporting.py) separates JUnit retention from
  summary deferral and reuses a single exception snapshot for JSON errors.
  [CLI regressions](../tests/meta/test_cli_reporting.py) cover both baseline
  operations and interruption policy: keep explicit integer codes, use 2 for
  other payloads, and report interruption even for explicit 0.
- [Dispatch](../snektest/parallel.py) separates ordinal scheduling from process
  supervision. A [real worker crash](../tests/integration/test_parallel_execution.py)
  exercises mutex release and replacement behind an earlier active case.
- [Fixture teardown](../snektest/fixtures.py) shares the per-attempt operation.
  [Ownership tests](../tests/meta/test_fixture_task_ownership.py) verify that a
  generator failure does not hide a leak or close a dependency too early.

## Original review

Linux, CPython 3.15.0. The [interface audit](interface-audit.md)
looks at what a test author has to know. This review asks which **internal
callers** have to know too much, and checked the most consequential suspicions
with [34 standalone CLI runs](../benchmarks/diagnosis_repair/architecture/README.md).

**Fix two observable problems before moving code.** A malformed exception note
can erase the JSON document. Deferring a console summary can discard passing
output needed by JUnit. Neither fix requires changing a public signature,
adding a plugin, or replacing the runner. A third finding needs an explicit
exit-code decision. Keep those changes separate from mechanical refactors.

## Where responsibilities belong

- **Selection:** `runner.collect` produces frozen metadata. `runner.run` takes
  fresh targets, not a live plan. CLI preview and local execution use
  `_collect_with_diagnostics`; the fixture host owns canonical collection in
  process mode. A worker validates its own recollection, not a pickled function.
- **Execution:** local `run_tests` and worker `_serve_worker` both call
  `execute_test`. It owns outcome, cleanup and attribution. The coordinator
  owns dispatch and reporting order, not the interpretation of assertions.
- **Completion:** both runners call `reporter.test_finished` before
  `result_for_retention` and construct `RunResult.from_execution` after scope
  teardown. Console consumes live results; JSON, JUnit and embedding consume
  retained results. CLI alone owns project defaults, persistence and history.

These are useful seams. Do not make embedding call the CLI, collapse selection
and execution into a reusable plan, or introduce a second outcome model.

## 1. Exception snapshots: make note extraction safe once

**Reproduced.** A test raised an exception with a `__notes__` property that
raised or returned `None`. Locally the body started but yielded no result; the
next test never started. JSON stdout was **empty**. With one worker the case
became a synthetic worker crash and the next test ran in a different process.
An ordinary `add_note()` and an exception with a broken `__str__` both preserved
the original error and allowed the following test to pass.

[`diagnostics._exception_notes`](../snektest/diagnostics.py) dynamically reads
and iterates notes before formatting each item. A safe formatter cannot protect
that lookup. Trying to snapshot the secondary error can walk back to the same
original exception. [`collection_errors._render_exception`](../snektest/collection_errors.py)
also performs dynamic lookup, though it checks the container.
[`_run_fixture_failure._original_notes`](../snektest/_run_fixture_failure.py)
already reads stored attributes without invoking the subclass property.
Only the test-body failure was exercised here; collection is a separate risk.

**First change:** share a private reader for stored original notes that cannot
invoke a property or iterate an arbitrary container. Treat unavailable notes as
absent; preserve the original error. Keep rendering and truncation policies at
their current callers. In particular, do not apply the run-host eight-note
budget to Hypothesis draw histories. Preserve synthesized fixture paths,
subprocess tails, group order, cause suppression and the opt-in live PDB store.
Do not add another fallback serializer as the primary fix.

**Prove it:** both malformed cases must yield a per-case error of the original
type and a following pass, one JSON document, and no worker replacement. Cover
console, JSON, JUnit and a failed import separately. Check ordinary notes,
shrinking, and run-fixture publication with `test_diagnostics.py`,
`test_collection_diagnostics.py`, `test_hypothesis_context.py` and
`test_run_fixture_diagnostics.py`.

## 2. CLI reporting: separate retention from when the summary is printed

**Reproduced.** Two passing cases printed captured output. With console plus
JUnit, both `<system-out>` elements disappeared on **either** baseline update
or comparison. Plain console plus JUnit, and JSON plus JUnit in all three modes,
retained both. The result was identical locally and with one worker. No test
needed to contain a benchmark. This contradicts the [retention policy](large-suite-memory.md).

In [`cli._run_configured_script`](../snektest/cli.py), `not defer` gates JUnit
retention. [`DeferredRunReporter`](../snektest/reporting.py) delays only the
final summary and forwards the wrapped reporter’s retention choice. By the time
`build_junit_xml` runs, `result_for_retention` has already discarded clean
output. Changing the XML writer cannot recover it.

**First change:** retain clean output whenever a completed-run consumer needs it,
independently of baseline mode. Keep console-only release after progress, even
with `-v`. Lock the 12 combinations in the probe, including actual captured
text and selectors rather than success codes alone. Add a function-teardown
print and a failing control. Keep `test_memory_safety.py` and
`test_compact_console.py` as negative controls against retaining everything.

**Then simplify:** one private CLI reporting module should choose a reporter,
its retention policy and deferred completion together. Give it effective CLI
settings, not raw argv. Keep configuration, failure-history selection and
execution out. Preserve the order: run, eligible baseline update, JUnit write,
deferred summary or final JSON, then history replacement. This order does not
make multiple files a transaction. A failed report write must not overwrite
history. Keep the existing `RunReporter` interface and `RunResult`.

## 3. CLI interruptions: decide compatibility before consolidating handlers

**Reproduced, not classified as a new contract.** A local body raising
`SystemExit(7)` exited 7 in both formats. `SystemExit(None)` exited 0 in
console and 2 in JSON; `SystemExit("stopped")` exited 1 versus 2. All six
progress streams correctly said `interrupted` and agreed with their own
process. Console exit 0 did not mean the test completed.

`_cli_observation` accounts for a propagated `SystemExit` using Python process
semantics. The JSON branch of `_run_configured_script` converts non-integers
to 2 before returning. `_main_inner` also handles errors outside execution.
[Progress documentation](progress.md) does not define the non-integer split.
Decide whether format independence or compatibility wins before changing exit
codes. In particular, do not silently make interrupted JSON commands green.

A useful first extraction is one **CLI error document builder** that chooses
the existing snapshot or takes it once and attaches collection diagnostics.
Keep phase-specific catches, interruption bookkeeping, descriptor restoration
and exit policy visible to the caller. `structured.build_json_error` already
owns serialization. Do not introduce a catch-all around the event loop or
reparse arguments after failure. Characterize with `test_cli_output_mode.py`,
`test_structured_output.py`, `test_progress.py`, `test_cli_startup.py` and
`test_failed_cli.py` before moving any catches.

## Lower-priority opportunities from source inspection

These are design observations, not measured regressions.

### Dispatch: separate scheduling decisions from connection ownership

[`parallel.run_tests_parallel`](../snektest/parallel.py) tracks pending and
active ordinals, mutexes, completed results, the report cursor, replacement
workers and outstanding reads. Normal completion and worker loss separately
release the ordinal and mutex. Publication pauses a case but must **not** release
either. Keep [`RunFixturePublication`](../snektest/run_fixture_publication.py)
in charge of staging, release and replay; never let it compete with a scheduler
read on the same connection.

If changing dispatch, put reservation, completion (including a synthetic crash
result), and draining the contiguous reportable prefix behind a single private
schedule. Keep connections, wait tasks, publication barriers, process shutdown
and replacement in the coordinator. Do not buffer a second plan. Count active
plus completed-but-unreported cases against `2 × workers`, or one for fail-fast.
A blocked mutex must not block unrelated work. Repeated selectors are distinct
ordinals. `_next_runnable_ordinal` scans blocked prefixes and removes from a
list; with all cases sharing one mutex, idle workers can repeatedly scan the
remaining list. Measure that workload before paying for another index.

Use real spawn tests in `test_parallel_execution.py`,
`test_run_fixture_publication.py`, `test_concurrent_run_loads.py` and
`test_run_fixture_interruption.py`. Include a crash holding a mutex behind a
slow earlier ordinal, with a replacement that must restore published data.

### Fixtures: share the cleanup operation, not the cache policy

[`FixtureRegistry`](../snektest/fixtures.py) repeats the sequence “advance
teardown, report its failure, reap fixture-owned descendants” for function,
session and run. A private operation for **one attempted generator** can own
that ordering. Scope closure must still mark the scope closed and drain pending
setups **before** traversing the stack: shutdown can itself register a failed
attempt. Function abandonment is a failure; cooperative cached setup cancellation
is not. A failed session load can retry while its old attempt still owns cleanup.
A run publication failure is cached and replayed, not retried.

Do not unify those caches, move teardown out of the owning `AsyncFixtureDriver`
task, or merge the synchronous dependency stack with the concurrent wait graph.
Keep temporary directory finalization after outcome classification. Verify the
change against `test_fixture_task_ownership.py`, `test_async_fixture_lifetimes.py`,
`test_concurrent_fixture_cycles.py` and `test_temporary_directory.py` on both
backends. No new public lifetime is needed.

### Runner, properties and diagnostics: preserve useful differences

- [`runner.py`](../snektest/runner.py) repeats keyword forwarding, but the
  public `run` and internal CLI call accept different inputs and responsibilities.
  Avoid a global options bag. Keep order local, absolute discovery spelling at
  embedding entry, and request validation before imports. `test_programmatic_runner.py`
  and `test_order_replay.py` exercise these distinctions.
- [`decorators.py`](../snektest/decorators.py) owns both declaration binding and
  the threaded async property handoff. If changing cancellation, move the
  handoff state and scheduling/retirement logic **together**, leaving signatures
  and native decorator metadata at declaration. Keep the source-less schema
  property path distinct. The worker must stop scheduling, release outstanding
  handoffs, acknowledge the bounded cleanup attempt and drain without masking
  infrastructure failure. Test through real properties, shrinking and timeout,
  not simulated task factories. Keep [`hypothesis_context.py`](../snektest/hypothesis_context.py)
  responsible for bindings around each coroutine step.
- The [fixture-context experiment](../benchmarks/diagnosis_repair/fixture_context/README.md)
  reinforces why the presenter should consume immutable diagnostics. A second
  per-case traceback registry for a console enhancement adds lifetime and
  confidentiality costs. Do not parse formatted notes to recover provenance.

## Verification scope

The existing focused suite passed 135 selectors across structured output, CLI
output policy, spawn, publication, fixture task ownership and cycles, run
interruption, Hypothesis context, embedding and diagnostic snapshots. The
standalone probes above exercised combinations not covered by those passing
selectors. No runtime refactor or full release gate was part of this review.
