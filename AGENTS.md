# AGENTS.md

## Project Overview

snektest is a Python testing framework with first class support for async and static typing.

## Authoring tests

Before adding tests, read `uv run snektest --agent-docs` (quick start and topic
index). Read only the topic you need (`--agent-docs TOPIC`) and print the
relevant bundled example (`--examples` lists names; use `--example parametrize`
for cases or `--example basic` for assertions). Copy the bundled call shapes
rather than assuming pytest-compatible arguments. Validate new parameter
selectors with `--collect-only`, then run the chosen case. Documentation snippets
must pass strict ty and execution checks in `tests/meta/test_doc_blocks.py`.

**Behavior:** Read [testing philosophy](docs/testing-philosophy.md) when
choosing assertions, test boundaries, or shared helpers. Check promised
results, effects, and recovery with visible expectations; use fixtures for
resource ownership and isolation. The repository's own no-mocks and
assertion-helper rules below are contributor policies, not downstream rules.

For HTTP, SQLite and file-driven integration recipes, use the [cookbook](docs/integration/README.md).
Run changes from disposable copies, including the deliberate defects: expect
an assertion about the broken behavior, not a timeout or cleanup error.

**Async progress:** Assert contract-established facts before waiting for later
progress. See `--agent-docs async` and `--example async` for bounded waits and
final result checks.

## Development Commands

### Agent authoring benchmarks

Use [benchmark staging](benchmarks/README.md) to compare new authors. Fresh
runs, including candidate-specific prototypes, default to their staged
skills. Use explicit controls to study guidance effects and retain the
recorded guidance mode and provenance with the run. Frozen submissions and
historical replays keep their original conditions; don't retrofit the current
skill or interpret replay as a fresh authoring measurement.

### Rehearsing or cutting a release

For a release request, version bump, dry run, or interrupted upload, follow
[the release runbook](docs/releasing.md). A rehearsal is local only. Tag and
publish only on explicit release authorization, from the verified merged tree.
Keep Actions settings unchanged; never combine manual and workflow publishing.
Use the project-scoped OS keyring entry only at upload, not a chat prompt,
repository secret, or remembered token. If unavailable, stop before tagging.

### Complete release gate

```bash
uv run --locked python scripts/release_check.py
```

This is the one release-health command locally and in GitHub Actions. Review
stage wall times and the ten slowest selectors in each test pass before
changing the CI budget. It checks
the lock, Ruff formatting and lint, ty, production dependency advisories, the
complete canonical `tests/` suite under coverage and again with forced lazy imports,
the 90% core-package threshold,
and independently built and installed wheel and source archives. CI runs it on
Python 3.15 under Linux, macOS, and Windows with a 15-minute outer timeout.

### Guidelines for writing tests
- Do not use monkeypatching or mocking.
- In this repository’s own tests, keep using the `assert_*` helpers from
  `snektest.assertions`. This is enforced by ruff (`S101` is not ignored for
  `tests/*`); a genuinely unavoidable bare assert needs an explicit
  `# noqa: S101`.

### Running Tests
```bash
# Run all tests
uv run snektest

# Run a specific test file
uv run snektest tests/test_myfeature.py

# Run a specific test function
uv run snektest tests/test_myfeature.py::test_something

# Run a specific parameterized case (case name in brackets)
uv run snektest tests/test_myfeature.py::test_something[case-name]

# Run one marker group
uv run snektest --mark fast

# List selectors without running bodies
uv run snektest --collect-only

# Stop on the first actionable failure
uv run snektest --fail-fast

# Print the ten slowest completed selectors
uv run snektest --durations 10
```

When changing the first-run path, run the README Quick Start commands in
sequence in a fresh project; runnable Python alone doesn't check the filters.
Use `--examples` for the index and `./examples` for a directory: bare `examples`
is an informational action even if the directory exists.

Each positional filter must contribute before global marker/keyword narrowing;
the final selection must also be nonempty by default. `--allow-empty` permits
empty files, directories, marker selections, and filters only when intentional;
explicit missing test-name and parameter-case filters remain errors. Empty parameter-case brackets are rejected during argument parsing in all modes, including with `--allow-empty`.

### Type Checking & Linting
```bash
# Type check
uv run ty check

# Lint/format
uv run ruff check
uv run ruff format --check
```

## Fixing linting issues
If possible let `ruff` fix issues automatically.

```bash
# Apply all automated fixes and format
uv run ruff check --fix .
uv run ruff format .
```

### Package Management
This project uses `uv` for dependency management. Install all locked development dependencies with `uv sync --locked --group dev`; this includes the required strict `ty` checker. The project requires Python >=3.15. The verified support matrix is GIL-enabled CPython 3.15 on Linux, macOS, and Windows. Free-threaded CPython and other implementations are unsupported; newer CPython versions are not yet verified.

Migration toolchain rationale and local/downstream validation for Python 3.15
are recorded in `docs/python315-migration.md`.

### Distribution Metadata

`snektest/_version.py` is the authoritative release version; the package exports
it as `snektest.__version__`, and the CLI prints it with `--version`. Development
builds use a PEP 440 development version and must never reuse a published
identity. Hatch's sdist target is an explicit allowlist. Both wheel and sdist
must include the package, typing marker, bundled examples, README, and MIT
license metadata, while excluding contributor-only and workstation files.
Artifact tests inspect both manifests and independently install and smoke-test
each archive. Versioned `v*` tags are immutable, must point to a pull request
merged into `main`, and must exactly match the package version. The release
workflow reruns the matrix gate before PyPI trusted publishing with attestations.
User-facing changes belong in `CHANGELOG.md`; private security reports follow
`SECURITY.md`.

## Architecture

### Test Collection & Execution Flow

1. **CLI Entry** (`_bootstrap.py:main`): Establish standalone startup policy before
   calling `cli.py:_standalone_main` to parse args, create filters, and start the event loop.
   Executable and module entry points default context-aware warnings to enabled;
   opt out with `-X context_aware_warnings=0` or
   `PYTHON_CONTEXT_AWARE_WARNINGS=0`, with Python's normal precedence and `-E`/`-I`
   semantics. Imports, programmatic runners, and direct `cli.main` calls retain
   host policy. When changing startup precedence, relaunch, streams, entry points,
   or signal handling, read `docs/cli-startup.md` and exercise real CLI, embedding,
   and independently installed artifact seams. Keep opt-outs and workers aligned;
   retain inherited ignored SIGINT/SIGQUIT/SIGHUP rather than broadening signal
   policy here. Caught handlers follow exec/spawn semantics; avoid bootstrap exec
   for intentional in-process custom handlers. Test real shell background jobs
   and child signal state, not just runner handlers. Coordinator-only SIGINT in
   worker mode may terminate children without fixture teardown; final interruption
   JSON is not evidence of graceful worker cleanup. The tested SIGINT-only reset
   launcher and signal matrix live in `docs/cli-startup.md`.
2. **Canonical Collection** (`collect_tests_from_filters`): Resolve one canonical path identity for absolute or relative filters, support package-relative imports through an isolated synthetic namespace, import each module once per run, sort directory candidates by normalized path, preserve source and filter order, finish all imports before execution, reject empty filters/plans unless explicitly allowed, reject invalid or colliding parameter cases, and assign an ordinal to every occurrence. Later in-process runs import modules fresh; failed imports roll back. Imported decorated functions are excluded by module ownership. Captured import output and warnings remain separate collection diagnostics in normalized runs and structured output. Git ignore checks use each symlink's discovery pathname, not its target. Unexpected Git filtering failures inside a worktree are collection errors. Explicit files bypass Git ignore checks; repeated filters remain repeated cases. Freeze case declarations before filtering. The registration line is a navigation hint, never a selector or part of worker identity.
3. **Local Execution**: With workers omitted, pass the complete plan directly to `run_tests`, with no cross-thread callback queue. It executes sequentially in process on one event loop. Fail-fast stops after a failure, error, XPASS, or function teardown failure; SKIP and XFAIL continue.
4. **Process Execution** (`parallel.py`): Explicit workers use spawn. One persistent
   host owns canonical collection and run fixtures; N persistent execution workers
   independently recollect and validate the manifest, each owning an event loop and
   session registry. Publication (`run_fixture_publication.py`) owns descriptor/failure
   caches, complete stage/release batches, and replacement replay. Repeated commits
   caused by requests crossing in-flight releases preserve existing worker-local copies.
   The scheduler hands it connections only after active scheduler reads finish.
   Concurrent async run-fixture loads share one in-flight request per identity. The
   worker publication module owns command reception and wraps case execution so
   cancelled waiters cannot abandon readers: outstanding loads drain before returning a
   result or receiving another command. Replacement workers restore published
   descriptors and cached failures before receiving work; each descriptor replay uses
   the configured timeout, and failed replay stops that child and aborts the run.
   Publication retires broken pipes while finishing the batch for survivors.
   Bound unsent delivery retries to one per ordinal.
   Fail reserved cases on loss, requeue only unsent work, and attribute idle
   or shutdown loss to session teardown. Drain live workers before host cleanup,
   including after replay failure or a transported test `BadRequestError`.
   Child shutdown `SystemExit`/`KeyboardInterrupt` are teardown diagnostics.
   Exercise `tests/integration/test_worker_loss.py` when changing these paths.
   Decoder exceptions use bounded, safe diagnostics even when their message formatter
   raises. `_DispatchSchedule` owns ordinal reservations, mutex release on completion
   or crash, and ordered draining. Publication retains the reservation. The
   coordinator owns reads, child replacement and shutdown. Active and completed-but-unreported cases are capped at twice the worker
   count, which bounds the result backlog behind an early slow case. Fail-fast lowers
   dispatch to one active case so a later body cannot start.
5. **Test Execution** (`execute_test`): Capture stdout/stderr, require terminal `None` after at most one native coroutine await (`TypeError` for other returns; never iterate generators), teardown function fixtures, and return a process-neutral `TestResult`.

### Embedded runner

`runner.py` adapts explicit targets for native async `collect`/`run`; keep request
validation ahead of imports and preserve `BadRequestError` versus `CollectionError`
with import diagnostics. Normalize only these APIs' selectors to absolute
discovery spelling, retaining aliases; canonical paths still own module identity.
Reserve `::` in the discovery path, not case IDs or resolved symlink targets.
Canonical collection rejects such paths after Git-ignore filtering and before
import, even with `allow_empty`. Collect off-loop in-process and return frozen
metadata, never a live plan. Run freshly through the canonical
local/spawn runner in the caller's matching runtime. LocalImports keeps synthetic packages registered through teardown and
any late collection thread. Keep same-root nested calls distinct without changing
spawn publication names. Test same-stem file/package layouts in both orders;
the package owns the ordinary import name. Reject non-identifier test names
before emitting selectors. Keep CLI defaults, display,
startup, and output writes out of this seam. Calls are serial within a process.
Keep rerun candidates in completed occurrence order via `is_actionable_failure`;
no deduplication, implicit retry, or session/run teardown attribution. Exercise
an exact snapshot selector (including an alias) through local and worker runs
when changing this seam; validate bundled consumer docs separately from test modules.

### CLI case order

`_case_order.py` reorders the local plan after canonical collection and
filtering, preserving repeated occurrences and reassigning ordinals. Share
this seam between execution and plain/verbose/JSON collection previews; leave
import order, worker manifests and global RNG state alone. Before imports,
reject repeated or mixed order flags and combinations with workers, `--failed`,
or info actions. `--shuffle` accepts ASCII decimal seeds in 0..4294967295;
the algorithm is private.
Verify local preview/run parity with repeated selectors, unchanged history under
`--no-cache`, and a real `Replay order:` command. See the README's
[order troubleshooting recipe](README.md#troubleshoot-order-sensitive-failures).

### CLI failure history

Keep persistence at the CLI boundary. Atomically replace the bounded v1 list
from `RunResult.rerun_selectors` after completed execution and successful report
and baseline writes. Preserve order and duplicates; an empty list replaces old
failures. Collection-only, actions, errors before completion, interruptions, and
programmatic calls never write. `--no-cache` bypasses reads and writes; write
failures never change the exit code or pollute stdout JSON.

`--failed` uses exact cached selectors, not configured paths/mark or saved flags.
Validate every selector before explicit keyword/marker narrowing; stale entries
fail before execution even with `--allow-empty`. Missing/invalid cache is a usage
error with guidance; an empty snapshot is a successful zero-test selection,
never a fallback to discovery. Reject repeated `--failed` and combinations with
positionals, info actions, order flags, `--update-benchmark-baseline`, or `--no-cache`.
Isolate `XDG_CACHE_HOME` in history tests; exercise real local/worker CLI and JSON.
The private cache keys the resolved nearest project directory (or cwd) by SHA-256;
see README’s [cache location](README.md#rerun-the-last-cli-failures) for platform
paths. For a POSIX cwd containing `::`, store the absolute path as a file URI,
then rebase before checking the discovery delimiter. Keep case IDs literal.
Selectors can contain sensitive case IDs; never persist output or settings.

### Fixture System

Decorate a generator annotated `Generator[T]` or `AsyncGenerator[T]` with
`@fixture`. Call the decorated function for a borrowed `T`; async fixture calls
are typed as `types.CoroutineType` and must be awaited. The registry owns teardown. Function/session setup path notes come from available
tracebacks in `diagnostics.py`: keep names and scopes only, without mutating
exceptions or extending attribution to cross-process run setup, cancellation,
or teardown. Handles, generator factories and
publication keys are internal. Outside a managed lifetime raise `FixtureError`;
never switch to standalone setup; extract a context manager and enter it in the
fixture. A commit-on-normal-exit context around `yield` can commit despite a
body error. For shared SQLite, partial setup, or lexical rollback, print
`uv run --locked snektest --example transactions`.

Managed async generators use `AsyncFixtureDriver` (`async_fixtures.py`): one
persistent fixture-owned task advances setup and teardown, with a shared setup
result and an explicit teardown signal. This preserves task-local scopes and
ContextVar tokens across yield in every scope. Context changes stay in that
task, not the loading test; yield resources explicitly. Sync fixture loading
runs inline but teardown can run in a different context. Use async fixtures for
runtime scopes or `ContextVar` tokens spanning yield.
Failed setup attempts retain ownership and dependency ordering; validation after
a run descriptor's yield still receives same-task teardown. `start_test()` opens
the function lifetime; function loads stay rejected after its teardown starts,
including during test-task cancellation. The fixture host awaits command reads
off-loop within one continuously running loop, so hosted async services remain
live between publication requests. Reject cached async setup wait cycles across
fixture tasks without cancelling ordinary shared setup.

`_teardown_fixture_attempt` records generator teardown before reaping tasks;
keep pending setup shutdown and cache lifetime specific to each scope.
Inside deferred registry cleanup, fixture cancellation and skip/xfail are
teardown failures. Parent cancellation still propagates outside that boundary.
Freeze pending dependency waits before cancelling setup; retain function edges
lost to earlier waiter cancellation. Reap dependent tasks before dependency tasks,
without assuming concurrent setup finalizers unwind in stack order.
All fixture state and teardown is owned by a `FixtureRegistry` (`fixtures.py`),
created fresh per run and reached ambiently through a `ContextVar` (set by
`run_tests` via `use_registry`). Direct calls use this registry; tests take no
context parameter.

- **Function fixtures** (`@fixture`): Set up on each call,
  pushed onto the registry's function stack, torn down after each test in reverse
  (first-in-last-out) order. May take arguments, passed at the call site.
- **Session fixtures** (`@fixture(scope="session")`): Cached in one execution-process registry
  keyed by the decorated function, created on first use, reused
  across tests assigned to that process, torn down when it exits. Concurrent first-awaits of an
  async session fixture share one setup coroutine. Session fixtures must not
  declare parameters. The overload checks zero-argument callability; the registry
  rejects even optional parameters on load. Use function fixtures for
  parameter-dependent setup, or return a factory/cache from a zero-argument
  session fixture. Use the shared `_call_shape.py` seam for cached fixture
  signature checks, including at setup. Worker replacement creates a new
  session incarnation.
- **Run fixtures** (`@fixture(scope="run")`): Zero-argument module-level fixtures
  set up lazily and exactly once by the fixture host. The yielded descriptor must
  round-trip through stdlib pickle in at most 1 MiB. Publication stages an
  independent decoded copy in every worker before commit; the host retains the
  original for teardown after worker sessions. Local mode enforces the same
  descriptor-copy contract. Cache initial decode failures as `FixtureError`
  even for concurrent local waiters; retain the original teardown slot.
  Async worker requests and host-side dependency loads
  must both await descriptor retrieval, including cached payloads.
  Run-fixture setup preserves interruption instead of converting it to a
  publication error. Established dependencies still tear down. Worker mode stops
  further dispatch, drains active work, tears down worker sessions and host
  fixtures, then propagates the interruption.
  Preserve one `FixtureError` publication wrapper for setup/serialization
  failures, using the original type and message without synthetic module names.
  Cache bounded text notes (user site, original notes, visible cause), not live
  exceptions or frames. Reuse the failure without retrying setup or formatting
  the original exception again. Keep host setup output and warnings in JSON
  `run_teardown_output`; a failing console run prints failed host setup output
  once unless full run teardown output is already shown. Local capture stays
  per-test, and already-uncaptured output needs no replay.
- **Fixtures depending on fixtures**: a fixture may call another in
  its body (resolved through the ambient registry). The dependency is registered
  for teardown after its own setup attempt finishes, so it lands below the
  depending fixture on the teardown stack and is torn down *after* it — a
  depending fixture may use its dependency during teardown. This holds across scopes. Function may depend on function, session, or run; session on session or
  run; run on run only. A session fixture depending on a function
  fixture raises `FixtureError` at load time, because the cached session fixture
  would outlive the per-test dependency. An async fixture may depend on sync or
  async fixtures; a sync fixture cannot await an async dependency.

```python
from collections.abc import AsyncGenerator

from snektest import fixture


@fixture
async def my_fixture() -> AsyncGenerator[str]:
    # setup
    yield "value"
    # teardown
```

### Managed temporary directories

`temporary.py` owns `temporary_directory` allocation, retention and off-loop
removal; `FixtureRegistry` supplies active test/session lifetime. Finalize function
roots only after ordinary fixture/task/background classification, session roots
after ordinary session teardown. When changing lifetime inference, outcome rules,
ownership checks, cancellation, worker transport or retained-path reporting, read
`docs/temporary-directories.md` and exercise real local/worker CLI/JSON, embedding
cancellation/progress, and installed-wheel seams. Preserve path-only reporting,
explicit base placement and cleanup-error attribution. Completed console reports
group multiple retained paths by test after failure details. Avoid global TMPDIR
mutation and claims of cleanup after process death or stalled filesystem IO.

### Keyword selection

`-k EXPR` / `--keyword EXPR` uses `keywords.py` to compile a pytest-style
case-insensitive substring expression without eval or recursive parsing.
Operators are lowercase `not`, `and`, `or`, in precedence order; parentheses
group. Bare terms accept Unicode word characters and `: + - . [ ] /` and
backslash. Single and double quotes make nonempty phrases literal; within quotes,
backslash can escape the matching quote or another backslash. Empty expressions match all. Repeated flags and malformed syntax are usage
errors before imports. No persistent keyword config is supported.

Collection validates positional selectors before globally intersecting keyword
and marker selection. A file with no keyword matches is allowed if the combined
selection is nonempty; empty positional files still require `--allow-empty`.
Missing explicit functions/cases always fail. Searchable names are function names
with bracketed case IDs, markers, and individual project-relative file/directory
components. Capture the nearest `pyproject.toml` root or cwd before imports.
Anchor files from one directory walk to its starting cwd; exclude checkout/parent
names and use only the basename for external files. No arbitrary attributes or
parameter-value repr matching. `-k slow` also matches names; `--mark slow` only
matches markers. Syntax supports neither regex/globs nor marker arguments.

Selection precedes ordinal assignment for the final plan, retaining order and
repeated occurrences. Host, original workers, replacement workers, local runs,
and collect-only share selection. Workers accept empty positional filters already
validated by the host and check its manifest. Valid keyword expressions do not
skip imports or schema generation. Programmatic runners accept `keyword=`.

### Markers

`@test(mark=...)` attaches a built-in marker describing the resources a test may
use: `"fast"` (in-memory, no IO/threads/subprocesses), `"medium"` (local IO or
threads), or `"slow"` (network IO, subprocesses, or other expensive external
resources). Use marks to select resource groups. Filter a run to
one group with `--mark fast|medium|slow`. `Marker` (`decorators.py`) is the type
alias for the three literals; markers are passed as a single literal.

`mutex="name"` on `@test`, `@cases` or `@test_hypothesis` declares one exact command-local mutex.
Same-name selected cases do not overlap; blocked ordinals are skipped so unrelated
cases can run. Mutexes are case-sensitive and do not provide cross-command or OS
locking.

### Intentional outcomes

`skip(reason)` and `xfail(reason)` stop a sync or async test dynamically. Reasons
must be non-empty, already-trimmed strings. `@test(xfail="reason")` marks a known
Snektest assertion failure as expected; `@cases` takes the same option for
all rows. A group of only Snektest assertion failures counts as one failure.
Mixed groups and unrelated exceptions remain errors. A
passing statically expected failure is XPASS and makes the command exit 1. SKIP
and XFAIL alone exit 0. All are first-class `TestResult` variants with matching
programmatic counts and JSON statuses. Function fixtures established before a
dynamic outcome still tear down. Teardown and background failures override the
successful exit behavior, and abandoned async tasks turn the outcome into a
failure.

### Process Workers

`-n COUNT` / `--workers COUNT` accepts a positive integer or `auto`; omission is
local sequential mode. `auto` resolves to
`min(os.process_cpu_count() or 1, selected_count)`. The count covers execution
workers only; process mode also has one fixture host, and `--workers 1` still
uses children. `--pdb` with workers or `--json-output` is a usage error. `-s --json-output` is supported; uncaptured process output is quarantined inside the JSON document.

### Async Hygiene

`task_cleanup.py` owns task tagging, descendant discovery, and bounded cancellation.
`task_scope(owner)` assigns the innermost test or fixture identity through one
context variable; `cancel_owned_tasks` discovers and reaps only that owner.
Execution and fixtures retain result attribution and lifetime ordering, without
separate ownership sets or cross-module task-exclusion checks. `runtime_tasks.py`
chains the asyncio loop's task factory, retaining owned native tasks until
completion. It prunes retrieved failures and releases remaining tasks at scope
close. Unretrieved failures at scope close become test errors/background
diagnostics or fixture teardown failures. Read `docs/async-backends.md` before
changing asyncio completion retention, retrieval detection or attribution.
Hypothesis retains its thread handoffs and uses the same cancellation machinery
for active examples.
Function fixtures tear down before test-owned tasks are classified. Tasks created
during fixture setup inherit that fixture's owner and remain alive through its
teardown; session-owned tasks may survive between tests.
Failed setup retains ownership before its first yield. Each attempted function
or session generator stays on its scope's teardown stack, independently of the
session cache, so retries cannot discard earlier cleanup. At scope teardown,
abandoned tasks produce fixture-attributed diagnostics alongside the original
setup error. Shared async session setup remains fixture-owned after a test cancels
its waiter, including between tests. Scope teardown cancels unfinished setup under
the cleanup budget before tearing down dependencies. Function setup still pending
when its test returns counts as abandoned fixture work unless its waiter
already requested cancellation. Drain that unwind without cancelling again;
cooperative cancellation
of unfinished cached setup is normal scope shutdown. Resistant
setup and cancellation/finalizer errors receive fixture-attributed teardown
diagnostics. Descendants created during forced setup finalization retain their
fixture owner. Keep references to user-created tasks and await them or cancel and
await them; protect fixture background-task setup and the yield with `try`/`finally`.
A fixture that returns while its tasks remain pending receives an attributed
teardown failure. Test-owned leaks are cancelled after function teardown. Owned-task cleanup re-scans cancellation-created descendants under one deadline. Forced finalizers run in their original task context so descendants retain ownership. If tasks survive the final close/reap attempt, the command stops rather than starting another test. Unrelated embedding tasks are left alone. New
tasks from an unrelated embedding application have no test owner and are left
alone. Asyncio cancellation waits are bounded; a resistant coroutine is force-closed
and the owning test or fixture fails. Trio instead fail-stops if owned work
survives the budget; native shutdown still needs an external deadline. Errors raised while force-closing abandoned tasks are retained as `task_cleanup` background diagnostics for tests, or individual fixture teardown failures. Cleanup continues to other tasks and later tests.
`task_diagnostics.py` supplies up to eight best-effort asyncio leak notes with
names and coroutine origins (not scheduling sites), falling back to suspension.
Standalone asyncio enables origin depth one only if off; preserve embedding
policy, Trio creation info, and existing error/status attribution.

### Python-native typing contracts

`type_contracts.py` owns bare `@test_typing` and `assert_type_error(rule)`.
Bodies are statically analyzed, never executed; function parameters are symbolic
inputs. Both top-level and implementation-module stubs expose the decorator as
`typing.no_type_check` for ordinary checks, including direct submodule imports. Static runs replace only that declaration through a temporary
partial stub and analyze original source with the optional pinned ty binary.
Preserve original imports/locations, exact per-block diagnostic cardinality,
innermost ownership, selected-function isolation, and shared positive controls.
Resolve direct Snektest imports with Python symbol tables, including local
imports and closures, rather than mutable runtime globals. Accept repeated
imports only when they bind the same identity. Marker values copied,
re-exported, or dynamically looked up are unsupported. Ownership uses body-only
line/Unicode-column spans; with-header diagnostics cannot certify rejection.
Select declarations by code name/first line, not mutable function names. Source
fingerprints are captured at registration and checked before/after ty; detected
edits are errors, not atomic protection against concurrent filesystem writers.
Broken imports cannot certify a rejection. Keep checker imports/invocation out of
collection and runtime-only runs. Each checker subprocess has bounded output and
must be killed/reaped on cancellation; this does not bound local collection.
A private session fixture retains at most one validated file report per execution
process/run. Key reuse by source fingerprint and explicit config content; later
runs/replacement workers start fresh. `--typing-config FILE` and programmatic
`typing_config=Path(...)` accept native ty config, not persistent Snektest config.
Default to the current interpreter unless native `environment.python` explicitly
selects another; preserve native extra-paths. Stage only the framework package,
never its hosting site-packages directory, so selected environments cannot inherit
unrelated host libraries or shadow target versions. Non-standard sys.path additions
need explicit native extra-paths. The deprecated/type-assertion-failure/
import-not-found error invariants remain enforced. Reject native ty baselines:
they can filter even protected errors out of the report. Inspect every per-file rule
override: native overrides outrank CLI severities, so reject relaxations of the
protected rules (including all=ignore/warn without explicit restoration) as run
errors. Keep native syntax/type diagnostics and fail closed on uninspectable
configuration. Preserve run-local context through worker
replacement. Require a single bare decorator; other contexts do not declare
expected errors. The temporary stub uses an internal deprecated reference probe
to reject known copied/re-exported marker escapes without executing Python.
Drain cancelled report streams before returning, not just the process exit:
paused transports can retain pipe descriptors. For checker changes, read
`docs/type-contracts.md` and exercise the public marker/decorator, real runner,
and independently installed artifact seams.

### Explicit log capture

`log_capture.py` owns `capture_logs` / `LogCapture`: opt-in stdlib capture with
original-record and safely rendered-message tuple snapshots. The handler lock
serializes emission, snapshots, and retirement; the process-local registry lock
protects overlapping captures and restores levels in parent-before-child order.
Keep these locks inside synchronous entry/exit operations, never across awaits.
Application handlers remain attached; only capture-owned handlers are removed.
Skip unchanged level writes. Retire registry ownership before fallible restoration
and refresh other scopes even if an application logger setter raises.
When changing capture thresholds, scope retirement, nesting, rendering, or logger
restoration, read `docs/log-capture.md` and exercise the public logger, real
runner/worker, and installed-package seams. Preserve explicit retention (no
implicit result attachments or redaction claims).

### Thread Observability

Execution temporarily installs and chains `threading.excepthook` and
`sys.unraisablehook` around each canonically sequential test, including function
teardown and task cleanup. An unhandled thread or unraisable exception turns a
pass into an error. New non-daemon threads alive afterward turn a pass into a
failure; daemon and current event-loop default-executor threads are exempt. Registered idle
AnyIO workers on that loop are also exempt by identity, never by thread name.
New busy AnyIO workers and raw lookalikes retain the ordinary leak diagnostic.
Additional background failures on an existing failure/error remain process-safe
`BackgroundFailure` diagnostics in console and JSON. Broken exception message formatters cannot hide thread or unraisable failures; diagnostics use a safe fallback and still chain the previous hooks. Unraisable diagnostics identify the test active at hook time, not necessarily
the test that created the object. Hooks are process-global,
so concurrent direct `execute_test` calls are unsupported. The standard runner
never overlaps tests within one process.

The supported blocking pattern is `await asyncio.to_thread(...)`. Context is
copied there, but fixtures should still be loaded before offload; raw
`threading.Thread` does not inherit the fixture-registry context. Threads cannot
be cancelled. A timed-out `to_thread` await leaves its function running and it
may delay event-loop shutdown. Raw leaked threads, sync or CPU-bound hangs,
imports, and sync teardown still need an outer process/CI timeout. There is no
threaded test executor.

### AnyIO and backend policy

When changing AnyIO thread recognition, fixture integration, or async runtime
selection, read `docs/async-backends.md`. `--backend asyncio|trio`, project
`backend`, and programmatic `backend=` are explicit and command-wide; asyncio
remains default. Require a matching embedding host and optional Trio dependency;
reject unavailable/unknown engines before imports without fallback. Propagate
choice through host/original/replacement workers and publication. `runtime.py`
and `runtime_tasks.py` own native engine/task seams. Trio cleanup is cooperative:
owned work surviving its budget raises infrastructure failure before another
case, never cross-task coroutine closure. Shielding may postpone body deadlines;
native shutdown can still need an outer process timeout. Preserve asyncio's
existing cleanup behavior and unrelated embedding tasks. Async fixture tasks may keep scopes
across yield; fixture-local context/cancellation is not the test's context.
Warnings are buffered by their fixture task and relayed at setup/teardown;
later fixture-background warnings belong to its teardown. Run-host setup
warnings travel with existing setup output. Respect capture opt-outs and avoid
lifetime warning catchers when context-aware warnings are explicitly disabled.
`thread_observation.py` isolates the private AnyIO RunVar identity lookup, reads
only an already-loaded backend, and fails closed on unknown registry shapes.
Preserve raw-thread/busy-new-worker leak checks; do not prewarm, daemonize, rename,
or shut down a caller-owned pool. Existing-thread work is not fully tracked.
The AnyIO and Trio extras share version constraints with the `dev` group in
`pyproject.toml`. Trio's native daemon thread cache
follows the existing daemon exemption; abandoned offloads may outlive the runtime.
Exercise real local/worker/embedding, Hypothesis/schema/typing/memory/progress,
and independently installed core-only/extra seams when changing these adapters.

### Timeouts

CLI runs apply a 60-second timeout to every async test by default.
`--timeout SECONDS` accepts a finite positive value, while `--no-timeout`
disables the test-body limit. The CLI passes that run-wide ceiling to
`execute_test`, which wraps the awaited body in the selected native deadline. It is
async-only and best-effort: the timeout only fires while the test is suspended
on an `await`, so a hung `await` becomes an error (`TestTimeoutError`, reported
as ERROR) and the run continues. Synchronous or CPU-bound work cannot be
interrupted. A `TimeoutError` the test raised itself is distinguished from a
fired timeout via `Timeout.expired()` and passes through unchanged. There is no
per-test timeout. Check deadline expiry on otherwise normal completion of
both the body and async fixture teardown: swallowed cancellation must not
turn a fired runner deadline into success. Don't infer expiry from elapsed time
or replace an application exception. Direct programmatic runner calls leave test bodies unbounded
unless they pass `timeout`.

Local collection and imports have no Snektest timeout. In explicit worker mode,
the configured timeout bounds each child bootstrap, but it is not a per-import
guarantee. Persistent workers also cannot enforce hard sync-body deadlines.
Hard sync and import limits require process-per-case isolation plus separately
isolated collection. Snektest deliberately leaves those hard limits to an outer
process or CI timeout; its release jobs use 15 minutes.

Cleanup remains bounded when the body timeout is disabled. Each async fixture
teardown and task-cancellation attempt gets the configured timeout, or 60 seconds
when `timeout=None`. Cleanup failures identify the fixture and do not stop later
teardown attempts. Function teardown runs before task-leak classification.
`SystemExit`, `KeyboardInterrupt`, and parent task cancellation propagate only
after cleanup; explicit test-raised `CancelledError` remains a failed test.
For asyncio, deliver any pending request before treating a nonzero entry count
as stale. Preserve the caller's task and count. Exercise between-case cancellation
with and without a stale count (`tests/meta/test_cancellation_carryover.py`).
Cancellation arriving during cleanup, including repeated requests, waits for
the bounded cleanup phase to finish. Later fixture scopes still receive teardown attempts.
Synchronous teardown cannot be interrupted on the local event-loop thread and
requires an outer process or CI timeout.

Interactions:

- **`@test_hypothesis`.** An async property test runs every example inside a
  single native thread offload (`decorators.py`), so the
  timeout wraps the whole property run, not each example. Copy sender ContextVars
  per handoff, not a frozen loop-entry context. `hypothesis_context.py` binds the
  worker's existing build context, settings and reporter around each coroutine
  send/throw/close, restoring them before suspension. Preserve native yield tokens,
  task identity and finalizer errors. Never re-enter BuildContext (it owns cleanup),
  hold thread-local bindings across awaits, or install them in unrelated tasks.
  Retain the worker build context through the bounded example-cleanup attempt;
  always acknowledge its retirement, preserving infrastructure errors over drain
  timeouts. Controls apply to the example task/directly awaited helpers, not separate tasks,
  threads or async fixtures. Exercise real shrinking/notes, cancellation, embedding
  isolation and installed archives when changing this private Hypothesis seam.
  Preserve named property arguments and Hypothesis shrink notes in console and
  JSON diagnostics. If the timeout fires while an
  example is suspended, task cancellation completes the cross-thread handoff and
  lets the Hypothesis worker stop. Cancellation stops new property examples and completes their cross-thread handoffs before bounded cleanup. Asyncio resistant examples are force-closed under the cleanup budget, and finalizer errors remain task_cleanup diagnostics; Trio fail-stops instead. Blocking thread work still needs an outer timeout. Synchronous or CPU-bound work in that thread
  remains uninterruptible. Sync property tests are not coroutines, so the timeout
  never applies. Prefer Hypothesis's own `deadline`/`max_examples` for per-example
  bounds; use `--no-timeout` if the complete property run must remain unbounded.
- **Timeout tracebacks.** `_await_test_body` attaches the directly awaited
  body's native cancellation traceback to `TestTimeoutError` only after deadline
  translation. Use ordinary snapshot/retention policy; no frames are inferred
  from groups or other tasks. Local `--pdb` prefers the deepest available frame
  in the test file and may otherwise land in framework code.

### Test and case declarations

Use `@test` or `@test(...)` for a function callable with no arguments.
Use `@cases` with the same optional mark, mutex and xfail configuration for
a table. Register rows immediately below the declaration using
`test_name.case("stable-id", value, accepted=True)`. Name flags and outcomes.
The positional-only ID precedes the original Python parameters; preserve
positional-only, keyword-only, default and variadic arguments. Bind at
registration. `_call_shape.py` follows signature wrappers and inspects Python
function call shapes for tests, cases, properties and cached fixtures without
evaluating deferred annotations; `inspect.signature` with `Format.STRING` alone
can still execute them. Register immutable data, not resources; allocate mutable
state per call. Use loops or
`itertools.product` for grids.

`declarations.py` owns registration. Require 1–10,000 rows per declaration,
even with `--allow-empty`. IDs are explicit, unique and exclude `, `, `[` and
`]`. Reject foreign and late additions. Preserve order and repeated filter
occurrences. When changing binding, selection or diagnostics, exercise
`tests/meta/test_case_registration.py` and the installed typing tests. Print
`--example parametrize`, save as `test_parametrize.py`, use `--collect-only`
for selectors, then run a shell-quoted selector locally and with workers.

### Property declarations

For controlled action sequences, read `uv run --locked snektest --agent-docs stateful`
and print `--example stateful`. See [the cookbook](docs/controlled-stateful-testing.md)
for pending jobs vs overlapping operations. Exercise `test_publication_order`
for fixed permutations; use `st.data()` for changing choices in the example task,
not child tasks. Keep legal choices stable and distinguish readiness, release and
observable completion. Function fixtures tear down after the property, not between
examples; put per-attempt state and cleanup inside the body. The bundled asyncio
example needs no extra or custom scheduler. When changing it, exercise the printed
property and pinned selector and remove the version guard in a disposable copy:
both should fail by stale-version assertion, not timeout.

`@test_hypothesis` collects one sync or async test, including all generated and
explicit examples. Use native `@example` for regressions in the same property,
and `@cases` for individually selectable rows. Accept one or more actual
Hypothesis `SearchStrategy` objects, all positional or all named. Reserve
`mark` and `mutex` as options. Bind against the original signature at decoration
without evaluating annotations: positional strategies fill from the left (and
can feed `*args`); named strategies include keyword-only and names Python admits
through `**kwargs`; preserve omitted defaults. Invalid calls fail collection,
including `--collect-only`.

Preserve native `@example`, `@seed`, and `@settings` in either placement relative
to the Snektest decorator. Keep native ordering and phase behavior: explicit
examples run top to bottom before generation if enabled, and explicit-only runs
need no generated examples. Exercise both decorator orders, explicit-only phases,
real sync/async properties, and invalid-binding collection when changing this seam.
Review existing `@example` and `@seed` on upgrade; they previously had no effect.
Forward successful async example results unchanged, including falsy values,
so Hypothesis owns the return-value health check as it does for sync examples.

### GraphQL contract testing

`test_graphql` (`schema.py`) uses optional `snektest[schema]` dependencies to
load local SDL or introspection JSON and collect one positive generated case per
selected root field. Introspection accepts raw `__schema` objects and `data`
wrappers; non-empty response errors reject the export even with usable data.
Files are UTF-8 with optional BOM. JSON is content-detected, while `.json` files
must parse as JSON. Collection never fetches introspection from the endpoint.
Queries are the default; `allow_mutations=True` permits mutations before filtering.
`operations=GraphQLFilter(...)` uses exact `GraphQLOperationSelector(kind=...,
field=...)` matches. Criteria are AND, include/exclude tuples are OR, and excludes
win. Filters never enable mutations on their own. Kinds work with custom root
type names; field names are case-sensitive. Empty selections fail collection.
Subscriptions are excluded. The body is metadata-only; `url` is
the complete endpoint and may be a literal or zero-argument sync/async provider.
Each case runs Hypothesis in a worker thread, preserving the main event loop for
fixture-started services. Use the adapter's envelope check in place of the native server check, which
assumes well-formed error details. Reject HTTP 5xx, malformed JSON, non-object
responses and `errors` other than absent, null or an empty list, even with
HTTP 200 or partial data. Run alongside native custom checks so simultaneous
failures keep their details.
Failure groups become `AssertionFailure` with the root field, generated query,
and HTTP status for server errors;
transport/configuration errors remain errors. A pass does not guarantee a 2xx status, `data`
presence or field types matching SDL. Generated values and server messages may be sensitive.
`headers` accepts literal dictionaries or zero-argument sync/async providers.
Pass fixtures as functions, not calls. Resolve URL then headers on the test loop
once per selected case, not per draw. `auth` registers a native Schemathesis provider
class on the loaded schema; `checks` adds native checks without replacing defaults.
Native auth and check callbacks run in the Hypothesis worker thread. Custom assertion
failures become contract failures; other callback exceptions remain errors.
Subscriptions and stateful sequences are unsupported. Generated mutations can
repeat during shrinking; use disposable services. Use ordinary tests for
application-specific response assertions.

### OpenAPI Contract Testing

`test_schema` (`schema.py`) is an optional Schemathesis integration installed
with `snektest[schema]`. It loads a local OpenAPI JSON/YAML document during
collection and expands it into one ordinary parameterized Snektest case per
operation. Each operation runs a positive Schemathesis strategy through the
existing Hypothesis worker-thread path, using Schemathesis's synchronous HTTP
transport so the main event loop remains available to fixture-started services.

The integration always runs `not_a_server_error` and
`response_schema_conformance`; native Schemathesis checks passed through
`checks=` run in addition. Positive mode does not enforce documented status
codes. For both APIs, native checks must raise `AssertionError` to signal a
violation; returning `False` is not a failure. A native `AuthProvider` class passed through `auth=`
supports cached login and token-refresh flows. Schemathesis raises contract
failures as a `BaseExceptionGroup`, so the adapter translates them to
`AssertionFailure` without changing core result classification. Network and
configuration exceptions remain errors. As for GraphQL, resolve literal or provider
`base_url` then `headers` once before the worker starts, including for a whole
workflow. Validate values before HTTP work. The
decorated function is metadata-only and is not called. Preserve original line
breaks in assertions so reproduction commands remain copyable when redirected.

`test_schema_workflow` builds Schemathesis's Hypothesis state machine from
explicit OpenAPI links and inferred producer-consumer relationships. It reports
one Snektest result for the complete generated workflow so Hypothesis can shrink
the operation sequence as a unit. It shares the operation decorator's auth,
checks, fixtures, timeout, marker, and Hypothesis-settings behavior. Construction
rejects schemas with no usable transitions and translates Schemathesis's grouped
link-validation errors to `BadRequestError` with source/status/link/target
context. Schemathesis clears Hypothesis's state-machine notes, so the adapter
records the final minimized method/path/status sequence itself and appends it to
the `AssertionFailure`; credentials, query values, and bodies are intentionally
excluded so console and JSON diagnostics are safe to retain.

Both schema decorators accept a `SchemaFilter`, applied to the loaded schema
before operation collection or state-machine construction. Each
`SchemaOperationSelector` combines its exact path/method/tag/operation-ID fields
with AND semantics; include and exclude tuples are OR sets, excludes take
precedence, and deprecated operations may be excluded globally. Operation tests
collect through Schemathesis's filter-aware `get_all_operations()` result
iterator rather than its unfiltered mapping interface. Empty operation selections
and workflow selections that retain no complete producer-consumer link raise
`BadRequestError` during collection.

Reject unknown generation modes and non-`None` `expected_statuses` outside
negative generation before loading the optional engine or schema. Never infer
negative requests from a status restriction.
`test_schema(generation="negative")` passes Schemathesis's negative generation
mode into each selected operation strategy. It enables
`negative_data_rejection` and `status_code_conformance` in addition to the
always-on server-error and response-schema checks. `expected_statuses` defaults
to all 4xx statuses. Reject empty collections and non-4xx or non-integer
entries with `BadRequestError` before engine configuration; 2xx acceptance,
undocumented statuses, configured-status mismatches, and all 5xx responses are
failures. Negative case names are prefixed with `negative`. Hypothesis
`Unsatisfiable` from an operation with no negatable request constraints is
translated to `SchemaGenerationError` with filtering guidance. Stateful
workflows remain positive-only.

### Large-suite memory

The serial runner retains one compact result per case but does not duplicate the
collected plan into a queue. Console-only reporting releases captured output from
clean passes whether or not a progress line is printed; JSON, JUnit, and
programmatic runs retain it for completed-run adapters. Failure output remains available. Normal
runs clear locals from ended traceback frames after creating bounded immutable
diagnostics. `--pdb` alone keeps live tracebacks and stops on the first failure.
Process dispatch permits at most twice the worker count in active or
completed-but-unreported cases, or one case in fail-fast mode. Measured budgets
and the reproducible benchmark command live in
`docs/large-suite-memory.md`. Lazy first-use initialization has a separate cold-run
budget; the warmed noisy-output run retains its original allocation limit.

### Lifecycle progress

`progress.py` owns opt-in `--progress-output PATH` JSONL observation, native
cross-process append locking, bounded metadata/snapshots/output, and heartbeat
threads independent of result reporters and descriptor capture. Fresh paths only;
`--progress-interval` is finite and at least 0.05 seconds (default 5). When changing
phase instrumentation, record identity, truncation, writer retirement, child spawn,
or terminal semantics, read `docs/progress.md` and exercise real gated subprocesses
in `tests/meta/test_progress.py` plus independently installed artifact entry points.
Keep selector/ordinal/attempt and worker-incarnation identities distinct. No locks
span awaits; teardown events use the cleanup caller's context, not an async
fixture driver's stale setup context. Retired writers ignore late collection-thread
events. Missing terminal events and unmatched child spans remain meaningful;
terminal observation does not certify fixture cleanup or physical process exit.
Preserve stdout JSON version 1 and the existing completion reporter interface.
Heartbeat threads cannot enforce hard deadlines or prove deadlock, and must not
inspect frames, locals, captured output, or exception messages. No persistent
progress config or top-level observer types are introduced by this slice.

### Structured output

Warning message formatters that raise use a safe text fallback. Capture always restores standard streams and debugger hooks even if exit-time warning rendering fails.

`RunResult` is the normalized completion consumed by console, JSON, and JUnit
adapters and returned by `run_tests_programmatic`. It owns status and teardown
counts, total duration, collection diagnostics, test results, and session/run
teardown diagnostics. Function teardown counts use individual failures, not
affected tests.

Keep CLI reporter selection and error documents in `_cli_reporting.py`. JUnit
needs passing captures even when a baseline defers the console summary.
For `SystemExit` reaching the CLI, preserve integer codes (including 0), map
other payloads to 2, mark progress interrupted, and leave history untouched.
For stored notes use `_exception_notes.py` without invoking user properties;
limit display at the caller. For author guidance on preserving failures and
adding safe context, see `--agent-docs reports`.

`--json-output` writes one schema-version-1 document to stdout for runs and CLI
errors. It retains framework version, exit code, every status, output, warnings,
markers, measurements, and bounded exception tracebacks. A command-level file
descriptor guard quarantines uncaptured stdout/stderr, child output, and direct
descriptor writes as `uncaptured_output`; malformed UTF-8 uses replacement
characters. Only standalone JSON commands retire stdout before interpreter
shutdown; direct `cli.main()` calls must preserve the host descriptor.
Use filesystem bytes for path hashes even with surrogateescaped argv.
`--junit-output PATH` maps the same `RunResult` to JUnit XML and emits
one synthetic error case per fixture teardown failure. Number duplicate synthetic names per classname after XML sanitization.
Escape CR in text so XML parsers preserve it. Replace XML 1.0-forbidden characters,
including NUL and lone surrogates, with U+FFFD in text and attributes. JSON and programmatic results retain the original strings.

`--collect-only` lists canonical selectors without executing bodies and emits a
versioned `collection` document with `--json-output`. `_collection_listing.py`
adds best-effort `Test:`/`Case:` locations, labels, and bounded static hints from
`_fixture_references.py` only for `--collect-only -v` console output. Keep fixture
references advisory: do not realize lazy bindings, invoke user code, or feed
hints into selection. Preserve exact selectors, plain output, and JSON success.
`-x` / `--fail-fast` stops
on actionable outcomes without opening PDB. `--durations N` orders completed
results by duration and prints exact rerun selectors. `RunResult.selected_tests`
and `stopped_early` distinguish the selected plan from cases that ran.

`configuration.py` treats invalid UTF-8 as a configuration error. It finds
the nearest `pyproject.toml` and validates
`[tool.snektest]`. It accepts `test_paths`, `backend`, `timeout`, `mark`, `capture_output`,
`json_output`, and `junit_output`; unknown keys fail. Keep parsing separate from
applying project defaults. Use the final actual output flag even for CLI errors;
valid configured JSON also applies if progress setup fails before the normal
config read. Keep informational actions independent of config. Relative paths use the
project directory. CLI filters and flags, including inverse output and marker
flags, override configured values. Open CLI-only progress from parsed arguments,
then resolve project defaults; opening progress must not depend on defaults.
`--output-schema-versions` lists supported JSON schema versions.

`collection_errors.py` owns bounded, user-first collection console reports.
`_selector_hints.py` adds bounded same-file miss notes without changing selection.
When changing selector hints, frame selection, syntax/cause/group rendering,
work/output limits, or host transport, read `docs/collection-errors.md` and
exercise real local/worker console and JSON subprocesses in
`tests/meta/test_collection_diagnostics.py`. Preserve selected-file context,
original error types, explicit truncation, and the exit-2/no-body contract.
Host bootstrap must recognize user `CollectionError` subclasses and guard
message formatting. Fold syntax and structured diff markers with their source
in `_terminal_rows.py`; check wide, combining and tabbed text in narrow color
and plain consoles.

Use `_type_names.py` for exception diagnostics, including formatter failures,
to read native names without invoking metaclass hooks.

`diagnostics.py` attaches a bounded escaped stderr tail to standard subprocess
exit/timeout exception notes. Inspect exact builtin stream types only and leave
captured stdout untouched; there is no redaction guarantee. Preserve diagnostic
notes in console, JSON, and JUnit error/failure details. Snapshot visible group
members before suppressed context so hidden aliases cannot consume their detail.
JUnit adds bounded nested exception summaries to the existing case, respecting
cause/context suppression without changing case counts or attributes.

Console runs default to compact output; `-v` / `--verbose` adds routine passing
progress lines during execution. Keep nonpasses and passes with diagnostics
or measurements visible. Show a lone routine pass at finish from `RunResult`
without retaining its output. Print details under the test's ordered progress
line, including function teardown failures even if the body passed. Keep
structured body and teardown counts independent. Keep global teardown diagnostics,
warnings, retained paths, durations, and final counts at the end. Index actionable
problems in `SUMMARY` only for multiple problems (count individual teardown failures)
or an exception group. Preserve group leaf-type hints and number nested members
(`2.1`) in details. Show outcome reasons once. A `Case:` line is a navigation hint.

Render one single-line `Rerun:` per actionable result (failure, error, XPASS,
or function teardown failure), never for global failures. Give advice instead
of a command for nonprintable arguments: console tab expansion can change the
target even inside quotes. Preserve exact selectors in structured results.
Quote for POSIX shells or Windows PowerShell; preserve `./` on dash-prefixed
selectors in listings, results and reruns.
Copy the command from real consumer output to verify the final exact selector
and effective options. Preserve launcher family and relevant settings, including
inverse overrides to project defaults, without replaying raw argv. Assume the
same cwd, environment, and unchanged project. Reruns omit suite state, arbitrary
Python options, and writes to reports, progress sidecars, or baselines.
For reordered console runs, emit `Replay order:` once on the first actionable
case or a global teardown failure. Replay the whole selection in the same
order with `--no-cache`, without report/progress/baseline writes; use advice
instead of an unsafe or overlong command. Keep `Rerun:` a singleton.

### Public Interface and Errors

The runtime and `snektest/__init__.pyi` expose the same deliberate top-level
interface. `Scope` is the canonical runtime/static fixture-scope representation;
accepted string literals normalize to it. `SnektestError` is the conventional
`Exception`-based root for exported assertion, request, collection, fixture,
schema-generation, and timeout errors. `AssertionFailure` also subclasses
`AssertionError`. `UnreachableError` remains internal `BaseException` control
flow so ordinary test-error handlers do not misclassify framework invariants.
`@cases` preserves the full signature with `ParamSpec`. `@test_hypothesis`
checks strategy output types against one to six positional parameters. For seven
or more positional strategies or any named strategies, it requires nominal
`SearchStrategy` values but cannot correlate them with parameters. Both forms
preserve the sync or async zero-argument callable type. Distribution tests
validate the built wheel rather than only the checkout.

### Assertions

Prefer Python `assert` in user-facing test modules. For this project's own
tests use the helpers above and exercise native statements via real consumer
modules. `assertion_rewrite.py` owns the scoped test source loader and AST
transform. See `docs/native-assertions.md` before changing source loading,
operator evaluation or assertion classification. Preserve single evaluation,
short-circuiting, original locations, lazy messages and bounded previews. Reject
native coroutines only in supported direct truth checks; the linked doc specifies
AST shapes and `and` bounds. Keep
first-false immediate `and` clause detail within eight combined checks (one per
comparison link); larger predicates and top-level `or`/`not` stay expression-only.
Do not catch general AssertionError as a test failure or rewrite application
imports. Reject optimized collection before test imports. Exercise package
siblings, embedding, local/worker CLI and installed artifacts.

Assertion helper argument order is
intentional: pass the observed/computed value first and the expected/reference
value second, following parameter names like `actual`, `expected`, `member`, and
`container`. Raises `AssertionFailure` with actual/expected values for better
error messages.

For equality diagnostics (key/index paths, text/byte diffs, set membership,
preview safety or work limits), read `docs/equality-diagnostics.md` and exercise
the helper and native assertion through local/worker CLI and JSON.
`equality.py` shares failure-only details across native `==` and helper `!=`
without changing either comparison or invoking user hooks for diagnostics.
Keep proven sibling mapping differences even when another value is opaque;
report a first sequence difference only after a known prefix. Keep clipped
keys consistent across paths and key lists; distinguish omitted bundle tails.
Compare line bodies individually so moved boundaries remain visible. Treat completed
messages as plain text in snapshots and reporters. Preserve nonempty helper
messages and JSON schema version 1.

The narrowing helpers return the narrowed value so a single call both asserts and
narrows under the strict ty config: `assert_is_not_none(x)` returns `x`
typed as non-`None`, and `assert_isinstance(obj, SomeType)` returns `obj` typed as
`SomeType`. Bind the result (`opts = assert_isinstance(result, CliOptions)`) to
narrow for later attribute access; for a pure assertion discard it
(`_ = assert_isinstance(x, int)`) to make that intent explicit.

`assert_raises(*expected_exceptions, msg=None, match=None)` accepts string regexes
and compiled `re.Pattern[str]` values. `match` searches `str(exception)` only after
type validation, preserves compiled flags, and accepts an empty pattern for any
renderable message. `msg` overrides assertion failure text, not matching behavior.
Capture `.exception` for the original typed object and use `assert_eq` on its text
for exact equality. Match does not inspect notes or causes: bind
`cause = assert_isinstance(caught.exception.__cause__, ExpectedError)` and assert
on that original cause explicitly. A different `msg=` does not prevent a passing
match or replace assertions on the raised text. Print `--example basic` for exact
text, regex, and cause examples. Mismatches or broken message formatters raise
`AssertionFailure` with the original exception as cause; fallback text is never
matched. Invalid regexes and bytes patterns raise `BadRequestError` at context
construction, before the body. The top-level stub re-exports the implementation's
generic signature; installed-wheel tests verify capture types and reject bytes
and non-pattern arguments.

For group matching, capture, or typing changes, see README’s [Exception Group
Assertions](README.md#exception-group-assertions) and print `--example async`.
Preserve complete nominal matching of immediate children, explicit subgroup
slots, and original causes without rendering exception instances. Exercise
overlapping types, repeated slots, control-flow propagation, and stock ty
destructuring through both public import paths.

### Memory Assertions

`assert_memory` (`assertions.py`) is a context-manager assertion, in the
`assert_raises` family, for peak-allocation budgets and leak detection. Budgets
are bytes-as-`int`; overloads make a budgetless call a type error. It measures
through a pluggable `MemoryBackend` (`memory.py`) — a thread-inclusive seam that
does not assume a synchronous `int` return, so a future memray backend slots in
behind the same protocol. Only `TracemallocBackend` exists today; it baselines
out tracemalloc's own allocations and never stops tracing it did not start.
A process-global non-blocking owner guard rejects overlap across sibling tasks or
threads; the contextvar separately provides same-context nesting diagnostics.
Retire the shared owner at exit so copied contexts can measure again.
An event-loop probe rejects an async region that suspends, because unrelated
sibling allocations could contaminate the global trace. Borrowed tracing
preserves the caller's depth, live traces, peak history, and
ownership. Because stdlib cannot restore a historical peak after reset, borrowed
measurements do not reset it and conservatively include prior peak history.

- Whole-block mode (`rounds=1`, `m.rounds` untouched) takes one peak sample over
  the block; there is no warmup in this mode.
- Rounds mode loops work over `m.rounds` (a stateful iterator of
  `warmup + rounds` iterations). `peak_bytes` is the max single-round peak;
  `growth_slope` is a Theil–Sen fit of retained bytes per round (bytes/round).
  `rounds` must be 1 through 1000 and `warmup >= 0`; the upper bound caps the
  fit's quadratic pairwise-slope allocation. A `slope_below` budget requires
  `rounds >= 10` (`BadRequestError` otherwise).
- Guarded misuse (all `BadRequestError`): nesting or process-wide overlap,
  invalid round/warmup counts, a `slope_below` budget under ten rounds, and a
  rounds iterator left unconsumed or partially consumed.
- Passing measurements flow through a run-scoped contextvar sink
  (`memory.py`) into `PassedResult.measurements`, are rendered on the green
  result line by the presenter, and appear under `memory_measurements` in
  `--json-output`.

Measurement lifetime: Measurement contexts are single-use, including after failed entry or exit. Create a fresh `assert_memory` or `assert_benchmark` context for each region. Access and advance `.rounds` only while that context is active; saved iterators cannot resume after exit.

### Performance Benchmarks

`assert_benchmark(median_below=..., p95_below=..., rounds=100, warmup=10)` is a
context-manager assertion for sync or async timing budgets in seconds. At least
one of the median or p95 budgets is required. Setup goes before the context;
timed work loops over `timing.rounds`, a stateful iterator of warmup plus
measured iterations. It reports min, median, nearest-rank p95, mean, and
population standard deviation, and uses strict `<` for each configured budget.
GC is suspended only during measured rounds by default. Optional `name=` values
identify multiple timed regions in console and JSON output. Benchmark contexts
cannot overlap because concurrent regions distort timings and process-wide GC
state.

`median_regression_below=` opts a named region into a stored median comparison;
the value is a fractional increase, and `regression_noise_floor=` supplies an
absolute allowance in seconds. The effective allowance is the larger of the
baseline-relative allowance and the noise floor, and the observed median must
remain strictly below baseline plus that allowance. Existing absolute budgets
still apply first. Console comparisons show the computed `limit_seconds` as
`baseline limit=<…>` instead of asking the reader to resolve the two allowances.
Complete benchmark measurements are retained on pass, failure,
and error results so baseline diagnostics remain available in console and JSON.

`--update-benchmark-baseline PATH` atomically updates opted-in regions after a
fully successful run. Filtered runs replace only matching entries and preserve
unselected entries; marked or keyword-filtered runs replace only observed tests. Baseline identity is
the project-relative path, test function, parameter case, and required unique
region name. Rounds, warmup, and GC policy are part of the stored measurement
protocol. `--benchmark-baseline PATH` compares at context exit, before result
reporting, so regressions are normal test failures with useful source tracebacks.
Comparison ignores stale entries outside the observed run; a matching update
prunes them. A rename is a missing current identity until an update covers both
the old and new scope.
Preflight existing update snapshots before imports. Never merge from that
unlocked read: validate again under the lock. Region identities are dynamic;
reject duplicates at merge, not repeated selectors without repeated measurements.
Updates hold a sidecar lock across the read/merge/write cycle and use atomic
replacement. A concurrent writer fails; a killed writer can leave a stale lock
that must be removed explicitly.

Snapshots store an exact machine fingerprint: Python implementation/version,
operating system, architecture, CPU model, and logical CPU count. Load and update
reject mismatches. No normalization is attempted. Shared hosted CI should create
a base-branch snapshot and compare the candidate on the same job machine;
committed snapshots require a pinned runner. Stored p95 gates, historical trend
analysis, statistical significance, and cross-machine normalization are deferred.

The normal `--timeout` bounds the complete async test, not an individual round;
it cannot interrupt synchronous or CPU-bound work. Passing measurements flow
through `benchmark.py` into each outcome's `benchmarks`, the console result line,
and `benchmark_measurements` in JSON output. Completed measurements also remain
attached to failed and error outcomes.

### Type Checking Configuration

The project uses ty with every available rule set to `error`, plus strict equality
semantics and strict generic narrowing. No rules are disabled. When adding code,
expect to fully annotate it and run `uv run ty check`. The strict rules include
`unused-coroutine` for bare async helper and fixture calls; warnings alone are
not a reliable runtime failure signal.

## Migration contract

The 0.16 to 0.17 notes must cover the Python 3.15 minimum (dropping Python 3.14),
the canonical `SnektestError` hierarchy and `Scope`, SKIP/XFAIL/XPASS semantics, normalized `RunResult`, JSON schema version
1, JUnit output, per-fixture teardown counts, native assertions, typed case
registration and direct fixture ownership. Keep the README and embedded
agent guide synchronized when this contract changes.

## Documentation Surfaces

User-facing guidance lives in four places that must stay in sync. When changing
public behavior or recommendations, update all of them in the same change:

1. `README.md` — user docs
2. `snektest/agent_docs.py` — quick start and topics; `--agent-docs all` prints
   `AGENT_DOCS` (the complete guide). `--llms` is the same command.
3. `snektest/examples/*.py` — bundled examples printed by `--example <name>`
4. This file (`AGENTS.md`) — contributor/architecture docs

Keep schema example prerequisites in the examples index: both templates need
a local schema before collection and a disposable service for execution.

The official bundled Library Skill at
`snektest/.agents/skills/snektest/SKILL.md` routes agents to the installed
guide and runnable examples. Keep its pointers aligned; keep detailed API
guidance in the relevant topic. Installation is downstream opt-in.

Rules of thumb:
- The canonical import style in all examples is top-level: `from snektest import assert_eq, test`.
- Never hand-write sample test output in `README.md`; run the example with `uv run snektest` and paste the actual output.
- Code blocks in docs must type-check under this repo's strict ty config and run as written.
- These rules are enforced by `tests/meta/test_doc_blocks.py`, which extracts every ```python block from `README.md` and `AGENT_DOCS`, type-checks them with ty, runs them with snektest, and diffs each adjacent ```text block against captured output. Annotate exceptions with an HTML comment directive before the fence, e.g. `<!-- snektest-doc: expect-fail -->` or `<!-- snektest-doc: expect-type-error, skip-run -->`. `expect-type-error` optionally pins a specific diagnostic — `expect-type-error=invalid-argument-type` (that rule anywhere) or `expect-type-error=invalid-argument-type@10` (that rule at block line 10) — so a signature regression to a different rule or line still fails the test (see `testutils/docblocks.py`).

### Import policy

Eligible runtime imports, including bundled examples, use explicit `lazy` syntax.
Future imports, stubs, and syntax-restricted contexts remain eager. Definitions
may resolve imported names immediately; Ruff TID255 is intentionally disabled
because explicit syntax is the convention, not a promise of universal deferral.
Keep Pydantic and `pdb` off ordinary CLI collection and execution paths.
Resolve debugger defaults at use, not in signatures. Baseline and static
typing report validation may load Pydantic when used.

`import_policy.py` owns synchronous, serialized initialization scopes. Collection
realizes top-level imports in the synthetic test namespace; property/schema engine
internals register eagerly within collection and schema-factory initialization.
The scope delegates unrelated imports to the existing filter and restores it on
all exits without changing the interpreter mode. Never span an await or a
fixture/test lifetime with this scope. It does not fix unrelated dependency
imports for embedding applications. See `docs/lazy-imports.md` for policy and
normal/forced-lazy validation.

### Code Style Notes

- Ruff with extensive rules enabled (see pyproject.toml:22-64)
- Tests allow magic numbers and private access (see per-file-ignores)
- Line length 88, but E501 ignored (long strings for messages okay)
- Mixed case names allowed in `annotations.py` for validators like `validate_SomeType`
