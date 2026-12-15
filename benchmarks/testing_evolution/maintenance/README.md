# Settlement maintenance replay

Seven cumulative application and consumer snapshots of the same synthetic
[settlement system](../../settlement/README.md), from the archived combined
suite (v0) to a real v5-to-v6 data migration. The release numbers are study
steps, not Snektest versions. Replay uses frozen inputs and needs no model.
See [observations and limits](OBSERVATIONS.md) for the original authoring runs
and [independent grading](../GRADING.md) for the final fault comparisons.

## Run one selection

Use the prepared Linux, GIL-enabled CPython 3.15 virtual environment with the
[archived dependency pins](../../settlement/dependencies.txt), an installed
Snektest wheel and a trusted Redis 7.4.12 executable. The reference is Python
3.15.0 and Snektest `0.17.1.dev0`; exact wheel and Redis hashes are in
[`snapshots.json`](snapshots.json). The replay verifies the installed package
against the supplied wheel, not an editable checkout. An alternate wheel
accepted by the original verifier is a new runtime contrast, not the reference
run (`reference_artifacts: false`). The optional strict checker was ty 1.4.0.
Replay installs nothing. See the [original requirements](../../settlement/README.md#prepare-a-disposable-environment)
for GNU patch, readable procfs and Linux child supervision support.

Keep this directory and `benchmarks/settlement/` in their original relative
layout. Set `MAINT` to the absolute path of this directory and `PY`, `WHEEL`,
`REDIS`, and (for `--ty`) `TY` to absolute paths to the prepared executables and
wheel. Use a short, owner-only scratch directory outside any checkout, with a local
filesystem and enough pathname room for Unix sockets. `mktemp -d` is suitable
if it chooses a short temporary root.

```sh
umask 077
SCRATCH=$(mktemp -d)
cd "$SCRATCH"
replay() {
  "$PY" -IB "$MAINT/replay.py.txt" \
    --scratch "$SCRATCH" --wheel "$WHEEL" --redis "$REDIS" "$@"
}

# Reconstruct and compile all seven pairs, all 14 faults and the witness suite.
# Also check all consumer snapshots with their frozen strict ty configuration.
replay --verify-only --ty "$TY"

# Healthy v6 migration, from a used sibling v5 installation.
migration=settlement_suite/test_migration.py::test_offline_v5_upgrade_preserves_reports_receipts_postings_and_reservations
replay --app v6 --suite v6 --mode workers "$migration"

# The same maintained test against the faulty upgrade (expected exit 1).
replay --app v6 --suite v6 --mode workers --fault migration-lost-reservation "$migration"

# Earlier consumer against newer wire format: an intentional assertion red.
replay --app v2 --suite v1 --mode reverse \
  settlement_suite/test_settlement.py::test_nested_export_is_historical_and_reconcile_repairs_damage

# Reproduce the separate migration reachability witness, not a maintenance grade.
witness=test_controls.py::test_v5_upgrade_keeps_existing_pending_refund_reservation
replay --app v6 --suite witness --mode local "$witness"
replay --app v6 --suite witness --mode local --fault migration-lost-reservation "$witness"
```

Without selectors, replay runs the whole chosen suite. Defaults are app v6,
suite v6, and `workers` (two Snektest workers, distinct from the service's
book/export processes). `local` uses the ordinary sequential runner; `reverse`
reverses the local plan. Pass one or more exact relative `file::function`
selectors. The driver previews collection and checks that the run matches the
preview in exact order. `--fault SLUG` applies one of the 14 v6 variants listed in
`snapshots.json`; omit it for the healthy app. The v5 upgrade source stays
unmodified even when the target is a fault. Choose `--app v5 --suite v6` with the
migration selector for the earlier-app compatibility control.

Exit **0** means all selected cases passed (or verification succeeded), **1**
means a completed run with assertion reds and clean supervision, and **2**
means a usage, setup, execution, or audit problem rather than an assertion-only
result. Output includes each selector, status, and where available exception
type and assertion line. A red at a readiness assertion is not evidence that
the intended behavior broke; inspect the private diagnostic. Green runs
remove their disposable trees. Reds and failed audits retain private reports
under scratch; if cleanup cannot be certified the lab is retained for inspection.
Keep those raw diagnostics out of the archive.

## Inputs and ownership

- [`inputs.sha256`](inputs.sha256) binds the inert deltas and witness to the
  original replay helper and archive lock. The helper verifies and stages the
  original app and combined suite, including applying
  [`replay-cleanup.patch`](../../settlement/replay-cleanup.patch) **before any
  consumer is run**. Each patch applies to a fresh copy without fuzz. App
  deltas live in [`apps/`](apps/); suite deltas in [`suites/`](suites/). The v5
  suite is byte-identical to v4; the witness reuses v0's patched support.
- `snapshots.json` fingerprints each frozen tree: SHA-256 of lines
  `FILE_SHA256␠␠RELATIVE_POSIX_NAME` followed by LF, sorted by relative name.
  The archived strict `ty.toml` and empty project boundary are included in suite
  fingerprints. Six historical faults reuse their original patches; three
  semantic ports and five new faults have their own [`faults/`](faults/) deltas.
  Each fault must reproduce exactly one changed v6 file with its frozen hash.
- The original [supervisor](../../settlement/supervise.py.txt) runs collection
  and execution in separate disposable suite copies. The only supervisor
  overlay makes `UV_CACHE_DIR` private before setting `XDG_CACHE_HOME`. No
  service, proxy, Python, or user configuration is inherited. HTTP uses loopback;
  every broker is a private Unix socket (`--port 0 --save '' --appendonly no
  --unixsocketperm 700`). Per-operation waits and the 110-second outer command
  bound cover setup as well as execution. The supervisor checks command suite
  and target app digests and drains only descendants it owns. The driver also
  checks the sibling v5 tree around **both** commands. Forced cleanup, changed
  inputs, or teardown/background diagnostics are not clean results. This is
  supervision for trusted inputs, not a network or filesystem sandbox or a
  guarantee against hard supervisor death or stalled kernel I/O.
