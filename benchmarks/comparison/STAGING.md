# Stage the agent comparison

From the repository root on Linux with CPython 3.15 and the checkout's locked
`uv` toolchain, choose a **new directory outside the checkout** for each run:

```bash
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.stage /tmp/study-fresh
```

Fresh staging creates 36 jobs (18 framework pairs across six tasks and three
repetitions) in the original order in `jobs.json`. Send each author the concrete
prompt in `work/jobNN/prompt.txt`; it already contains that job's absolute path.
Each job has its assigned `GUIDE.md`, `SPEC.md`, `subject.py`, strict `pyproject.toml`
and `./check`. Authoring is separate from staging; no model is launched here.
Before handing out prompts, the coordinator should read `uv run --locked snektest
--agent-docs` and print the bundled `--example basic` and `--example parametrize`.
Fresh Snektest jobs use the current checkout's API: classic (`@test()`, `Param`,
`load_fixture`, and assertion helpers) on the pre-redesign checkout, or the
original native-assert guide on the redesign. The pytest jobs do not change.
Classic results are a new comparison, not a replay of the original trial.

After an author writes `test_solution.py`, run `./check` inside that job. It
enters the pinned `uv` environment from the original checkout, even after the
staging command has exited; keep that checkout and `uv` available. It uses the
locked project `ty`, puts the checkout ahead of installed Snektest, and checks
both typing and execution. Every invocation creates the next `.attemptN/` with
`source.txt`, `types`, `run`, and `status` (typing exit code, then runtime exit
code). These are local processes, not a sandbox: only run reviewed suites.

## Replay the frozen submissions

Use a compatible **redesign checkout** that has the comparison files and
supports `@cases`, direct fixtures, and native assertions. Classic checkouts
reject frozen staging rather than changing the submissions.

```bash
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.stage /tmp/study-final --frozen
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.stage /tmp/study-first --frozen --first
```

Final staging restores the checked final suite and all its recorded attempts.
First staging restores the first checked suite and only `.attempt1`. The
snapshots and exit codes are from the original study; the empty `types` and
`run` files keep the layout without archiving check transcripts. Both modes copy
`usage.json`, which contains aggregate per-job author metrics for the original
full sessions, **not** first-attempt-only usage or model calls made during replay.
Staging does not recheck or score submissions. Running `./check` on a frozen
workspace appends a new attempt; use a separate run directory if you need to
retain only the original records.
