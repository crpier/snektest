# Test interface pilot

For the repeatable Snektest versus pytest authoring benchmark, use the
[paired comparison](../README.md) instead of these historical adapters.

Start with [Breaking change: tests, cases and fixtures](breaking-change.md)
for the proposed author experience. The [fixture ownership probes](deferral/README.md)
cover deferred schema inputs and standalone setup.
This archive records the experiments **before** the interface changed.
For current usage, see the [project README](../../README.md).

For the experiments behind the draft, see the
[assertion interface study](assertions/README.md), the
[case maintenance benchmark](maintenance/README.md), the
[behavioral contracts experiment](contracts/README.md), the
[fresh checkpoint experiment](fresh/README.md), the
[asyncio comparison](concurrency/README.md), the
[paired documentation study](guidance/README.md) or the
[Hybrid follow-up and assertion checks](hybrid/README.md), or see the
[pilot findings](pilot/README.md), [machine-readable results](pilot/results.json),
[the submitted code](pilot/attempts) and [independent reviews](pilot/reviews).

## Replay (Linux, CPython 3.15)

The archived adapters, submissions and source patches require the **old**
framework, including `Param` and `load_fixture`. Start from the project root
and prepare a disposable copy. Use that copy as the repository root for the
commands below and the individual study READMEs. The experiments used the
baseline source with the later ty 1.4.0 and Ruff 0.17.7 toolchain. Check
`uv run --locked ty --version` in the replay directory before comparing exact
diagnostics. A checkout that still pins ty 1.1.0 uses an older checker.

```sh
replay=$(mktemp -d)
git archive fddd5c20feee13cc4af8304ecdc95a0ab05878a2 | tar -x -C "$replay"
cp -R benchmarks/interface_design "$replay/benchmarks/"
cp pyproject.toml uv.lock "$replay/"
cd "$replay"
uv sync --locked --group dev
```

For the original pilot:

```sh
lab=$(mktemp -d)
uv pip install --target "$lab/extras" --no-deps pytest-asyncio==1.5.0
bench=benchmarks/interface_design
uv run --locked python -m benchmarks.interface_design.static_checks "$lab/extras"
uv run --locked python -m benchmarks.interface_design.evaluate \
  "$bench/pilot/attempts" "$lab/extras" --output "$lab/results.json"
uv run --locked python -m benchmarks.interface_design.summarize "$lab/results.json"
diff -u "$bench/pilot/results.json" "$lab/results.json"
```

This runs submitted Python code. Review new submissions before executing them.
The harness provides separate temporary directories, not a security sandbox.
Use a disposable isolated machine for untrusted participants. No model or
orchestrator is needed for replay. A hung mutant can hit a process timeout;
these and other scheduling-dependent outcomes may vary. Exit status of the
benchmark means the experiment ran, not that every submission passed.

## Interfaces

The adapters in [frameworks](frameworks) are real importable Python modules
and public stubs when staged without the final `.txt`. The suffix keeps consumer
programs (including intentional typing errors) out of project discovery.
The runner, selector expansion, fixture registry, assertions and cleanup are
stock Snektest. No ty plugins, checker patching or alternative import stubs
for Snektest itself. The templates are for evaluating the tested subset, not
production candidates: no new worker, run-scope, marker or Hypothesis interfaces.

- [pytest](prompts/pytest.md): pytest-asyncio auto mode, session loop for
  fixtures and tests, third-party plugin autoload disabled.
- [Classic](prompts/classic.md): unchanged Snektest.
- [Direct](prompts/direct.md): fixture calls load values; `@cases` captures the
  full signature with ParamSpec for subsequent `.case(name, ...)` calls.
- [Context](prompts/context.md): similar, but an injected `Case` also satisfies
  `Session`. The first parameter of a fixture selects its scope. The caller
  supplies an explicit context; case rows do not.
- [Plan](prompts/plan.md): positionally compose fixture sources and named
  alternative axes using `using(...).and_(...).test`. A TypeVarTuple grows
  with the plan. Rows are one argument, not implicit tuple splatting.

Direct and Context re-register an entire axis for each addition (quadratic);
an empty registration is not itself a collected test. Context tokens do not
prove reference lifetimes or prevent double release. Plan wraps tests in an
async adapter and does not model shrinking. All findings concern author-facing
typing and behavior, not type safety of adapter internals.

## Run new authors

```sh
uv run --locked python -m benchmarks.interface_design.prepare "$lab/work" "$lab/extras"
```

New author staging defaults to **candidate-skill-v1**. Each workspace gets
one `.agents/skills/<candidate>/SKILL.md`. Its description lets a compatible
harness discover it; the author chooses whether to load its body. The job prompt
permits read-only use of local guidance, including hidden project skills, but
neither names a skill nor injects its body. `AGENTS.md` recommends the assigned
skill by candidate name and points to `GUIDE.md` for exact syntax, worked
examples and any study-specific advice, including advice-only treatments.
Maintenance starts with `./start`, which prints `TICKET.md`, before consulting
the assigned skill. Edit permissions and check budgets are unchanged.
Use the staged framework or prototype, not the current Snektest API.

This applies to `prepare` (including `--hybrid`), `guides stage`,
`async_study stage`, `fresh_study stage`, `contract_study stage`, `maintain`,
and the [assertions staging driver](assertions/stage.py.txt). Add
`--historical` to any of these commands to stage the original author prompts
and workspace contents without a skill or pointer. Use that option when
recreating the original guide ablations: a skill changes which guidance
receives attention, even though no arm receives another arm's example,
helper, or treatment. Treat skill-enabled runs as a new protocol, not a
replication of the archived author evidence. Frozen replays and controls
still use their original workspaces.

Keep `guidance.json` from the run directory with the evidence. It records
protocol, candidate, and SHA-256 digests of the exact staged guidance and
effective author prompt for each job. It is separate from `jobs.json` and the
frozen attempt and result formats; it records what was offered, not what the
harness discovered or the author loaded. To add a prototype, register its
skill advice in [`_author_guidance.py`](_author_guidance.py) and invoke the adapter after its
local guide and examples have been staged. Refer only to that candidate's
material and keep the original author prompt available for historical runs.

Start a fresh, isolated coding session per entry in `$lab/work/jobs.json`,
rooted at that job's workspace, using its specified model and medium thinking.
Use the same tool access and project-skill discovery settings for all jobs.
Keep parent project instructions, unrelated skills, prior conversations,
results, other solutions, witnesses and mutations out of the session. Pass
only the job prompt; do not activate the skill on the author's behalf. In the
pilot the agent writes only `test_solution.py`, runs `./check` and may revise once.
The script uses GNU timeout (15 s per command), strict ty and the assigned
runner. Each invocation with source records a snapshot and two exit codes.
Keep first failures, do not fix submissions or silently reroll failed jobs.

For independent review use two fresh reviewers per scenario. Give each
only its rubric in [prompts](prompts), the specification, clean subject, and
the 15 final files in independently shuffled order labelled A–O. Keep the
key separate until after review. Do not provide execution results, authors,
framework labels or design history. Syntax is visible. Reviews are qualitative,
not evidence that a suite ran. This stage and model dispatch are intentionally
orchestrator-independent; preparation emits jobs, not an API client.

```sh
uv run --locked python -m benchmarks.interface_design.evaluate \
  "$lab/submissions" "$lab/extras" --freeze "$lab/work" --output "$lab/new.json"
uv run --locked python -m benchmarks.interface_design.summarize "$lab/new.json"
```

Use a fresh archive path. Final files are stored by task/interface/model;
`history.json` contains per-attempt status (ty first, then runner), earlier
sources and failure excerpts. Replay rechecks final files, not historical
attempts or agent behavior.

## Measurement rules

- First = both author-side commands exited zero on the first submitted source.
  Clean = final strict ty, assigned module import, two successful reference
  executions with identical ordered selectors and no skipped tests. The import
  check is a heuristic, not proof of idiomatic usage.
- Audit is a separate instrumented reference run. Count the complete authorization
  input multiset; check SQLite store lifetime and transaction pairing; check
  one pool open/successful close with paired acquisitions and returns. These
  are aggregate traces, not a proof of teardown on arbitrary failures. Sample
  reruns the first bracketed selector or the first test alone.
- Before grading, independent witness programs must accept the reference
  and raise AssertionError on each single-fault variant. Six primary variants
  per scenario. Only repeatably green runtime suites enter mutation runs.
  New subprocess per run, 12 s outer timeout. A JUnit failure or error requires
  exit 1 and the original selectors present. The runners classify exceptions
  differently; report both, separate from passes, timeouts and invalid runs.
  Neither JUnit category proves the intended assertion detected the fault.
  The two post-review SQLite mutants are recorded under `followup` only.
- Static registration checks use the first parameterized test, erase its
  body, and require a passing ty control. Separately change its last ordinary
  argument to bytes (may be a fixture) and add a required keyword-only argument.
  This measures checking of the registration itself, not operations inside
  the test. The additional fixed [probes](probes) isolate three-input and
  lifetime behavior. No statistical ranking or combined score.
