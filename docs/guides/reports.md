# Collection and reports

An explicit test name or case ID must exist, even with `--allow-empty`.
Collection completes before execution. Directory files are ordered by normalized
path, test cases retain source definition order, and filters retain command-line
order. Absolute and relative paths resolve to the same module identity;
package-relative imports work. When `test_item.py` sits beside a `test_item/`
package with `__init__.py`, relative imports of `test_item` resolve to the
package; Snektest can still collect the file. Use named functions: collection
rejects a test whose `__name__` is not a Python identifier (such as `<lambda>`)
because it cannot form an exact selector.

Overlapping filters import a module once per run. Later runs import it afresh.
Snektest ignores decorated functions imported from another module. With
capture enabled, JSON records import output and warnings separately from
test output.

Recursive discovery in Git worktrees skips Git-ignored paths, checking symlink
names rather than their targets. Explicit files bypass ignores. Unexpected Git
filtering failures are collection errors. Empty case brackets (`test_cases[]`)
are invalid even with `--allow-empty`.

`--collect-only` imports the selected modules and lists the canonical selectors
without calling test bodies. Keep the `./` prefix on selectors whose relative
path starts with `-` so the CLI treats them as paths, not flags.
Add `-v` / `--verbose` for navigation: `Test:` and
`Case:` point to the declaration and row registration when available, alongside
any mark, mutex, or xfail label. Selectors and their order stay the same.

`Fixture references (static):` lists possible references with fixture scope and
source location. A conditional reference can appear even if this case never
uses it. `via` names the fixture through which an indirect reference was found.
The scan is bounded and can miss lazy or dynamic lookups, references through
ordinary helpers, and references behind framework adapters. Use these hints to
find source, not to infer runtime fixture use or to filter tests.

Verbose navigation does not change the selectors or their order in plain
listings or JSON. `--json-output` emits the same versioned `collection` document
with selectors, markers, import diagnostics, and raw uncaptured output. In JSON
v1, `tests[].name` holds the exact selector in both collection and run documents.
The embedding API instead exposes `CollectedTest.selector` on collected tests.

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
The standalone CLI discards stdout from coordinator shutdown hooks (including
`atexit`) after reporting. Use fixture teardown for output you need in the
report. Direct calls to `snektest.cli.main()` leave stdout with the host.

An interruption is not a completed run. When `SystemExit` reaches the CLI,
console and JSON preserve integer codes (including an explicit 0); no argument,
`None`, or any other non-integer gives exit 2. Check for a JSON `test_run`
rather than relying on exit 0 alone. An execution worker that exits unexpectedly
is reported as a worker failure, not a request to stop the whole command.

**What does green mean?** If a check requires particular tests to pass, verify
that the report is a completed `test_run` with exit 0, the intended selectors
and `passed` results for those cases. SKIP, XFAIL and an intentionally empty
selection can all exit 0. Conversely, every body can pass and fixture teardown
can still fail the run. A callback firing doesn't prove its work succeeded:
check the delivered result, not just the signal. See the [green-run audit](https://github.com/crpier/snektest/blob/main/benchmarks/green_runs/README.md)
for runnable counterexamples.

Use a lazy assertion message (`assert condition, message`) for facts you
already know. For an escaping error, catch the specific exception, call
`error.add_note(...)` with a short, stable, non-sensitive phase label, then
bare `raise`. Avoid log reads that could mask the failure; omit raw logs and
secrets. See `snektest --example transactions` for two calls to one fixture.
Reports read stored notes without invoking custom properties or iterators.
If a warning's message formatter raises, capture uses fallback text and still
restores streams and debugger hooks.

`--junit-output PATH` writes the same normalized run as JUnit XML. Passing tests
keep captured output even when updating or comparing a benchmark baseline. SKIP and XFAIL
map to skipped cases, assertion failures and XPASS map to failures, and unexpected
exceptions map to errors. Every fixture teardown failure gets a separate error
case so JUnit counts use the same unit as JSON and console output. Repeated
teardown names within a scope get ` #2`, ` #3`, etc. in report order, not
worker IDs. Carriage returns survive XML parsing, including in CRLF. A grouped or
chained exception keeps one error case: its details include bounded summaries
of group members, causes, and unsuppressed contexts. XML 1.0-forbidden characters
such as NUL and lone surrogates become U+FFFD in text and attributes. JSON and
programmatic results retain the original strings and the fuller exception tree.

`-x` / `--fail-fast` stops after the first failed assertion, unexpected error,
XPASS, or function fixture teardown failure. SKIP and XFAIL do not stop it. To
preserve that exact ordering with explicit workers, Snektest dispatches one case
at a time. The summary states how many selected tests ran. `--durations N` lists
up to N completed tests from slowest to fastest; each line includes the exact
selector accepted by the CLI.

Copy the `Rerun:` command from the console details for a failure, error, XPASS,
or function-fixture teardown failure. It runs one exact test or case. Use the same
working directory, Python environment, and unchanged project. The command is
quoted for a POSIX shell or for PowerShell on Windows. Module launches (`python -m snektest`
or `python -m snektest.cli`) suggest `python -m snektest`; the installed script
and default programmatic reporter suggest `snektest`.
If an argument contains a tab, newline or other nonprintable character,
`Rerun:` gives advice instead of a command: a terminal may display different
text than the actual argument. Prefer printable case IDs. Tools should pass
selectors unchanged as arguments, not reconstruct them from console text.

CLI rerun commands retain backend, timeout, and capture overrides to project
defaults, plus any worker setting, typing config, and benchmark baseline
comparison. They clear an overridden project marker filter instead of replaying
the original selection filters. They run in console mode without writing reports,
progress sidecars, or baseline updates, even if the project configures JUnit.
They do not recreate suite state, launch the debugger, or replay arbitrary
Python startup options. If a project launcher provisions a private broker,
database or other required environment, pass the selector through that
launcher instead. A bare rerun command cannot recreate those resources.

## Live lifecycle progress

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
See [lifecycle progress](https://github.com/crpier/snektest/blob/main/docs/progress.md) for record semantics, failure handling,
privacy, resource limits, and platform validation boundaries. Use
`snektest --agent-docs progress` for the CLI reference. The existing completion
reporter interface and JSON result schema version 1 are unchanged; no persistent
progress config is added.

## Collection errors

A collection failure exits 2 and shows the selected file/filter, original error,
and useful user-code source context instead of a framework traceback. Syntax
locations and carets appear when Python supplies the relevant details. Reports
retain meaningful causes, notes, and exception-group members.
Common case registration errors include corrective guidance.
A missing test name or case ID in an explicit file can add a `Did you mean:`
note or a `List tests:` / `List cases:` fallback. Put the suggested arguments
after your Snektest launcher; selection never autocorrects.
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
output/warnings. See [collection error diagnostics](https://github.com/crpier/snektest/blob/main/docs/collection-errors.md)
for frame selection, display limits, and worker behavior.

## Console output

Console runs hide routine passing lines so outcomes and diagnostics stand out,
whether output goes to a terminal or a file. Nonpasses and passes with warnings,
measurements, or other diagnostics still get a line. If just one test completes
with a routine pass, its selector is shown at the end. Use `-v` / `--verbose` to
also show every routine pass as results are reported.

Both modes report results in plan order, even with workers. Each reported
test's failure and function-fixture teardown details appear right below its
status line. Run-wide diagnostics and final counts stay at the end, with a short
problem index for multiple actionable problems or an exception group. Read the
failure details above a shortened summary for full messages and group member
tracebacks. Nested member `2.1` is the first member inside member `2`.
Structured list, dictionary and multiline diffs wrap with their change markers.
Diff markers and summary shortening use terminal cells, so wide characters can
occupy two columns. Long selectors stay intact even if the terminal wraps them.
During test runs, verbosity affects passing progress lines, not structured
reports, lifecycle progress, or exit status. With `--collect-only`, it instead
adds [collection navigation hints](#collection-and-reports).
