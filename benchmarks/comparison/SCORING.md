# Score the submitted suites

From the repository root on Linux with CPython 3.15:

```bash
uv run --locked --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
  python -m benchmarks.comparison.score /tmp/study --workers 6
```

The positional path is a run directory outside the checkout. By default all
jobs in `jobs.json` are scored; append job IDs (e.g. `job00 job01`) to select a
finished subset. Each job needs `work/<id>/pyproject.toml` and `test_solution.py`.
Numbered `.attemptN/` snapshots are optional. Replay is independent of authoring
and `./check`; only run trusted, reviewed code. These are isolated working
directories, not a security sandbox.

Each job publishes `RUN/scores/<id>.json` atomically. Use `--replace` to rerun
jobs with existing scores. Unselected scores and source workspaces are never
modified. A selected missing submission still gets an explicit non-scored
record and causes a nonzero exit, as does a scorer error. Ordinary runtime-invalid
suites get diagnostics and a null score rather than a zero or batch error.

The scorer copies the submission and config byte-for-byte into a fresh temporary
directory under `RUN` for each command and provides its own reference, audit or
mutant `subject.py`. The child uses the `uv` interpreter with the current source
checkout first for Snektest, and the locked `ty` on `PATH` checks the same test
file with `score-strict.ty.toml`. Fresh submissions should use the checkout's API. Original
frozen native-assert submissions require a redesign checkout; the scorer does not
translate them for classic Snektest.

Both frameworks have the same outer wall deadline: 12 seconds by default per
reference, type check, audit, whole-mutant or isolated process. Change it with
`--reference-timeout` and `--mutant-timeout`; the latter also applies to the
isolated clean control. `--isolation-budget` defaults to 32 seconds per fault
for all isolated replays combined. On timeout, the scorer kills the command's
process group. A killed process supplies no assertion evidence.

## What counts as a detection

1. Two fresh runs on the original must execute the same ordered, nonempty,
   unique selectors and pass without skips, expected outcomes, or teardown
   failures. Neither may log a fault hit.
2. A whole-mutant run must retain the clean selector set, record a valid hit,
   and nominate a failing assertion selector. A hang, incidental error, or hit
   marker alone is not proof of detection.
3. The exact selector must pass by itself on a fresh original, then fail as
   an assertion and log a hit on a fresh mutant. This excludes detections
   that only work because another case ran first. At most one witness counts
   per fault. Repo recovery faults are scored separately.

Pytest evidence comes from live call exceptions, not console/JUnit prefixes.
It includes test assertions, `pytest.fail`, `pytest.raises` mismatches, and the
actual `pytest.raises` wrong-type rejection branch, observed with a passive
CPython monitor rather than a replacement context manager. A pytest exception
group must contain only assertion evidence. For Snektest, the scorer uses the
runner's failure classification (including pure groups when supported) and
requires visible assertion provenance in the submitted test. It excludes fixture
setup/teardown assertions, reported background failures and unexpected timeouts
wrapped by `assert_raises`. A failure in a different case does not itself earn
credit and cannot stand in for the isolated witness.

## Reading a version 1 score

- `status`, `reason`, `runtime_valid`, `case_count`, and `reference` describe the
  runtime validity gate. `score` counts non-null witnesses in `faults.oracles`;
  `recovery_score` counts those in `faults.recovery` for Repo only. The matching
  denominators are `possible_score` and `possible_recovery_score`.
- `strict_ty` records the independent type check, `lifecycle_audit` records the
  Auth/Repo/Pool protocol independently, and `check` describes numbered author
  attempts (`source.txt` and `status`, plus `types`/`run` transcripts if present).
  These observations do not gate mutation replays.
- Each fault has a `signal`, `reason`, full run, candidate selectors, and
  isolated control/mutant runs with their own reasons. In particular, `survived`
  means reached and green, `unreached` means no hit on an otherwise useful run,
  and `not_reproduced` means no isolated witness. The observations distinguish
  timeouts, skips, invalid runs and incidental failures.
- Observations retain selectors, cases, lifecycle events, hit counts, deadlines
  and structured reports (or raw output if parsing fails). Reads of each
  stdout, stderr, report, and evidence log are limited to 4 MiB. Replay output
  may contain local paths and captured diagnostics; keep it in the external run.
