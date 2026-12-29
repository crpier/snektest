# Changelog

Notable user-facing changes are recorded here.

## Unreleased

- Add a project-level `llms.txt` index linking to raw guides and runnable examples.
- Split the README into a quick start and searchable guides for writing,
  running and integrating tests. Add an optional dependency table. Retire the
  `--agent-docs migration` topic in favor of the current feature guides.

## 0.17.2

- Keep cleaning up fixtures after teardown raises cancellation or tries to
  skip or xfail. Reap dependent tasks before their pending dependencies and
  avoid spurious leak diagnostics during cooperative async setup cancellation.
- Reject native ty baselines in typing contracts: they can hide failed
  `assert_type` checks and broken imports. Unreadable configs now identify the
  file. Repeated direct imports of the same typing marker are supported.
- Preserve completed results and attempt host cleanup when a worker dies
  during fixture publication, between cases or at shutdown. Report child
  teardown interruptions explicitly. Worker request errors now stop dispatch
  and exit 2 after cleanup instead of looking like worker crashes.
- Cache local run-fixture decoding failures just as workers do. Allow a child
  task to measure memory once the parent measurement has finished.
- Apply markers and keywords to the combined selection after validating each
  positional filter. Preserve keyword roots and directory walks across import
  side effects. Keep dash-prefixed selectors copyable and allow failure history
  from POSIX working directories containing `::`.
- Collect test files beside same-named packages, handle surrogateescaped paths
  and reject function names that cannot form selectors. Isolate synthetic test
  imports across embedded runs and release them when local runs finish.
- Keep standalone JSON parseable when shutdown callbacks print to stdout.
  JUnit now preserves carriage returns and distinguishes repeated fixture
  teardown failures. Invalid UTF-8 project configuration is a usage error.
- Align wrapped diff and syntax markers with terminal cells, expand traceback
  tabs consistently and omit unavailable syntax locations. Show differences
  in clipped mapping keys, frozensets, blank lines and moved line breaks.
- Preserve collection and background errors even when custom exception
  formatting or class metadata access fails.
- Keep the root field and generated query in malformed GraphQL error reports.
  Reject invalid negative OpenAPI status restrictions during collection.
- Validate existing benchmark snapshots before importing tests for an update.
  Explain how to avoid duplicate identities without overwriting prior results.
- Show setup requirements for schema examples and JUnit reports. Clarify
  native custom check return values and delayed finalizer attribution.

## 0.17.1

- Fix an asyncio cancellation left over from an earlier case turning a later
  test's explicit `CancelledError` into a run interruption or worker exit.
  The later case now fails normally; new caller cancellation still propagates.
- Report an expired async body or fixture teardown deadline even if the
  coroutine catches cancellation and returns normally.
- Add a runnable integration cookbook with failure drills for loopback HTTP,
  SQLite transactions, file arrivals and overlapping background jobs.
- Defer loading Python's debugger until needed by a breakpoint or post-mortem
  session, reducing startup work during ordinary collection and execution.
- Start the README with one test and two commands that select it. Group
  `--help` by task, with common run and selection commands first. Document how
  to override each project default and run a directory named `examples`.
- Show guidance instead of a copyable `Rerun:` command if nonprintable
  arguments could break the line or change the selected test on paste.

## 0.17.0

- Preserve the original test or import error when exception notes are malformed.
  Reporting no longer calls user-defined note properties or iterators.
- Keep passing body and function teardown output in JUnit when comparing or
  updating benchmark baselines, including with process workers.
- Align console and JSON interruptions: `SystemExit` reaching the CLI keeps
  explicit integer codes, including 0. No argument, `None`, or another
  non-integer now means exit 2, rather than console exit 0 or 1.
- Reject unknown OpenAPI generation modes and `expected_statuses` outside
  negative generation at collection instead of silently ignoring an expectation.
- Honor the last JSON/console flag on CLI errors, including usage errors, and
  the valid project reporting default when progress output cannot be created.
- Skip expression-only subtrees when looking for native assertion statements.
- Teach async test authors to check already-established facts before waiting
  for later progress, with a runnable publication example in `--example async`.

- Add `--agent-docs stateful`, a runnable `--example stateful` and a
  [cookbook](docs/controlled-stateful-testing.md) for generating action orders,
  isolating Hypothesis attempts and pinning a delayed-delivery regression using
  the existing testing API.
- Document Snektest's testing philosophy: check observable behavior, effects,
  and recovery; keep expectations visible and give resources explicit lifetimes.
  The guide and basic example now demonstrate these checks. Bundle an opt-in
  Library Skill that leads agents to the installed guide and runnable examples.
- Default fresh agent benchmark assignments, including supported prototypes, to
  staged skills. Record guidance provenance, keep explicit controls, and
  preserve frozen replay conditions.
- Add typed `assert_raises_group` and `assert_group_members` for exact
  membership of an `ExceptionGroup`'s immediate children. Match types without
  depending on group order, count duplicates, and destructure original exceptions
  in expected type order. Nested groups are checked explicitly, without flattening.
- Make `--agent-docs` (also `--llms`) a short authoring guide with a topic index.
  Add a topic name to read just that section, or use `--agent-docs all` for the
  complete guide. `--examples` still lists runnable Python examples, printed by
  `--example NAME`.
- Make console runs compact by default: skip routine passing progress lines in
  multi-test runs and show failure details under each ordered result as it arrives.
  Use `-v` / `--verbose` during runs to add all ordinary passing lines.
- Add `--collect-only -v` console navigation with declaration and case
  registration locations, labels, and possible static fixture references.
  Selectors, plain listings, and successful JSON collection are unchanged.
- Add advisory notes for missing test names and case IDs in explicit files.
  When keyword and marker filters together leave nothing selected, name both
  in the error. Invalid selectors still fail without running test bodies.
- Add `--failed` to rerun only actionable test occurrences from the last completed
  CLI run, in order, and `--no-cache` to opt out of private per-user history.
  The snapshot stores selectors only and is replaced, not accumulated.
- Add local `--reverse` and `--shuffle SEED` to change the order of selected
  occurrences after filtering, including in `--collect-only`. Reordered console
  failures show `Replay order:` for the whole selection, separate from `Rerun:`.
- Reduce collection work by avoiding repeated module scans for consecutive
  named selectors in the same module, including `--failed`, and placing
  generated assertion nodes at their original source locations without
  revisiting parsed trees. No persistent cache is added; each collection
  still starts fresh.
- Avoid loading Pydantic during ordinary CLI collection and test execution.
- Add typed, native async `collect` and `run` for embedding. Inspect immutable
  collection rows and import diagnostics, pass exact selectors to a fresh local
  or worker run, and read per-test exception snapshots and actionable rerun
  selectors from the existing result models. Reruns are explicit; JSON schemas
  are unchanged. CLI and embedding discovery reject test file paths containing
  reserved `::` before importing them, even when empty selections are allowed.
- Support bare `@test` and keep `@test()` and configured forms. **Breaking:**
  replace `@test([Param(...)], ...)` with `@cases` and a typed
  `test_name.case("id", ...)` per invocation. Use Python loops for products.
  Update multi-axis selectors and benchmark baselines for the new IDs.
  Case failure reports include the registration location.
- Let `@test_hypothesis` take positional or named strategies, including
  keyword-only inputs, with one selector per property. Check strategy objects
  and signature binding at collection, even for `--collect-only`. Statically
  match up to six positional strategy types to parameters and preserve the
  zero-argument sync or async callable type. Native `@example`, `@seed`, and
  `@settings` work above or below the decorator; review existing `@example`
  and `@seed` uses, which were silently ignored and now take effect. Async
  examples now forward their return values to Hypothesis for the same native
  health check as sync examples.
- **Breaking:** call fixtures directly (`db(path)`, `await client()`). Remove
  public `load_fixture`, `Fixture` and `AsyncFixture`. For standalone setup
  use Python context managers. Audit old `with fixture()` sites: a borrowed
  value may itself be a context manager with different behavior.
  Pass zero-argument functions instead of handles to OpenAPI and GraphQL
  URL and header options. Literal values remain supported.
- Add `--example transactions`, a runnable SQLite cookbook for sharing a
  connection, cleaning up partial setup, and choosing a rollback boundary.
- Detect async session/run fixture dependency cycles across concurrent setup
  tasks. Fix direct and indirect async run descriptor retrieval in worker runs.
- Preserve the original type, message, and bounded diagnostic notes for fresh
  and cached run-fixture setup or serialization failures. Failing worker console
  runs surface captured failed host setup output once; JSON v1 is unchanged.
- Validate `@test`, `@cases`, and cached fixture function signatures without
  evaluating deferred annotations, including during fixture setup.
- Report exception groups containing only Snektest assertion failures as
  one failure, honoring XFAIL. Mixed groups remain errors.

- Support Python `assert` in collected test modules with bounded equality
  differences, failed comparison links, lazy context messages and XFAIL.
  Top-level `and` points to the first false immediate clause within eight total
  checks (one per comparison link), showing operand detail for comparisons.
  Application `AssertionError` and explicit raises remain errors. Existing
  assertion helpers keep their semantics. **Breaking:** collection rejects
  optimized Python (`-O`, `-OO`, nonzero `PYTHONOPTIMIZE`) rather than
  risk silently skipped assertions.
- Reject non-`None` terminal returns from ordinary tests and cases as `TypeError`
  (`ERROR`), after at most one native coroutine await and without iterating
  generators. Rewritten direct truth checks for native coroutines also raise
  `TypeError`, including eligible immediate `and` clauses. Async fixture calls
  expose `types.CoroutineType` so ty can flag bare unawaited calls.

- Update the `typing` extra and development checker to ty 1.4.0 and the development Ruff minimum to 0.17.7.

- Show available test and helper await frames in asyncio and Trio body timeout
  tracebacks. Local `--pdb` prefers a frame in the test file when present.

- Add best-effort function/session fixture setup notes listing the available
  dependency names and scopes, without values or changes to the original exception.
- Show up to two distinct member types and the first member's message detail in
  console group summaries, with nested member numbers in tracebacks.
- Print one copyable console `Rerun:` command per failure, error, XPASS, or
  function-fixture teardown failure, with `Case:` locations for parameterized
  results. Keep module invocation and relevant run options for the exact selector
  without writing reports or updating the benchmark baseline.
- Add up to eight asyncio leak notes with task names and available coroutine
  creation or suspension locations, without changing status or Trio diagnostics.
- Chain the asyncio loop's task factory to retain owned native pending tasks
  and unretrieved failures. At scope close, report still-unretrieved failures
  as test errors or background diagnostics, or as fixture teardown failures.
  Reports are bounded to eight exception snapshots per owner plus an omission count.

- Omit empty console traceback headers for diagnostics without captured frames, including static typing contract failures.

- Include bounded summaries of grouped and chained exceptions in JUnit failure and error details, and preserve visible group member diagnostics when they are also a suppressed exception context.

- Show the effective median limit on benchmark baseline result lines, separately from any absolute budget.

- Explain exact byte-string mismatches using the first differing byte offset, hex values, and bounded escaped context.
- Include a bounded, escaped tail of captured stderr in standard subprocess exit and timeout exception notes without copying the exception's captured stdout. JUnit failure and error details now preserve exception notes too.

- Allow single- or double-quoted literal phrases in `-k` expressions, including parameter-case names with whitespace or punctuation.
- Flag function-fixture teardown failures on the test progress line and distinguish passed bodies from successful cleanup in the console summary. Keep long, literal source paths and OpenAPI reproduction lines intact in redirected runtime diagnostics. Structured status and teardown counts are unchanged.

- Print exception notes after console assertion details, including Hypothesis's shrunk example and `note()` output. Shrunk examples use the property name and declared positional argument names rather than internal wrapper labels.
- Keep console progress on one line and group retained temporary paths by test after failure details, so large retained sets no longer bury the failure.

- Give missing-module collection errors a console hint to check the import name and ensure the project or dependency is installed in Snektest's Python environment. Import behavior and JSON diagnostics are unchanged.

- Refresh runtime, optional, development, and build dependencies, including Rich 15, ty 1.1, Schemathesis 4.34, AnyIO 4.16, and Trio 0.35. Update the locked environment and the local and CI uv pin to 0.13.12. In native ty config, use `import-not-found` in place of `unresolved-import`.

- Fix Hypothesis thread-local controls in async example tasks on both backends: support `note`, `event`, `target`, and dynamic `st.data().draw()` after awaits. Bind example/settings/reporter per coroutine step without contaminating unrelated loop tasks or re-running Hypothesis cleanup, and retain shrunk notes in exception diagnostics. Separate spawned tasks/threads and async fixtures do not inherit this binding.

- Add explicit command-wide `--backend asyncio|trio`, project `backend`, and programmatic selection with optional `snektest[trio]`. Preserve asyncio by default; use native Trio for fixture/task lifetimes, original/replacement workers, Hypothesis/schema handoffs, ty subprocesses, measurements, and progress. Reject unavailable or mismatched runtimes without fallback. Trio cleanup is cooperative and fail-stops before another case if owned work survives its budget; shielding/shutdown still require an outer deadline. (#100)

- Give every managed async fixture one owning task for setup, yield, and teardown, allowing AnyIO scopes and async services to span yield in all fixture scopes. Keep the run-fixture host loop live between requests, retain warning diagnostics and unfinished-setup cleanup, report malformed yields without losing structured output, and reject function loads after teardown starts. Fixture ContextVar changes are now isolated from tests; pass context/resources through yielded values. Sync loading is unchanged. (#100)

- Begin optional Python-native typing contracts with bare `@test_typing`, native
  `typing.assert_type`, and exact `assert_type_error("rule")` blocks. Analyze
  original sync/async source without executing bodies; preserve selectors and
  normalized results. Both package/module stubs skip bodies during ordinary ty
  checks, so run Snektest to validate contracts. (#96)
- Reuse one bounded file report per run/worker and accept explicit native
  `--typing-config FILE` / programmatic configuration, including Python environments
  and extra import roots. Isolate target dependencies from host-only packages and
  versions; preserve source locations, lexical assertion identity, and exact
  diagnostic ownership. Invalid declarations, source edits, missing dependencies,
  and checker failures cannot certify expected rejections. Reject per-file
  overrides that weaken protected diagnostics instead of silently passing
  positive-only contracts. (#96)
- Bound native typing reports and drain/reap checker processes on timeout,
  cancellation, and output-limit failures. Add real process/pipe, malformed-report,
  installed-extra, environment-isolation, and qualified-import acceptance without
  fake checkers. Hard collection/synchronous deadlines still require an external
  command timeout; OS-specific fault evidence remains qualified. (#96)

- Recognize idle AnyIO asyncio pool workers by current-loop registration and identity, without importing AnyIO, prewarming/shutting down pools, or exempting thread names or newly created busy workers. Add the optional `snektest[anyio]` extra, executable examples, and explicit task-local fixture-scope/backend limitations. (#100)

- Add typed `temporary_directory(base=..., retention=...)` with inferred test/session ownership, default cleanup even on failure, explicit on-failure/always retention, off-loop recursive removal, ownership checks, and path-only console/programmatic/JSON reporting. Keep resource teardown before deletion and cleanup errors alongside original failures. Session policy is process-local; no global TMPDIR mutation, process management, historical pruning or hard-kill cleanup guarantees. (#97)

- Make console collection errors user-first, with selected file/filter context, original types, source/carets, causes, notes, groups, and migration hints for retired imports. Add `--full-traceback` for bounded framework/dependency details in local and worker modes; preserve JSON schema/output and collection semantics. Broken exception message formatters use a safe fallback instead of hiding the original collection error. (#102)

- Add opt-in `--progress-output PATH` lifecycle JSONL sidecars and `--progress-interval` still-running snapshots without changing stdout JSON or completion reporters. Observe collection/files, test occurrences, fixture setup/teardown, and worker incarnations; preserve partial evidence across interruption/crashes with explicit termination, privacy, metadata and output limits. (#101)
- Define the POSIX CLI signal contract: preserve inherited ignores rather than reset background-job policy; document custom-handler exec/spawn boundaries, a SIGINT-only background launcher, application-child ownership, and coordinator-only worker interruption limits. Add real shell/local/worker/subprocess and embedding coverage. (#108)
- Enable context-aware warnings by default at standalone CLI startup, including spawned/replacement workers. Honor explicit Python startup opt-outs and precedence; preserve interpreter options, venv, argument boundaries, streams and exits across relaunch, while leaving library/programmatic policy unchanged. Interpreter/site startup hooks may repeat. (#107)

- Expand executable assertion guidance for exact/regex exception text, `msg` overrides, original causes, actual-first comparisons, and bound narrowing results; make the embedded guide and copyable examples part of the recommended authoring workflow. Explicit assertion helper behavior is unchanged. (#104)

- Add `assert_raises(match=...)` for regex search of exception messages, supporting strings and compiled string patterns while preserving typed exception capture. Message mismatches and broken formatters are assertion failures with the original cause; invalid regexes and bytes patterns are rejected before entering the context body. `msg=` remains a failure-message override. (#105)

- Add typed, explicit `capture_logs` / `LogCapture` for stdlib logger hierarchies, original structured records and safely rendered message snapshots, sync/async fixture lifetimes, overlapping scopes, and thread-originated records. Preserve application handlers, avoid unnecessary level writes, and retire capture ownership safely if application level setters fail, without automatic result attachments. (#95)

- Correct the invalid test filename diagnostic to identify the required `test_` prefix instead of `_test`, without changing filename validation rules. (#103)

- Share bounded equality diagnostics between native `assert … == …` and `assert_eq`: deeper key/index paths, first missing or extra sequence items, missing or extra members of supported sets, and nested multiline diffs that expose trailing whitespace and line endings. Preserve comparison semantics, helper messages, and JSON schema version 1 without invoking custom hooks in diagnostics. (#94)

- Adopt explicit lazy imports throughout the runtime and bundled examples. Package imports, ordinary decorators, and CLI help/version defer property/schema engines. Preserve eager collection of test-module imports and scoped engine registration under forced-lazy mode without changing the caller's interpreter mode or retaining an import filter. The release gate now runs the complete suite in both modes. (#93)

- Require Python 3.15 or newer and drop Python 3.14 support. Move the Linux, macOS, and Windows release gate to GIL-enabled CPython 3.15, require Pydantic 2.14 for its Python 3.15 support, and update the pinned uv and validation toolchain. Existing virtual environments must be recreated with Python 3.15 before upgrading. (#92)

- Add pytest-style `-k EXPR` / `--keyword EXPR` selection for names, parameter cases, and markers, with case-insensitive substrings and boolean expressions. Selection works globally across positional paths in local, worker, and collect-only modes. Keyword-filtered benchmark updates preserve unobserved tests.

- Preserve worker-local run-fixture copies when cross-loads race a publication batch's release, rather than crashing on a repeated commit.

- Bound run-fixture descriptor restoration in replacement workers with the configured timeout and stop failed replacements before dispatch. Decoder exceptions with broken message formatters remain fixture publication failures rather than corrupting the worker protocol.

- Retain task ownership when fixture setup fails before yielding. Scope teardown reports abandoned tasks and finalizer failures without replacing the setup error; session retries preserve cleanup for every attempt. Pending shared async session setup also survives cancellation of a test's waiter across tests. Bound cancellation of unfinished setup at scope teardown and retain its cleanup errors as fixture diagnostics. Function setup left pending when its test returns is reported as abandoned fixture work and cleaned before the next test.

- Add `test_graphql` contracts from local SDL or raw/data-wrapped introspection JSON through `snektest[schema]`, with fixture-backed endpoints and headers, native auth providers and custom checks, root-field filters, explicit mutation opt-in, and root-field-attributed generated failures with HTTP server-error status codes.

- Reap cancellation-created task descendants under one cleanup deadline, preserve ownership during forced finalization, and stop unsafe continuation if owned tasks survive. (#74)

- Bound cancellation-resistant async Hypothesis cleanup, stop new examples, release worker handoffs, and retain finalizer diagnostics. (#73)

- Make memory and benchmark contexts single-use; reject rounds access or resumption outside their active lifetime instead of publishing stale samples. (#72)

- Restore capture state unconditionally and retain safe warning text when exit-time message formatting raises. (#71)

- Replace XML-forbidden characters in JUnit reports with U+FFFD without changing JSON or programmatic strings. (#70)

- Serialize worker run-fixture readers, share concurrent first loads, and drain pending readers after waiter cancellation. (#69)

- Preserve run-fixture setup interruption and exit codes after dependency cleanup; workers stop new dispatch and tear down before propagating host interruption. (#68)

- Preserve thread and unraisable failures when an exception message formatter raises. (#67)

- Contain forced task-finalizer errors, retain attributed diagnostics, and finish reaping tasks without aborting later selected tests. (#66)

- Finish bounded fixture and task cleanup before propagating cancellation received during teardown, including repeated requests and later fixture scopes. (#65)

- Reject empty parameter-case brackets consistently before local or worker execution, including collect-only and `--allow-empty`. (#64)

- Fixed Git ignore filtering for symlink discovery paths; failed Git batches now report collection errors inside a worktree. (#63)

- Added deterministic, import-safe collection and strict empty-selection checks.
- Added bounded async cleanup, async-test timeouts, and task ownership diagnostics.
- Added process workers, run fixtures, memory assertions, and benchmark baselines.
- Added a deliberate public API and background-thread failure diagnostics.
- Added one cross-platform release gate and trusted, attested PyPI publishing.
- Rejected non-finite timeouts and documented the verified runtime and hard-timeout boundaries.
- Added reasoned SKIP, XFAIL, and strict XPASS outcomes across console, JSON, and programmatic runs.
- Added a versioned, machine-safe JSON contract, normalized run results, and JUnit XML output.
- Added collect-only, fail-fast, slowest-duration selectors, project defaults, schema-version discovery, and 0.17 migration guidance.
- Capped each parameterized test at 10,000 Cartesian cases, removed the serial callback queue, bounded worker run-ahead, released unused passing output and traceback locals, and added large-suite memory budgets. (#38)
- Stabilized the Windows release gate by allowing nested CLI processes enough startup time under coverage. (#59)

## 0.16.0

Earlier development release.
