# Settlement system benchmark

Replay an independent consumer suite and its post-hoc follow-up on a frozen,
synthetic Flask/SQLite/Celery application. The two suites use real loopback HTTP,
private Redis, solo workers, a report subprocess, and Linux filesystem events.
No models, framework-private helpers, mocks, or production application changes
are needed. This is a systems-testing case study, not a CI benchmark or a
comparison with another test runner.

[Application contract](frozen/README.md) · [Study protocol](PROTOCOL.md) ·
[Results and limitations](RESULTS.md) · [Separate isolation matrix](../isolation/README.md)

| Input | What's archived |
| --- | --- |
| [`frozen/`](frozen/) | The exact application source (inert `*.py.txt`). The contract's lab setup was made portable; the behavioral contract is unchanged. |
| [`first/`](first/) | The first six cases and their support, frozen before grading. |
| [`combined/`](combined/) | Two diffs from the first suite and the separate in-flight case. Reconstructs all eight post-hoc cases. |
| [`faults/`](faults/) | Nine single-fault diffs, independently applied to the reference, with triggers, intended outcomes, and original hashes in `manifest.json`. Witness selectors there describe historical validation, not consumer scores or current replay targets. |
| [`evidence/`](evidence/) | Normalized historical and portable replay results (not service logs, captured output, or process IDs). |

## Prepare a disposable environment

Use Linux with a local filesystem, readable procfs, child subreaper support,
`waitid(P_PIDFD)` (Linux 5.4+) and `/usr/bin/patch` (GNU patch). Supply a
GIL-enabled CPython 3.15 virtual environment and an explicit, trusted Redis
**7.4.12** executable. The archived runs used CPython 3.15.0 on Linux x86_64.
Do not start a shared Redis server for this benchmark. The launcher starts a
per-case broker with `--port 0 --save '' --appendonly no` and an owner-only
Unix socket; HTTP never leaves loopback.

Provide a local Snektest **0.17.0** wheel or a built **0.17.x development**
wheel, not an editable checkout. The development wheel need not be published.
A checkout wheel can be produced with `uv build --wheel --out-dir "$LAB/wheels"`
from its source tree, before assigning `WHEEL` to that absolute wheel filename.
Use the bundled [`dependencies.txt`](dependencies.txt) to pin all runtime
packages except Snektest. For example, with `ARCHIVE` the absolute path to this
directory, `PY315` the absolute path to an existing GIL-enabled Python 3.15,
and `WHEEL` and `REDIS` the absolute paths to the local artifacts:

```sh
umask 077
LAB=$(mktemp -d /tmp/snek.XXXXXX)
export UV_CACHE_DIR="$(uv cache dir)"
export XDG_CACHE_HOME="$LAB/cache"
uv --no-config venv --python "$PY315" "$LAB/env"
PY="$LAB/env/bin/python"
uv --no-config pip install --python "$PY" -r "$ARCHIVE/dependencies.txt" "$WHEEL"
```

The `uv` preparation may download ordinary packages. Replay itself uses no
network besides loopback HTTP. It verifies the installed package against the
provided wheel and prints the wheel and Redis SHA-256 values with their
versions. These identify the replay, not an assertion that a new wheel or
machine matches the historical measurement. An existing correctly pinned
disposable environment also works; the replay does not install or change it.

## Replay

Use a short, owner-only `LAB` **outside any checkout** (to fit the Unix socket
pathname). Run the script explicitly; no benchmark test is importable as Python
from this archive. These are shell commands, not Snektest selectors to run in
the checkout.

```sh
replay() {
  "$PY" -IB "$ARCHIVE/replay.py.txt" \
    --scratch "$LAB" --wheel "$WHEEL" --redis "$REDIS" "$@"
}

# Verify all staged source trees, patches, runtime inputs, and the wheel.
replay --verify-only
# Optional strict typing of both staged consumer suites; TY is an absolute ty path.
replay --verify-only --ty "$TY"

# Healthy combined suite, full local and two-worker runs (the defaults).
replay
# Each fault, both full-suite and exact-selector contrasts, local and workers.
replay --fault all --shape both --mode both
# A shorter contrast, including queued and in-flight interruption, with workers.
replay --fault skip-booked --shape exact --mode workers
# The independent first suite on reference and all faults, as originally graded.
replay --suite first --fault all --shape full --mode local
# The independent first suite's exact confirmations of the six nonzero runs.
replay --suite first --fault all --shape exact --mode local
# Local order control, same eight cases in reverse.
replay --mode local --reverse
```

Repeat `--fault SLUG` to select specific faults. `--shape exact` validates
an exact selector with `--collect-only` on both builds then runs a fresh
healthy/fault pair. `skip-booked` has two exact targets in the combined suite.
The first suite has no exact fault witness for its three green survivors; use
full mode for them. `--shape full` previews and checks the complete ordered
plan and runs one healthy full control per requested mode, then each fault.
For a healthy exact selector alone, use `--shape exact --selector 'file::name'`
with the relative selector from [historical.json](evidence/historical.json).

Replay exits **0** when the requested contrasts match, including intentional
nonzero child exits. Rows report the child's exit code, ordered selection
(`.` means the suite), number of passes, non-passing selector/type/site, and
leader wall time. For assertion failures it checks the recorded line in the
test function, not merely an exit code. For a nested check (such as the reader
status check), this is the calling line, not the inner assertion. An unexpected result or cleanup
problem stops the replay; there are no retries. The first suite's late cases
reproduce a classification, not the stronger direct assertions of the
combined suite. See [Results](RESULTS.md) for what the historical service
observations established independently of waiting.

## Ownership and cleanup

The launcher stages all nine fault trees and both suites under a new private
lab. It verifies the reconstructed historical sources before adding an empty
project-boundary file and a [replay-only cleanup patch](replay-cleanup.patch).
The patch changes **no test assertions, app behavior, or deadlines**. It limits
the fixture's signals to its owned `Popen` children instead of targeting
process groups after reaping; the outer supervisor adopts and audits any
orphaned service descendants. The unmodified source bytes remain recoverable
and are checked before applying this patch.

The Linux [supervisor](supervise.py.txt) gives each CLI command a new suite copy
and a fresh home, temp and cache environment; service, proxy and user settings
are not inherited. It compares suite/app digests before and after each command,
checks case-state removal on normal completion, and audits the child report
independently. It uses an outer 110-second command bound, waits briefly for
ordinary tracker exit,
and sends TERM then KILL only to its own children, verified via `waitid` on
pidfds. It reaps adopted descendants, even in a different process group or
session. Forced cleanup is not a successful result. Child output and case
service logs are disposable within the lab; successful and ordinary failed
replays remove it. If the supervisor cannot certify cleanup the launcher can
retain the private lab and prints its path for inspection. Hard supervisor
death and stuck kernel/filesystem I/O are outside these bounds. This is
supervision, not a filesystem or network sandbox; use trusted executables and
inputs. Do not copy raw diagnostic artifacts into the repository.
