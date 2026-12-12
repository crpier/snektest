# Snektest vs pytest: runner performance and typing

This lab replays the synthetic comparison independently of the AI-agent study.
It does not launch agents or need their outputs. No sibling-project or SQLite
suite is included. It targets GIL-enabled Linux CPython 3.15 and **requires the
redesigned Snektest interface** (`@test`, `@cases`, `.case(...)`, direct fixture
calls). The harness can be installed on a benchmark-only branch, but won't time
the old API there. Run it from a checkout that also contains the redesign.

From the repository root, use a **new output directory outside the checkout**:

```bash
study=$(mktemp -d)
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.performance "$study/timing"
```

A quick run covering startup, collection, exact selection, and async fixtures:

```bash
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.performance "$study/smoke" --rounds 1 \
  --only single-sync collect-functions-1k select-row-10k async-fixture-1k
```

## Timing method

- Suites are generated from scratch. They include one tiny sync test, 1,000
  ordinary functions across 20 files, tables of 1,000 and 10,000 rows, directory
  collection of 1,000 functions and 10,000 rows, and selecting one exact row
  from the larger table. The async suites run 1,000 parametrized cases with an
  asyncio checkpoint, or with a function-scoped async generator that awaits
  during both setup and teardown. Paired bodies use the same native assertions.
- Both runners launch with `sys.executable`. The checkout takes precedence over
  installed Snektest, and an isolated output project prevents checkout test
  configuration from leaking in. Pytest uses quiet output, with third-party
  plugin autoload disabled. Async pytest cells explicitly load `pytest-asyncio`
  in auto mode with session-scoped loops to approximate Snektest's single run
  loop. The async fixture workload also measures pytest with function-scoped
  loops; fixture lifetime is still function-scoped in all three cells.
- Each round shuffles the workload order and the order of its adjacent framework
  invocations (`--seed`, default `2026`). One warmup per cell is recorded but not
  summarized. Default: seven measured rounds. Exact row selection is also checked
  in an untimed `--collect-only` invocation.
- Wall time spans process launch through reap; it includes interpreter startup,
  discovery, enabled plugins, capture, and console reporting. RSS is Linux
  `wait4` peak RSS for the CLI process. These are fresh **processes**, not cold
  filesystem caches, and the two reporters and runners do different work. Do not
  interpret this as an isolated body-throughput measurement, a comparison of
  worker modes, or a claim about application-heavy suites. Use an outer timeout
  if needed; the timing loop does not impose a per-command deadline.

`manifest.json` identifies the workload commands, environment versions, checkout
source digest, and seed. `samples.jsonl` includes actual execution order, wall
nanoseconds, peak RSS in KiB, and the observed and expected pass/collection
counts. A nonzero exit or wrong count invalidates the sample and makes the
harness return nonzero. `summary.json` reports median, median absolute deviation,
minimum, maximum, and count in milliseconds and MiB. Ratios divide pytest by
Snektest **within matching valid rounds** before aggregation (above 1 means
pytest took longer or used more RSS). Failed samples and warmups do not
contribute. Any failure excerpts are from the locally generated synthetic suites.

## Strict typing lab

Add `--typing` to a timing run, or run the lab on its own:

```bash
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.performance "$study/typing" --typing-only
```

The lab generates isolated mutations of the frozen valid consumer files in
[`perf/typing/`](perf/typing/). Both use a session-scoped async fixture, one row,
and an explicitly typed test body. The project-pinned `ty` runs with the same
strict config for both (`all = "error"`, strict equality and generic narrowing).
The real CLIs independently collect each file and execute it, selecting the
exact `[small]` row for each valid control. The lab records rule names and all
three exit codes in `typing/results.json`; an unexpected observation exits
nonzero. No timings from this lab are added to the performance results.

| Isolated edit | Snektest: expected ty rule | Native pytest: expected ty rule | Runtime expectation |
| --- | --- | --- | --- |
| None | — | — | Both collect and pass |
| Register a string in an integer row position | `invalid-argument-type` | — | Both collect, then error |
| Omit a required row argument | `missing-argument` | — | Both reject collection |
| Change provider annotation and value to `str`, leaving the consumer `int` | `invalid-assignment` | — | Both collect, then error |
| Rename the fixture without updating its consumer | `unresolved-reference` | — | Both collect, then error |
| Add an integer and a string in the test body | `unsupported-operator` | `unsupported-operator` | Both collect, then error |

The rename may also trigger a cascading `unsound-assignment` diagnostic. This
probe compares signature-bound row registration and ordinary typed fixture
calls to pytest's native runtime row binding and name injection. It does not
compare third-party typed wrappers or imply either runner enforces Python
annotations at runtime.
