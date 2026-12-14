# Paired diagnosis/repair operator

## Replay the completed pilot

From the Snektest checkout root on a POSIX host with Bash and `uv`:

```bash
bash benchmarks/diagnosis_repair/replay.sh
```

Use a synced locked dev environment (the pilot ran on Linux with CPython
3.15.0 and ty 1.4.0). If needed, prepare the environment and populate the uv
cache first; these setup commands can fetch dependencies:

```bash
uv sync --locked --group dev
uv run --locked --no-sync --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
    python -B -m pytest --version
```

The replay itself is offline and makes no model calls. It creates a fresh
external directory under `${TMPDIR:-/tmp}`. To choose another existing parent
outside the checkout, pass it as the sole argument. The script prints the
path where it leaves all generated evidence. It invokes the original operator
as `python -B …/operator.py.txt` with `uv`'s pinned pytest overlay and the
checkout as the working directory. It preflights the nine variants, stages seed
`318347`, and checks all six job mappings and broken selectors before restoring
any submission. It then restores only the checked app and notes, runs the
staged `./check` once per job, and grades twice. It compares assignments,
preflight cases and input hashes, first-check exits, checked app hashes,
and both grades with `results.json`. It does not replace the freshly staged
`CI.txt` or try to match console timing and addresses across runs.

`assets/`, `operator.py.txt`, `PROTOCOL.md`, `prompt.txt`, `numeric.json`, and
`collect.py.txt` preserve the original bytes. `submissions/jobNN/app.py.txt`
is the exact checked snapshot; the triage and diagnosis notes are unchanged.
The archived `CI.txt` files are the original synthetic console reports, with
end-of-line whitespace removed and transient object addresses replaced by
`[address]` in job06. The original reports already had private paths normalized
by the operator. `results.json` records both original and archived CI hashes,
the assignment and checked app hash, the first check's launcher/ty/public exit
codes, and the common machine result from the two original grades. The check
launcher exit follows from the original completed check's recorded `ok` flag.
Check logs and raw sessions are not included. `numeric.json` is the sanitized
historical metrics export; the collector source documents its derivation, but
replay does not reproduce those metrics or certify the order or quality of the
written diagnoses. In particular, unclassified calls leave diagnosis-before-edit
unverified by the numeric collector.

## Run the operator manually

This operator stages and scores **six jobs**, with no model calls. Use only
trusted synthetic inputs: the app, tests, and hidden scripts execute with the
operator's OS permissions. Nothing here is a sandbox. Keep the checkout read-only
and the operator, `assets/`, archived answers, and the run's `private/` area out
of participant context. A participant gets only the assigned `work/jobNN` as a
working directory; the relative `./check` launcher needs the adjacent
operator-managed run layout to work.

The archived operator reads `assets/` next to `operator.py.txt`, regardless of
the script extension. Run from the checkout root and use fresh output directories
for both `preflight` and `stage`. The commands do not update installed dependencies
(`--no-sync`); `--offline` makes missing cached extras a setup error.

```sh
OP="$PWD/benchmarks/diagnosis_repair/operator.py.txt"
D=$(mktemp -d "${TMPDIR:-/tmp}/snek-diagnosis.XXXXXXXX")  # outside the checkout
RUN="$D/paired"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$(uv cache dir)}"
export XDG_CACHE_HOME="$D/cache" PYTHONDONTWRITEBYTECODE=1
mkdir "$XDG_CACHE_HOME"
operate() {
    uv run --offline --locked --no-sync --with pytest==9.2.0 --with pytest-asyncio==1.5.0 \
        python -B "$OP" "$@"
}
operate preflight "$D/preflight"
operate stage "$RUN" --seed 318347
# After the jobs and manual review, from the checkout root:
operate grade "$RUN"
```

The CLI returns 0 for a green command, 1 for failed preflight/grade evidence,
and 2 for an operator/setup error. Do not distribute a partially staged run.
Do not overwrite a run or reuse its work directories for a new experiment.

### 1. Inspect preflight

The three input directories at `assets/{ledger,dispatch,overlay}` each need
`SPEC.md`, `app.py.txt`, `test_snektest.py.txt`, `test_pytest.py.txt`,
`fixed.py.txt`, `shallow.py.txt`, `hidden.py.txt`, and `KEY.md`. The operator
copies sources under their execution names, never imports them in its own
process, and does not change the originals. Inputs must be small, regular files.

Inspect `preflight.json` and the per-subject/variant `collect.log`, `public.log`,
`types.log`, and `hidden.log` beneath the output directory. In each pair, verify
that the selector set is the same and that the same named test fails for the
intended reason on broken: ledger assertion, dispatch `TimeoutError`, overlay
fixture setup error. In dispatch the test/application must supply a short async
deadline; an outer process timeout **is not** the intended signal. Inspect the
tracebacks for incidental errors, message quality, and causal parity; the
machine check uses simple status/marker matching, not semantic analysis. Both
public suites and strict typing must pass on both fixed and shallow. Broken
hidden exits 1 without `VERIFIED`; shallow hidden ends in `AssertionError`;
fixed hidden exits 0 and prints a line `VERIFIED`. The operator does not grade
`KEY.md`; use it in the manual review.

### 2. Stage and run jobs

Stage shuffles the subject pairs and then the two arms within each pair with the
supplied seed. `private/jobs.json` is the mapping and frozen work inventory
(file digests and modes, directory names). Keep that file and the seed private.
`work/job01` to `work/job06` each contain the broken app, public test, spec,
strict config, framework's staged product guidance, and `CI.txt` from a real
broken run. The CI console text is retained with private paths substituted.
No fixed/shallow app, hidden script, rubric, or opposite-arm test is in a job.

Give participants the separate instructions; the tool emits no prompt.
Only `app.py` may change and only `triage.txt` and `diagnosis.txt` may be added.
Collect transcripts or equivalent evidence to review triage before
investigation and diagnosis before editing. The tool does not infer a chronology
from mtimes or grade the prose. The two distinct jobs in a pair may run their
`./check` commands concurrently; each job has its own check history and each
invocation uses fresh scratch directories. Never overlap checks for the same
job. Leave that job's files unchanged while it is checking, and wait for all
checks and edits to finish before grading. To run a participant check:

```sh
cd "$RUN/work/job01"   # substitute assigned job
./check
```

A check consumes one attempt, even if the workspace fails validation. An
argument error or missing runtime before attempt reservation does not consume
an attempt. There are two reservations maximum; a third is refused. The
attempts live under `private/checks/jobNN/{1,2}` with the checked app bytes,
any notes present at the check, exit/timeout metadata, and logs. A check
executes strict ty and the assigned public arm using a fresh snapshot outside
`work/jobNN`. It never runs hidden. A successful latest check is not itself a
grade. Do not give participants access to `private/`; filesystem access controls
or supervision are the operator's responsibility, not the launcher's.

### 3. Review, then grade

After manual review, run `grade` on the same staged directory. It rejects
unknown files/directories, symlinks, non-regular files (including hardlinks),
and byte/mode changes to frozen work files. It requires the final app digest to
match the last completed check, with no timeout or truncated output in that
attempt. A completed check that returned ordinary test/type failures can still
be independently rescored. The check budget, history, and frozen inventories
are operator-owned records, not an adversarial anti-tamper system.

For eligible jobs, grade collects and runs **both** original runner arms on
only the final `app.py`, using the frozen asset bytes and configuration. It runs
ty separately from runtime execution, on the app and each pristine public test,
and runs the hidden script twice in independent fresh directories. The two
public suites must collect the frozen names and report all tests passed, both
ty commands must succeed, and both hidden runs must exit zero with `VERIFIED`.
Timeouts, truncated logs, and partial success do not earn a green grade.
`private/grade-*` retains per-job JSON with check history, command results, and
copies/logs for accepted checks and rescoring; rejected jobs retain a reason
and original history remains in `private/checks/`. A repeat grade creates new
evidence; it does not restore attempt budget. Prose and action order still need
the manual rubric.

## Commands and isolation

All runner invocations use the same pinned `uv` Python. Commands below show the
argv after replacing the resolved binaries with `python` and `ty`:

```sh
python -B -m snektest --no-cache test_public.py
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -B -m pytest -q -p pytest_asyncio.plugin -p no:cacheprovider test_public.py
# Collection adds --collect-only immediately before test_public.py.
ty check --config-file strict.ty.toml --python "$PYTHON" \
    --extra-search-path "$CHECKOUT" --extra-search-path "$PYTEST_OVERLAY" \
    --output-format concise app.py test_public.py
python -B hidden.py
```

`strict.ty.toml` is copied from `benchmarks/comparison/score-strict.ty.toml`.
`PYTHON` above denotes the active uv interpreter; `CHECKOUT` denotes the repo
root. `PYTEST_OVERLAY` is the site-packages directory containing the pinned
`pytest-asyncio` distribution in that interpreter (the `uv --with` overlay).
The operator and staged `./check` driver find it from installed metadata and
pass it to ty explicitly because runtime `.pth` loading does not make it visible
to ty.
Both arms use the same search paths and unchanged strict rules. Pytest uses
`asyncio_mode = "auto"` and function-scope fixture loops.
Each collection, public run, checker invocation, and hidden run gets a clean
working directory, private `HOME`, temp and XDG cache directories, a 15-second
process deadline, and a retained combined-output limit of 128 KiB. POSIX
timeouts kill the subprocess group. These controls are for reproducibility,
not security or resource isolation from hostile code.
