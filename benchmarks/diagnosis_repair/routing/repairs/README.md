# Routing: test repair replay

This bundle keeps four consumer scenarios and the five distinct test repairs
accepted across eight reviewed jobs. `jobs.json` maps each job to its guidance
condition and archived repair, with the SHA-256 of the exact reviewed test
bytes. The two async repairs differ; the fixture, cases, and XFAIL pairs each
share one file. Each scenario includes its original specification, subject,
and broken starter. The Python sources are inert `.py.txt` files here.

## Run without a model

From the Snektest checkout root, with the locked development environment
already installed (CPython 3.15, Snektest 0.17.0.dev0, and ty 1.4.0):

```sh
bash benchmarks/diagnosis_repair/routing/repairs/replay.sh
```

The script also works when the bundle is copied elsewhere: invoke that copy
from the checkout root. An optional argument selects an existing scratch parent
outside the checkout (default: `${TMPDIR:-/tmp}`). Replay uses offline uv
without syncing, keeps the uv cache separate from the private XDG cache, runs
each command in a fresh temporary project, and cleans up on exit. It needs no
original lab, author jobs, or grade artifacts.

## What the replay checks

The replay checks repair hashes, runs strict ty on the starters and all five
repairs, and checks the original red outcomes. It then compares each repaired
suite's ordered collect-only selectors, runs the whole suite and each exact
selector, and runs each subject control against its designated selector. The
structured checks distinguish body outcomes from runner warnings, background
failures, teardown failures, and leaked tasks.

| Scenario | Original red | Subject controls |
| --- | --- | --- |
| Fixture | FAIL: fresh fixture calls hide the debit. | Reject overdraw acceptance, state change on rejection, blocked retry, and a successful reservation without a debit. |
| Async | FAIL: early return leaves the watcher pending. | Duplicate acceptance, changed exception text, and a duplicate write each produce an assertion failure **without** a leak. |
| Cases | Strict ty rejects a positional argument to a keyword-only parameter; collection exits 2. | Detect early and late discounts with the corresponding exact case selector. |
| XFAIL | ERROR: the assertion in an imported helper is not rewritten. | The original and a wrong slug both XFAIL; the fixed slug yields XPASS (exit 1); an unrelated application `AssertionError` remains ERROR (exit 1). |

Each deliberately weakened test passes its public gate but misses a control:
no debit, wrong exception text, late discount, or missing separator. The weak
slug test reports XPASS on the missing separator, wrongly treating it as a fix.
A separate async weak test joins its watcher only on success; on the wrong
message it still fails the assertion, but the replay requires a leak diagnostic
as well. These controls check that public outcomes alone are insufficient;
the replay does not rerun or rescore author sessions.
