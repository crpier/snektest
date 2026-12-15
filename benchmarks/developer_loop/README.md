# Fresh-process developer loop (0.17.0)

A small passing selector took **141 ms** end to end on the release; the
first live failure line in a two-test run appeared at **122 ms**, not at its
**299 ms** exit. Ordinary collection imports the debugger even when nobody
uses it. A disposable patch deferring that import saved **15–20 ms** across
these short commands without changing discovery, capture, or launch policy.

## Run it

From the `v0.17.0` (`4643400`) checkout, use its lock and the built release
wheel. Set `WHEEL` to the absolute path of `snektest-0.17.0-py3-none-any.whl`
and `HARNESS` to the absolute path of [measure.py.txt](measure.py.txt).
The wheel measured here had SHA-256
`8482e774f68cea44fb7aad9378ef551220c40081e7d3b4d512983672a5881ab6`.

```sh
export UV_CACHE_DIR="$(uv cache dir)"
SCRATCH=$(mktemp -d)
export XDG_CACHE_HOME="$SCRATCH/cache"
uv export --locked --no-dev --no-emit-project -o "$SCRATCH/requirements.txt"
uv venv --python 3.15.0 "$SCRATCH/release"
uv pip install --python "$SCRATCH/release/bin/python" --no-deps \
    -r "$SCRATCH/requirements.txt" "$WHEEL"
taskset -c 27 "$SCRATCH/release/bin/python" "$HARNESS" \
    --scratch "$SCRATCH" --release "$SCRATCH/release/bin/snektest" \
    --rounds 20 > "$SCRATCH/results.json"
```

Choose an available, quiet CPU. Linux 5.3+ is required for pidfds. A quick
smoke run uses `--rounds 1`; two warm-ups per command still run. To isolate
the change, the harness expects **both** arms to report 0.17.0. Use a private
copy of the installation for the candidate, never patch the release or a
shared uv cache. With [the measured patch](defer-pdb.patch.txt) next to the harness:

```sh
uv venv --python 3.15.0 "$SCRATCH/candidate"
uv pip install --python "$SCRATCH/candidate/bin/python" --no-deps --link-mode copy \
    -r "$SCRATCH/requirements.txt" "$WHEEL"
patch -d "$SCRATCH/candidate/lib/python3.15/site-packages" -p1 --fuzz=0 \
    < "$(dirname "$HARNESS")/defer-pdb.patch.txt"
taskset -c 27 "$SCRATCH/release/bin/python" "$HARNESS" \
    --scratch "$SCRATCH" --release "$SCRATCH/release/bin/snektest" \
    --candidate "$SCRATCH/candidate/bin/snektest" --rounds 20 > "$SCRATCH/pairs.json"
```

The harness needs no new Python dependencies. It creates and cleans up its own synthetic Git project
and isolated history per arm and scenario. No timings are pass/fail gates.

## Measurements

CPython 3.15.0, x86-64 Linux, i7-14700F, pinned to logical CPU 27 (one physical
core, not exclusive). Validation used a different physical core during part
of the run; package resources were not isolated. No repo checkout imports,
`uv run` overhead, workers, JSON output, or TTY/color rendering in timed runs.
This is **warm filesystem, fresh processes**: two warm-ups per arm per command,
no filesystem cache flush, no warmed runner or persistent collection cache. Each of the 20
measured pairs used the same suite, defaults and affinity, with arm order
alternating AB/BA. The candidate was a copy of the wheel installation, with
only the two Python files patched. The no-op Python, version and help rows
are controls; they do not import test modules.

Elapsed time starts before launching the installed executable (including the
normal warning-policy relaunch) and ends at observed process exit. The first
body probe writes a monotonic timestamp straight to fd 2 on entry, leaving
Python capture enabled. The first reported failure is when the reader sees
its console `... FAIL (` line, not when it sees the final counts. An async
150 ms tail keeps the failure observable well before exit; it is deliberate
workload shape, not synchronization or a performance requirement. Output is
piped and drained as it arrives. Exit is observed via pidfd and Linux
`wait4` reports peak process RSS (not Python allocations or summed RSS of a
process tree); this is a serial, 1,000-failure console suite, not a worker
stress test. Children are bounded and reaped.

Values are median **[Q1, Q3]**. Delta is the median and IQR of the *paired*
candidate-minus-release values, not the difference between medians. Time is
in milliseconds unless noted.

| Workload / endpoint | 0.17.0 | Candidate | Paired delta |
| --- | ---: | ---: | ---: |
| Python `-c pass` exit | 9.3 [9.2, 9.5] | 9.2 [9.2, 9.3] | −0.02 [−0.07, +0.09] |
| `--version` exit | 79.1 [78.8, 79.8] | 79.9 [78.8, 80.2] | +0.3 [−0.7, +1.3] |
| `--help` exit | 78.9 [78.6, 79.2] | 78.9 [78.3, 79.6] | −0.3 [−0.6, +1.3] |
| One exact passing parameter row, exit | 141.3 [140.5, 144.3] | 126.0 [124.6, 127.0] | −16.4 [−18.3, −15.0] |
| `--failed`, one seeded failing row, exit | 145.3 [143.8, 147.8] | 128.9 [128.5, 129.4] | −15.9 [−18.7, −15.0] |
| `--failed`, first FAIL line | 120.3 [119.0, 121.8] | 101.3 [101.1, 101.7] | −18.4 [−20.7, −17.5] |
| Exact row `--collect-only`, exit | 113.3 [112.2, 113.9] | 93.2 [92.6, 93.8] | −19.7 [−21.3, −18.6] |
| `-k 'needle and fast'`, one match after 384 imports, exit | 240.9 [239.3, 241.8] | 222.9 [222.3, 224.2] | −17.4 [−18.9, −16.0] |
| 384-file `--collect-only`, exit | 207.1 [205.9, 208.2] | 187.6 [186.9, 188.5] | −19.5 [−21.0, −18.4] |
| Two-test feedback, first test body | 105.3 [104.3, 106.3] | 88.0 [87.5, 89.4] | −16.9 [−18.1, −16.0] |
| Two-test feedback, first FAIL line | 121.5 [120.5, 122.8] | 102.9 [102.2, 104.9] | −18.3 [−19.4, −17.5] |
| Two-test feedback, exit | 299.5 [298.5, 301.2] | 284.5 [283.2, 288.0] | −15.2 [−16.6, −12.4] |
| 1,000-failure suite, exit | 1,322 [1,311, 1,352] | 1,303 [1,289, 1,336] | −15 [−19, −13] |
| 1,000-failure suite, peak RSS (MiB) | 34.28 [34.25, 34.31] | 32.31 [32.27, 32.35] | −1.97 [−2.03, −1.94] |

`--failed` is seeded by actually failing a case in each arm's private cache;
its collect-only preview must find that case. The directory runs exercise
Git-ignore filtering (the ignored file would raise on import), package-relative
imports, and the same canonical import plan before keyword narrowing. Repeated
commands use the same project files; `--failed` rewrites the same failure
history between samples. These are synthetic projects, not estimates of user
application import cost. The improvement is a largely fixed startup saving:
about 12% of the exact rerun, not a meaningful throughput change across 1,000
failures. Results do not establish cold disk, Windows, or CI behavior.

## Why the candidate helps

`PYTHONPROFILEIMPORTTIME=1` on the real installed exact-selector command
showed `pdb` taking **17.0 ms cumulative** (16.9–17.2 ms across five traces),
bringing in `_pyrepl` and other debugger dependencies. On `--collect-only`,
`pdb` took 17.4 ms of `snektest.output`'s 18.0 ms subtree. An exact-selector
`cProfile` corroborated the call site (the import executes in
`snektest.output`); its timings are instrumented, not the A/B measurements.
To reproduce, print `--example parametrize` to `test_parametrize.py`, verify
`'test_parametrize.py::test_price[small]'` with `--collect-only`, then run that
selector with `PYTHONPROFILEIMPORTTIME=1` and `--no-cache` in both installs.

The `lazy import pdb` was realized by default-argument expressions in
`snektest/output.py` (`pdb.Pdb`) and `snektest/execution.py`
(`pdb.post_mortem`). The candidate resolves the former only when creating the
inline debugger and calls the latter through a small deferred wrapper. It
keeps the existing injectable callables and changes no discovery, test
execution order, fixture lifetimes, or output capture policy. Matched traces
no longer contained `pdb` on ordinary collection or execution. Neither arm
imported `pdb` for `--version`, consistent with the neutral startup controls.

Validation: exact previews, real failure-history replays, filtered imports,
live feedback and expected counts/exits passed in every measured pair.
Both installed arms passed interactive `breakpoint()` with capture and
`--pdb` inspections of a failing test's local variable, stopping before the
next test. The candidate also passed Ruff, strict ty and 128 focused existing
tests (breakpoint, `--pdb` including teardown, startup/worker policy, CLI
reporting, collection diagnostics, and failure history), both normally and
with forced lazy imports. [All 20 paired samples per command](paired-20.json)
include the summary and CPU affinity, without command output or machine paths.
These measurements isolate the debugger change, not the net effect of all
post-release edits.
