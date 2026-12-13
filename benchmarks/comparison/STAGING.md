# Stage the agent comparison

From the repository root on Linux with CPython 3.15 and the checkout's locked
`uv` toolchain, choose a **new directory outside the checkout** for each run:

```bash
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.stage /tmp/study-fresh
```

Fresh staging creates 36 jobs (18 framework pairs across six tasks and three
repetitions) in the original order. Each job has `SPEC.md`, `subject.py`, a
strict `pyproject.toml`, `./check`, and a discoverable `GUIDE.md`. The same prompt
template names the assigned framework and job path and permits local guidance
lookup without specifying which path to take. Every condition requires fully
typed functions, tests of public behavior, idiomatic fixtures where requested,
and no Any, casts, type ignores, mocks, or monkeypatches. The prompt specifies
native assertions for pytest and redesign Snektest, assertion helpers for classic
Snektest, and at most two checks for all jobs.

## Choose the guidance condition

| `--guidance` | Snektest | pytest |
| --- | --- | --- |
| `product` (default) | Official skill + `AGENTS.md` pointer | `AGENTS.md` pointer to the local guide |
| `matched` | Official skill + `AGENTS.md` pointer | Benchmark-authored skill + `AGENTS.md` pointer |
| `plain` | Discoverable docs only | Discoverable docs only |
| `skill-only` | Official skill, no `AGENTS.md` | Discoverable docs only |
| `docs-only` | `AGENTS.md` pointer to the local guide | `AGENTS.md` pointer to the local guide |

The pinned pytest 9.2.0 and pytest-asyncio 1.5.0 do not ship a skill. The
`matched` condition gives both arms the same recommendation: consult the
framework's skill when writing, reviewing, or debugging tests, and fall back
to local docs if it is unavailable. It matches guidance delivery, not official
product distributions or byte count. Both `plain` and `docs-only` keep docs
available; only `docs-only` proactively points the author to them.

Stage each Snektest candidate from its own checkout. Where an official skill
is required, staging copies only the exact `SKILL.md` allowlisted for the wheel
and sdist, fails if it is missing, and ignores neighboring drafts. It snapshots
the candidate's CLI guide topics and bundled examples into the job's `docs/`.
From the job directory, `./snektest --agent-docs [TOPIC]`, `./snektest --examples`,
and `./snektest --example NAME` print those frozen files without loading the
checkout. Classic candidates (`@test()`, `Param`, `load_fixture`, and assertion
helpers) use a benchmark-authored classic skill and guide, with the older full
`--agent-docs` output instead of individual topics. Classic runs are new
comparisons, not frozen replays.

`jobs.json` marks every fresh job's condition. `guidance.json` records candidate
versions, which skills were staged and where they came from, and hashes of the
staged inputs. This is the record of guidance made available, not evidence an
author read it. Record the revision and any local changes separately when
candidates share a development version. Keep each checkout unchanged through
checking: the snapshot freezes guidance, not the runner code that `./check`
later executes.

## Hand off a fresh job

1. Start an independent author session **with `work/jobNN` as its working
   directory**, project skill discovery enabled, and unrelated skills and
   inherited project instructions excluded. Send that job's `prompt.txt` as
   written. Do not start the session from the benchmark checkout.
2. If the harness supports automatic project skill discovery, let it advertise
   the staged skill normally. An explicit skill invocation or manual injection
   changes the discovery condition: record it as such, and do not mix it with
   automatic-discovery results. For docs-only and plain jobs, do not supply a
   skill from outside the workspace.
3. Keep the two-check budget; do not pre-read the guide for the author or give
   additional framework instructions. Staging does not launch model or provider
   sessions.

**Preflight discovery before dispatch.** Use the harness's skill listing in
one workspace per arm and condition. Check names *and source paths* against
`guidance.json`. A clean environment variable set alone isn't sufficient:
Pi can discover ancestor `.agents/skills` directories as project skills even
with a temporary `HOME`. Stage outside those trees and use a clean profile.
For Pi, the offline RPC `get_commands` response should list only the expected
`skill:` entry (or none) in a clean workspace. Verify project instructions
separately. Correct harness contamination before a study; don't intervene
when an author simply doesn't load an available skill.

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

`--frozen` and `--frozen --first` retain the historical prompts, guides, and
layout; neither can be combined with `--guidance`. Final staging restores the
checked final suite and all its recorded attempts.
First staging restores the first checked suite and only `.attempt1`. The
snapshots and exit codes are from the original study; the empty `types` and
`run` files keep the layout without archiving check transcripts. Both modes copy
`usage.json`, which contains aggregate per-job author metrics for the original
full sessions, **not** first-attempt-only usage or model calls made during replay.
Staging does not recheck or score submissions. Running `./check` on a frozen
workspace appends a new attempt; use a separate run directory if you need to
retain only the original records.
