# Rerun the cross-process diagnostic contrasts

Read [CONTRASTS.md](CONTRASTS.md) for the failure-only examples and the result.
This is a downstream prototype, not a feature proposal or a CI gate. The `.txt`
Python inputs only become importable in a disposable suite. No dependency or
application changes are required beyond the single faults already archived.

## Inputs and run

Use the Linux prerequisites in `benchmarks/settlement/README.md`, including the
same-architecture trusted Redis **7.4.12** binary and an existing dedicated,
GIL-enabled CPython **3.15** environment with the benchmark dependencies and
matching wheel already installed. No network downloads or services are part
of this run. Set absolute paths `PY`, `WHEEL`, `REDIS`, `ARCHIVE` (the archived
settlement benchmark), and `STUDY` (this directory). Optionally set `TY` to an
existing `ty` 1.4.0 executable. Only use trusted tools and source. The outer
supervisor is not a network or filesystem sandbox.

```sh
umask 077
LAB=$(mktemp -d /tmp/evid.XXXXXX)
export UV_CACHE_DIR="$(uv cache dir)"
export XDG_CACHE_HOME="$LAB/cache" TMPDIR="$LAB"
cp -R "$STUDY" "$LAB/drivers"
STUDY="$LAB/drivers"
for driver in study overlays summarize overhead; do
  cp "$STUDY/$driver.py.txt" "$STUDY/$driver.py"
done
cd "$LAB"

study() {
  "$PY" -IB "$STUDY/study.py" --archive "$ARCHIVE" --wheel "$WHEEL" \
    --redis "$REDIS" --scratch "$LAB" "$@"
}

# Full observed matrix; append --ty "$TY" to check all staged consumers.
study --out "$LAB/workers"
# One exact worker contrast and its healthy control, in both report modes.
study --out "$LAB/one" --arm scoped --fault file-retry --no-controls
# Optional local comparison (scoped arm).
study --out "$LAB/local" --arm scoped --mode local
```

The launcher uses archived staging, applies `replay-cleanup.patch` before
loading any consumer, and verifies the installed wheel and Redis. Only the
console selection/validation is adapted in a copy of the archived supervisor.
Each supervised command gets isolated home, caches and temp, owner-only Redis
socket with persistence disabled and TCP disabled, loopback HTTP, and a
50-second outer bound. The child report and descendant/state audit are separate.
Outcome checks are exact selectors and body/teardown classifications; the
optional full-matrix audit below also checks the reported source assertion.
Healthy arms share a three-case selection; fault arms run exact cases.

Bodies intentionally fail; the **study** returns nonzero only on a mismatch or
supervision failure. Each command's raw JSON/text, stderr and audit are retained
below the output directory. Review before sharing: raw files can contain local
paths, process information and identifiers despite the prototype's own positive
projections. On interruption let the supervisor clean up; don't kill it with an
external hard signal. When done, delete your private `LAB` only after a clean
audit (an incomplete audit marks the staging directory for inspection).

## Read rows offline in Neovim

The headless example needs Neovim 0.12+ and consumes an existing v1 JSON file;
it doesn't launch settlement or add settings. For other mutants change the
relative selector to the name in the corresponding data row. Set up editor
state under the same `LAB` and use `-u NONE -i NONE -n`.

```sh
mkdir -m 700 "$LAB/editor" "$LAB/editor/runtime"
env -i PATH=/usr/bin:/bin LC_ALL=C.UTF-8 HOME="$LAB/editor" TMPDIR="$LAB" \
  XDG_CACHE_HOME="$LAB/editor/cache" XDG_CONFIG_HOME="$LAB/editor/config" \
  XDG_DATA_HOME="$LAB/editor/data" XDG_STATE_HOME="$LAB/editor/state" \
  XDG_RUNTIME_DIR="$LAB/editor/runtime" \
  timeout -k 2s 8s nvim --headless -u NONE -i NONE -n -l "$STUDY/quickfix.lua" \
    "$LAB/workers/scoped-file-retry-json/stdout.json" \
    'settlement_suite/test_settlement.py::test_export_retries_after_filesystem_obstruction_is_removed'

# Full workers output only; writes aggregate sizes/times, never raw snippets.
"$PY" -IB "$STUDY/summarize.py" "$LAB/workers"
# Optional illustrative timing microbenchmark (no services).
"$PY" -IB "$STUDY/overhead.py"
```

The prototype is in [evidence_scope.py.txt](evidence_scope.py.txt). The
aggregation and timing scripts are optional. Never archive raw logs, staging
paths or the audit's process data.
